import json
from datetime import date

import pyarrow.parquet as pq

from ingestion.caminhos import CAMINHO_ZONAS, URL_ZONAS, caminho_destino, url_mes
from ingestion.contrato import CONTRATO
from ingestion.destino import DestinoLocal
from ingestion.job import executar

HOJE = date(2026, 12, 1)
JAN_2022 = date(2022, 1, 1)


def rodar(tlc, raiz, meses, zonas=False):
    return executar(
        meses,
        http=tlc.cliente(),
        destino=DestinoLocal(raiz),
        hoje=HOJE,
        esperar=lambda s: None,
        zonas=zonas,
    )


def test_mes_2011_mais_vai_para_a_particao_ja_no_contrato(tlc, tmp_path, mini_parquet):
    """Protege contra gravar no bucket um parquet fora do contrato ou fora da partição dt."""
    tlc.responder(url_mes(JAN_2022), (200, mini_parquet))

    assert rodar(tlc, tmp_path, [JAN_2022]) == 0

    assert pq.read_schema(tmp_path / caminho_destino(JAN_2022)) == CONTRATO


def test_segunda_execucao_do_mesmo_mes_nao_baixa_de_novo(tlc, tmp_path, mini_parquet):
    """Protege contra rodar o mesmo mês duas vezes rebaixar ou duplicar dados (idempotência)."""
    tlc.responder(url_mes(JAN_2022), (200, mini_parquet))
    rodar(tlc, tmp_path, [JAN_2022])
    gravado = (tmp_path / caminho_destino(JAN_2022)).read_bytes()

    assert rodar(tlc, tmp_path, [JAN_2022]) == 0

    assert tlc.pedidos == [url_mes(JAN_2022)]
    assert (tmp_path / caminho_destino(JAN_2022)).read_bytes() == gravado


def test_403_em_mes_recente_e_ainda_nao_publicado_e_sai_com_0(tlc, tmp_path, capsys):
    """Protege contra o catchup agendado falhar só porque a TLC ainda não publicou o mês."""
    recente = date(2026, 11, 1)
    tlc.responder(url_mes(recente), (403, b""))

    assert rodar(tlc, tmp_path, [recente]) == 0

    logs = [json.loads(linha) for linha in capsys.readouterr().out.splitlines()]
    assert {"severity": "INFO", "message": "mês ainda não publicado pela TLC"} in [
        {"severity": log["severity"], "message": log["message"]} for log in logs
    ]


def test_403_em_mes_antigo_falha_com_exit_1(tlc, tmp_path, capsys):
    """Protege contra um mês histórico sumido passar despercebido e o Dataform rodar incompleto."""
    tlc.responder(url_mes(JAN_2022), (403, b""))

    assert rodar(tlc, tmp_path, [JAN_2022]) == 1

    assert len(tlc.pedidos) == 5  # esgotou o retry antes de desistir
    logs = [json.loads(linha) for linha in capsys.readouterr().out.splitlines()]
    assert [(log["severity"], log.get("tarefa")) for log in logs if "tarefa" in log] == [
        ("ERROR", "2022-01")
    ]


def test_falha_num_mes_nao_impede_os_outros_mas_sai_com_1(tlc, tmp_path, mini_parquet):
    """Protege contra um mês quebrado esconder os demais ou o job sair com 0 e soltar o Dataform."""
    fev_2022 = date(2022, 2, 1)
    tlc.responder(url_mes(JAN_2022), (404, b""))
    tlc.responder(url_mes(fev_2022), (200, mini_parquet))

    assert rodar(tlc, tmp_path, [JAN_2022, fev_2022]) == 1

    assert not (tmp_path / caminho_destino(JAN_2022)).exists()
    assert pq.read_schema(tmp_path / caminho_destino(fev_2022)) == CONTRATO


def test_legado_2009_2010_e_copiado_sem_contrato(tlc, tmp_path):
    """Protege contra o contrato 2011+ rejeitar ou alterar o arquivo legado (nível 3)."""
    mes = date(2009, 1, 1)
    tlc.responder(url_mes(mes), (200, b"parquet legado"))

    assert rodar(tlc, tmp_path, [mes]) == 0

    assert (tmp_path / caminho_destino(mes)).read_bytes() == b"parquet legado"


def test_zonas_sao_gravadas_uma_vez(tlc, tmp_path):
    """Protege contra rebaixar a tabela de zonas a cada execução ou gravá-la fora de raw/misc."""
    tlc.responder(URL_ZONAS, (200, b"LocationID,Borough\n1,EWR\n"))

    assert rodar(tlc, tmp_path, [], zonas=True) == 0
    assert rodar(tlc, tmp_path, [], zonas=True) == 0

    assert tlc.pedidos == [URL_ZONAS]
    assert (tmp_path / CAMINHO_ZONAS).read_bytes() == b"LocationID,Borough\n1,EWR\n"
