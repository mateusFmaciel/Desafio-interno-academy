from datetime import date

import pytest

from ingestion.caminhos import caminho_destino, url_mes
from ingestion.cli import ler_argumentos, resolver_periodo
from ingestion.periodo import intervalo, janela_movel, ler_mes


def test_intervalo_inclui_inicio_e_fim_atravessando_o_ano():
    """Protege contra perder o mês final ou errar a virada de ano no backfill."""
    assert intervalo(ler_mes("2021-11"), ler_mes("2022-02")) == [
        date(2021, 11, 1),
        date(2021, 12, 1),
        date(2022, 1, 1),
        date(2022, 2, 1),
    ]


def test_inicio_depois_do_fim_falha():
    """Protege contra um backfill com período invertido rodar vazio e sair com sucesso."""
    with pytest.raises(ValueError, match="depois do fim"):
        intervalo(ler_mes("2022-03"), ler_mes("2022-01"))


def test_janela_movel_sao_os_5_meses_anteriores_ao_atual():
    """Protege contra o catchup agendado pular meses atrasados ou pedir o mês corrente."""
    assert janela_movel(date(2026, 2, 15)) == [
        date(2025, 9, 1),
        date(2025, 10, 1),
        date(2025, 11, 1),
        date(2025, 12, 1),
        date(2026, 1, 1),
    ]


def test_sem_periodo_usa_a_janela_movel():
    """Protege contra a execução agendada (sem argumentos) não processar nada."""
    assert resolver_periodo(None, None, hoje=date(2026, 12, 1)) == janela_movel(date(2026, 12, 1))


def test_so_inicio_sem_fim_falha():
    """Protege contra um período pela metade virar, sem aviso, a janela móvel."""
    with pytest.raises(ValueError, match="juntos"):
        resolver_periodo("2022-01", None, hoje=date(2026, 12, 1))


def test_periodo_vem_da_variavel_de_ambiente(monkeypatch):
    """Protege contra o Cloud Run Job ignorar o período passado por variável de ambiente."""
    monkeypatch.setenv("INGESTAO_INICIO", "2022-01")
    monkeypatch.setenv("INGESTAO_FIM", "2022-03")
    args = ler_argumentos([])
    assert (args.inicio, args.fim) == ("2022-01", "2022-03")


def test_url_e_caminho_particionado_de_um_mes_2011_mais():
    """Protege contra baixar o arquivo errado ou gravar fora da partição hive dt=AAAA-MM-01."""
    mes = date(2022, 1, 1)
    assert url_mes(mes) == (
        "https://d37ci6vzurychx.cloudfront.net/trip-data/yellow_tripdata_2022-01.parquet"
    )
    assert caminho_destino(mes) == "raw/yellow/dt=2022-01-01/yellow_tripdata_2022-01.parquet"


def test_2009_e_2010_vao_para_o_prefixo_legado():
    """Protege contra o schema legado (sem LocationID) quebrar a tabela externa de 2011+."""
    assert caminho_destino(date(2010, 12, 1)) == (
        "raw/yellow_legacy/dt=2010-12-01/yellow_tripdata_2010-12.parquet"
    )
    assert caminho_destino(date(2011, 1, 1)) == (
        "raw/yellow/dt=2011-01-01/yellow_tripdata_2011-01.parquet"
    )
