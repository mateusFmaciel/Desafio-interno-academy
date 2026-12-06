"""Simula, localmente e sem custo, o contrato da bronze sobre um mês de cada era da TLC.

Reproduz em DuckDB a lógica da procedure (transformations/includes/bronze.js):
  1. casa cada coluna do arquivo com as 21 do contrato pelo nome, sem diferenciar caixa;
  2. crítica ausente -> ERRO_COLUNA_CRITICA (a carga para);
  3. coluna fora do contrato -> AVISO_COLUNA_EXTRA (a carga segue);
  4. opcional ausente -> NULL, sem registro;
  5. SAFE_CAST para o tipo do contrato. Aqui também se mede quantos valores PRESENTES no
     arquivo viram NULL na conversão (valor perdido), o que a procedure não mede.

O contrato é lido de transformations/includes/contrato.js (fonte única), não copiado.
Os arquivos ficam em dados/raw/yellow*/ (fora do git). É um spike: sem TDD e sem CI,
porque depende de arquivos locais grandes.

Diferença conhecida: o TRY_CAST do DuckDB é uma aproximação do SAFE_CAST do BigQuery
(ambos devolvem NULL em vez de erro e arredondam DOUBLE -> INT64).

Uso: uv run python scripts/simular_contrato.py
"""

from __future__ import annotations

import re
from pathlib import Path

import duckdb

RAIZ = Path(__file__).resolve().parent.parent
CONTRATO_JS = RAIZ / "transformations" / "includes" / "contrato.js"
PASTAS = [RAIZ / "dados" / "raw" / "yellow_legacy", RAIZ / "dados" / "raw" / "yellow"]

TIPO_DUCKDB = {
    "INT64": "BIGINT",
    "FLOAT64": "DOUBLE",
    "STRING": "VARCHAR",
    "TIMESTAMP": "TIMESTAMP",
}


def ler_contrato() -> list[tuple[str, str, bool]]:
    """(nome, tipo BigQuery, crítica?) na ordem do contrato.js."""
    texto = CONTRATO_JS.read_text(encoding="utf-8")
    bloco = texto.split("const COLUNAS_BRONZE = [", 1)[1].split("];", 1)[0]
    linhas = re.findall(r'\["(\w+)",\s*"(\w+)",\s*(CRITICA|OPCIONAL)\]', bloco)
    if len(linhas) != 21:
        raise SystemExit(f"Esperava 21 colunas no contrato.js, achei {len(linhas)}")
    return [(nome, tipo, papel == "CRITICA") for nome, tipo, papel in linhas]


def simular_mes(
    con: duckdb.DuckDBPyConnection, arquivo: Path, contrato: list[tuple[str, str, bool]]
) -> dict:
    caminho = arquivo.as_posix()
    # Só o schema do arquivo (rodapé do parquet), como o INFORMATION_SCHEMA da staging.
    colunas = con.execute(f"DESCRIBE SELECT * FROM read_parquet('{caminho}')").fetchall()
    no_arquivo = {nome.lower(): (nome, tipo) for nome, tipo, *_ in colunas if nome != "dt"}
    no_contrato = {nome.lower() for nome, _, _ in contrato}

    criticas_faltantes = [n for n, _, crit in contrato if crit and n.lower() not in no_arquivo]
    opcionais_ausentes = [n for n, _, crit in contrato if not crit and n.lower() not in no_arquivo]
    extras = sorted(orig for chave, (orig, _) in no_arquivo.items() if chave not in no_contrato)

    # Valor perdido no SAFE_CAST: presente no arquivo, NULL depois da conversão.
    presentes = [(n, t) for n, t, _ in contrato if n.lower() in no_arquivo]
    expressoes = ", ".join(
        f'count(*) FILTER (WHERE "{no_arquivo[n.lower()][0]}" IS NOT NULL '
        f'AND TRY_CAST("{no_arquivo[n.lower()][0]}" AS {TIPO_DUCKDB[t]}) IS NULL)'
        for n, t in presentes
    )
    total, *perdidos = con.execute(
        f"SELECT count(*), {expressoes} FROM read_parquet('{caminho}')"
    ).fetchall()[0]
    perdas = {
        f"{n} ({no_arquivo[n.lower()][1]}->{t})": p
        for (n, t), p in zip(presentes, perdidos, strict=True)
        if p
    }
    mudancas_tipo = sorted(
        f"{no_arquivo[n.lower()][0]}:{no_arquivo[n.lower()][1]}"
        for n, t in presentes
        if no_arquivo[n.lower()][1] != TIPO_DUCKDB[t]
    )
    nomes_outra_caixa = sorted(
        no_arquivo[n.lower()][0] for n, _ in presentes if no_arquivo[n.lower()][0] != n
    )
    return {
        "mes": arquivo.stem.removeprefix("yellow_tripdata_"),
        "linhas": total,
        "criticas_faltantes": criticas_faltantes,
        "opcionais_ausentes": opcionais_ausentes,
        "extras": extras,
        "perdas": perdas,
        "mudancas_tipo": mudancas_tipo,
        "nomes_outra_caixa": nomes_outra_caixa,
        "resultado": "PARA (ERRO_COLUNA_CRITICA)" if criticas_faltantes else "CARREGA",
    }


def main() -> None:
    contrato = ler_contrato()
    criticas = sum(1 for *_, c in contrato if c)
    print(
        f"Contrato lido de {CONTRATO_JS.relative_to(RAIZ)}: {len(contrato)} colunas, "
        f"{criticas} críticas\n"
    )
    arquivos = sorted(
        (p for pasta in PASTAS for p in pasta.glob("dt=*/yellow_tripdata_*.parquet")),
        key=lambda p: p.name,
    )
    con = duckdb.connect()
    con.execute("SET memory_limit = '3GB'")
    resultados = [simular_mes(con, arq, contrato) for arq in arquivos]

    print(f"{'Mês':<8} {'Linhas':>12}  {'Críticas':>8}  {'Resultado':<27} Valores perdidos no cast")
    for r in resultados:
        casadas = criticas - len(r["criticas_faltantes"])
        perdidos = sum(r["perdas"].values())
        texto_perda = f"{perdidos:,} ({100 * perdidos / r['linhas']:.4f}%)" if perdidos else "0"
        print(
            f"{r['mes']:<8} {r['linhas']:>12,}  {casadas:>4}/{criticas:<3}  "
            f"{r['resultado']:<27} {texto_perda}"
        )

    print("\nDetalhe por mês:")
    for r in resultados:
        print(f"\n[{r['mes']}] {r['resultado']}")
        if r["criticas_faltantes"]:
            print(
                f"  críticas faltantes ({len(r['criticas_faltantes'])}): "
                f"{', '.join(r['criticas_faltantes'])}"
            )
        if r["extras"]:
            print(f"  AVISO_COLUNA_EXTRA: {', '.join(r['extras'])}")
        if r["opcionais_ausentes"]:
            print(f"  opcionais ausentes (viram NULL): {', '.join(r['opcionais_ausentes'])}")
        if r["nomes_outra_caixa"]:
            print(f"  nomes com outra caixa (casam): {', '.join(r['nomes_outra_caixa'])}")
        if r["mudancas_tipo"]:
            print(
                f"  tipo diferente do contrato (SAFE_CAST converte): "
                f"{', '.join(r['mudancas_tipo'])}"
            )
        for coluna, n in r["perdas"].items():
            print(f"  VALOR PERDIDO no SAFE_CAST: {coluna} -> {n:,} linhas")


if __name__ == "__main__":
    main()
