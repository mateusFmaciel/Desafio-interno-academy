"""V2 do Dataform (transformations/): contrato híbrido, staging única da silver e assertions
da gold por janela. Na bronze NDJSON (V2), a bronze é só `declaration` (quem grava é o job),
o drift sai de JSON_KEYS(payload) e a silver extrai o payload com funções LAX_*.

Testes de estrutura sobre o código-fonte, sem Node, Docker nem GCP: o `dataform compile`
prova que o grafo e o SQL montam, e só a execução no BigQuery prova o comportamento.
Aqui fica travado o que a compilação não pega (ex.: uma assertion da gold que volta a
varrer a tabela inteira, ou a silver que volta a ler a bronze três vezes).
"""

import re
from pathlib import Path

import duckdb
import pytest

RAIZ = Path(__file__).resolve().parent.parent
DATAFORM = RAIZ / "transformations"
CONTRATO = DATAFORM / "includes" / "contrato.js"
BRONZE_JS = DATAFORM / "includes" / "bronze.js"
BRONZE_DEFS = DATAFORM / "definitions" / "bronze"
SILVER_JS = DATAFORM / "includes" / "silver.js"
GOLD_JS = DATAFORM / "includes" / "gold.js"
SILVER_DEFS = DATAFORM / "definitions" / "silver"
GOLD_DEFS = DATAFORM / "definitions" / "gold"
ASSERTIONS = DATAFORM / "definitions" / "assertions"
MIGRACAO = RAIZ / "sql" / "migracao_silver_v2.sql"

# Chaves do payload JSON: em minúsculas, como o job grava (o JSON é case-sensitive).
CRITICAS = {
    "vendorid",
    "tpep_pickup_datetime",
    "tpep_dropoff_datetime",
    "passenger_count",
    "trip_distance",
    "pulocationid",
    "dolocationid",
    "payment_type",
    "fare_amount",
    "tip_amount",
    "total_amount",
}
# As 9 opcionais que nenhuma tabela da gold usa (só a bronze guarda).
FORA_DA_SILVER = {
    "ratecodeid",
    "store_and_fwd_flag",
    "extra",
    "mta_tax",
    "tolls_amount",
    "improvement_surcharge",
    "congestion_surcharge",
    "airport_fee",
    "request_source",
}
TABELAS_GOLD = [
    "kpi_diario",
    "pagamentos_mensal",
    "perfil_horario",
    "qualidade_mensal",
    "zonas_mensal",
]


def ler(caminho: Path) -> str:
    return caminho.read_text(encoding="utf-8")


def contrato() -> list[tuple[str, str, str]]:
    """O contrato da era 2011+ (COLUNAS_BRONZE). As eras legadas ficam em blocos próprios."""
    bloco = re.search(r"const COLUNAS_BRONZE = \[(.*?)\n\];", ler(CONTRATO), re.S).group(1)
    return re.findall(r'\["(\w+)", "(\w+)", (CRITICA|OPCIONAL)\]', bloco)


def era(nome: str) -> dict[str, bool]:
    """{chave: crítica?} de uma era legada do contrato.js (COLUNAS_ERA_2009, COLUNAS_ERA_2010)."""
    bloco = re.search(rf"const {nome} = \[(.*?)\n\];", ler(CONTRATO), re.S).group(1)
    return {c: p == "CRITICA" for c, p in re.findall(r'\["(\w+)", (CRITICA|OPCIONAL)\]', bloco)}


def mapa(nome: str) -> list[tuple[str, int]]:
    """Pares [padrão, código] de um mapeamento de texto do legado em silver.js."""
    bloco = re.search(rf"const {nome} = \[(.*?)\];", ler(SILVER_JS), re.S).group(1)
    return [(p, int(c)) for p, c in re.findall(r'\["([^"]+)", (\d+)\]', bloco)]


def tipagem_silver() -> list[tuple[str, str, str]]:
    bloco = re.search(r"const TIPAGEM_SILVER = \[(.*?)\n\];", ler(SILVER_JS), re.S).group(1)
    return re.findall(r'\["(\w+)", "(\w+)", "(\w+)"\]', bloco)


def bloco_if(texto: str, condicao: str) -> str:
    """Corpo de um `IF <condicao> THEN ... END IF;` da procedure."""
    inicio = texto.index(f"IF {condicao} THEN")
    return texto[inicio : texto.index("END IF;", inicio)]


# --- 1. contrato híbrido -------------------------------------------------------------------


def test_contrato_separa_11_criticas_de_10_opcionais():
    """Protege contra coluna da gold virar opcional ou coluna de era virar crítica."""
    colunas = contrato()
    criticas = {nome for nome, _, papel in colunas if papel == "CRITICA"}
    opcionais = {nome for nome, _, papel in colunas if papel == "OPCIONAL"}
    assert len(colunas) == 21
    assert criticas == CRITICAS
    assert opcionais == FORA_DA_SILVER | {"cbd_congestion_fee"}


def test_bronze_yellow_viagens_e_so_declaration():
    """Protege contra o Dataform voltar a criar ou carregar a bronze que o job grava."""
    sqlx = ler(BRONZE_DEFS / "yellow_viagens.sqlx")
    assert 'type: "declaration"' in sqlx
    assert 'schema: "bronze"' in sqlx and 'name: "yellow_viagens"' in sqlx
    for carga in ["CREATE ", "INSERT", "CALL", "LOAD DATA", "PROCEDURE"]:
        assert carga not in sqlx, carga
    # A procedure de carga mensal (LOAD DATA + SAFE_CAST) saiu do includes/bronze.js.
    for carga in ["LOAD DATA", "PROCEDURE", "CALL "]:
        assert carga not in ler(BRONZE_JS), carga


def test_auditoria_compara_as_chaves_do_payload_com_o_contrato_na_janela():
    """Protege contra o drift deixar de ser registrado, ou ler a bronze fora da janela."""
    auditoria = ler(BRONZE_JS)
    assert "UNNEST(JSON_KEYS(payload, 1)) AS chave" in auditoria
    assert "WHERE ${janela}" in auditoria
    assert "${contratosPorEra()}" in auditoria
    for status in ["'ERRO_COLUNA_CRITICA'", "'AVISO_COLUNA_EXTRA'"]:
        assert status in auditoria
    # Rodar a mesma janela de novo não duplica o registro.
    assert "WHERE NOT EXISTS" in auditoria


def test_drift_registra_e_nao_trava_a_execucao():
    """Protege contra uma coluna nova ou ausente da TLC voltar a parar o pipeline inteiro."""
    auditoria = ler(BRONZE_JS) + ler(BRONZE_DEFS / "auditoria_schema_drift.sqlx")
    assert "RAISE" not in auditoria and "ASSERT" not in auditoria


def test_tabela_de_auditoria_do_schema_drift():
    """Protege contra mudar o schema da auditoria_schema_drift que o Looker ou a governança leem."""
    sqlx = ler(BRONZE_DEFS / "auditoria_schema_drift.sqlx")
    assert 'type: "operations"' in sqlx and "hasOutput: true" in sqlx
    assert 'tags: ["bronze"]' in sqlx  # sem a tag, o Workflow nunca a executa
    assert 'ref("bronze", "yellow_viagens")' in sqlx
    ddl = re.search(
        r"CREATE TABLE IF NOT EXISTS \$\{self\(\)\} \((.*?)\)\nPARTITION BY dt", sqlx, re.S
    )
    assert ddl, "auditoria_schema_drift precisa ser criada e particionada por dt"
    colunas = re.findall(r"(\w+) (DATE|STRING|TIMESTAMP)", ddl.group(1))
    assert colunas == [
        ("dt", "DATE"),
        ("status", "STRING"),
        ("colunas_faltantes", "STRING"),
        ("colunas_extras", "STRING"),
        ("detectado_em", "TIMESTAMP"),
    ]


# --- 2. silver: uma leitura da bronze --------------------------------------------------------


def test_silver_tipa_so_as_criticas_e_o_cbd():
    """Protege contra a silver voltar a ler as 9 colunas que a gold não usa."""
    da_bronze = {coluna for coluna, _, _ in tipagem_silver()}
    assert da_bronze == CRITICAS | {"cbd_congestion_fee"}


def test_staging_extrai_cada_campo_do_payload_com_funcao_tolerante():
    """Protege contra um tipo inesperado no JSON derrubar a silver, ou ler o payload todo."""
    silver = ler(SILVER_JS)
    extracao = re.search(r"const EXTRACAO = \{(.*?)\n\};", silver, re.S).group(1)
    assert "INT64: (chave) => `LAX_INT64(payload.${chave})`" in extracao
    assert "FLOAT64: (chave) => `LAX_FLOAT64(payload.${chave})`" in extracao
    assert (
        "TIMESTAMP: (chave) => `SAFE_CAST(JSON_VALUE(payload.${chave}) AS TIMESTAMP)`" in extracao
    )
    assert {tipo for _, _, tipo in tipagem_silver()} <= set(
        re.findall(r"(\w+): \(chave\)", extracao)
    )
    # Só as 12 chaves da TIPAGEM_SILVER: nada de SAFE_CAST de coluna nem do payload inteiro.
    assert "SAFE_CAST(${coluna}" not in silver and "JSON_KEYS" not in silver


def test_so_a_staging_le_a_bronze():
    """Protege contra a silver voltar a ler a bronze três vezes por execução."""
    leitores = {
        arquivo.name
        for arquivo in SILVER_DEFS.glob("*.sqlx")
        if 'ref("bronze", "yellow_viagens")' in ler(arquivo)
    }
    assert leitores == {"_stg_classificado.sqlx"}


@pytest.mark.parametrize(
    "tabela", ["yellow_viagens", "yellow_viagens_quarentena", "auditoria_deduplicacao"]
)
def test_tabelas_da_silver_leem_a_staging_na_janela(tabela):
    """Protege contra gravar na silver uma staging de outra janela (execuções sobrepostas)."""
    sqlx = ler(SILVER_DEFS / f"{tabela}.sqlx")
    pre, consulta = sqlx.split('FROM ${ref("_stg_classificado")}')
    assert 'filtroJanela("dt", vars.data_inicio, vars.data_fim)' in consulta
    # A trava da staging vem antes do DELETE da janela.
    assert pre.index("travaStaging(") < pre.index("DELETE FROM")


def test_staging_expira_em_uma_hora():
    """Protege contra a staging ficar para sempre no BigQuery, cobrando armazenamento."""
    staging = ler(SILVER_DEFS / "_stg_classificado.sqlx")
    assert 'type: "operations"' in staging and "hasOutput: true" in staging
    assert "expiration_timestamp = TIMESTAMP_ADD(CURRENT_TIMESTAMP(), INTERVAL 1 HOUR)" in staging
    assert "PARTITION BY dt" in staging


def test_desempate_da_q5_sem_hash_e_cobrindo_todas_as_colunas_nao_chave():
    """Protege contra a deduplicação escolher linhas diferentes a cada execução."""
    silver = ler(SILVER_JS)
    assert "FARM_FINGERPRINT" not in silver and "TO_JSON_STRING" not in silver
    bloco = re.search(r"const DESEMPATE_Q5 = \[(.*?)\];", silver, re.S).group(1)
    desempate = re.findall(r'"(\w+) (?:ASC|DESC) NULLS LAST"', bloco)
    assert desempate[0] == "total_amount"  # D2-a: fica a de maior total_amount
    chave = {"vendor_id", "embarque", "desembarque", "pu_location_id", "do_location_id"}
    # Se todas empatam, as linhas são iguais em tudo o que a silver guarda: determinístico.
    assert set(desempate) == {silver for _, silver, _ in tipagem_silver()} - chave


def test_migracao_remove_da_silver_as_9_colunas_fora_da_gold():
    """Protege contra o INSERT incremental falhar numa silver criada com o schema antigo."""
    migracao = ler(MIGRACAO)
    for tabela in ["yellow_viagens", "yellow_viagens_quarentena"]:
        bloco = migracao.split(f"mateus_silver.{tabela}\n")[1].split(";")[0]
        removidas = set(re.findall(r"DROP COLUMN IF EXISTS (\w+)", bloco))
        assert removidas == {"ratecode_id"} | (FORA_DA_SILVER - {"ratecodeid"})


# --- 3. gold ---------------------------------------------------------------------------------


@pytest.mark.parametrize("tabela", TABELAS_GOLD)
def test_gold_sem_assertions_built_in(tabela):
    """Protege contra voltar a assertion built-in, que varre a tabela inteira da gold."""
    assert "assertions:" not in ler(GOLD_DEFS / f"{tabela}.sqlx")


@pytest.mark.parametrize("tabela", TABELAS_GOLD)
def test_cada_tabela_da_gold_tem_assertion_filtrada_pela_janela(tabela):
    """Protege contra uma tabela da gold ficar sem as regras de chave, nulos e condições."""
    sqlx = ler(ASSERTIONS / f"gold_{tabela}_regras.sqlx")
    assert 'type: "assertion"' in sqlx
    assert 'tags: ["gold"]' in sqlx
    assert f'tabela: ref("gold", "{tabela}")' in sqlx
    assert 'janela: filtroJanela("dt", vars.data_inicio, vars.data_fim)' in sqlx
    for campo in ["chave:", "naoNulas:", "condicoes:"]:
        assert campo in sqlx


def test_assertion_da_gold_le_so_a_janela():
    """Protege contra a assertion da gold ler partições fora da janela."""
    regras = ler(GOLD_JS).split("function regrasDaJanela")[1].split("\n}\n")[0]
    assert "SELECT * FROM ${tabela} WHERE ${janela}" in regras
    assert regras.count("${tabela}") == 1  # o resto lê o CTE já filtrado


@pytest.mark.parametrize("tabela", ["kpi_diario", "pagamentos_mensal"])
def test_somas_da_gold_nunca_ficam_nulas(tabela):
    """Protege contra soma NULL na gold antes de 2025 (cbd_congestion_fee nulo)."""
    sqlx = ler(GOLD_DEFS / f"{tabela}.sqlx")
    for soma in re.finditer(r"SUM\(", sqlx):
        assert sqlx[: soma.start()].endswith("COALESCE("), sqlx[soma.start() : soma.start() + 60]


def test_metricas_compartilhadas_da_gold_nunca_ficam_nulas():
    """Protege contra soma NULL nas métricas compartilhadas da gold (metricasCorridas)."""
    metricas = ler(GOLD_JS).split("function metricasCorridas")[1].split("\n}\n")[0]
    somas = re.findall(r"SUM\(", metricas)
    assert len(somas) == 1  # todas as somas passam pelo helper `soma`
    assert "`COALESCE(SUM(IF(${se(condicao)}, ${expr}, 0)), 0)`" in metricas


# --- 4. zonas com geometria (V2, etapa 1) ---------------------------------------------------


def test_bronze_taxi_zones_e_tabela_externa_sobre_o_ndjson_das_zonas():
    """Protege contra a bronze ler outro arquivo ou formato, ou perder o WKT das zonas."""
    sqlx = ler(DATAFORM / "definitions" / "bronze" / "taxi_zones.sqlx")
    for trecho in ['type: "operations"', 'schema: "bronze"', 'name: "taxi_zones"']:
        assert trecho in sqlx
    assert "hasOutput: true" in sqlx and 'tags: ["bronze"]' in sqlx
    assert "CREATE OR REPLACE EXTERNAL TABLE ${self()}" in sqlx
    assert "format = 'NEWLINE_DELIMITED_JSON'" in sqlx
    uri = "gs://${dataform.projectConfig.vars.gcs_bucket}/raw/misc/taxi_zones.jsonl"
    assert f"uris = ['{uri}']" in sqlx
    colunas = re.findall(r"^\s+(\w+) (INT64|STRING|FLOAT64),?$", sqlx, re.M)
    assert colunas == [
        ("location_id", "INT64"),
        ("borough", "STRING"),
        ("zone", "STRING"),
        ("shape_leng", "FLOAT64"),
        ("shape_area", "FLOAT64"),
        ("wkt", "STRING"),
    ]


def test_dim_zonas_une_os_poligonos_por_zona_sem_mudar_as_265_linhas():
    """Protege contra a geometria duplicar zonas na dim_zonas (e na gold) ou derrubar o join."""
    sqlx = ler(SILVER_DEFS / "dim_zonas.sqlx")
    # A base continua sendo os 265 IDs; a geometria entra por LEFT JOIN já agregada.
    assert "FROM UNNEST(GENERATE_ARRAY(1, 265)) AS id" in sqlx
    geo = re.search(r"LEFT JOIN \((.*?)\) AS g\s+ON g\.location_id = id", sqlx, re.S)
    assert geo, "a geometria precisa entrar num LEFT JOIN agregado, ligado por location_id"
    subconsulta = geo.group(1)
    assert "ST_UNION_AGG(SAFE.ST_GEOGFROMTEXT(wkt, make_valid => TRUE)) AS geometria" in subconsulta
    assert 'FROM ${ref("taxi_zones")}' in subconsulta
    assert "GROUP BY location_id" in subconsulta
    assert "g.geometria" in sqlx


def test_migracao_cria_a_bronze_com_o_schema_e_a_particao_do_load_do_job():
    """Protege contra o load do job falhar por schema ou partição diferentes da tabela criada."""
    from ingestion.bronze import SCHEMA_BRONZE

    migracao = ler(RAIZ / "sql" / "migracao_bronze_ndjson.sql")
    ddl = re.search(
        r"CREATE TABLE bronze\.yellow_viagens \((.*?)\)\nPARTITION BY dt\n", migracao, re.S
    )
    assert ddl, (
        "a bronze nova precisa ser particionada por dt (DAY, como o TimePartitioning do job)"
    )
    assert re.findall(r"(\w+) (DATE|TIMESTAMP|JSON)", ddl.group(1)) == SCHEMA_BRONZE
    assert "NOT NULL" not in ddl.group(1)  # o load usa colunas NULLABLE
    assert "RENAME TO yellow_viagens_v1" in migracao  # a V1 fica guardada, não é apagada


ASSERTION_CRITICA = "bronze_sem_coluna_critica_ausente"


def test_assertion_falha_com_coluna_critica_ausente_na_janela():
    """Protege contra um mês sem coluna crítica chegar à gold com NULL aprovado (payment_type)."""
    sqlx = ler(ASSERTIONS / f"{ASSERTION_CRITICA}.sqlx")
    assert 'type: "assertion"' in sqlx and f'name: "{ASSERTION_CRITICA}"' in sqlx
    assert 'tags: ["bronze"]' in sqlx  # sem a tag, o Workflow nunca a executa
    assert 'FROM ${ref("auditoria_schema_drift")}' in sqlx
    assert 'filtroJanela("dt", vars.data_inicio, vars.data_fim)' in sqlx
    assert "status = 'ERRO_COLUNA_CRITICA'" in sqlx
    assert "AVISO_COLUNA_EXTRA" not in sqlx  # coluna nova não bloqueia nada


@pytest.mark.parametrize("tabela", TABELAS_GOLD)
def test_gold_espera_a_assertion_da_coluna_critica(tabela):
    """Protege contra a gold rodar com coluna crítica ausente: a gold não lê a auditoria."""
    config = ler(GOLD_DEFS / f"{tabela}.sqlx").split("\n}\n")[0]
    dependencias = re.search(r"dependencies: \[(.*?)\]", config)
    assert dependencias, f"{tabela} precisa de dependencies"
    assert f'"{ASSERTION_CRITICA}"' in dependencias.group(1)


# --- 5. legado 2009–2010 (nível 3) ---------------------------------------------------------

# Colunas reais (DESCRIBE dos parquets de 2009-01 e 2010-12), já em minúsculas como no payload.
COLUNAS_2009 = (
    "vendor_name trip_pickup_datetime trip_dropoff_datetime passenger_count trip_distance "
    "start_lon start_lat rate_code store_and_forward end_lon end_lat payment_type fare_amt "
    "surcharge mta_tax tip_amt tolls_amt total_amt"
).split()
COLUNAS_2010 = (
    "vendor_id pickup_datetime dropoff_datetime passenger_count trip_distance pickup_longitude "
    "pickup_latitude rate_code store_and_fwd_flag dropoff_longitude dropoff_latitude "
    "payment_type fare_amount surcharge mta_tax tip_amount tolls_amount total_amount"
).split()
OPCIONAIS_LEGADO = {
    "rate_code",
    "store_and_forward",
    "store_and_fwd_flag",
    "surcharge",
    "mta_tax",
    "tolls_amt",
    "tolls_amount",
}


@pytest.mark.parametrize(
    ("nome", "colunas"), [("COLUNAS_ERA_2009", COLUNAS_2009), ("COLUNAS_ERA_2010", COLUNAS_2010)]
)
def test_cada_era_legada_tem_o_contrato_com_as_colunas_reais(nome, colunas):
    """Protege contra o legado gerar ERRO_COLUNA_CRITICA ou AVISO_COLUNA_EXTRA falsos todo mês."""
    contrato_da_era = era(nome)
    assert sorted(contrato_da_era) == sorted(colunas)  # nenhuma extra, nenhuma faltando
    assert {c for c, critica in contrato_da_era.items() if not critica} == OPCIONAIS_LEGADO & set(
        colunas
    )


@pytest.mark.parametrize(
    ("dt", "esperada"),
    [
        ("2009-01-01", "2009"),
        ("2009-12-01", "2009"),
        ("2010-01-01", "2010"),
        ("2010-12-01", "2010"),
        ("2011-01-01", "2011"),
        ("2026-09-01", "2011"),
    ],
)
def test_auditoria_escolhe_o_contrato_pela_era_do_mes(dt, esperada):
    """Protege contra um mês de 2009 ser auditado com o contrato de 2011+ (ou o contrário)."""
    # O CASE de eraDoMes, executado no DuckDB (DATE e CASE têm a mesma semântica do BigQuery).
    caso = re.search(r"function eraDoMes\(coluna\) \{\n  return `(.*?)`;", ler(CONTRATO), re.S)
    sql = caso.group(1).replace("${coluna}", "?::DATE")
    assert duckdb.execute(f"SELECT {sql}", [dt] * sql.count("?")).fetchone()[0] == esperada
    auditoria = ler(BRONZE_JS)
    assert '${eraDoMes("dt")} AS era' in auditoria
    assert auditoria.count("c.era = k.era") == 2  # nas críticas faltantes e nas extras


CODIGOS_PAGAMENTO = {  # todos os valores observados nos parquets de 2009-01 e 2010-12
    "CASH": 2,
    "Cash": 2,
    "Credit": 1,
    "CREDIT": 1,
    "No Charge": 3,
    "Dispute": 4,
    "CSH": 2,
    "CRD": 1,
    "CAS": 2,
    "CRE": 1,
    " noc ": 3,
    "UNK": 5,
}


def test_pagamento_legado_mapeia_os_codigos_reais_de_2009_e_2010():
    """Protege contra os códigos CSH/CRD de 2010 (~14 M corridas/mês) virarem "Desconhecido"."""
    casos = " ".join(
        f"WHEN UPPER(TRIM(t)) LIKE '{p}' THEN {c}" for p, c in mapa("PAGAMENTO_LEGADO")
    )
    for codigo, esperado in CODIGOS_PAGAMENTO.items():
        sql = f"SELECT CASE WHEN t IS NULL THEN NULL {casos} ELSE 5 END FROM (SELECT ? AS t)"
        assert duckdb.execute(sql, [codigo]).fetchone()[0] == esperado, codigo
    silver = ler(SILVER_JS)
    # O texto só entra quando o número não existe, e texto nulo continua nulo ("Não informado").
    assert (
        "COALESCE(LAX_INT64(payload.payment_type), CASE WHEN ${texto} IS NULL THEN NULL" in silver
    )


def test_fornecedor_legado_vira_o_codigo_da_tlc():
    """Protege contra o vendor_name/vendor_id do legado (CMT, VTS, DDS) virar NULL na silver."""
    assert mapa("FORNECEDOR_LEGADO") == [("CMT", 1), ("VTS", 2), ("DDS", 3)]
    silver = ler(SILVER_JS)
    assert "JSON_VALUE(payload.vendor_id)" in silver and "JSON_VALUE(payload.vendor_name)" in silver
    assert "COALESCE(LAX_INT64(payload.vendorid), CASE UPPER(TRIM(" in silver


def test_campos_do_legado_entram_por_coalesce_depois_da_extracao():
    """Protege contra um campo de 2009/2010 ficar NULL, ou um JSON null travar o COALESCE."""
    bloco = re.search(r"const CHAVES_LEGADO = \{(.*?)\n\};", ler(SILVER_JS), re.S).group(1)
    assert dict(re.findall(r"(\w+): \[([^\]]*)\]", bloco)) == {
        "embarque": '"pickup_datetime", "trip_pickup_datetime"',
        "desembarque": '"dropoff_datetime", "trip_dropoff_datetime"',
        "fare_amount": '"fare_amt"',
        "tip_amount": '"tip_amt"',
        "total_amount": '"total_amt"',
    }
    # COALESCE de valores já extraídos (SQL NULL), nunca de JSON cru.
    assert '`COALESCE(${chaves.map((chave) => EXTRACAO[tipo](chave)).join(", ")})`' in ler(
        SILVER_JS
    )


def test_zona_do_legado_sai_das_coordenadas_dentro_de_nyc_com_uma_zona_por_ponto():
    """Protege contra o legado ficar sem zona, trocar os eixos ou duplicar a corrida (só texto)."""
    silver = ler(SILVER_JS)
    assert "lat BETWEEN 40.4 AND 41.0 AND lon BETWEEN -74.3 AND -73.6" in silver
    assert "ST_GEOGPOINT(lon, lat) AS ponto FROM pontos" in silver  # lon antes de lat
    assert "ON ST_CONTAINS(z.geometria, p.ponto)" in silver  # duas colunas: spatial join
    assert "STRUCT(do_id AS id, do_lon AS lon, do_lat AS lat)" in silver
    assert "WHERE geometria IS NOT NULL" in silver
    # Uma zona por ponto distinto: um polígono sobreposto nunca duplica a corrida.
    assert "SELECT p.lon, p.lat, MIN(z.location_id) AS location_id" in silver
    assert "GROUP BY p.lon, p.lat" in silver
    assert "COALESCE(b.pu_id, zpu.location_id) AS pu_location_id" in silver
    assert "COALESCE(b.do_id, zdo.location_id) AS do_location_id" in silver
    staging = ler(SILVER_DEFS / "_stg_classificado.sqlx")
    assert 'ref("dim_zonas")' in staging
