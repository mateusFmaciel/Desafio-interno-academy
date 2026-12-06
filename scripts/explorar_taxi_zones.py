"""Exploração local do shapefile de zonas da TLC (taxi_zones) e do legado 2009–2010.

Spike exploratório (sem TDD): roda só na máquina, com DuckDB + extensão `spatial`.
Não toca a GCP. Responde três perguntas (resultado em docs/exploracao-taxi-zones.md):

  A. O que é o shapefile e como levá-lo para WGS84 (formato do BigQuery GEOGRAPHY).
  B. O que os polígonos acrescentam aos dados 2011+ (densidade, fluxos OD, regra nova).
  C. Se o point-in-polygon dá LocationID às corridas de 2009–2010, que só têm lat/lon.

Entradas (todas em dados/, fora do git):
  dados/raw/taxi_zones/*                     shapefile (o script corrige nomes trocados)
  dados/raw/misc/taxi_zone_lookup.csv        as 265 zonas
  dados/raw/yellow/dt=2011-01-01, dt=2026-09-01
  dados/raw/yellow_legacy/dt=2009-01-01, dt=2010-12-01   (baixados da TLC)

Saídas: dados/processed/taxi_zones/ (shapefile corrigido, GeoJSON e CSV com WKT).

Uso: uv run python scripts/explorar_taxi_zones.py
"""

from __future__ import annotations

import shutil
import struct
import sys
from pathlib import Path

import duckdb

RAIZ = Path(__file__).resolve().parent.parent
DADOS = RAIZ / "dados"
ORIGEM_SHP = DADOS / "raw" / "taxi_zones"
LOOKUP = DADOS / "raw" / "misc" / "taxi_zone_lookup.csv"
SAIDA = DADOS / "processed" / "taxi_zones"
YELLOW = DADOS / "raw" / "yellow"
LEGADO = DADOS / "raw" / "yellow_legacy"

# Caixa que envolve NYC + EWR, com folga. Fora dela, a coordenada é lixo (0,0, sinal
# trocado, 3555...) e nem chega ao point-in-polygon.
CAIXA_NYC = {"lon_min": -74.30, "lon_max": -73.65, "lat_min": 40.45, "lat_max": 40.95}

# Amostra do point-in-polygon: 2% do mês (~280 mil corridas) basta para as proporções.
AMOSTRA_PCT = 2


# ---------------------------------------------------------------------------
# Shapefile: os arquivos chegaram com as extensões trocadas e sem o índice .shx.
# ---------------------------------------------------------------------------
def _identificar(caminho: Path) -> str | None:
    """Diz o que o arquivo é pelo conteúdo, não pela extensão."""
    cabeca = caminho.read_bytes()[:128]
    if len(cabeca) >= 100 and struct.unpack(">i", cabeca[:4])[0] == 9994:
        # .shp e .shx têm o mesmo cabeçalho; no .shp, o 1º registro começa com o número 1
        # seguido do tamanho do conteúdo; no .shx, vêm offset (50) e tamanho.
        numero = struct.unpack(">i", cabeca[100:104])[0]
        return "shp" if numero == 1 else "shx"
    if cabeca[:1] in (b"\x03", b"\x83") and b"OBJECTID" in caminho.read_bytes()[:2000]:
        return "dbf"
    texto = cabeca.decode("latin-1").strip()
    if texto.startswith(("PROJCS", "GEOGCS")):
        return "prj"
    if len(caminho.read_bytes()) < 32:
        return "cpg"
    return None


def _gerar_shx(shp: Path, shx: Path) -> int:
    """Recria o índice .shx: cabeçalho do .shp + (offset, tamanho) de cada registro."""
    dados = shp.read_bytes()
    registros, posicao = [], 100
    while posicao < len(dados):
        _, tamanho = struct.unpack(">ii", dados[posicao : posicao + 8])
        registros.append((posicao // 2, tamanho))  # em palavras de 16 bits
        posicao += 8 + tamanho * 2
    cabecalho = bytearray(dados[:100])
    cabecalho[24:28] = struct.pack(">i", (100 + 8 * len(registros)) // 2)
    corpo = b"".join(struct.pack(">ii", o, t) for o, t in registros)
    shx.write_bytes(bytes(cabecalho) + corpo)
    return len(registros)


def preparar_shapefile() -> Path:
    destino = SAIDA / "shapefile"
    destino.mkdir(parents=True, exist_ok=True)
    print("\n== Arquivos do shapefile (extensão no disco -> conteúdo real)")
    for arquivo in sorted(ORIGEM_SHP.iterdir()):
        tipo = _identificar(arquivo)
        print(f"  {arquivo.name:<18} -> {tipo or '?'} ({arquivo.stat().st_size:,} bytes)")
        if tipo in ("shp", "dbf", "prj", "cpg"):
            shutil.copy(arquivo, destino / f"taxi_zones.{tipo}")
    shp = destino / "taxi_zones.shp"
    n = _gerar_shx(shp, destino / "taxi_zones.shx")
    print(f"  .shx recriado com {n} registros em {destino}")
    return shp


# ---------------------------------------------------------------------------
def titulo(texto: str) -> None:
    print(f"\n{'=' * 78}\n{texto}\n{'=' * 78}")


def mostrar(con: duckdb.DuckDBPyConnection, sql: str, limite: int = 40) -> None:
    con.sql(sql).show(max_rows=limite, max_width=200)


def parquet(pasta: Path, mes: str) -> str:
    arquivo = pasta / f"dt={mes}-01" / f"yellow_tripdata_{mes}.parquet"
    if not arquivo.exists():
        sys.exit(f"Falta {arquivo}")
    return arquivo.as_posix()


# ---------------------------------------------------------------------------
def secao_a_shapefile(con: duckdb.DuckDBPyConnection, shp: Path) -> None:
    titulo("A. Shapefile: conteúdo, CRS, qualidade e reprojeção para WGS84")
    con.execute(f"""
        CREATE TABLE zonas_2263 AS
        SELECT LocationID AS location_id, zone AS zona, borough, geom
        FROM ST_Read('{shp.as_posix()}')
    """)
    con.execute(f"""
        CREATE TABLE lookup AS
        SELECT LocationID AS location_id, Borough AS borough, Zone AS zona, service_zone
        FROM read_csv('{LOOKUP.as_posix()}', header = true)
    """)
    # always_xy: sem ele o PROJ devolve (lat, lon) para o EPSG:4326 e o mapa sai espelhado.
    con.execute("""
        CREATE TABLE zonas AS
        SELECT
          location_id, zona, borough,
          ST_Transform(geom, 'EPSG:2263', 'EPSG:4326', always_xy := true) AS geom,
          ST_Area(geom) * 0.09290341 / 1e6 AS area_km2,         -- pés² -> km²
          ST_Perimeter(geom) / 5280 AS perimetro_mi,
          ST_NPoints(geom) AS vertices,
          geom AS geom_2263
        FROM zonas_2263
    """)
    mostrar(
        con,
        """
        SELECT count(*) AS zonas, count(DISTINCT location_id) AS ids,
               min(location_id) AS id_min, max(location_id) AS id_max,
               sum(vertices) AS vertices_total, max(vertices) AS vertices_max,
               count(*) FILTER (WHERE NOT ST_IsValid(geom)) AS invalidas,
               list(DISTINCT ST_GeometryType(geom)) AS tipos,
               round(sum(area_km2), 1) AS area_total_km2
        FROM zonas
        """,
    )
    print("Sanidade da reprojeção (centróides esperados: EWR em NJ, JFK ~(-73,78; 40,64)):")
    mostrar(
        con,
        """
        SELECT location_id, zona, round(ST_X(ST_Centroid(geom)), 4) AS lon,
               round(ST_Y(ST_Centroid(geom)), 4) AS lat, round(area_km2, 2) AS area_km2
        FROM zonas WHERE location_id IN (1, 132, 138, 161, 230) ORDER BY location_id
        """,
    )
    print("Shapefile x lookup CSV (265 linhas):")
    mostrar(
        con,
        """
        SELECT l.location_id, l.borough, l.zona,
               z.location_id IS NOT NULL AS tem_poligono,
               l.zona IS DISTINCT FROM z.zona OR l.borough IS DISTINCT FROM z.borough AS diverge
        FROM lookup AS l FULL JOIN zonas AS z USING (location_id)
        WHERE z.location_id IS NULL OR l.location_id IS NULL
           OR l.zona IS DISTINCT FROM z.zona OR l.borough IS DISTINCT FROM z.borough
        ORDER BY 1
        """,
    )
    print("Nomes de zona repetidos (mesmo nome, IDs diferentes):")
    mostrar(
        con,
        """
        SELECT zona, list(location_id ORDER BY location_id) AS ids
        FROM zonas GROUP BY zona HAVING count(*) > 1
        """,
    )
    print("Zonas com mais vértices (peso no mapa) e efeito do ST_SimplifyPreserveTopology:")
    mostrar(
        con,
        """
        SELECT location_id, zona, vertices FROM zonas ORDER BY vertices DESC LIMIT 5
        """,
    )
    mostrar(
        con,
        """
        SELECT tolerancia_graus,
               sum(ST_NPoints(ST_SimplifyPreserveTopology(geom, tolerancia_graus)))
                 AS vertices_total,
               round(100 * sum(abs(ST_Area(ST_SimplifyPreserveTopology(geom, tolerancia_graus))
                 - ST_Area(geom))) / sum(ST_Area(geom)), 3) AS erro_area_pct
        FROM zonas, (VALUES (0.00001), (0.0001), (0.0005)) AS t(tolerancia_graus)
        GROUP BY 1 ORDER BY 1
        """,
    )
    print("Vizinhança (zonas que se tocam) — base para análises de 'zona vizinha':")
    con.execute("""
        CREATE TABLE vizinhos AS
        SELECT a.location_id AS zona_a, b.location_id AS zona_b
        FROM zonas_2263 AS a JOIN zonas_2263 AS b
          ON a.location_id < b.location_id AND ST_Intersects(a.geom, b.geom)
    """)
    mostrar(
        con,
        """
        SELECT count(*) AS pares_vizinhos,
               (SELECT count(*) FROM zonas WHERE location_id NOT IN
                  (SELECT zona_a FROM vizinhos UNION SELECT zona_b FROM vizinhos)) AS ilhas
        FROM vizinhos
        """,
    )


def exportar(con: duckdb.DuckDBPyConnection) -> None:
    titulo("Exportação (formato pronto para um futuro bq load com GEOGRAPHY)")
    geojson = (SAIDA / "zonas_wgs84.geojson").as_posix()
    csv = (SAIDA / "zonas_wkt.csv").as_posix()
    con.execute(f"""
        COPY (SELECT location_id, zona, borough, round(area_km2, 4) AS area_km2,
                     ST_SimplifyPreserveTopology(geom, 0.00001) AS geom FROM zonas)
        TO '{geojson}' WITH (FORMAT gdal, DRIVER 'GeoJSON')
    """)
    con.execute(f"""
        COPY (SELECT location_id, zona, borough, round(area_km2, 4) AS area_km2,
                     round(ST_X(ST_Centroid(geom)), 6) AS centroide_lon,
                     round(ST_Y(ST_Centroid(geom)), 6) AS centroide_lat,
                     ST_AsText(ST_SimplifyPreserveTopology(geom, 0.00001)) AS geom_wkt
              FROM zonas ORDER BY location_id)
        TO '{csv}' (HEADER)
    """)
    for caminho in (geojson, csv):
        print(f"  {caminho}  ({Path(caminho).stat().st_size / 1e6:.1f} MB)")


# ---------------------------------------------------------------------------
def secao_b_2011_mais(con: duckdb.DuckDBPyConnection, mes: str) -> None:
    titulo(f"B. O que os polígonos acrescentam aos dados 2011+ ({mes})")
    # Aproximação das aprovadas da silver: regras 1–6 (sem a dedup Q5, que aqui não
    # muda proporções). O objetivo é ver a forma dos mapas, não reconciliar números.
    con.execute(f"""
        CREATE TABLE viagens AS
        SELECT PULocationID::INT AS pu, DOLocationID::INT AS do_, trip_distance, total_amount
        FROM read_parquet('{parquet(YELLOW, mes)}')
        WHERE trip_distance > 0 AND total_amount > 0
          AND tpep_dropoff_datetime > tpep_pickup_datetime
          AND date_diff('second', tpep_pickup_datetime, tpep_dropoff_datetime)
              BETWEEN 60 AND 10800
          AND PULocationID BETWEEN 1 AND 263 AND DOLocationID BETWEEN 1 AND 263
    """)
    total = con.execute("SELECT count(*) FROM viagens").fetchall()[0][0]
    print(f"Corridas aprovadas (aproximação): {total:,}")

    print("Densidade: embarques por km² (o lookup sozinho não tem área; o shapefile tem):")
    mostrar(
        con,
        """
        WITH emb AS (SELECT pu AS location_id, count(*) AS embarques FROM viagens GROUP BY 1)
        SELECT z.location_id, z.zona, z.borough, e.embarques, round(z.area_km2, 2) AS area_km2,
               round(e.embarques / z.area_km2) AS embarques_por_km2
        FROM emb AS e JOIN zonas AS z USING (location_id)
        ORDER BY embarques_por_km2 DESC LIMIT 10
        """,
    )
    print("Embarques x desembarques por borough (saldo = 'exporta' ou 'importa' corridas):")
    mostrar(
        con,
        """
        WITH e AS (SELECT z.borough, count(*) n FROM viagens v JOIN zonas z ON z.location_id = v.pu
                   GROUP BY 1),
             d AS (SELECT z.borough, count(*) n FROM viagens v JOIN zonas z ON z.location_id = v.do_
                   GROUP BY 1)
        SELECT borough, e.n AS embarques, d.n AS desembarques, d.n - e.n AS saldo
        FROM e FULL JOIN d USING (borough) ORDER BY embarques DESC
        """,
    )
    print("Fluxos OD (caminhos): top 15 pares de zonas diferentes, linha centróide->centróide:")
    # Agrega primeiro (milhões de linhas -> milhares de pares) e só depois junta a geometria:
    # agrupar pela geometria estoura a memória.
    con.execute("""
        CREATE TABLE fluxos AS
        WITH pares AS (
          SELECT pu, do_, count(*) AS corridas, round(avg(total_amount), 2) AS ticket
          FROM viagens WHERE pu <> do_ GROUP BY pu, do_
        ),
        centroides AS (SELECT location_id, ST_Centroid(geom) AS c FROM zonas)
        SELECT p.*, ST_MakeLine(cp.c, cd.c) AS linha
        FROM pares p
        JOIN centroides cp ON cp.location_id = p.pu
        JOIN centroides cd ON cd.location_id = p.do_
    """)
    mostrar(
        con,
        """
        SELECT zp.zona AS origem, zd.zona AS destino, f.corridas, f.ticket,
               round(ST_Length_Spheroid(f.linha) / 1609.34, 2) AS reta_mi
        FROM fluxos f JOIN zonas zp ON zp.location_id = f.pu JOIN zonas zd ON zd.location_id = f.do_
        ORDER BY f.corridas DESC LIMIT 15
        """,
    )
    mostrar(
        con,
        """
        SELECT count(*) AS pares_od_distintos,
               count(*) FILTER (WHERE corridas >= 100) AS pares_com_100_ou_mais,
               round(100 * sum(corridas) FILTER (WHERE corridas >= 100) / sum(corridas), 1)
                 AS pct_corridas_cobertas
        FROM fluxos
        """,
    )
    con.execute(f"""
        COPY (SELECT pu AS pu_location_id, do_ AS do_location_id, corridas, ticket,
                     ST_AsText(linha) AS linha_wkt
              FROM fluxos WHERE corridas >= 100 ORDER BY corridas DESC)
        TO '{(SAIDA / f"fluxos_od_{mes}.csv").as_posix()}' (HEADER)
    """)

    print("Regra candidata 'distancia_impossivel': trip_distance < menor distância entre as")
    print("bordas das duas zonas (em linha reta; qualquer rota real é >= a isso):")
    con.execute("""
        CREATE TABLE dist_zonas AS
        SELECT a.location_id AS pu, b.location_id AS do_,
               ST_Distance(a.geom_2263, b.geom_2263) / 5280 AS dist_min_mi
        FROM zonas a JOIN zonas b ON a.location_id <> b.location_id
    """)
    mostrar(
        con,
        """
        SELECT count(*) AS corridas_zonas_diferentes,
               count(*) FILTER (WHERE v.trip_distance < d.dist_min_mi) AS impossiveis,
               round(100 * count(*) FILTER (WHERE v.trip_distance < d.dist_min_mi) / count(*), 3)
                 AS pct,
               count(*) FILTER (WHERE v.trip_distance < d.dist_min_mi * 0.5)
                 AS impossiveis_folga_50pct
        FROM viagens v JOIN dist_zonas d ON d.pu = v.pu AND d.do_ = v.do_
        """,
    )
    mostrar(
        con,
        """
        SELECT zp.zona AS origem, zd.zona AS destino, round(d.dist_min_mi, 2) AS dist_min_mi,
               count(*) AS corridas, round(median(v.trip_distance), 2) AS trip_distance_mediana
        FROM viagens v JOIN dist_zonas d ON d.pu = v.pu AND d.do_ = v.do_
        JOIN zonas zp ON zp.location_id = v.pu JOIN zonas zd ON zd.location_id = v.do_
        WHERE v.trip_distance < d.dist_min_mi
        GROUP BY ALL ORDER BY corridas DESC LIMIT 8
        """,
    )


# ---------------------------------------------------------------------------
# Era -> (colunas de lon/lat de embarque e desembarque, vendor, pagamento, embarque)
ERAS_LEGADO = {
    "2009-01": {
        "pu": ("Start_Lon", "Start_Lat"),
        "do": ("End_Lon", "End_Lat"),
        "vendor": "vendor_name",
        "pagamento": "Payment_Type",
        "embarque": "Trip_Pickup_DateTime",
    },
    "2010-12": {
        "pu": ("pickup_longitude", "pickup_latitude"),
        "do": ("dropoff_longitude", "dropoff_latitude"),
        "vendor": "vendor_id",
        "pagamento": "payment_type",
        "embarque": "pickup_datetime",
    },
}


def _na_caixa(lon: str, lat: str) -> str:
    c = CAIXA_NYC
    return (
        f"{lon} BETWEEN {c['lon_min']} AND {c['lon_max']} "
        f"AND {lat} BETWEEN {c['lat_min']} AND {c['lat_max']}"
    )


def secao_c_legado(con: duckdb.DuckDBPyConnection) -> None:
    titulo("C. Legado 2009–2010: o point-in-polygon dá LocationID?")
    for mes, era in ERAS_LEGADO.items():
        arq = parquet(LEGADO, mes)
        (plon, plat), (dlon, dlat) = era["pu"], era["do"]
        print(f"\n--- {mes} ---  schema do arquivo:")
        mostrar(con, f"SELECT column_name, column_type FROM (DESCRIBE SELECT * FROM '{arq}')")

        print("Qualidade das coordenadas no mês inteiro (embarque | desembarque):")
        mostrar(
            con,
            f"""
            SELECT count(*) AS corridas,
              round(100 * count(*) FILTER (WHERE {plon} IS NULL OR {plat} IS NULL) / count(*), 2)
                AS pu_nulo_pct,
              round(100 * count(*) FILTER (WHERE {plon} = 0 AND {plat} = 0) / count(*), 2)
                AS pu_zero_pct,
              round(100 * count(*) FILTER (WHERE {_na_caixa(plon, plat)}) / count(*), 2)
                AS pu_na_caixa_nyc_pct,
              round(100 * count(*) FILTER (WHERE {_na_caixa(dlon, dlat)}) / count(*), 2)
                AS do_na_caixa_nyc_pct
            FROM '{arq}'
            """,
        )

        print("Valores de vendor e pagamento (texto; o contrato espera INT64):")
        mostrar(
            con,
            f"""
            SELECT 'vendor' AS campo, {era["vendor"]} AS valor, count(*) AS n
            FROM '{arq}' GROUP BY 2
            UNION ALL
            SELECT 'pagamento', {era["pagamento"]}, count(*) FROM '{arq}' GROUP BY 2
            ORDER BY campo, n DESC
            """,
        )
        print("Drift semântico: o que o SAFE_CAST do contrato faria com essas colunas:")
        mostrar(
            con,
            f"""
            SELECT any_value({era["embarque"]}) AS exemplo_embarque_texto,
              round(100 * count(*) FILTER (WHERE TRY_CAST({era["embarque"]} AS TIMESTAMP) IS NULL)
                / count(*), 2) AS embarque_vira_null_pct,
              round(100 * count(*) FILTER (WHERE TRY_CAST({era["pagamento"]} AS BIGINT) IS NULL)
                / count(*), 2) AS pagamento_vira_null_pct
            FROM '{arq}'
            """,
        )

        print(f"Point-in-polygon numa amostra de {AMOSTRA_PCT}% (embarque e desembarque):")
        con.execute(f"""
            CREATE OR REPLACE TABLE amostra AS
            SELECT row_number() OVER () AS id,
                   {plon} AS plon, {plat} AS plat, {dlon} AS dlon, {dlat} AS dlat
            FROM '{arq}' USING SAMPLE {AMOSTRA_PCT} PERCENT (bernoulli, 42)
        """)
        con.execute(f"""
            CREATE OR REPLACE TABLE pip AS
            WITH pts AS (
              SELECT id, 'embarque' AS papel, ST_Point(plon, plat) AS p,
                     {_na_caixa("plon", "plat")} AS na_caixa FROM amostra
              UNION ALL
              SELECT id, 'desembarque', ST_Point(dlon, dlat),
                     {_na_caixa("dlon", "dlat")} FROM amostra
            )
            SELECT pts.id, pts.papel, pts.na_caixa, z.location_id, z.borough
            FROM pts LEFT JOIN zonas z ON pts.na_caixa AND ST_Within(pts.p, z.geom)
        """)
        mostrar(
            con,
            """
            SELECT papel, count(DISTINCT id) AS corridas,
              round(100 * count(DISTINCT id) FILTER (WHERE location_id IS NOT NULL)
                / count(DISTINCT id), 2) AS ganhou_location_id_pct,
              round(100 * count(DISTINCT id) FILTER (WHERE NOT na_caixa) / count(DISTINCT id), 2)
                AS fora_caixa_pct,
              round(100 * count(DISTINCT id) FILTER (WHERE na_caixa AND location_id IS NULL)
                / count(DISTINCT id), 2) AS na_caixa_sem_zona_pct,
              count(*) - count(DISTINCT id) AS pontos_em_2_zonas
            FROM pip GROUP BY papel ORDER BY papel DESC
            """,
        )
        con.execute(f"CREATE OR REPLACE TABLE pip_{mes.replace('-', '_')} AS SELECT * FROM pip")


def continuidade(con: duckdb.DuckDBPyConnection) -> None:
    titulo("Continuidade: borough de embarque em 2010-12 (via GIS) x 2011-01 (via PULocationID)")
    arq_2011 = parquet(YELLOW, "2011-01")
    mostrar(
        con,
        f"""
        WITH g AS (
          SELECT borough, count(*) AS n FROM pip_2010_12
          WHERE papel = 'embarque' AND borough IS NOT NULL GROUP BY 1),
        t AS (
          SELECT l.borough, count(*) AS n FROM '{arq_2011}' AS v
          JOIN lookup AS l ON l.location_id = v.PULocationID
          WHERE v.PULocationID BETWEEN 1 AND 263 GROUP BY 1)
        SELECT borough,
               round(100 * g.n / sum(g.n) OVER (), 2) AS pct_2010_12_gis,
               round(100 * t.n / sum(t.n) OVER (), 2) AS pct_2011_01_tlc
        FROM g FULL JOIN t USING (borough) ORDER BY pct_2011_01_tlc DESC NULLS LAST
        """,
    )
    print("Top 10 zonas de embarque: GIS 2010-12 x TLC 2011-01 (% do total com zona):")
    mostrar(
        con,
        f"""
        WITH g AS (
          SELECT location_id, count(*) AS n FROM pip_2010_12
          WHERE papel = 'embarque' AND location_id IS NOT NULL GROUP BY 1),
        t AS (
          SELECT PULocationID AS location_id, count(*) AS n FROM '{arq_2011}'
          WHERE PULocationID BETWEEN 1 AND 263 GROUP BY 1),
        j AS (
          SELECT location_id,
                 100 * g.n / sum(g.n) OVER () AS pg, 100 * t.n / sum(t.n) OVER () AS pt
          FROM g FULL JOIN t USING (location_id))
        SELECT j.location_id, z.zona, round(pg, 2) AS pct_2010_12_gis,
               round(pt, 2) AS pct_2011_01_tlc
        FROM j JOIN zonas z USING (location_id) ORDER BY pt DESC NULLS LAST LIMIT 10
        """,
    )
    mostrar(
        con,
        f"""
        WITH g AS (SELECT location_id, count(*) n FROM pip_2010_12
                   WHERE papel = 'embarque' AND location_id IS NOT NULL GROUP BY 1),
             t AS (SELECT PULocationID AS location_id, count(*) n FROM '{arq_2011}'
                   WHERE PULocationID BETWEEN 1 AND 263 GROUP BY 1)
        SELECT round(corr(g.n, t.n), 4) AS correlacao_por_zona, count(*) AS zonas_em_comum
        FROM g JOIN t USING (location_id)
        """,
    )


def main() -> None:
    SAIDA.mkdir(parents=True, exist_ok=True)
    shp = preparar_shapefile()
    con = duckdb.connect()
    con.execute("SET memory_limit = '3GB'")
    con.execute("INSTALL spatial; LOAD spatial;")
    con.execute("SET geometry_always_xy = true")  # lon, lat (exigido no DuckDB 2.0)
    secao_a_shapefile(con, shp)
    exportar(con)
    secao_b_2011_mais(con, "2026-09")
    secao_c_legado(con)
    continuidade(con)


if __name__ == "__main__":
    main()
