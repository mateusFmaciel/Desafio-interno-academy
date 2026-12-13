"""Conversão do shapefile taxi_zones (EPSG:2263) para NDJSON com WKT em WGS84.

O shapefile é sintético, gravado em tmp_path: o teste não lê o arquivo real da TLC nem
toca a GCP. As coordenadas são reais de NYC (1º ponto da zona 1, Newark), em pés.
"""

import json
import re

import pytest
import shapefile

from scripts.converter_shapefile import main

# (x, y) em EPSG:2263 e o mesmo ponto em WGS84 (lon, lat), conferido uma vez com o pyproj.
X, Y = 933100.9, 192536.1
LON, LAT = -74.18445, 40.69500


def quadrado(x, y, lado, horario=True):
    """Anel fechado. No shapefile, anel externo é horário e furo é anti-horário."""
    anel = [(x, y), (x, y + lado), (x + lado, y + lado), (x + lado, y), (x, y)]
    return anel if horario else anel[::-1]


def gravar_shapefile(caminho, partes_por_zona):
    with shapefile.Writer(str(caminho), shapeType=shapefile.POLYGON) as w:
        w.field("OBJECTID", "N", 9, 0)
        w.field("Shape_Leng", "N", 24, 15)
        w.field("Shape_Area", "N", 24, 15)
        w.field("zone", "C", 80)
        w.field("LocationID", "N", 9, 0)
        w.field("borough", "C", 80)
        for i, partes in enumerate(partes_por_zona, start=1):
            w.poly(partes)
            w.record(i, 0.1, 0.0007, "Newark Airport", i, "EWR")


def converter(tmp_path, partes_por_zona):
    shp = tmp_path / "taxi_zones.shp"
    saida = tmp_path / "saida" / "taxi_zones.jsonl"
    gravar_shapefile(shp, partes_por_zona)
    main(["--entrada", str(shp), "--saida", str(saida)])
    return saida


def test_shapefile_vira_ndjson_com_chaves_minusculas_e_wkt_em_wgs84(tmp_path):
    """Protege contra o BigQuery receber chaves erradas, eixos trocados ou coordenadas em pés."""
    saida = converter(tmp_path, [[quadrado(X, Y, 1000)], [quadrado(X, Y, 500)]])

    conteudo = saida.read_bytes()
    assert b"\r\n" not in conteudo  # NDJSON: uma linha por zona, com \n mesmo no Windows
    linhas = [json.loads(linha) for linha in conteudo.decode("utf-8").splitlines()]
    assert len(linhas) == 2
    zona = linhas[0]
    assert zona == {
        "location_id": 1,
        "borough": "EWR",
        "zone": "Newark Airport",
        "shape_leng": 0.1,
        "shape_area": 0.0007,
        "wkt": zona["wkt"],
    }
    assert zona["wkt"].startswith("POLYGON ((")
    lon, lat = map(float, re.search(r"\(\(([-\d.]+) ([-\d.]+)", zona["wkt"]).groups())
    assert lon == pytest.approx(LON, abs=1e-4)  # 1º número é a longitude (always_xy)
    assert lat == pytest.approx(LAT, abs=1e-4)


def test_zona_com_ilhas_vira_multipolygon_e_furo_fica_no_mesmo_poligono(tmp_path):
    """Protege contra perder as ilhas de uma zona ou preencher o furo como se fosse ilha."""
    ilhas = [quadrado(X, Y, 1000), quadrado(X + 5000, Y, 1000)]
    com_furo = [quadrado(X, Y, 1000), quadrado(X + 250, Y + 250, 500, horario=False)]
    saida = converter(tmp_path, [ilhas, com_furo])

    wkt_ilhas, wkt_furo = [json.loads(linha)["wkt"] for linha in saida.read_text().splitlines()]
    assert wkt_ilhas.startswith("MULTIPOLYGON (((")
    assert wkt_ilhas.count("((") == 2  # dois polígonos
    assert wkt_furo.startswith("POLYGON ((")
    externo, furo = wkt_furo.removeprefix("POLYGON ((").removesuffix("))").split("), (")
    assert furo.split(",")[0] not in externo  # o 2º anel é o furo, não o externo repetido
    lon_furo, lat_furo = map(float, furo.split(",")[0].split())
    assert LON < lon_furo < LON + 0.01 and LAT < lat_furo < LAT + 0.01  # furo dentro e em graus
