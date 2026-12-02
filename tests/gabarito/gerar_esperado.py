"""Gera `esperado_2022_01.json`: as respostas de Q1–Q9 sobre os arquivos reais de 2022-01.

Uso (os arquivos vêm da ingestão local, em `dados/`, que fica fora do Git):

    uv run python -m ingestion --inicio 2022-01 --fim 2022-01 --destino local
    uv run python -m tests.gabarito.gerar_esperado \\
        --parquet dados/raw/yellow/dt=2022-01-01/yellow_tripdata_2022-01.parquet \\
        --zonas dados/raw/misc/taxi_zone_lookup.csv
"""

import argparse
import hashlib
import json
from pathlib import Path

import duckdb

from tests.gabarito.gabarito import ARQUIVO_ESPERADO, responder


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
    parser.add_argument("--saida", type=Path, default=ARQUIVO_ESPERADO)
    args = parser.parse_args(argv)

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
        "respostas": responder(con),
    }
    args.saida.write_text(
        json.dumps(gabarito, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(f"gabarito gravado em {args.saida}")
    return 0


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
