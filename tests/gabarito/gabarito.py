"""Executa o gabarito do desafio SQL (`desafio.sql`) numa conexão DuckDB.

A conexão já precisa ter as tabelas `trips` e `zones`: as reais de 2022-01 (no
`gerar_esperado.py`) ou as sintéticas dos testes. O resultado vira dados simples
(listas, números e textos ISO), prontos para o JSON e para comparar com o BigQuery.

Há duas referências:
- `responder`: a tabela bruta, como o enunciado manda (confere a bronze e a Q5).
- `responder_deduplicado`: o que a gold enxerga. Q1–Q5 sobre `trips` deduplicada pela Q5;
  Q6–Q9 sobre a deduplicada **e aprovada** pelas 11 regras da silver (a gold lê só
  `silver.yellow_viagens`). As regras são reescritas aqui em DuckDB, sem copiar o SQL do
  BigQuery, para a conferência ser independente.
"""

import re
from datetime import date, datetime, timedelta
from decimal import Decimal
from pathlib import Path

import duckdb

PASTA = Path(__file__).parent
ARQUIVO_SQL = PASTA / "desafio.sql"
ARQUIVO_ESPERADO = PASTA / "esperado_2022_01.json"
ARQUIVO_ESPERADO_DEDUP = PASTA / "esperado_2022_01_dedup.json"
MARCADOR = re.compile(r"^-- (Q\d+)\b.*$", re.MULTILINE)


def consultas(arquivo: Path = ARQUIVO_SQL) -> dict[str, str]:
    """{"Q1": sql, ...}, na ordem do arquivo. O texto antes do primeiro marcador é ignorado."""
    partes = MARCADOR.split(arquivo.read_text(encoding="utf-8"))
    # split com grupo: [cabeçalho, "Q1", corpo, "Q2", corpo, ...]
    return {
        questao: corpo.strip().rstrip(";")
        for questao, corpo in zip(partes[1::2], partes[2::2], strict=True)
    }


def executar(con: duckdb.DuckDBPyConnection, questao: str) -> dict:
    """Roda uma questão e devolve {"colunas": [...], "linhas": [[...], ...]}."""
    cursor = con.execute(consultas()[questao])
    return {
        "colunas": [descricao[0] for descricao in cursor.description],
        "linhas": [[_simples(valor) for valor in linha] for linha in cursor.fetchall()],
    }


def responder(con: duckdb.DuckDBPyConnection) -> dict[str, dict]:
    """Todas as questões, na ordem do `desafio.sql`."""
    return {questao: executar(con, questao) for questao in consultas()}


# Q5 do enunciado: uma linha por chave, a de maior total_amount. Em 2022-01, nenhum grupo
# empata no maior total com linhas diferentes, então o desempate do BigQuery
# (FARM_FINGERPRINT) não muda o resultado.
_DEDUPLICAR = """
    SELECT *
    FROM main.trips
    QUALIFY ROW_NUMBER() OVER (
        PARTITION BY VendorID, tpep_pickup_datetime, tpep_dropoff_datetime,
            PULocationID, DOLocationID
        ORDER BY total_amount DESC NULLS LAST
    ) = 1
"""

# As 11 regras aprovadas (docs/dashboard-spec.md, seção 2; a 8, fare_invalido, não rejeita).
# Cada expressão é verdadeira quando a corrida FALHA. Nas regras 1–7, nulo falha.
_REGRAS_SILVER = {
    "distancia": "NOT COALESCE(trip_distance > 0, FALSE)",
    "valor": "NOT COALESCE(total_amount > 0, FALSE)",
    "ordem": "NOT COALESCE(tpep_dropoff_datetime > tpep_pickup_datetime, FALSE)",
    "duracao": "NOT COALESCE(epoch(tpep_dropoff_datetime - tpep_pickup_datetime)"
    " BETWEEN 60 AND 10800, FALSE)",
    "origem": "NOT COALESCE(PULocationID BETWEEN 1 AND 263, FALSE)",
    "destino": "NOT COALESCE(DOLocationID BETWEEN 1 AND 263, FALSE)",
    "outlier_data_dt": "NOT COALESCE(CAST(tpep_pickup_datetime AS DATE)"
    " BETWEEN DATE '{inicio}' AND DATE '{fim}', FALSE)",
    "gorjeta_negativa": "COALESCE(tip_amount < 0, FALSE)",
    "distancia_extrema": "COALESCE(trip_distance > 150, FALSE)",
    # Mesma aritmética da silver (microssegundos / 3,6e9): na borda de 80 mph, outra ordem
    # de operações em ponto flutuante daria 80,00000000000001 e reprovaria a corrida.
    "velocidade_extrema": "COALESCE(trip_distance / NULLIF((epoch_us(tpep_dropoff_datetime)"
    " - epoch_us(tpep_pickup_datetime)) / 3600000000, 0) > 80, FALSE)",
    "valor_extremo": "COALESCE(total_amount > 1000, FALSE)",
}
QUESTOES_SOBRE_APROVADAS = ("Q6", "Q7", "Q8", "Q9")


def responder_deduplicado(con: duckdb.DuckDBPyConnection, dt: date) -> dict[str, dict]:
    """Q1–Q9 sobre a base que a gold enxerga; `dt` é o 1º dia do mês do arquivo.

    Cada base vira um schema com `trips` e `zones` (`dedup` e `aprovadas`). O `desafio.sql`
    roda sem mudança: o nome sem schema e o `current_schema()` da Q1 apontam para ele.
    As tabelas de `main` ficam intactas.
    """
    ultimo_dia = (dt.replace(day=28) + timedelta(days=4)).replace(day=1) - timedelta(days=1)
    janela = {"inicio": dt - timedelta(days=1), "fim": ultimo_dia + timedelta(days=1)}
    falhas = " OR ".join(f"({regra.format(**janela)})" for regra in _REGRAS_SILVER.values())
    bases = {
        "dedup": _DEDUPLICAR,
        "aprovadas": f"SELECT * FROM dedup.trips WHERE NOT ({falhas})",
    }
    respostas: dict[str, dict] = {}
    try:
        for schema, consulta in bases.items():
            con.execute(f"CREATE OR REPLACE SCHEMA {schema}")
            con.execute(f"CREATE TABLE {schema}.trips AS {consulta}")
            con.execute(f"CREATE VIEW {schema}.zones AS SELECT * FROM main.zones")
        for questao in consultas():
            con.execute(
                "SET schema = 'aprovadas'"
                if questao in QUESTOES_SOBRE_APROVADAS
                else "SET schema = 'dedup'"
            )
            respostas[questao] = executar(con, questao)
    finally:
        con.execute("SET schema = 'main'")
        for schema in bases:
            con.execute(f"DROP SCHEMA IF EXISTS {schema} CASCADE")
    return respostas


def _simples(valor: object) -> object:
    if isinstance(valor, datetime | date):
        return valor.isoformat()
    if isinstance(valor, Decimal):
        return float(valor)
    if isinstance(valor, list):
        return [_simples(item) for item in valor]
    return valor
