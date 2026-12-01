"""URLs da TLC e caminhos determinísticos no destino (docs/arquitetura.md, seção 4)."""

from datetime import date

BASE_URL = "https://d37ci6vzurychx.cloudfront.net"
URL_ZONAS = f"{BASE_URL}/misc/taxi_zone_lookup.csv"
CAMINHO_ZONAS = "raw/misc/taxi_zone_lookup.csv"
ULTIMO_ANO_LEGADO = 2010


def nome_arquivo(mes: date) -> str:
    return f"yellow_tripdata_{mes:%Y-%m}.parquet"


def url_mes(mes: date) -> str:
    return f"{BASE_URL}/trip-data/{nome_arquivo(mes)}"


def eh_legado(mes: date) -> bool:
    """2009 e 2010 não têm LocationID e têm outro schema: vão para outro prefixo."""
    return mes.year <= ULTIMO_ANO_LEGADO


def caminho_destino(mes: date) -> str:
    # dt com dia 01 faz a partição hive virar DATE no BigQuery (AAAA-MM viraria STRING).
    prefixo = "raw/yellow_legacy" if eh_legado(mes) else "raw/yellow"
    return f"{prefixo}/dt={mes:%Y-%m-01}/{nome_arquivo(mes)}"
