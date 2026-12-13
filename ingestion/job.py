"""Orquestra a ingestão: confere o período, depois baixa zonas + meses que faltam.

O arquivo da TLC vai para o destino exatamente como foi publicado. Com `bronze` (V2), o
mesmo Parquet também vira NDJSON e é carregado na partição do mês no BigQuery, antes do
upload: o Parquet no destino é a marca de "mês concluído" (docs/claude/arquitetura.md).
"""

import tempfile
import time
from collections.abc import Callable
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Protocol

import httpx

from ingestion.caminhos import (
    CAMINHO_ZONAS,
    URL_ZONAS,
    caminho_destino,
    eh_legado,
    nome_arquivo,
    url_mes,
)
from ingestion.destino import Destino
from ingestion.download import ErroDownload, baixar, existe_na_origem
from ingestion.log import log


class Bronze(Protocol):
    def carregar(self, parquet: Path, mes: date, *, agora: datetime) -> None: ...


def ingerir_mes(
    mes: date,
    *,
    http: httpx.Client,
    destino: Destino,
    pasta: Path,
    esperar: Callable[[float], None],
    bronze: Bronze | None = None,
    agora: datetime | None = None,
) -> bool:
    caminho = caminho_destino(mes)
    arquivo = pasta / nome_arquivo(mes)
    baixar(url_mes(mes), arquivo, http, esperar=esperar)
    if bronze is not None:
        if eh_legado(mes):
            # 2009–2010 não têm LocationID: ficam fora da bronze no nível 1.
            log("INFO", "mês legado fica fora da bronze", mes=f"{mes:%Y-%m}")
        else:
            # Antes do upload: se a carga falhar, o mês não fica no destino e é refeito.
            bronze.carregar(arquivo, mes, agora=agora or datetime.now(UTC))
            log("INFO", "mês carregado na bronze", mes=f"{mes:%Y-%m}")
    destino.enviar(arquivo, caminho)
    log("INFO", "mês gravado", mes=f"{mes:%Y-%m}", caminho=caminho, bytes=arquivo.stat().st_size)
    return True


def ingerir_zonas(
    *, http: httpx.Client, destino: Destino, pasta: Path, esperar: Callable[[float], None]
) -> bool:
    """Devolve se gravou (False quando as zonas já estavam no destino)."""
    if destino.existe(CAMINHO_ZONAS):
        log("INFO", "zonas já existem no destino; download pulado", caminho=CAMINHO_ZONAS)
        return False
    arquivo = pasta / "taxi_zone_lookup.csv"
    baixar(URL_ZONAS, arquivo, http, esperar=esperar)
    destino.enviar(arquivo, CAMINHO_ZONAS)
    log("INFO", "zonas gravadas", caminho=CAMINHO_ZONAS)
    return True


def executar(
    meses: list[date],
    *,
    http: httpx.Client,
    destino: Destino,
    exigir_publicados: bool,
    esperar: Callable[[float], None] = time.sleep,
    zonas: bool = True,
    bronze: Bronze | None = None,
) -> int:
    """Processa o período e devolve o exit code: 0 sem falha real, 1 com falha.

    1. Mês que já está no destino: só avisa e pula (nem consulta o site).
    2. Os que faltam são conferidos na TLC com HEAD. Com `exigir_publicados` (período
       informado à mão), um mês ausente no site, ou que não deu para conferir, encerra
       o job com 1 antes de qualquer download. Sem ele (janela móvel agendada), o mês
       ausente é "ainda não publicado" e o que não deu para conferir vira falha, sem
       travar os outros.
    3. Zonas e meses são baixados um a um. Uma falha não interrompe os outros, mas o
       exit code 1 faz o Cloud Workflows parar antes do Dataform.
    """
    rotulo = {mes: f"{mes:%Y-%m}" for mes in meses}
    agora = datetime.now(UTC)  # o mesmo data_ingestao para todos os meses da execução
    log(
        "INFO",
        "ingestão iniciada",
        meses=list(rotulo.values()),
        zonas=zonas,
        exigir_publicados=exigir_publicados,
    )

    pendentes, ja_existiam = [], []
    for mes in meses:
        if destino.existe(caminho_destino(mes)):
            log("INFO", "mês já existe no destino; download pulado", mes=rotulo[mes])
            ja_existiam.append(rotulo[mes])
        else:
            pendentes.append(mes)

    ausentes, sem_conferir = [], []
    for mes in pendentes:
        try:
            if not existe_na_origem(url_mes(mes), http, esperar=esperar):
                ausentes.append(mes)
        except ErroDownload as erro:
            log("ERROR", "falha ao conferir o mês na TLC", mes=rotulo[mes], erro=repr(erro))
            sem_conferir.append(mes)
    nao_publicados = [rotulo[mes] for mes in ausentes]
    nao_conferidos = [rotulo[mes] for mes in sem_conferir]
    if exigir_publicados and (ausentes or sem_conferir):
        if ausentes:
            log("ERROR", "meses não publicados pela TLC; nada foi baixado", meses=nao_publicados)
        log(
            "ERROR",
            "ingestão terminada sem baixar nada",
            nao_publicados=nao_publicados,
            nao_conferidos=nao_conferidos,
        )
        return 1
    for mes in ausentes:
        log("INFO", "mês ainda não publicado pela TLC", mes=rotulo[mes])

    tarefas: list[tuple[str, Callable[[Path], bool]]] = []
    if zonas:
        tarefas.append(
            ("zonas", lambda p: ingerir_zonas(http=http, destino=destino, pasta=p, esperar=esperar))
        )
    for mes in pendentes:
        if mes in ausentes or mes in sem_conferir:
            continue
        tarefas.append(
            (
                rotulo[mes],
                lambda p, mes=mes: ingerir_mes(
                    mes,
                    http=http,
                    destino=destino,
                    pasta=p,
                    esperar=esperar,
                    bronze=bronze,
                    agora=agora,
                ),
            )
        )

    gravados, falhas = [], list(nao_conferidos)
    for nome, tarefa in tarefas:
        # Uma pasta temporária por tarefa: o arquivo some assim que a tarefa termina.
        with tempfile.TemporaryDirectory(prefix="ingestao-") as pasta:
            try:
                if tarefa(Path(pasta)):
                    gravados.append(nome)
            except Exception as erro:  # fronteira do job: registra e segue para o próximo
                log("ERROR", "falha na ingestão", tarefa=nome, erro=repr(erro))
                falhas.append(nome)
    log(
        "INFO" if not falhas else "ERROR",
        "ingestão terminada",
        gravados=gravados,
        ja_existiam=ja_existiam,
        nao_publicados=nao_publicados,
        falhas=falhas,
    )
    return 1 if falhas else 0
