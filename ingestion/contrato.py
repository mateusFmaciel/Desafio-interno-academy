"""Contrato físico do parquet 2011+ (docs/arquitetura.md, seção 5).

Só padroniza a forma: nomes em minúsculo, um tipo por coluna (o mais largo) e NULL nas
colunas que o mês não tem. Não filtra linhas nem muda valores: regra de negócio fica
no Dataform. Sem isso, a tabela externa do BigQuery quebra com o erro `cpp_type` ao ler
meses com tipos diferentes (por exemplo, INT64 em 2023 e DOUBLE em 2022).

Tipos confirmados nos rodapés reais de 2021-01 a 2026-06 (spike de 2026-12-01).
"""

from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq

LINHAS_POR_LOTE = 128 * 1024

CONTRATO = pa.schema(
    [
        ("vendorid", pa.int64()),  # INT64 até 2023-01, INT32 a partir de 2023-02
        ("tpep_pickup_datetime", pa.timestamp("us")),
        ("tpep_dropoff_datetime", pa.timestamp("us")),
        ("passenger_count", pa.float64()),  # DOUBLE até 2023-01, INT64 a partir de 2023-02
        ("trip_distance", pa.float64()),
        ("ratecodeid", pa.float64()),  # DOUBLE até 2023-01, INT64 a partir de 2023-02
        ("store_and_fwd_flag", pa.string()),  # large_string a partir de 2023-02
        ("pulocationid", pa.int64()),  # INT32 a partir de 2023-02
        ("dolocationid", pa.int64()),  # INT32 a partir de 2023-02
        ("payment_type", pa.int64()),
        ("fare_amount", pa.float64()),
        ("extra", pa.float64()),
        ("mta_tax", pa.float64()),
        ("tip_amount", pa.float64()),
        ("tolls_amount", pa.float64()),
        ("improvement_surcharge", pa.float64()),
        ("total_amount", pa.float64()),
        ("congestion_surcharge", pa.float64()),
        ("airport_fee", pa.float64()),  # vira Airport_fee a partir de 2023-02
        ("cbd_congestion_fee", pa.float64()),  # nova em 2025-01
        ("request_source", pa.string()),  # nova em 2026-06
    ]
)


class ContratoInvalido(Exception):
    """O arquivo tem uma coluna que o contrato não conhece: falha em vez de descartar."""


def aplicar_contrato(origem: Path, destino: Path) -> None:
    """Reescreve `origem` em `destino` no schema CONTRATO, lote a lote (pouca memória)."""
    with pq.ParquetFile(origem) as arquivo:  # fecha o arquivo antes do unlink no job
        nomes = arquivo.schema_arrow.names
        originais = {nome.lower(): nome for nome in nomes}
        if len(originais) != len(nomes):
            raise ContratoInvalido(f"colunas repetidas sem diferenciar maiúsculas: {origem.name}")
        desconhecidas = sorted(set(originais) - set(CONTRATO.names))
        if desconhecidas:
            raise ContratoInvalido(f"colunas fora do contrato em {origem.name}: {desconhecidas}")

        with pq.ParquetWriter(destino, CONTRATO) as saida:
            for lote in arquivo.iter_batches(batch_size=LINHAS_POR_LOTE):
                colunas = [_coluna(lote, originais.get(campo.name), campo) for campo in CONTRATO]
                saida.write_batch(pa.RecordBatch.from_arrays(colunas, schema=CONTRATO))


def _coluna(lote: pa.RecordBatch, nome_original: str | None, campo: pa.Field) -> pa.Array:
    if nome_original is None:
        return pa.nulls(lote.num_rows, campo.type)  # coluna que ainda não existia no mês
    try:
        # cast seguro: falha se um valor não couber no tipo, em vez de truncar.
        return lote.column(nome_original).cast(campo.type)
    except pa.ArrowInvalid as erro:
        raise ContratoInvalido(f"coluna {nome_original} não cabe em {campo.type}: {erro}") from erro
