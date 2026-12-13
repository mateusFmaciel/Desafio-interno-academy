"""Converte o shapefile taxi_zones da TLC (EPSG:2263) em NDJSON com WKT em WGS84.

Roda só na máquina, uma vez (as zonas quase nunca mudam), e não toca a GCP. A saída tem
1 linha JSON por registro do shapefile, lida pela tabela externa `bronze.taxi_zones`:

    {"location_id": 1, "borough": "EWR", "zone": "Newark Airport",
     "shape_leng": 0.116, "shape_area": 0.00078, "wkt": "POLYGON ((-74.18 40.69, ...))"}

O BigQuery só aceita GEOGRAPHY em WGS84 (lon/lat), e o shapefile vem em pés (State Plane
NY Long Island). Por isso cada ponto é reprojetado antes de virar WKT. A conversão de WKT
para GEOGRAPHY fica no SQL (`silver.dim_zonas`), com `make_valid`. Só os vértices são
reprojetados; no BigQuery as arestas viram geodésicas, diferença desprezível em zonas de
poucos km com vértices a cada poucos metros.

Uso:
    uv run python scripts/converter_shapefile.py \
        --saida dados/processed/taxi_zones/taxi_zones.jsonl
Depois, enviar o arquivo para gs://<bucket>/raw/misc/taxi_zones.jsonl.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import shapefile
from pyproj import Transformer

ENTRADA_PADRAO = Path("dados/processed/taxi_zones/shapefile/taxi_zones.shp")
SAIDA_PADRAO = Path("dados/processed/taxi_zones/taxi_zones.jsonl")
CRS_ORIGEM = "EPSG:2263"  # NAD83 / New York Long Island (ftUS), o .prj do shapefile
CRS_DESTINO = "EPSG:4326"  # WGS84, o único que o GEOGRAPHY do BigQuery aceita


def _anel(pontos, transformar) -> str:
    return "(" + ", ".join(f"{lon} {lat}" for lon, lat in map(transformar, pontos)) + ")"


def _poligono(aneis, transformar) -> str:
    return "(" + ", ".join(_anel(anel, transformar) for anel in aneis) + ")"


def para_wkt(geometria: dict, transformar) -> str:
    """GeoJSON (Polygon ou MultiPolygon) → WKT, reprojetando cada ponto.

    Quem separa ilha (outro polígono) de furo (anel do mesmo polígono) é o
    `__geo_interface__` do pyshp, pela orientação dos anéis. Aqui só se escreve o texto.
    """
    tipo, coordenadas = geometria["type"], geometria["coordinates"]
    if tipo == "Polygon":
        return "POLYGON " + _poligono(coordenadas, transformar)
    if tipo == "MultiPolygon":
        poligonos = ", ".join(_poligono(p, transformar) for p in coordenadas)
        return f"MULTIPOLYGON ({poligonos})"
    raise ValueError(f"Geometria inesperada no shapefile: {tipo}")


def converter(entrada: Path, saida: Path) -> int:
    """Grava o NDJSON e devolve quantas zonas foram escritas."""
    transformador = Transformer.from_crs(CRS_ORIGEM, CRS_DESTINO, always_xy=True)

    def transformar(ponto):
        return transformador.transform(ponto[0], ponto[1])

    saida.parent.mkdir(parents=True, exist_ok=True)
    total = 0
    # newline="\n": no Windows, o modo texto gravaria \r\n no fim de cada linha.
    with (
        shapefile.Reader(str(entrada)) as leitor,
        saida.open("w", encoding="utf-8", newline="\n") as f,
    ):
        for registro in leitor.iterShapeRecords():
            campos = registro.record.as_dict()
            zona = {
                "location_id": int(campos["LocationID"]),
                "borough": campos["borough"],
                "zone": campos["zone"],
                "shape_leng": float(campos["Shape_Leng"]),
                "shape_area": float(campos["Shape_Area"]),
                "wkt": para_wkt(registro.shape.__geo_interface__, transformar),
            }
            f.write(json.dumps(zona, ensure_ascii=False) + "\n")
            total += 1
    return total


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--entrada", type=Path, default=ENTRADA_PADRAO, help="taxi_zones.shp")
    parser.add_argument("--saida", type=Path, default=SAIDA_PADRAO, help="arquivo .jsonl")
    args = parser.parse_args(argv)
    total = converter(args.entrada, args.saida)
    print(f"{total} zonas gravadas em {args.saida}")


if __name__ == "__main__":
    main()
