import json
from datetime import date

from ingestion.caminhos import CAMINHO_ZONAS, URL_ZONAS, caminho_destino, url_mes
from ingestion.destino import DestinoLocal
from ingestion.job import executar

JAN_2022 = date(2022, 1, 1)
FEV_2022 = date(2022, 2, 1)


def rodar(tlc, raiz, meses, *, exigir_publicados=True, zonas=False, bronze=None):
    return executar(
        meses,
        http=tlc.cliente(),
        destino=DestinoLocal(raiz),
        exigir_publicados=exigir_publicados,
        esperar=lambda s: None,
        zonas=zonas,
        bronze=bronze,
    )


class BronzeFake:
    """Anota (bytes do parquet, mês) de cada carga; com `falhar`, a carga levanta erro."""

    def __init__(self, falhar=False):
        self.falhar = falhar
        self.cargas = []

    def carregar(self, parquet, mes, *, agora):
        if self.falhar:
            raise RuntimeError("BigQuery fora do ar")
        self.cargas.append((parquet.read_bytes(), mes))


def logs(capsys) -> list[tuple[str, str]]:
    linhas = [json.loads(linha) for linha in capsys.readouterr().out.splitlines()]
    return [(linha["severity"], linha["message"]) for linha in linhas]


def arquivos(raiz) -> list[str]:
    return sorted(p.relative_to(raiz).as_posix() for p in raiz.rglob("*") if p.is_file())


def test_mes_e_gravado_na_particao_byte_a_byte_como_veio_da_tlc(tlc, tmp_path):
    """Protege contra o job alterar o arquivo da TLC (o contrato é do BigQuery) ou errar o dt."""
    tlc.responder(url_mes(JAN_2022), (200, b"parquet original da tlc"))

    assert rodar(tlc, tmp_path, [JAN_2022]) == 0

    assert (tmp_path / caminho_destino(JAN_2022)).read_bytes() == b"parquet original da tlc"


def test_periodo_parcialmente_no_destino_so_baixa_o_que_falta(tlc, tmp_path, capsys):
    """Protege contra reprocessar (ou consultar o site por) um mês que já está no destino."""
    tlc.responder(url_mes(JAN_2022), (200, b"janeiro"))
    tlc.responder(url_mes(FEV_2022), (200, b"fevereiro"))
    rodar(tlc, tmp_path, [JAN_2022])
    tlc.pedidos.clear()
    capsys.readouterr()

    assert rodar(tlc, tmp_path, [JAN_2022, FEV_2022]) == 0

    assert tlc.pedidos == [("HEAD", url_mes(FEV_2022)), ("GET", url_mes(FEV_2022))]
    assert (tmp_path / caminho_destino(JAN_2022)).read_bytes() == b"janeiro"
    assert (tmp_path / caminho_destino(FEV_2022)).read_bytes() == b"fevereiro"
    assert ("INFO", "mês já existe no destino; download pulado") in logs(capsys)


def test_periodo_explicito_com_mes_ausente_no_site_falha_antes_de_baixar(tlc, tmp_path, capsys):
    """Protege contra um período com mês inexistente gravar metade dos dados e parecer completo."""
    tlc.responder(url_mes(JAN_2022), (200, b"janeiro"))
    tlc.responder(url_mes(FEV_2022), (403, b""))
    tlc.responder(URL_ZONAS, (200, b"LocationID,Borough\n"))

    assert rodar(tlc, tmp_path, [JAN_2022, FEV_2022], zonas=True) == 1

    assert tlc.downloads() == []
    assert arquivos(tmp_path) == []
    assert ("ERROR", "meses não publicados pela TLC; nada foi baixado") in logs(capsys)


def test_janela_movel_com_mes_ainda_nao_publicado_sai_com_0(tlc, tmp_path, capsys):
    """Protege contra o catchup agendado falhar só porque a TLC ainda não publicou o mês."""
    recente = date(2026, 11, 1)
    tlc.responder(url_mes(JAN_2022), (200, b"janeiro"))
    tlc.responder(url_mes(recente), (403, b""))
    tlc.responder(URL_ZONAS, (200, b"LocationID,Borough\n"))

    assert rodar(tlc, tmp_path, [JAN_2022, recente], exigir_publicados=False, zonas=True) == 0

    assert tlc.downloads() == [URL_ZONAS, url_mes(JAN_2022)]
    assert arquivos(tmp_path) == [CAMINHO_ZONAS, caminho_destino(JAN_2022)]
    assert ("INFO", "mês ainda não publicado pela TLC") in logs(capsys)


def test_site_fora_do_ar_na_conferencia_nunca_vira_mes_nao_publicado(tlc, tmp_path):
    """Protege contra uma TLC fora do ar (5xx) passar como "não publicado" e o job sair com 0."""
    tlc.responder(url_mes(JAN_2022), (503, b""))
    tlc.responder(url_mes(FEV_2022), (200, b"fevereiro"))

    # Período informado à mão: falha antes de baixar qualquer mês.
    assert rodar(tlc, tmp_path, [JAN_2022, FEV_2022]) == 1
    assert tlc.downloads() == []
    assert arquivos(tmp_path) == []

    # Janela móvel: o mês que não deu para conferir é falha, mas não trava os outros.
    assert rodar(tlc, tmp_path, [JAN_2022, FEV_2022], exigir_publicados=False) == 1
    assert arquivos(tmp_path) == [caminho_destino(FEV_2022)]


def test_falha_num_mes_nao_impede_os_outros_mas_sai_com_1(tlc, tmp_path):
    """Protege contra um mês quebrado esconder os demais ou o job sair com 0 e soltar o Dataform."""
    tlc.responder(url_mes(JAN_2022), (200, b""), (404, b""))  # HEAD ok, download quebra
    tlc.responder(url_mes(FEV_2022), (200, b"fevereiro"))

    assert rodar(tlc, tmp_path, [JAN_2022, FEV_2022]) == 1

    assert arquivos(tmp_path) == [caminho_destino(FEV_2022)]


def test_zonas_sao_gravadas_uma_vez(tlc, tmp_path):
    """Protege contra rebaixar a tabela de zonas a cada execução ou gravá-la fora de raw/misc."""
    tlc.responder(URL_ZONAS, (200, b"LocationID,Borough\n1,EWR\n"))

    assert rodar(tlc, tmp_path, [], zonas=True) == 0
    assert rodar(tlc, tmp_path, [], zonas=True) == 0

    assert tlc.downloads() == [URL_ZONAS]
    assert (tmp_path / CAMINHO_ZONAS).read_bytes() == b"LocationID,Borough\n1,EWR\n"


def test_parquet_so_vai_para_o_destino_depois_da_carga_na_bronze(tlc, tmp_path):
    """Protege contra um load que falhou deixar o mês no GCS e a próxima execução pulá-lo."""
    tlc.responder(url_mes(JAN_2022), (200, b"parquet"))

    assert rodar(tlc, tmp_path, [JAN_2022], bronze=BronzeFake(falhar=True)) == 1
    assert arquivos(tmp_path) == []  # sem o parquet no destino, o mês será refeito

    bronze = BronzeFake()
    assert rodar(tlc, tmp_path, [JAN_2022], bronze=bronze) == 0
    assert bronze.cargas == [(b"parquet", JAN_2022)]
    assert arquivos(tmp_path) == [caminho_destino(JAN_2022)]


def test_mes_legado_vai_para_a_bronze_e_para_o_prefixo_legado(tlc, tmp_path):
    """Protege contra o legado 2009–2010 voltar a ficar fora da bronze (o payload aceita tudo)."""
    jan_2009 = date(2009, 1, 1)
    tlc.responder(url_mes(jan_2009), (200, b"parquet de 2009"))
    bronze = BronzeFake()

    assert rodar(tlc, tmp_path, [jan_2009], bronze=bronze) == 0

    assert bronze.cargas == [(b"parquet de 2009", jan_2009)]
    assert arquivos(tmp_path) == ["raw/yellow_legacy/dt=2009-01-01/yellow_tripdata_2009-01.parquet"]
