"""Download em streaming e conferência de existência na TLC, com retry e backoff.

O CloudFront da TLC responde 403 tanto para "mês não publicado" quanto para rate limit.
Por isso o 403 entra no retry: só um 403 que persiste depois de todas as tentativas
quer dizer que o arquivo não existe no site.
"""

import time
from collections.abc import Callable
from pathlib import Path

import httpx

from ingestion.log import log

RETENTAVEIS = {403, 429, 500, 502, 503, 504}
AUSENTE = {403, 404}  # o CloudFront responde 403 (não 404) para arquivo inexistente
TAMANHO_BLOCO = 1024 * 1024


class ErroDownload(Exception):
    """Falha real: o job deve sair com exit code diferente de 0."""


def baixar(
    url: str,
    arquivo: Path,
    http: httpx.Client,
    tentativas: int = 5,
    espera_base: float = 2.0,
    esperar: Callable[[float], None] = time.sleep,
) -> None:
    """Grava `url` em `arquivo`, em blocos de 1 MiB, sem carregar o arquivo na memória."""
    status = _requisitar(
        "GET", url, http, tentativas, espera_base, esperar, ao_receber=lambda r: _gravar(r, arquivo)
    )
    if status != 200:
        raise ErroDownload(f"download de {url} falhou: {status}")


def existe_na_origem(
    url: str,
    http: httpx.Client,
    tentativas: int = 5,
    espera_base: float = 2.0,
    esperar: Callable[[float], None] = time.sleep,
) -> bool:
    """Confere com HEAD (sem baixar) se a TLC publicou `url`.

    403/404 persistente: não existe. Outro erro (5xx, rede): `ErroDownload`, porque
    "não deu para conferir" não é o mesmo que "não existe".
    """
    status = _requisitar("HEAD", url, http, tentativas, espera_base, esperar)
    if status == 200:
        return True
    if status in AUSENTE:
        return False
    raise ErroDownload(f"não foi possível conferir {url}: {status}")


def _requisitar(
    metodo: str,
    url: str,
    http: httpx.Client,
    tentativas: int,
    espera_base: float,
    esperar: Callable[[float], None],
    ao_receber: Callable[[httpx.Response], None] | None = None,
) -> int | str | None:
    """Repete a requisição enquanto a falha for passageira e devolve o último status.

    Com 200, chama `ao_receber` ainda dentro do stream (é onde o download grava o corpo).
    Uma falha de rede no meio da gravação também entra no retry.
    """
    ultimo: int | str | None = None
    for tentativa in range(tentativas):
        if tentativa:
            espera = espera_base * 2 ** (tentativa - 1)
            log("WARNING", "nova tentativa", metodo=metodo, url=url, motivo=ultimo, espera_s=espera)
            esperar(espera)
        try:
            with http.stream(metodo, url) as resposta:
                if resposta.status_code == 200:
                    if ao_receber is not None:
                        ao_receber(resposta)
                    return 200
                ultimo = resposta.status_code
        except httpx.TransportError as erro:  # rede instável: conexão caiu no meio, timeout
            ultimo = repr(erro)
            continue
        if ultimo not in RETENTAVEIS:
            return ultimo
    return ultimo


def _gravar(resposta: httpx.Response, arquivo: Path) -> None:
    # Grava num .parcial e só renomeia no fim: um download cortado nunca parece completo.
    parcial = arquivo.with_name(arquivo.name + ".parcial")
    with parcial.open("wb") as saida:
        for bloco in resposta.iter_bytes(TAMANHO_BLOCO):
            saida.write(bloco)
    parcial.replace(arquivo)
