"""Bordas das regras do desafio SQL, com tabelas sintéticas em memória (sem o parquet real)."""

import json
import re
from datetime import date, datetime, timedelta
from pathlib import Path

import duckdb
import pytest

from tests.gabarito.gabarito import (
    _REGRAS_SILVER,
    ARQUIVO_ESPERADO,
    ARQUIVO_ESPERADO_DEDUP,
    consultas,
    executar,
    responder_deduplicado,
)

EMBARQUE = datetime(2022, 1, 15, 10, 0)
COLUNAS_TRIPS = (
    "VendorID",
    "tpep_pickup_datetime",
    "tpep_dropoff_datetime",
    "trip_distance",
    "PULocationID",
    "DOLocationID",
    "payment_type",
    "tip_amount",
    "total_amount",
)


@pytest.fixture
def con():
    """DuckDB em memória com `trips` e `zones` mínimas (só as colunas que as questões usam)."""
    con = duckdb.connect()
    con.execute(
        "CREATE TABLE trips (VendorID BIGINT, tpep_pickup_datetime TIMESTAMP,"
        " tpep_dropoff_datetime TIMESTAMP, trip_distance DOUBLE, PULocationID BIGINT,"
        " DOLocationID BIGINT, payment_type BIGINT, tip_amount DOUBLE, total_amount DOUBLE)"
    )
    con.execute(
        "CREATE TABLE zones (LocationID BIGINT, Borough VARCHAR, Zone VARCHAR,"
        " service_zone VARCHAR)"
    )
    yield con
    con.close()


def corrida(duracao_s: int = 600, **campos) -> dict:
    """Uma corrida válida por padrão. Os campos passados sobrescrevem o padrão.

    O desembarque é o embarque (padrão ou passado) + `duracao_s`, salvo se vier explícito.
    """
    embarque = campos.get("tpep_pickup_datetime", EMBARQUE)
    base = {
        "VendorID": 1,
        "tpep_pickup_datetime": embarque,
        "tpep_dropoff_datetime": embarque + timedelta(seconds=duracao_s),
        "trip_distance": 2.0,
        "PULocationID": 100,
        "DOLocationID": 100,
        "payment_type": 1,
        "tip_amount": 0.0,
        "total_amount": 15.0,
    }
    return base | campos


def inserir(con, *corridas: dict, vezes: int = 1) -> None:
    linhas = [tuple(c[coluna] for coluna in COLUNAS_TRIPS) for c in corridas] * vezes
    marcadores = ", ".join("?" * len(COLUNAS_TRIPS))
    con.executemany(f"INSERT INTO trips ({', '.join(COLUNAS_TRIPS)}) VALUES ({marcadores})", linhas)


def zonas(con, *linhas: tuple[int, str, str]) -> None:
    """Cada linha é (LocationID, Borough, Zone)."""
    con.executemany(
        "INSERT INTO zones (LocationID, Borough, Zone, service_zone) VALUES (?, ?, ?, 'Zona')",
        linhas,
    )


COLUNAS_Q4 = [
    "corridas_invalidas",
    "falha_distancia",
    "falha_valor",
    "falha_ordem",
    "falha_duracao",
    "falha_origem",
    "falha_destino",
]


def test_desafio_sql_tem_as_nove_questoes_em_ordem():
    """Protege contra um marcador `-- Qn` mal escrito sumir com uma questão do gabarito."""
    assert list(consultas()) == [f"Q{n}" for n in range(1, 10)]


def test_q4_nulo_falha_a_regra_correspondente(con):
    """Protege contra um campo nulo passar como válido (comparação com nulo não é verdadeira)."""
    inserir(con, corrida(), corrida(trip_distance=None), corrida(PULocationID=None))

    assert executar(con, "Q4") == {"colunas": COLUNAS_Q4, "linhas": [[2, 1, 0, 0, 0, 1, 0]]}


def test_q4_corrida_com_varias_falhas_conta_uma_vez_nas_invalidas(con):
    """Protege contra somar as falhas no total de inválidas (que é de corridas distintas)."""
    inserir(con, corrida(trip_distance=0.0, total_amount=-5.0))

    assert executar(con, "Q4") == {"colunas": COLUNAS_Q4, "linhas": [[1, 1, 1, 0, 0, 0, 0]]}


def test_q4_duracao_aceita_1_minuto_e_3_horas_inclusive(con):
    """Protege contra errar as bordas da duração (60 e 10800 segundos são válidos)."""
    inserir(
        con,
        corrida(duracao_s=60),
        corrida(duracao_s=10800),
        corrida(duracao_s=59),
        corrida(duracao_s=10801),
    )

    assert executar(con, "Q4") == {"colunas": COLUNAS_Q4, "linhas": [[2, 0, 0, 0, 2, 0, 0]]}


def test_q5_duplicata_fica_com_o_maior_total_amount(con):
    """Protege contra a deduplicação manter a linha errada ou não deduplicar."""
    inserir(
        con,
        corrida(total_amount=10.0),
        corrida(total_amount=30.0),  # mesma chave: fica esta
        corrida(VendorID=2, total_amount=5.0),  # outra chave: fica
    )

    assert executar(con, "Q5") == {
        "colunas": ["corridas", "soma_total_amount"],
        "linhas": [[2, 35.0]],
    }


def test_q6_top_5_destinos_deixa_264_e_265_de_fora(con):
    """Protege contra o destino desconhecido (264/265) entrar no ranking ou o corte sair errado."""
    zonas(con, *[(i, "Manhattan", f"Zona {i}") for i in range(1, 7)], (264, "Unknown", "N/A"))
    inserir(con, corrida(DOLocationID=264), vezes=10)
    inserir(con, corrida(DOLocationID=265), vezes=9)
    for location_id, vezes in [(1, 6), (2, 5), (3, 4), (4, 3), (5, 2), (6, 1)]:
        inserir(con, corrida(DOLocationID=location_id), vezes=vezes)

    assert executar(con, "Q6") == {
        "colunas": ["location_id", "zona", "borough", "corridas"],
        "linhas": [[i, f"Zona {i}", "Manhattan", 7 - i] for i in range(1, 6)],
    }


def test_q9_desempate_por_media_corridas_e_menor_location_id(con):
    """Protege contra errar o desempate triplo da Q9 ou aceitar zona com menos de 50 corridas."""
    zonas(
        con,
        (20, "Bronx", "B20"),
        (21, "Bronx", "B21"),
        (30, "Brooklyn", "K30"),
        (31, "Brooklyn", "K31"),
        (50, "Manhattan", "M50"),
        (51, "Manhattan", "M51"),
        (40, "Queens", "Q40"),
        (41, "Queens", "Q41"),
    )
    inserir(con, corrida(DOLocationID=20, total_amount=30.0), vezes=50)  # média maior vence
    inserir(con, corrida(DOLocationID=21, total_amount=25.0), vezes=60)
    inserir(con, corrida(DOLocationID=30, total_amount=20.0), vezes=50)
    inserir(con, corrida(DOLocationID=31, total_amount=20.0), vezes=60)  # mais corridas vence
    inserir(con, corrida(DOLocationID=50, total_amount=99.0), vezes=49)  # < 50: fora
    inserir(con, corrida(DOLocationID=51, total_amount=10.0), vezes=50)
    inserir(con, corrida(DOLocationID=41, total_amount=20.0), vezes=50)
    inserir(con, corrida(DOLocationID=40, total_amount=20.0), vezes=50)  # menor id vence

    assert executar(con, "Q9") == {
        "colunas": ["borough", "location_id", "zona", "corridas", "media_total_amount"],
        "linhas": [
            ["Bronx", 20, "B20", 50, 30.0],
            ["Brooklyn", 31, "K31", 60, 20.0],
            ["Manhattan", 51, "M51", 50, 10.0],
            ["Queens", 40, "Q40", 50, 20.0],
        ],
    }


def test_q7_pico_conta_so_validas_e_empate_fica_com_a_menor_hora(con):
    """Protege contra o pico contar corridas inválidas ou o desempate da hora variar."""
    dia_10, dia_11 = datetime(2022, 1, 10), datetime(2022, 1, 11)
    inserir(
        con,
        corrida(tpep_pickup_datetime=dia_10.replace(hour=9)),
        corrida(tpep_pickup_datetime=dia_10.replace(hour=9)),
        corrida(tpep_pickup_datetime=dia_10.replace(hour=8)),
        corrida(tpep_pickup_datetime=dia_10.replace(hour=8)),  # 9h e 8h empatam: fica 8h
        corrida(tpep_pickup_datetime=dia_11.replace(hour=8)),
        corrida(tpep_pickup_datetime=dia_11.replace(hour=8)),
        corrida(tpep_pickup_datetime=dia_11.replace(hour=8)),
    )
    # Inválidas no dia 11: se contassem, ele viraria o pico.
    inserir(con, corrida(tpep_pickup_datetime=dia_11.replace(hour=8), trip_distance=0.0), vezes=2)

    assert executar(con, "Q7") == {
        "colunas": ["dia", "embarques_dia", "hora", "embarques_hora"],
        "linhas": [["2022-01-10", 4, 8, 2]],
    }


def test_q8_percentual_sobre_as_validas_sem_perder_zona_desconhecida(con):
    """Protege contra a Q8 contar inválidas ou sumir com a corrida cuja zona não existe."""
    zonas(con, (1, "Manhattan", "M1"), (2, "Queens", "Q2"))
    inserir(con, corrida(PULocationID=1), vezes=3)
    inserir(con, corrida(PULocationID=2), corrida(PULocationID=200))  # 200 não está em zones
    inserir(con, corrida(PULocationID=2, total_amount=0.0))  # inválida: fica fora

    assert executar(con, "Q8") == {
        "colunas": ["borough", "corridas_validas", "percentual"],
        "linhas": [["Manhattan", 3, 60.0], ["Queens", 1, 20.0], [None, 1, 20.0]],
    }


def test_json_de_referencia_de_2022_01_esta_versionado():
    """Protege contra o gabarito de 2022-01 sumir do Git ou ganhar a coluna `dt` do caminho."""
    esperado = json.loads(ARQUIVO_ESPERADO.read_text(encoding="utf-8"))

    assert list(esperado["respostas"]) == [f"Q{n}" for n in range(1, 10)]
    respostas = esperado["respostas"]
    total_linhas, _, _, colunas = respostas["Q1"]["linhas"][0]
    assert total_linhas == 2_463_931
    assert len(colunas) == 19  # as do arquivo da TLC, sem a `dt` do caminho local
    # Consistência entre as respostas (pega um JSON editado à mão ou desatualizado):
    invalidas = respostas["Q4"]["linhas"][0][0]
    q8 = respostas["Q8"]["linhas"]
    assert sum(linha[1] for linha in q8) == total_linhas - invalidas
    assert sum(linha[2] for linha in q8) == pytest.approx(100)
    assert respostas["Q5"]["linhas"][0][0] <= total_linhas
    assert all(linha[3] >= 50 for linha in respostas["Q9"]["linhas"])


# --- 2ª referência: a base que a gold enxerga (deduplicada; Q6–Q9 só com as aprovadas) ---
DT = date(2022, 1, 1)


def test_deduplicado_q1_a_q5_contam_cada_chave_da_q5_uma_vez(con):
    """Protege contra a 2ª referência somar as duplicatas que a silver removeu."""
    inserir(con, corrida(total_amount=10.0), corrida(total_amount=30.0))  # mesma chave
    inserir(con, corrida(VendorID=2, total_amount=5.0))

    respostas = responder_deduplicado(con, DT)

    assert respostas["Q1"]["linhas"][0][0] == 2
    assert respostas["Q3"]["linhas"] == [[1, 2, 35.0, 17.5]]
    assert respostas["Q5"]["linhas"] == [[2, 35.0]]


def test_deduplicado_q6_a_q9_ignoram_quem_falha_uma_regra_extra_da_silver(con):
    """Protege contra a referência de Q6–Q9 incluir corridas que a silver pôs em quarentena.

    Cada corrida extra passa na Q4, mas quebra uma das 5 regras que só a silver aplica.
    Na Q2 (todas as corridas do dia) elas continuam contando.
    """
    zonas(con, (1, "Manhattan", "M1"), (100, "Queens", "Q100"))  # 100: embarque padrão

    def no_minuto(minuto: int, **campos) -> dict:  # chaves da Q5 distintas: nada se deduplica
        return corrida(
            DOLocationID=1, tpep_pickup_datetime=EMBARQUE.replace(minute=minuto), **campos
        )

    inserir(con, no_minuto(1), no_minuto(2), no_minuto(3))
    extras = [
        no_minuto(4, tip_amount=-1.0),  # gorjeta_negativa
        no_minuto(5, trip_distance=151.0, duracao_s=10000),  # distancia_extrema
        no_minuto(6, trip_distance=50.0, duracao_s=600),  # velocidade_extrema
        no_minuto(7, total_amount=1000.01),  # valor_extremo
        corrida(DOLocationID=1, tpep_pickup_datetime=datetime(2022, 3, 1, 10)),  # outlier_data_dt
    ]
    inserir(con, *extras)

    respostas = responder_deduplicado(con, DT)

    assert respostas["Q2"]["linhas"][0][0] == 7  # 3 + 4 extras no dia 15 (sem a de março)
    assert respostas["Q6"]["linhas"] == [[1, "M1", "Manhattan", 3]]
    assert respostas["Q8"]["linhas"] == [["Queens", 3, 100.0]]


def test_deduplicado_outlier_de_data_aceita_um_dia_antes_e_um_depois_do_mes(con):
    """Protege contra errar as bordas da regra 7 (dt − 1 dia até o último dia do mês + 1 dia)."""
    zonas(con, (1, "Manhattan", "M1"))
    for dia in [datetime(2021, 12, 31, 10), datetime(2022, 2, 1, 10)]:  # dentro
        inserir(con, corrida(DOLocationID=1, tpep_pickup_datetime=dia))
    for dia in [datetime(2021, 12, 30, 10), datetime(2022, 2, 2, 10)]:  # fora
        inserir(con, corrida(DOLocationID=1, tpep_pickup_datetime=dia))

    assert responder_deduplicado(con, DT)["Q6"]["linhas"] == [[1, "M1", "Manhattan", 2]]


def test_deduplicado_nao_altera_as_tabelas_da_conexao(con):
    """Protege contra a 2ª referência trocar `trips` e estragar a 1ª (gerada na mesma conexão)."""
    inserir(con, corrida(), vezes=2)

    responder_deduplicado(con, DT)

    assert con.execute("SELECT COUNT(*) FROM trips").fetchone() == (2,)
    assert con.execute("SELECT current_schema()").fetchone() == ("main",)


def test_json_deduplicado_de_2022_01_esta_versionado():
    """Protege contra a 2ª referência sumir do Git ou divergir da silver validada na GCP."""
    esperado = json.loads(ARQUIVO_ESPERADO_DEDUP.read_text(encoding="utf-8"))
    respostas = esperado["respostas"]

    assert list(respostas) == [f"Q{n}" for n in range(1, 10)]
    unicas = respostas["Q1"]["linhas"][0][0]
    assert unicas == 2_452_562  # silver: aprovadas + quarentena
    assert respostas["Q5"]["linhas"][0][0] == unicas  # nada mais a deduplicar
    assert respostas["Q4"]["linhas"][0][0] == 78_559  # EDA: 6 regras da Q4 sobre a deduplicada
    assert sum(linha[1] for linha in respostas["Q8"]["linhas"]) == 2_373_555  # aprovadas
    assert sum(linha[2] for linha in respostas["Q8"]["linhas"]) == pytest.approx(100)
    assert sum(linha[1] for linha in respostas["Q3"]["linhas"]) == unicas


def test_deduplicado_nulo_nas_regras_extras_nao_reprova_mas_embarque_nulo_reprova(con):
    """Protege contra as regras 9–12 reprovarem por nulo (só as 1–7 reprovam nulo)."""
    zonas(con, (1, "Manhattan", "M1"), (100, "Queens", "Q100"))
    inserir(con, corrida(DOLocationID=1, tip_amount=None))  # gorjeta nula: aprovada
    sem_embarque = corrida(DOLocationID=1) | {"tpep_pickup_datetime": None}
    inserir(con, sem_embarque)  # ordem, duração e outlier_data_dt falham

    assert responder_deduplicado(con, DT)["Q6"]["linhas"] == [[1, "M1", "Manhattan", 1]]


def test_deduplicado_velocidade_de_exatamente_80_mph_passa(con):
    """Protege contra a borda de 80 mph divergir da silver por arredondamento de ponto flutuante."""
    zonas(con, (1, "Manhattan", "M1"), (100, "Queens", "Q100"))
    inserir(con, corrida(DOLocationID=1, trip_distance=20.0, duracao_s=900))  # 80 mph: passa
    inserir(
        con,
        corrida(
            DOLocationID=1,
            tpep_pickup_datetime=EMBARQUE.replace(minute=1),
            trip_distance=20.01,
            duracao_s=900,
        ),
    )  # 80,04 mph: reprova

    assert responder_deduplicado(con, DT)["Q6"]["linhas"] == [[1, "M1", "Manhattan", 1]]


def test_regras_do_gabarito_sao_as_mesmas_da_silver():
    """Protege contra mudar uma regra só no Dataform (ou só aqui) e a conferência seguir verde."""
    silver_js = (Path(__file__).parent.parent / "transformations/includes/silver.js").read_text(
        encoding="utf-8"
    )
    bloco = silver_js[silver_js.index("const REGRAS = [") : silver_js.index("];")]

    assert re.findall(r'\[\s*"(\w+)",', bloco) == list(_REGRAS_SILVER)
