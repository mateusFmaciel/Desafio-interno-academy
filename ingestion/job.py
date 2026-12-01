"""Orquestra a ingestão: zonas + cada mês do período, com idempotência e exit code."""

import tempfile
import time
from collections.abc import Callable
from datetime import date
from pathlib import Path

import httpx

from ingestion.caminhos import (
    CAMINHO_ZONAS,
    URL_ZONAS,
    caminho_destino,
    eh_legado,
    nome_arquivo,
    url_mes,
)
from ingestion.contrato import aplicar_contrato
from ingestion.destino import Destino
from ingestion.download import NaoPublicado, baixar
from ingestion.log import log
from ingestion.periodo import eh_recente


def ingerir_mes(
    mes: date,
    *,
    http: httpx.Client,
    destino: Destino,
    hoje: date,
    pasta: Path,
    esperar: Callable[[float], None],
) -> str:
    caminho = caminho_destino(mes)
    contexto = {"mes": f"{mes:%Y-%m}", "caminho": caminho}
    if destino.existe(caminho):
        log("INFO", "mês já existe no destino; download pulado", **contexto)
        return "ja_existe"

    bruto = pasta / nome_arquivo(mes)
    try:
        baixar(url_mes(mes), bruto, http, esperar=esperar)
    except NaoPublicado:
        if not eh_recente(mes, hoje):
            raise
        log("INFO", "mês ainda não publicado pela TLC", **contexto)
        return "nao_publicado"

    if eh_legado(mes):
        destino.enviar(bruto, caminho)  # nível 3 traduz o schema; aqui é cópia fiel
    else:
        saida = pasta / "contrato.parquet"
        aplicar_contrato(bruto, saida)
        bruto.unlink()  # no Cloud Run o disco é RAM: libera antes do upload
        destino.enviar(saida, caminho)
    log("INFO", "mês gravado", **contexto)
    return "gravado"


def ingerir_zonas(
    *, http: httpx.Client, destino: Destino, pasta: Path, esperar: Callable[[float], None]
) -> str:
    if destino.existe(CAMINHO_ZONAS):
        log("INFO", "zonas já existem no destino; download pulado", caminho=CAMINHO_ZONAS)
        return "ja_existe"
    arquivo = pasta / "taxi_zone_lookup.csv"
    baixar(URL_ZONAS, arquivo, http, esperar=esperar)
    destino.enviar(arquivo, CAMINHO_ZONAS)
    log("INFO", "zonas gravadas", caminho=CAMINHO_ZONAS)
    return "gravado"


def executar(
    meses: list[date],
    *,
    http: httpx.Client,
    destino: Destino,
    hoje: date,
    esperar: Callable[[float], None] = time.sleep,
    zonas: bool = True,
) -> int:
    """Processa tudo e devolve o exit code: 0 se não houve falha real, 1 caso contrário.

    Uma falha num mês não interrompe os outros (o log mostra tudo de uma vez), mas o
    exit code 1 faz o Cloud Workflows parar antes do Dataform.
    """
    falhas = []
    tarefas: list[tuple[str, Callable[[Path], str]]] = []
    if zonas:
        tarefas.append(
            ("zonas", lambda p: ingerir_zonas(http=http, destino=destino, pasta=p, esperar=esperar))
        )
    for mes in meses:
        tarefas.append(
            (
                f"{mes:%Y-%m}",
                lambda p, mes=mes: ingerir_mes(
                    mes, http=http, destino=destino, hoje=hoje, pasta=p, esperar=esperar
                ),
            )
        )

    log("INFO", "ingestão iniciada", meses=[f"{m:%Y-%m}" for m in meses], zonas=zonas)
    for nome, tarefa in tarefas:
        # Uma pasta temporária por tarefa: o arquivo some assim que a tarefa termina.
        with tempfile.TemporaryDirectory(prefix="ingestao-") as pasta:
            try:
                tarefa(Path(pasta))
            except Exception as erro:  # fronteira do job: registra e segue para o próximo
                log("ERROR", "falha na ingestão", tarefa=nome, erro=repr(erro))
                falhas.append(nome)
    log("INFO" if not falhas else "ERROR", "ingestão terminada", falhas=falhas)
    return 1 if falhas else 0
