"""Confere Q1–Q9 de 2022-01 na gold contra o gabarito deduplicado (DuckDB).

As consultas da gold ficam em `sql/conferencia_gold_2022_01.sql` (marcadores `-- Qn`, como o
`desafio.sql`). A referência é `tests/gabarito/esperado_2022_01_dedup.json`.
- Contagens, textos e datas: igualdade exata.
- Floats (somas, médias e %): tolerância relativa de 1e-9. A ordem da soma em ponto flutuante
  muda as últimas casas entre o DuckDB e o BigQuery.

Usa a API REST do BigQuery com o ADC (como o `dataform_api.py`), sem dependência nova.

Uso:
    uv run python -m scripts.conferir_gold --dry-run   # só estima os bytes (não executa)
    uv run python -m scripts.conferir_gold             # executa e compara
"""

import argparse
import json
import math
import os
import sys
import time
from collections.abc import Callable
from pathlib import Path

import httpx

from scripts.dataform_api import cliente_autenticado
from tests.gabarito.gabarito import ARQUIVO_ESPERADO_DEDUP, consultas

API_BQ = "https://bigquery.googleapis.com/bigquery/v2/"
ARQUIVO_SQL = Path(__file__).resolve().parent.parent / "sql" / "conferencia_gold_2022_01.sql"
# A gold não guarda a lista de colunas do parquet (é metadado do arquivo, não da corrida).
IGNORADAS = {"Q1": {"colunas"}}
TOLERANCIA = 1e-9
# Teto por consulta: a gold de um mês tem KB; o BigQuery cobra no mínimo 10 MB por tabela lida.
TETO_BYTES = 100 * 2**20
ESPERAS_MAXIMAS = 30
_CONVERSORES = {
    "INTEGER": int,
    "INT64": int,
    "FLOAT": float,
    "FLOAT64": float,
    "NUMERIC": float,
    "BIGNUMERIC": float,
}


class BigQuery:
    """O mínimo do jobs.query: executar (esperando o job) e estimar bytes (dry run)."""

    def __init__(
        self,
        http: httpx.Client,
        projeto: str,
        regiao: str,
        esperar: Callable[[float], None] = time.sleep,
    ):
        self.http = http
        self.projeto = projeto
        self.regiao = regiao
        self.esperar = esperar

    def consultar(self, sql: str) -> dict:
        """{"colunas": [...], "linhas": [[...]]}, com os textos da API convertidos pelo tipo."""
        resposta = self._query(sql, dry_run=False)
        esperas = 0
        while not resposta.get("jobComplete"):
            esperas += 1
            if esperas > ESPERAS_MAXIMAS:
                raise RuntimeError(f"consulta sem terminar após {ESPERAS_MAXIMAS} esperas")
            self.esperar(2.0)
            trabalho = resposta["jobReference"]
            resposta = self._conferir(
                self.http.get(
                    f"projects/{self.projeto}/queries/{trabalho['jobId']}",
                    params={"location": trabalho.get("location", self.regiao)},
                )
            )
        if resposta.get("pageToken"):
            raise RuntimeError("resultado paginado: a conferência espera poucas linhas")
        campos = resposta["schema"]["fields"]
        return {
            "colunas": [campo["name"] for campo in campos],
            "linhas": [
                [
                    _converter(celula["v"], campo["type"])
                    for celula, campo in zip(linha["f"], campos, strict=True)
                ]
                for linha in resposta.get("rows", [])
            ],
        }

    def estimar_bytes(self, sql: str) -> int:
        return int(self._query(sql, dry_run=True)["totalBytesProcessed"])

    def _query(self, sql: str, *, dry_run: bool) -> dict:
        corpo = {
            "query": sql,
            "useLegacySql": False,
            "location": self.regiao,
            "dryRun": dry_run,
            "maximumBytesBilled": str(TETO_BYTES),
            # Abaixo do read timeout do cliente (60 s): o servidor responde antes do httpx desistir.
            "timeoutMs": 30_000,
        }
        return self._conferir(self.http.post(f"projects/{self.projeto}/queries", json=corpo))

    @staticmethod
    def _conferir(resposta: httpx.Response) -> dict:
        if resposta.is_error:
            raise RuntimeError(f"{resposta.request.method} {resposta.request.url}: {resposta.text}")
        return resposta.json()


def _converter(valor: object, tipo: str) -> object:
    if valor is None:
        return None
    return _CONVERSORES.get(tipo, str)(valor)


def comparar(esperado: dict[str, dict], obtido: dict[str, dict]) -> list[str]:
    """Diferenças entre as respostas (vazia = tudo bate). Compara as colunas pelo nome."""
    diferencas: list[str] = []
    for questao, referencia in esperado.items():
        resposta = obtido.get(questao)
        if resposta is None:
            diferencas.append(f"{questao}: sem resposta da gold")
            continue
        ignoradas = IGNORADAS.get(questao, set())
        colunas = [c for c in referencia["colunas"] if c not in ignoradas]
        if resposta["colunas"] != colunas:
            diferencas.append(
                f"{questao}: colunas esperadas {colunas}, obtidas {resposta['colunas']}"
            )
            continue
        if len(resposta["linhas"]) != len(referencia["linhas"]):
            diferencas.append(
                f"{questao}: esperado {len(referencia['linhas'])} linha(s),"
                f" obtido {len(resposta['linhas'])}"
            )
            continue
        indices = [referencia["colunas"].index(c) for c in colunas]
        for numero, (linha_ref, linha) in enumerate(
            zip(referencia["linhas"], resposta["linhas"], strict=True), start=1
        ):
            for coluna, indice, valor in zip(colunas, indices, linha, strict=True):
                if not _iguais(linha_ref[indice], valor):
                    diferencas.append(
                        f"{questao} linha {numero}, {coluna}:"
                        f" esperado {linha_ref[indice]}, obtido {valor}"
                    )
    return diferencas


def _iguais(esperado: object, obtido: object) -> bool:
    if isinstance(esperado, float) or isinstance(obtido, float):
        if not isinstance(esperado, int | float) or not isinstance(obtido, int | float):
            return False
        return math.isclose(esperado, obtido, rel_tol=TOLERANCIA, abs_tol=TOLERANCIA)
    return esperado == obtido


def main(argv: list[str] | None = None) -> int:
    env = os.environ.get
    parser = argparse.ArgumentParser(prog="python -m scripts.conferir_gold", description=__doc__)
    parser.add_argument("--projeto", default=env("GCP_PROJECT"))
    parser.add_argument("--regiao", default=env("GCP_REGION", "us-central1"))
    parser.add_argument("--dry-run", action="store_true", help="só estima os bytes de cada questão")
    args = parser.parse_args(argv)
    if not args.projeto:
        parser.error("defina --projeto (ou GCP_PROJECT)")

    questoes = consultas(ARQUIVO_SQL)
    with cliente_autenticado(API_BQ) as http:
        bq = BigQuery(http, args.projeto, args.regiao)
        if args.dry_run:
            total = 0
            for questao, sql in questoes.items():
                total += (n := bq.estimar_bytes(sql))
                print(f"{questao}: {n / 2**20:.2f} MiB")
            print(f"total estimado: {total / 2**20:.2f} MiB")
            return 0
        obtido = {questao: bq.consultar(sql) for questao, sql in questoes.items()}

    esperado = json.loads(ARQUIVO_ESPERADO_DEDUP.read_text(encoding="utf-8"))["respostas"]
    diferencas = comparar(esperado, obtido)
    for questao in esperado:
        status = "difere" if any(d.startswith(questao) for d in diferencas) else "ok"
        print(f"{questao}: {status}")
    for diferenca in diferencas:
        print(f"  {diferenca}", file=sys.stderr)
    return 1 if diferencas else 0


if __name__ == "__main__":
    raise SystemExit(main())
