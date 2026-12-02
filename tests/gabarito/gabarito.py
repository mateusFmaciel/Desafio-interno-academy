"""Executa o gabarito do desafio SQL (`desafio.sql`) numa conexão DuckDB.

A conexão já precisa ter as tabelas `trips` e `zones`: as reais de 2022-01 (no
`gerar_esperado.py`) ou as sintéticas dos testes. O resultado vira dados simples
(listas, números e textos ISO), prontos para o JSON e para comparar com o BigQuery.
"""

import re
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path

import duckdb

PASTA = Path(__file__).parent
ARQUIVO_SQL = PASTA / "desafio.sql"
ARQUIVO_ESPERADO = PASTA / "esperado_2022_01.json"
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


def _simples(valor: object) -> object:
    if isinstance(valor, datetime | date):
        return valor.isoformat()
    if isinstance(valor, Decimal):
        return float(valor)
    if isinstance(valor, list):
        return [_simples(item) for item in valor]
    return valor
