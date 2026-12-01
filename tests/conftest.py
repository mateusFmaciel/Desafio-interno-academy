"""Fakes compartilhados pelos testes. Nada aqui toca a rede ou a GCP."""

import httpx
import pytest


class TlcFake:
    """Servidor da TLC de mentira: responde por URL e anota cada requisição recebida.

    Cada URL tem uma fila de respostas (status, corpo), consumida por qualquer método
    (HEAD ou GET). A última se repete para sempre, então `responder(url, (403, b""))`
    simula um 403 persistente.
    """

    def __init__(self):
        self.rotas: dict[str, list[tuple[int, bytes]]] = {}
        self.pedidos: list[tuple[str, str]] = []  # (método, url), na ordem em que chegaram

    def responder(self, url: str, *respostas: tuple[int, bytes]) -> None:
        self.rotas[url] = list(respostas)

    def downloads(self) -> list[str]:
        """Só as URLs pedidas com GET: o que de fato foi baixado (o HEAD não baixa)."""
        return [url for metodo, url in self.pedidos if metodo == "GET"]

    def _atender(self, request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        self.pedidos.append((request.method, url))
        fila = self.rotas.get(url, [(404, b"")])
        status, corpo = fila.pop(0) if len(fila) > 1 else fila[0]
        return httpx.Response(status, content=corpo)

    def cliente(self) -> httpx.Client:
        # MockTransport: o httpx nunca abre conexão, só chama _atender.
        return httpx.Client(transport=httpx.MockTransport(self._atender))


@pytest.fixture
def tlc() -> TlcFake:
    return TlcFake()
