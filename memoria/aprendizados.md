# Aprendizados

Formato: `AAAA-MM-DD · funcionou | evitar · lição`. Lição que se repetir 2 vezes vira regra em `.claude/rules/`.

- 2026-11-30 · evitar · Ler os parquets da TLC com muitos range-requests seguidos (DuckDB httpfs) gera 403 do CloudFront. Faça retry com backoff e pouco paralelismo.
- 2026-11-30 · evitar · Hook que procura um texto no comando (ex.: `bq query`) precisa ancorar na posição de comando (início de linha ou depois de ; & |). Sem isso, ele bloqueia mensagens de commit que citam o texto.
