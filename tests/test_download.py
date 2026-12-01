import pytest

from ingestion.download import ErroDownload, NaoPublicado, baixar

URL = "https://tlc.fake/yellow_tripdata_2022-01.parquet"


def test_403_temporario_tenta_de_novo_com_backoff_exponencial(tlc, tmp_path):
    """Protege contra o rate limit do CloudFront (403 passageiro) derrubar a ingestão."""
    tlc.responder(URL, (403, b""), (403, b""), (200, b"conteudo"))
    esperas = []
    destino = tmp_path / "mes.parquet"

    baixar(URL, destino, tlc.cliente(), espera_base=1.0, esperar=esperas.append)

    assert destino.read_bytes() == b"conteudo"
    assert esperas == [1.0, 2.0]


def test_403_persistente_vira_nao_publicado(tlc, tmp_path):
    """Protege contra confundir "mês ainda não publicado" com uma falha genérica."""
    tlc.responder(URL, (403, b""))

    with pytest.raises(NaoPublicado):
        baixar(URL, tmp_path / "mes.parquet", tlc.cliente(), tentativas=3, esperar=lambda s: None)

    assert len(tlc.pedidos) == 3


def test_404_falha_na_hora_sem_retry(tlc, tmp_path):
    """Protege contra mascarar um erro real (URL errada) como 403 ou insistir à toa."""
    tlc.responder(URL, (404, b""))

    with pytest.raises(ErroDownload, match="404"):
        baixar(URL, tmp_path / "mes.parquet", tlc.cliente(), esperar=lambda s: None)

    assert len(tlc.pedidos) == 1
