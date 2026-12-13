"""Carga de um mês na bronze do BigQuery: Parquet da TLC → NDJSON (DuckDB) → partição `dt`.

Cada linha do NDJSON tem só 3 campos: `dt` (mês do arquivo), `data_ingestao` (instante
UTC da execução) e `payload` (a corrida inteira, como objeto JSON). Assim a bronze não
quebra com schema drift: coluna nova, sumida ou com outro tipo continua cabendo no
`payload`. O contrato de tipos fica na entrada da silver (memoria/v2.md).

- As chaves do `payload` vão em minúsculas: o tipo JSON do BigQuery é case-sensitive, e a
  TLC já publicou `Airport_fee` e `airport_fee`, `VendorID` e `vendorid`.
- Timestamps vão como `AAAA-MM-DDTHH:MM:SS`: o DuckDB gravaria com espaço e até 9 casas
  de nanossegundo, o que só gasta bytes.
- O NDJSON sai em gzip: o disco do Cloud Run é RAM, e o arquivo sem compressão de um mês
  passa de 1 GB.
"""

from __future__ import annotations

from datetime import UTC, date, datetime
from pathlib import Path

import duckdb

SCHEMA_BRONZE = [("dt", "DATE"), ("data_ingestao", "TIMESTAMP"), ("payload", "JSON")]


def _texto(valor: str) -> str:
    """Literal SQL entre aspas simples (caminhos e chaves vêm de fora do código)."""
    return "'" + valor.replace("'", "''") + "'"


def _coluna(nome: str) -> str:
    return '"' + nome.replace('"', '""') + '"'


def parquet_para_ndjson(
    parquet: Path,
    saida: Path,
    mes: date,
    *,
    agora: datetime,
    memoria: str = "1GB",
    threads: int = 2,
) -> None:
    """Grava `saida` (NDJSON gzip), uma linha por corrida do `parquet`."""
    with duckdb.connect() as con:
        # Limites para caber no Cloud Run; a ordem das linhas não importa para a bronze.
        con.execute(f"SET memory_limit = {_texto(memoria)}")
        con.execute(f"SET threads = {int(threads)}")
        con.execute("SET preserve_insertion_order = false")
        # Spill em disco na pasta da tarefa (apagada no fim), não no diretório da imagem.
        con.execute(f"SET temp_directory = {_texto((saida.parent / 'duckdb').as_posix())}")
        con.execute("SET TimeZone = 'UTC'")  # TIMESTAMPTZ formatado em UTC, não no fuso local

        # Sem hive_partitioning: num caminho com dt=AAAA-MM-01/, o DuckDB criaria a coluna dt
        # dentro do payload (o dt da bronze é o campo de fora).
        origem = f"read_parquet({_texto(parquet.as_posix())}, hive_partitioning = false)"
        campos = []
        for nome, tipo, *_ in con.execute(f"DESCRIBE SELECT * FROM {origem}").fetchall():
            valor = _coluna(nome)
            if tipo.startswith("TIMESTAMP"):
                valor = f"strftime({valor}, '%Y-%m-%dT%H:%M:%S')"
            elif tipo in ("DOUBLE", "FLOAT"):
                # O DuckDB grava NaN e Infinity sem aspas: JSON inválido, que faria o
                # BigQuery rejeitar o mês inteiro. Viram null, como um valor ausente.
                valor = f"CASE WHEN isfinite({valor}) THEN {valor} END"
            campos.append(f"{_texto(nome.lower())}, {valor}")

        con.execute(
            f"""
            COPY (
              SELECT
                DATE {_texto(mes.isoformat())} AS dt,
                {_texto(f"{agora.astimezone(UTC):%Y-%m-%dT%H:%M:%S}Z")} AS data_ingestao,
                json_object({", ".join(campos)}) AS payload
              FROM {origem}
            ) TO {_texto(saida.as_posix())} (FORMAT JSON, COMPRESSION gzip)
            """
        )


class CargaBronze:
    """Troca a partição do mês na bronze (`WRITE_TRUNCATE` em `tabela$AAAAMMDD`).

    Rodar o mesmo mês de novo só substitui a partição: nunca duplica corridas. O client vem
    do ADC (sa-ingestao), nunca de chave JSON.
    """

    def __init__(
        self,
        *,
        projeto: str | None,
        dataset: str = "bronze",
        tabela: str = "yellow_viagens",
        client=None,
        memoria: str = "1GB",
    ):
        if client is None:
            from google.cloud import bigquery  # importa só quando a carga é usada

            client = bigquery.Client(project=projeto)
        self.client = client
        self.tabela = f"{projeto or client.project}.{dataset}.{tabela}"
        self.memoria = memoria

    def carregar_ndjson(self, ndjson: Path, mes: date) -> None:
        from google.cloud import bigquery

        config = bigquery.LoadJobConfig(
            source_format=bigquery.SourceFormat.NEWLINE_DELIMITED_JSON,
            write_disposition=bigquery.WriteDisposition.WRITE_TRUNCATE,
            schema=[bigquery.SchemaField(nome, tipo) for nome, tipo in SCHEMA_BRONZE],
            # Partição diária em dt (sempre dia 01): o decorador $AAAAMM01 é de partição DAY.
            time_partitioning=bigquery.TimePartitioning(
                type_=bigquery.TimePartitioningType.DAY, field="dt"
            ),
        )
        # A partição no decorador: o WRITE_TRUNCATE troca só o mês, não a tabela inteira.
        destino = f"{self.tabela}${mes:%Y%m%d}"
        with ndjson.open("rb") as arquivo:
            self.client.load_table_from_file(arquivo, destino, job_config=config).result()

    def carregar(self, parquet: Path, mes: date, *, agora: datetime) -> None:
        """Converte o Parquet ao lado dele mesmo e carrega a partição do mês."""
        ndjson = parquet.with_name(parquet.stem + ".jsonl.gz")
        parquet_para_ndjson(parquet, ndjson, mes, agora=agora, memoria=self.memoria)
        try:
            self.carregar_ndjson(ndjson, mes)
        finally:
            ndjson.unlink(missing_ok=True)  # libera a RAM do /tmp antes do upload no GCS
