"""Mapeia o schema de todos os meses da TLC lendo só o rodapé dos parquets (sem baixar dados).

Para cada mês de 2011-01 até o último publicado, lê do rodapé (HTTP Range, poucos KB):
nomes e tipos das colunas, total de linhas e nulos por coluna. Depois aplica o contrato da
bronze (lido de transformations/includes/contrato.js) e responde, mês a mês:
  - o contrato carrega? (11 críticas presentes, comparando nomes sem diferenciar caixa)
  - há coluna fora do contrato? (vira AVISO_COLUNA_EXTRA)
  - há tipo que o SAFE_CAST pode perder? (texto onde o contrato espera número/data)
  - há crítica 100% nula?

Os meses com o mesmo schema são agrupados em "eras", com as fronteiras exatas.
O resultado bruto fica em dados/processed/schemas_tlc.json (cache: rodar de novo não acessa a
rede). Custo na GCP: zero. Spike exploratório, sem TDD.

Uso: uv run python scripts/mapear_schemas_tlc.py [--ate AAAA-MM]
"""

from __future__ import annotations

import argparse
import json
import time
from datetime import date
from pathlib import Path

import duckdb
from simular_contrato import ler_contrato  # mesma pasta: o contrato.js é a fonte única

RAIZ = Path(__file__).resolve().parent.parent
CACHE = RAIZ / "dados" / "processed" / "schemas_tlc.json"
URL = "https://d37ci6vzurychx.cloudfront.net/trip-data/yellow_tripdata_{}.parquet"

# Tipos de origem que o SAFE_CAST converte sem perder valor, por tipo do contrato.
COMPATIVEIS = {
    "INT64": {"INT32", "INT64"},
    "FLOAT64": {"INT32", "INT64", "DOUBLE", "FLOAT"},
    "STRING": {"BYTE_ARRAY"},
    "TIMESTAMP": {"INT64"},  # com logical_type Timestamp (conferido à parte)
}


def meses(inicio: date, fim: date):
    atual = inicio
    while atual <= fim:
        yield f"{atual:%Y-%m}"
        atual = date(atual.year + (atual.month == 12), atual.month % 12 + 1, 1)


def ler_rodape(con: duckdb.DuckDBPyConnection, mes: str) -> dict | None:
    """Schema + linhas + nulos de um mês. None se o mês não está publicado (403/404)."""
    url = URL.format(mes)
    for tentativa in range(5):
        try:
            schema = con.execute(
                f"SELECT name, type, CAST(logical_type AS VARCHAR) FROM parquet_schema('{url}') "
                "WHERE name <> 'schema'"
            ).fetchall()
            meta = con.execute(
                f"""SELECT path_in_schema, sum(stats_null_count), sum(row_group_num_rows)
                    FROM parquet_metadata('{url}') GROUP BY path_in_schema"""
            ).fetchall()
            linhas = max(r[2] for r in meta)
            nulos = {r[0]: r[1] for r in meta}
            return {
                "linhas": linhas,
                "colunas": [
                    {"nome": n, "fisico": t, "logico": lg, "nulos": nulos.get(n)}
                    for n, t, lg in schema
                ],
            }
        except duckdb.Error as erro:
            texto = str(erro)
            if "404" in texto or ("403" in texto and tentativa == 4):
                return None  # não publicado (a TLC responde 403 para mês inexistente)
            time.sleep(2**tentativa)  # 403 também é rate limit do CloudFront: backoff
    return None


def avaliar(rodape: dict, contrato: list[tuple[str, str, bool]]) -> dict:
    no_arquivo = {c["nome"].lower(): c for c in rodape["colunas"]}
    no_contrato = {n.lower() for n, _, _ in contrato}
    faltantes = [n for n, _, crit in contrato if crit and n.lower() not in no_arquivo]
    extras = sorted(c["nome"] for k, c in no_arquivo.items() if k not in no_contrato)
    riscos, criticas_vazias = [], []
    for nome, tipo, critica in contrato:
        col = no_arquivo.get(nome.lower())
        if not col:
            continue
        logico = col["logico"] or ""
        if "NullType" in logico:
            continue  # coluna vazia: vira NULL (validado no BigQuery com 2015-06)
        if col["fisico"] not in COMPATIVEIS[tipo]:
            riscos.append(f"{col['nome']}:{col['fisico']}->{tipo}")
        elif tipo == "TIMESTAMP" and "Timestamp" not in logico:
            riscos.append(f"{col['nome']}:INT64 sem tipo Timestamp")
        elif tipo == "TIMESTAMP" and "NanoSeconds()" in logico:  # nanossegundos: confirmar no BQ
            riscos.append(f"{col['nome']}:unidade {logico}")
        if critica and col["nulos"] is not None and col["nulos"] >= rodape["linhas"] > 0:
            criticas_vazias.append(col["nome"])
    return {"faltantes": faltantes, "extras": extras, "riscos": riscos, "vazias": criticas_vazias}


def assinatura(rodape: dict) -> str:
    """Schema do mês (nome + tipo físico + lógico), para agrupar meses iguais em eras."""
    return " | ".join(
        f"{c['nome']}:{c['fisico']}{'/' + c['logico'] if c['logico'] else ''}"
        for c in sorted(rodape["colunas"], key=lambda c: c["nome"].lower())
    )


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--ate", default=f"{date.today():%Y-%m}")
    args = parser.parse_args()
    fim = date.fromisoformat(f"{args.ate}-01")

    cache = json.loads(CACHE.read_text(encoding="utf-8")) if CACHE.exists() else {}
    con = duckdb.connect()
    con.execute("INSTALL httpfs; LOAD httpfs")
    for mes in meses(date(2011, 1, 1), fim):
        if mes in cache:
            continue
        rodape = ler_rodape(con, mes)
        if rodape is None:
            print(f"{mes}: não publicado, fim da varredura")
            break
        cache[mes] = rodape
        CACHE.parent.mkdir(parents=True, exist_ok=True)
        CACHE.write_text(json.dumps(cache, indent=1), encoding="utf-8")
        print(f"{mes}: {rodape['linhas']:,} linhas, {len(rodape['colunas'])} colunas")
        time.sleep(3)  # pouco paralelismo: o CloudFront limita leituras seguidas

    contrato = ler_contrato()
    ordem = sorted(cache)
    print(f"\n{len(ordem)} meses lidos ({ordem[0]} a {ordem[-1]})\n")

    # Eras: meses consecutivos com o mesmo schema.
    eras, atual = [], None
    for mes in ordem:
        sig = assinatura(cache[mes])
        if atual and atual["sig"] == sig:
            atual["fim"] = mes
            atual["linhas"].append(cache[mes]["linhas"])
        else:
            atual = {"inicio": mes, "fim": mes, "sig": sig, "linhas": [cache[mes]["linhas"]]}
            eras.append(atual)

    print(f"=== {len(eras)} eras de schema (meses seguidos com schema idêntico) ===")
    anterior = None
    for era in eras:
        rodape = cache[era["inicio"]]
        r = avaliar(rodape, contrato)
        status = "PARA" if r["faltantes"] else ("RISCO" if r["riscos"] or r["vazias"] else "OK")
        n = len(era["linhas"])
        print(f"\n[{status}] {era['inicio']} -> {era['fim']} ({n} meses)")
        atuais = {c.split(":")[0].lower(): c for c in era["sig"].split(" | ")}
        if anterior:
            mudou = sorted(
                atuais[k] if k in atuais else f"-{anterior[k]}"
                for k in set(atuais) | set(anterior)
                if atuais.get(k) != anterior.get(k)
            )
            print("  mudou em relação à era anterior: " + "; ".join(mudou))
        else:
            print("  schema inicial: " + era["sig"])
        anterior = atuais
        if r["faltantes"]:
            print(f"  críticas faltantes: {', '.join(r['faltantes'])}")
        if r["extras"]:
            print(f"  AVISO_COLUNA_EXTRA: {', '.join(r['extras'])}")
        if r["riscos"]:
            print(f"  risco de tipo: {', '.join(r['riscos'])}")
        if r["vazias"]:
            print(f"  crítica 100% nula: {', '.join(r['vazias'])}")

    # Críticas totalmente nulas podem variar mês a mês, mesmo com o schema igual.
    vazias = {m: r for m in ordem if (r := avaliar(cache[m], contrato)["vazias"])}
    if vazias:
        print("\n=== Meses com coluna crítica 100% nula ===")
        for m, cols in vazias.items():
            print(f"  {m}: {', '.join(cols)}")

    resumo = {"OK": 0, "RISCO": 0, "PARA": 0}
    for mes in ordem:
        r = avaliar(cache[mes], contrato)
        resumo["PARA" if r["faltantes"] else "RISCO" if r["riscos"] or r["vazias"] else "OK"] += 1
    print(f"\n=== Resumo por mês: {resumo} ===")


if __name__ == "__main__":
    main()
