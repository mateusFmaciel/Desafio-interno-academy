"""Fakes compartilhados pelos testes. Nada aqui toca a rede ou a GCP."""

import io

import httpx
import pyarrow as pa
import pyarrow.parquet as pq
import pytest


class TlcFake:
    """Servidor da TLC de mentira: responde por URL e anota cada requisição recebida.

    Cada URL tem uma fila de respostas (status, corpo). A última se repete para sempre,
    então `responder(url, (403, b""))` simula um 403 persistente.
    """

    def __init__(self):
        self.rotas: dict[str, list[tuple[int, bytes]]] = {}
        self.pedidos: list[str] = []

    def responder(self, url: str, *respostas: tuple[int, bytes]) -> None:
        self.rotas[url] = list(respostas)

    def _atender(self, request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        self.pedidos.append(url)
        fila = self.rotas.get(url, [(404, b"")])
        status, corpo = fila.pop(0) if len(fila) > 1 else fila[0]
        return httpx.Response(status, content=corpo)

    def cliente(self) -> httpx.Client:
        # MockTransport: o httpx nunca abre conexão, só chama _atender.
        return httpx.Client(transport=httpx.MockTransport(self._atender))


@pytest.fixture
def tlc() -> TlcFake:
    return TlcFake()


def parquet_em_bytes(tabela: pa.Table) -> bytes:
    """Serializa uma tabela pequena como parquet, para servir pelo TlcFake."""
    buffer = io.BytesIO()
    pq.write_table(tabela, buffer)
    return buffer.getvalue()


@pytest.fixture
def mini_parquet() -> bytes:
    """Um mês 2011+ mínimo, no formato de 2025 (INT32, `Airport_fee` maiúsculo)."""
    return parquet_em_bytes(
        pa.table(
            {
                "VendorID": pa.array([1, 2], pa.int32()),
                "passenger_count": pa.array([1, 3], pa.int64()),
                "Airport_fee": pa.array([0.0, 1.75], pa.float64()),
            }
        )
    )
