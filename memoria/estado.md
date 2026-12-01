# Estado

- **Atualizado em:** 2026-11-30, branch `docs/arquitetura` (nada commitado ainda)
- **Fase atual:** passo 1 da etapa 4 feito (CI). O passo 0 está feito, **exceto o `.env.example`**. Depois dele vem o passo 2: ingestão local com TDD (`docs/roadmap.md`).

## Feito
- Fundação GCP + IAM mínimo provisionados e testados em `nyc-taxi-lab-dev`, com o Antigravity (`docs/iam.md`, `docs/iam-gcloud.md`, `docs/claude/`). **Não rode setup de novo.**
- `docs/arquitetura.md` consolidado (fluxo, 3 níveis, nomes, layout do bucket, contrato PyArrow, medallion, orquestração, CI/CD, custo).
- Alinhados à arquitetura: `CLAUDE.md`, `docs/dataset.md`, `.claude/rules/{ingestion,bigquery-dataform,gcp}.md`, as skills `deploy` e `tdd`. A etapa 4 do roadmap foi reescrita com os 12 passos (0 a 11).
- `.github/workflows/ci.yml` criado (aceita "nenhum teste" até o passo 2).

## Decisões tomadas
- **Nível 1:** janela **2021-01+**. A validação Q1–Q9 é feita em **2022-01**, contra o gabarito DuckDB.
- **Bucket:** `raw/yellow/dt=AAAA-MM-01/` (2011+), `raw/yellow_legacy/dt=AAAA-MM-01/` (2009–2010, nível 3) e `raw/misc/taxi_zone_lookup.csv` (ingerido pelo job).
- **Dependências:** só `pyarrow` na produção (sem polars). `duckdb` só no grupo `--dev`.
- O Workflow não passa overrides ao job: a `sa-workflows` usa `run.invoker` + `run.viewer`.

## Próximo passo
1. Commit e PR desta branch (quando o usuário pedir), com o check do CI verde.
2. Passo 2 com `claude --agent orquestrador` + `/goal` (critério na tabela do roadmap). Remover a tolerância ao exit code 5 do pytest no `ci.yml` quando os primeiros testes existirem.
3. No primeiro `/deploy` (passo 5): o binding da `sa-workflows` no job e a cleanup policy do Artifact Registry (feitos pelo usuário no perfil `admin-pessoal`).

## Pendências
- `.env.example`: alinhar às variáveis novas (o conteúdo proposto está na seção 3 de `docs/arquitetura.md`). A leitura está bloqueada pela regra `deny Read(./.env.*)` do `settings.json`, então o usuário aplica à mão.
- Dataform e Git: token no Secret Manager + `secretAccessor` para o Dataform Service Agent, ou workspace (decidir no passo 6).
- O tipo de `request_source` (passo 2), a estratégia incremental do Dataform (passo 6) e a frequência do cron (passo 9).
- O acesso do colega e o hook `guard-iam.sh` (etapa 2).

## Armadilhas
- **Qualquer comando `gcloud`, `bq` ou `gsutil`, inclusive leitura, exige autorização explícita do usuário.**
- Commits e PRs **sem** menção a assistentes de IA como autores (`.claude/rules/git.md`).
- Cota de 50 GiB/dia no BigQuery: o backfill da silver vai em lotes.
