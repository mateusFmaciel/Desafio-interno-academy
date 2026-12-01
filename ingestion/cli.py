"""Linha de comando do job: `python -m ingestion [--inicio AAAA-MM --fim AAAA-MM]`.

Cada argumento também vem de variável de ambiente, que é como o Cloud Run Job recebe
configuração. Sem período, roda a janela móvel (execução agendada pelo Workflows).
"""

import argparse
import os
from datetime import date
from pathlib import Path

import httpx

from ingestion.destino import DestinoGcs, DestinoLocal
from ingestion.job import executar
from ingestion.log import log
from ingestion.periodo import intervalo, janela_movel, ler_mes

TIMEOUT = httpx.Timeout(60.0, connect=10.0)


def ler_argumentos(argv: list[str] | None = None) -> argparse.Namespace:
    env = os.environ.get
    parser = argparse.ArgumentParser(prog="python -m ingestion", description=__doc__)
    parser.add_argument("--inicio", default=env("INGESTAO_INICIO"), help="AAAA-MM")
    parser.add_argument("--fim", default=env("INGESTAO_FIM"), help="AAAA-MM")
    parser.add_argument(
        "--destino", choices=["gcs", "local"], default=env("INGESTAO_DESTINO", "gcs")
    )
    parser.add_argument(
        "--raiz-local",
        default=env("INGESTAO_RAIZ_LOCAL", "dados"),
        help="pasta usada com --destino local",
    )
    parser.add_argument("--bucket", default=env("GCS_BUCKET"), help="bucket com --destino gcs")
    parser.add_argument("--sem-zonas", action="store_true", help="não ingere as zonas")
    return parser.parse_args(argv)


def resolver_periodo(inicio: str | None, fim: str | None, hoje: date) -> list[date]:
    if inicio is None and fim is None:
        return janela_movel(hoje)
    if inicio is None or fim is None:
        raise ValueError("informe --inicio e --fim juntos (ou nenhum dos dois)")
    return intervalo(ler_mes(inicio), ler_mes(fim))


def main(argv: list[str] | None = None) -> int:
    args = ler_argumentos(argv)
    hoje = date.today()  # uma vez só: a janela não muda se o job virar o dia
    try:
        meses = resolver_periodo(args.inicio, args.fim, hoje=hoje)
    except ValueError as erro:
        log("ERROR", "período inválido", erro=str(erro))
        return 2
    if args.destino == "gcs":
        if not args.bucket:
            log("ERROR", "defina GCS_BUCKET (ou --bucket) para gravar no GCS")
            return 2
        destino = DestinoGcs(args.bucket)
    else:
        destino = DestinoLocal(Path(args.raiz_local))

    # Período informado à mão: um mês que não existe no site é erro (o job falha antes
    # de baixar). Janela móvel agendada: o mês recente pode só não ter sido publicado.
    exigir_publicados = args.inicio is not None
    with httpx.Client(timeout=TIMEOUT, follow_redirects=True) as http:
        return executar(
            meses,
            http=http,
            destino=destino,
            exigir_publicados=exigir_publicados,
            zonas=not args.sem_zonas,
        )
