"""Download em streaming com retry e backoff exponencial.

O CloudFront da TLC responde 403 tanto para "mês não publicado" quanto para rate limit.
Por isso o 403 entra no retry: se ele persistir, quem decide o que fazer é o chamador
(`NaoPublicado`), porque só ele sabe se o mês é recente.
"""

import time
from collections.abc import Callable
from pathlib import Path

import httpx

from ingestion.log import log

RETENTAVEIS = {403, 429, 500, 502, 503, 504}
TAMANHO_BLOCO = 1024 * 1024


class ErroDownload(Exception):
    """Falha real: o job deve sair com exit code diferente de 0."""


class NaoPublicado(ErroDownload):
    """403 que persistiu depois de todas as tentativas."""


def baixar(
    url: str,
    arquivo: Path,
    http: httpx.Client,
    tentativas: int = 5,
    espera_base: float = 2.0,
    esperar: Callable[[float], None] = time.sleep,
) -> None:
    """Grava `url` em `arquivo`, em blocos de 1 MiB, sem carregar o arquivo na memória."""
    ultimo: int | str | None = None
    for tentativa in range(tentativas):
        if tentativa:
            espera = espera_base * 2 ** (tentativa - 1)
            log("WARNING", "nova tentativa de download", url=url, motivo=ultimo, espera_s=espera)
            esperar(espera)
        try:
            with http.stream("GET", url) as resposta:
                if resposta.status_code == 200:
                    _gravar(resposta, arquivo)
                    return
                ultimo = resposta.status_code
        except httpx.TransportError as erro:  # rede instável: conexão caiu no meio, timeout
            ultimo = repr(erro)
            continue
        if ultimo not in RETENTAVEIS:
            raise ErroDownload(f"HTTP {ultimo} em {url}")
    if ultimo == 403:
        raise NaoPublicado(f"HTTP 403 persistente em {url}")
    raise ErroDownload(f"{url} falhou após {tentativas} tentativas: {ultimo}")


def _gravar(resposta: httpx.Response, arquivo: Path) -> None:
    # Grava num .parcial e só renomeia no fim: um download cortado nunca parece completo.
    parcial = arquivo.with_name(arquivo.name + ".parcial")
    with parcial.open("wb") as saida:
        for bloco in resposta.iter_bytes(TAMANHO_BLOCO):
            saida.write(bloco)
    parcial.replace(arquivo)
