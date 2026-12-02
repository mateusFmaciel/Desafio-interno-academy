"""Gera as respostas de referência de Q1–Q9 sobre os arquivos reais de 2022-01.

- `--base bruta` (padrão): `esperado_2022_01.json`, a tabela da TLC como o enunciado manda.
- `--base deduplicada`: `esperado_2022_01_dedup.json`, o que a gold enxerga (ver
  `responder_deduplicado`).

Uso (os arquivos vêm da ingestão local, em `dados/`, que fica fora do Git):

    uv run python -m ingestion --inicio 2022-01 --fim 2022-01 --destino local
    uv run python -m tests.gabarito.gerar_esperado [--base deduplicada] \
        --parquet dados/raw/yellow/dt=2022-01-01/yellow_tripdata_2022-01.parquet \
        --zonas dados/raw/misc/taxi_zone_lookup.csv
"""

import argparse
import hashlib
import json
import re
from datetime import date
from pathlib import Path

import duckdb

from tests.gabarito.gabarito import (
    ARQUIVO_ESPERADO,
    ARQUIVO_ESPERADO_DEDUP,
    responder,
    responder_deduplicado,
)

BASES = {
    "bruta": "trips = o parquet da TLC sem alteração (enunciado).",
    "deduplicada": "Q1–Q5: trips deduplicada pela Q5. Q6–Q9: deduplicada e aprovada pelas"
    " 11 regras da silver (docs/dashboard-spec.md, seção 2), como silver.yellow_viagens.",
}


def carregar(con: duckdb.DuckDBPyConnection, parquet: Path, zonas: Path) -> None:
    """Cria `trips` e `zones` como no enunciado (read_parquet e read_csv com cabeçalho).

    `hive_partitioning = false`: o parquet local fica em `.../dt=2022-01-01/`, e o DuckDB
    transformaria esse pedaço do caminho numa 20ª coluna `dt` que o arquivo do desafio não tem.
    """
    con.execute(
        f"CREATE TABLE trips AS SELECT * FROM read_parquet({_literal(parquet)},"
        " hive_partitioning = false)"
    )
    con.execute(f"CREATE TABLE zones AS SELECT * FROM read_csv({_literal(zonas)}, header = true)")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m tests.gabarito.gerar_esperado")
    parser.add_argument("--parquet", type=Path, required=True)
    parser.add_argument("--zonas", type=Path, required=True)
    parser.add_argument("--base", choices=list(BASES), default="bruta")
    parser.add_argument("--saida", type=Path, help="padrão: o JSON versionado da base")
    args = parser.parse_args(argv)
    padrao = ARQUIVO_ESPERADO_DEDUP if args.base == "deduplicada" else ARQUIVO_ESPERADO
    saida = args.saida or padrao

    con = duckdb.connect()
    # Uma thread: a soma de DOUBLE em paralelo muda a ordem das parcelas e, com ela, as
    # últimas casas decimais. Assim o JSON sai idêntico a cada geração.
    con.execute("SET threads = 1")
    carregar(con, args.parquet, args.zonas)
    gabarito = {
        # Nome, tamanho e sha256 dos arquivos (não o caminho local): se a TLC republicar o
        # mês, dá para saber se o gabarito e o BigQuery partiram dos mesmos bytes. Sem data de
        # geração, para o JSON continuar idêntico a cada execução.
        "fonte": {"parquet": _identificar(args.parquet), "zonas": _identificar(args.zonas)},
        "duckdb": duckdb.__version__,
    }
    if args.base == "deduplicada":
        gabarito["base"] = BASES["deduplicada"]
        gabarito["respostas"] = responder_deduplicado(con, _mes_do_arquivo(args.parquet))
    else:
        gabarito["respostas"] = responder(con)
    saida.write_text(json.dumps(gabarito, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"gabarito gravado em {saida}")
    return 0


def _mes_do_arquivo(parquet: Path) -> date:
    """O `dt` do arquivo, pelo nome da TLC (`yellow_tripdata_AAAA-MM.parquet`)."""
    achado = re.search(r"(\d{4})-(\d{2})\.parquet$", parquet.name)
    if not achado:
        raise SystemExit(f"nome fora do padrão da TLC: {parquet.name}")
    return date(int(achado[1]), int(achado[2]), 1)


def _identificar(arquivo: Path) -> dict:
    sha256 = hashlib.sha256()
    with arquivo.open("rb") as entrada:
        for bloco in iter(lambda: entrada.read(1024 * 1024), b""):
            sha256.update(bloco)
    return {"nome": arquivo.name, "bytes": arquivo.stat().st_size, "sha256": sha256.hexdigest()}


def _literal(caminho: Path) -> str:
    return "'" + caminho.as_posix().replace("'", "''") + "'"


if __name__ == "__main__":
    raise SystemExit(main())
