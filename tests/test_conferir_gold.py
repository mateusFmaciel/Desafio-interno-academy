"""Conferência da gold contra o gabarito deduplicado (scripts/conferir_gold.py), sem rede."""

import json
import re

import httpx
import pytest

from scripts.conferir_gold import ARQUIVO_SQL, TETO_BYTES, BigQuery, comparar
from tests.gabarito.gabarito import consultas


class BigQueryFake:
    """API REST do BigQuery de mentira: devolve as respostas na ordem e anota os pedidos."""

    def __init__(self, *respostas: dict):
        self.respostas = list(respostas)
        self.pedidos: list[tuple[str, str, dict | None]] = []

    def _atender(self, request: httpx.Request) -> httpx.Response:
        corpo = json.loads(request.content) if request.content else None
        self.pedidos.append((request.method, request.url.path, corpo))
        return httpx.Response(200, json=self.respostas.pop(0))

    def cliente(self) -> BigQuery:
        http = httpx.Client(
            base_url="https://bigquery.googleapis.com/bigquery/v2/",
            transport=httpx.MockTransport(self._atender),
        )
        return BigQuery(http, "p", "us-central1", esperar=lambda s: None)


def resultado(campos: list[tuple[str, str]], *linhas: list) -> dict:
    """Resposta do jobs.query: valores sempre como texto, como a API REST manda."""
    return {
        "jobComplete": True,
        "totalBytesProcessed": "1024",
        "schema": {"fields": [{"name": nome, "type": tipo} for nome, tipo in campos]},
        "rows": [{"f": [{"v": valor} for valor in linha]} for linha in linhas],
    }


def test_consultar_converte_os_tipos_que_a_api_manda_como_texto():
    """Protege contra comparar '2452562' (texto) com 2452562 e acusar uma diferença falsa."""
    fake = BigQueryFake(
        resultado(
            [("n", "INTEGER"), ("x", "FLOAT"), ("dia", "DATE"), ("b", "STRING")],
            ["2452562", "47411294.729664", "2022-01-21", None],
        )
    )

    obtido = fake.cliente().consultar("SELECT 1")

    assert obtido == {
        "colunas": ["n", "x", "dia", "b"],
        "linhas": [[2452562, 47411294.729664, "2022-01-21", None]],
    }
    metodo, caminho, corpo = fake.pedidos[0]
    assert (metodo, caminho) == ("POST", "/bigquery/v2/projects/p/queries")
    assert corpo["useLegacySql"] is False and corpo["location"] == "us-central1"
    assert corpo["maximumBytesBilled"] == str(TETO_BYTES)


def test_consultar_recusa_resultado_paginado():
    """Protege contra comparar só a 1ª página e aprovar um resultado truncado em silêncio."""
    paginado = resultado([("n", "INTEGER")], ["1"]) | {"pageToken": "p2"}

    with pytest.raises(RuntimeError, match="paginado"):
        BigQueryFake(paginado).cliente().consultar("SELECT n")


def test_consultar_espera_o_job_terminar():
    """Protege contra ler uma resposta vazia quando a consulta passa do tempo da 1ª chamada."""
    fake = BigQueryFake(
        {"jobComplete": False, "jobReference": {"jobId": "j1", "location": "us-central1"}},
        {"jobComplete": False, "jobReference": {"jobId": "j1", "location": "us-central1"}},
        resultado([("n", "INTEGER")], ["7"]),
    )

    assert fake.cliente().consultar("SELECT 7")["linhas"] == [[7]]
    assert [p[:2] for p in fake.pedidos[1:]] == [
        ("GET", "/bigquery/v2/projects/p/queries/j1"),
        ("GET", "/bigquery/v2/projects/p/queries/j1"),
    ]


def test_dry_run_devolve_so_os_bytes_estimados():
    """Protege contra a estimativa de custo executar a consulta de verdade."""
    fake = BigQueryFake({"jobComplete": True, "totalBytesProcessed": "5242880"})

    assert fake.cliente().estimar_bytes("SELECT 1") == 5_242_880
    assert fake.pedidos[0][2]["dryRun"] is True


def test_comparar_tolera_float_ate_1e_9_relativo_e_exige_contagem_exata():
    """Protege contra reprovar a gold pela ordem da soma em float ou aprovar 1 corrida a mais."""
    esperado = {"Q5": {"colunas": ["corridas", "soma"], "linhas": [[2452562, 47411294.729664005]]}}

    quase = {"Q5": {"colunas": ["corridas", "soma"], "linhas": [[2452562, 47411294.7296641]]}}
    uma_a_mais = {
        "Q5": {"colunas": ["corridas", "soma"], "linhas": [[2452563, 47411294.729664005]]}
    }
    longe = {"Q5": {"colunas": ["corridas", "soma"], "linhas": [[2452562, 47411294.80]]}}

    assert comparar(esperado, quase) == []
    assert comparar(esperado, uma_a_mais) == [
        "Q5 linha 1, corridas: esperado 2452562, obtido 2452563"
    ]
    assert len(comparar(esperado, longe)) == 1  # 1e-9 de 47,4 M tolera só ±0,047


def test_comparar_q1_ignora_a_lista_de_colunas_do_arquivo():
    """Protege contra exigir da gold a lista de colunas do parquet, que ela não guarda."""
    esperado = {
        "Q1": {
            "colunas": ["linhas", "menor_embarque", "maior_embarque", "colunas"],
            "linhas": [[3, "2008-12-31T22:23:09", "2022-05-18T20:41:57", ["VendorID"]]],
        }
    }
    obtido = {
        "Q1": {
            "colunas": ["linhas", "menor_embarque", "maior_embarque"],
            "linhas": [[3, "2008-12-31T22:23:09", "2022-05-18T20:41:57"]],
        }
    }

    assert comparar(esperado, obtido) == []


def test_comparar_acusa_linha_faltando_e_coluna_diferente():
    """Protege contra um top 5 com 4 linhas ou uma coluna renomeada passarem como iguais."""
    esperado = {"Q6": {"colunas": ["location_id", "corridas"], "linhas": [[236, 10], [237, 9]]}}

    assert comparar(
        esperado, {"Q6": {"colunas": ["location_id", "corridas"], "linhas": [[236, 10]]}}
    ) == ["Q6: esperado 2 linha(s), obtido 1"]
    assert comparar(
        esperado, {"Q6": {"colunas": ["id", "corridas"], "linhas": [[236, 10], [237, 9]]}}
    ) == ["Q6: colunas esperadas ['location_id', 'corridas'], obtidas ['id', 'corridas']"]


def test_conferencia_sql_tem_as_nove_questoes_e_so_le_a_gold_de_2022_01():
    """Protege contra pular uma questão ou a conferência varrer a silver/bronze (custo)."""
    questoes = consultas(ARQUIVO_SQL)

    assert list(questoes) == [f"Q{n}" for n in range(1, 10)]
    for questao, sql in questoes.items():
        assert "silver." not in sql and "bronze." not in sql, questao
        # Cada leitura da gold com o seu filtro (a Q7 lê duas tabelas).
        leituras = len(re.findall(r"FROM gold\.", sql))
        assert leituras >= 1, questao
        assert sql.count("dt = DATE '2022-01-01'") == leituras, questao
