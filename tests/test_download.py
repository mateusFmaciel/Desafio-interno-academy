import pytest

from ingestion.download import ErroDownload, baixar, existe_na_origem

URL = "https://tlc.fake/yellow_tripdata_2022-01.parquet"


def sem_espera(segundos: float) -> None:
    pass


def test_403_temporario_tenta_de_novo_com_backoff_exponencial(tlc, tmp_path):
    """Protege contra o rate limit do CloudFront (403 passageiro) derrubar a ingestão."""
    tlc.responder(URL, (403, b""), (403, b""), (200, b"conteudo"))
    esperas = []
    destino = tmp_path / "mes.parquet"

    baixar(URL, destino, tlc.cliente(), espera_base=1.0, esperar=esperas.append)

    assert destino.read_bytes() == b"conteudo"
    assert esperas == [1.0, 2.0]


def test_404_falha_na_hora_sem_retry(tlc, tmp_path):
    """Protege contra mascarar um erro real (URL errada) como 403 ou insistir à toa."""
    tlc.responder(URL, (404, b""))

    with pytest.raises(ErroDownload, match="404"):
        baixar(URL, tmp_path / "mes.parquet", tlc.cliente(), esperar=sem_espera)

    assert tlc.pedidos == [("GET", URL)]


def test_existe_na_origem_confere_com_head_sem_baixar(tlc):
    """Protege contra a pré-checagem do período baixar o arquivo inteiro só para saber se existe."""
    tlc.responder(URL, (200, b"conteudo"))

    assert existe_na_origem(URL, tlc.cliente(), esperar=sem_espera) is True

    assert tlc.pedidos == [("HEAD", URL)]


def test_403_persistente_na_origem_e_mes_ausente_depois_do_retry(tlc):
    """Protege contra um 403 passageiro (rate limit) ser lido como "mês não existe no site"."""
    tlc.responder(URL, (403, b""))

    assert existe_na_origem(URL, tlc.cliente(), tentativas=3, esperar=sem_espera) is False

    assert tlc.pedidos == [("HEAD", URL)] * 3


def test_erro_5xx_persistente_na_origem_nao_vira_mes_ausente(tlc):
    """Protege contra uma TLC fora do ar ser registrada como "mês não publicado"."""
    tlc.responder(URL, (503, b""))

    with pytest.raises(ErroDownload, match="503"):
        existe_na_origem(URL, tlc.cliente(), tentativas=2, esperar=sem_espera)
