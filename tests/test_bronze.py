"""Parquet da TLC → NDJSON (DuckDB real) → partição da bronze (BigQuery falso).

O Parquet é sintético, gravado pelo próprio DuckDB em tmp_path. Nada toca a GCP: o
client do BigQuery é um fake que só anota o que receberia.
"""

import gzip
import json
from datetime import UTC, date, datetime

import duckdb
from google.cloud import bigquery

from ingestion.bronze import CargaBronze, parquet_para_ndjson
from ingestion.cli import ler_argumentos

JAN_2022 = date(2022, 1, 1)
AGORA = datetime(2026, 12, 13, 15, 4, 5, tzinfo=UTC)


def gravar_parquet(caminho):
    """Nomes com maiúsculas como a TLC publica (VendorID, Airport_fee) e um TIMESTAMP_NS."""
    duckdb.sql(
        "COPY (SELECT 2::INTEGER AS VendorID,"
        " TIMESTAMP_NS '2022-01-01 00:35:40.123456789' AS tpep_pickup_datetime,"
        " 1.25::DOUBLE AS Airport_fee, NULL::VARCHAR AS store_and_fwd_flag)"
        f" TO '{caminho.as_posix()}' (FORMAT PARQUET)"
    )


class BigQueryFake:
    """Anota cada load em vez de chamar a API."""

    project = "projeto-do-adc"

    def __init__(self):
        self.cargas = []

    def load_table_from_file(self, arquivo, destino, job_config):
        self.cargas.append({"conteudo": arquivo.read(), "destino": destino, "config": job_config})
        return self

    def result(self):  # o "job" é o próprio fake: o load termina na hora
        return self


def test_parquet_vira_ndjson_com_chaves_minusculas_e_timestamp_curto(tmp_path):
    """Protege contra o JSON (case-sensitive) ter VendorID e vendorid, ou timestamp longo."""
    parquet, saida = tmp_path / "jan.parquet", tmp_path / "jan.jsonl.gz"
    gravar_parquet(parquet)

    parquet_para_ndjson(parquet, saida, JAN_2022, agora=AGORA)

    linhas = gzip.decompress(saida.read_bytes()).decode("utf-8").splitlines()
    assert [json.loads(linha) for linha in linhas] == [
        {
            "dt": "2022-01-01",
            "data_ingestao": "2026-12-13T15:04:05Z",
            "payload": {
                "vendorid": 2,
                "tpep_pickup_datetime": "2022-01-01T00:35:40",
                "airport_fee": 1.25,
                "store_and_fwd_flag": None,
            },
        }
    ]


def test_pasta_hive_do_caminho_nao_vira_coluna_no_payload(tmp_path):
    """Protege contra o DuckDB ler dt=AAAA-MM-01 do caminho e criar uma coluna que a TLC não tem."""
    pasta = tmp_path / "raw" / "yellow" / "dt=2022-01-01"
    pasta.mkdir(parents=True)
    gravar_parquet(pasta / "jan.parquet")

    parquet_para_ndjson(pasta / "jan.parquet", tmp_path / "jan.jsonl.gz", JAN_2022, agora=AGORA)

    linha = json.loads(gzip.decompress((tmp_path / "jan.jsonl.gz").read_bytes()))
    assert sorted(linha["payload"]) == [
        "airport_fee",
        "store_and_fwd_flag",
        "tpep_pickup_datetime",
        "vendorid",
    ]


def test_carga_troca_so_a_particao_do_mes_com_payload_json(tmp_path):
    """Protege contra o load apagar a bronze toda, duplicar o mês ou gravar payload STRING."""
    ndjson = tmp_path / "jan.jsonl.gz"
    ndjson.write_bytes(b"ndjson do mes")
    bq = BigQueryFake()

    CargaBronze(
        projeto="nyc-taxi-lab-dev", dataset="bronze", tabela="yellow_viagens", client=bq
    ).carregar_ndjson(ndjson, JAN_2022)

    [carga] = bq.cargas
    assert carga["destino"] == "nyc-taxi-lab-dev.bronze.yellow_viagens$20220101"
    assert carga["conteudo"] == b"ndjson do mes"
    config = carga["config"]
    assert config.source_format == bigquery.SourceFormat.NEWLINE_DELIMITED_JSON
    assert config.write_disposition == bigquery.WriteDisposition.WRITE_TRUNCATE
    assert [(c.name, c.field_type) for c in config.schema] == [
        ("dt", "DATE"),
        ("data_ingestao", "TIMESTAMP"),
        ("payload", "JSON"),
    ]
    assert config.time_partitioning.type_ == bigquery.TimePartitioningType.DAY
    assert config.time_partitioning.field == "dt"


def test_tabela_da_bronze_vem_das_variaveis_de_ambiente(monkeypatch):
    """Protege contra o Cloud Run Job carregar em outro projeto ou tabela que o configurado."""
    for nome in ["GCP_PROJECT", "BQ_DATASET_BRONZE", "BQ_TABLE_BRONZE", "DUCKDB_MEMORY_LIMIT"]:
        monkeypatch.delenv(nome, raising=False)
    padrao = ler_argumentos([])
    assert (padrao.projeto, padrao.dataset_bronze, padrao.tabela_bronze) == (
        None,  # sem GCP_PROJECT, vale o projeto do ADC
        "bronze",
        "yellow_viagens",
    )
    assert (padrao.memoria_duckdb, padrao.sem_bronze) == ("1GB", False)

    monkeypatch.setenv("GCP_PROJECT", "nyc-taxi-lab-dev")
    monkeypatch.setenv("BQ_DATASET_BRONZE", "bronze_v2")
    monkeypatch.setenv("BQ_TABLE_BRONZE", "viagens_json")
    args = ler_argumentos([])
    assert (args.projeto, args.dataset_bronze, args.tabela_bronze) == (
        "nyc-taxi-lab-dev",
        "bronze_v2",
        "viagens_json",
    )


def ndjson_de(tmp_path, select):
    """Converte um Parquet de 1 linha feito com `select` e devolve a linha do NDJSON."""
    parquet, saida = tmp_path / "x.parquet", tmp_path / "x.jsonl.gz"
    duckdb.sql(f"COPY (SELECT {select}) TO '{parquet.as_posix()}' (FORMAT PARQUET)")
    parquet_para_ndjson(parquet, saida, JAN_2022, agora=AGORA)
    return gzip.decompress(saida.read_bytes()).decode("utf-8")


def test_nan_e_infinito_viram_null_para_o_json_ser_valido(tmp_path):
    """Protege contra um NaN gravado cru (JSON inválido) fazer o BigQuery rejeitar o mês inteiro."""
    linha = ndjson_de(tmp_path, "'NaN'::DOUBLE AS extra, 'inf'::DOUBLE AS mta_tax")
    assert json.loads(linha)["payload"] == {"extra": None, "mta_tax": None}
