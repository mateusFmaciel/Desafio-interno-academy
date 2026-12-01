# Roadmap

Cada etapa tem um **critério de pronto com prova visível**, que pode ser usado direto no `/goal`. Marque os `[x]` ao concluir.
O que entra em cada etapa (hooks, skills, modo de trabalho) está em `docs/workflow-claude.md`. A arquitetura está em `docs/arquitetura.md`.

## Etapa 0: Ambiente Claude
- [x] CLAUDE.md, rules, subagentes, skills e hooks
- [x] Commit inicial (branch `chore/setup-claude`)
- [x] Push para o `origin` e merge (PR #1)

## Etapa 1: Arquitetura cloud (sessão normal)
- [x] `docs/arquitetura.md`: componentes, fluxo de dados, nomes dos recursos, região e estimativa de custo
- [x] Diagrama atualizado (`docs/arquitetura.excalidraw` + Mermaid em `docs/arquitetura.md`)
- [x] 2009–2010 sem LocationID: prefixo separado no GCS (`raw/yellow_legacy/`), tratamento no nível 3
- **Pronto:** você revisou e aprovou o documento

## Etapa 2: IAM mínimo (sessão normal, com o Antigravity)
- [x] `docs/iam.md`: tabela de papel → service account ou pessoa → por quê
- [x] Comandos reproduzíveis: `docs/iam-gcloud.md` e `docs/claude/iam-comandos-producao.md`
- [x] Provisionado e testado em `nyc-taxi-lab-dev` (4 testes mock em `docs/claude/iam-ambiente-simulado-dev.md`)
- [ ] Acesso do colega (leitura ou revisão, sem poder de alterar o projeto)
- [ ] Hook novo: `guard-iam.sh` (bloqueia `roles/owner`, `roles/editor` e a criação de chave JSON de service account)
- **Pronto:** `gcloud projects get-iam-policy $GCP_PROJECT` mostra só os papéis da tabela

## Etapa 3: CI/CD (sessão normal)
- [x] `.github/workflows/ci.yml`: `uv sync --locked`, `ruff check`, `ruff format --check` e `pytest` em cada PR e em cada push na `main`
- [ ] Nível 2: `cloudbuild.yaml` com trigger no merge da `main` (passo 14 da etapa 4)
- [ ] (opcional) GitHub Actions com Workload Identity Federation, sem chave JSON
- **Pronto:** o check do PR está verde no GitHub (`gh pr checks`)

## Etapa 4: Pipeline nível 1 (janela 2021-01+)

A ordem segue o caminho do dado e vai do mais barato ao mais caro. Tudo que roda local vem antes do que toca a GCP. **Primeiro o baseline de 2022 (passos 4 a 6): job de ingestão → GCS → load no BigQuery, com as contagens conferidas.** O Workflow e o Scheduler vêm por último: eles só ligam peças que já foram provadas.

> **Mudança de plano em 2026-12-01:** o Cloud Run Job deixou de aplicar o contrato PyArrow e só ingere (cópia fiel). O contrato de tipos passou para o BigQuery (`docs/arquitetura.md`, seção 6). Os passos foram renumerados.

Os passos 0, 1, 13 (dashboard, que é trabalho visual) e 14 são feitos em sessão normal. Do passo 2 ao 12, use `claude --agent orquestrador` com **um `/goal` por passo**, com a coluna "Pronto" como critério. Os passos que tocam a GCP pedem autorização antes de cada `gcloud`/`bq`.

| # | Passo | Arquivos | GCP? | Pronto (prova) |
|---|---|---|---|---|
| [ ] 0 | Alinhar a documentação à arquitetura (`CLAUDE.md`, `docs/`, rules, `.env.example`). A infraestrutura já está provisionada | `docs/arquitetura.md`, `.env.example` | não | os docs não citam mais `raw/staging/trusted/marts` nem `year=/month=`, e o `.env.example` tem as variáveis de `docs/arquitetura.md` (**falta só ele**) |
| [x] 1 | CI no GitHub | `.github/workflows/ci.yml` | não | check verde no PR |
| [x] 2 | Ingestão **local** com TDD: período e janela móvel de 5 meses, URL, download em streaming com retry, 403, caminho `dt=AAAA-MM-01` e zonas. Remove a tolerância a "nenhum teste" do CI | `ingestion/`, `tests/` | não | `uv run python -m ingestion --inicio 2022-01 --fim 2022-01 --destino local` gera o arquivo |
| [x] 3 | **Ingestão sem contrato**: cópia fiel do parquet, pré-checagem com `HEAD` (período informado à mão falha antes de baixar se um mês não existe no site; janela móvel tolera "não publicado"), remove `pyarrow` e `contrato.py`. `Dockerfile` + `.gcloudignore` | `ingestion/`, `tests/`, `Dockerfile` | não | 20 testes passando. Smoke: 2026-11/12 → exit 1 sem gravar; 2022-01 gravado com o tamanho do `Content-Length`; a imagem roda local |
| [x] 4 | **Baseline 2022 (1/3):** 2022 para o GCS (feito com 2022-01 → 2022-12) (`--destino gcs`), rodado local com ADC impersonando a `sa-ingestao` | nenhum código novo | sim | `gcloud storage ls -l gs://$GCS_BUCKET/raw/yellow/` com 6 meses e `raw/misc/taxi_zone_lookup.csv` |
| [x] 5 | **Baseline 2022 (2/3):** Cloud Run Job via `/deploy` (+ binding da `sa-workflows` no job e cleanup policy do Artifact Registry), executado com 2022-01 → 2022-12. Até o passo 14, o build usa o contorno da skill `/deploy` (lições aprendidas) | `Dockerfile` | sim | execução com sucesso em `gcloud run jobs executions list`, logs JSON com 6 meses "já existe" e 6 "gravado" |
| [ ] 6 | **Baseline 2022 (3/3):** `LOAD DATA` de 2022 na `bronze.yellow_viagens` | `sql/bronze_yellow_2022.sql` | sim | dry-run informado; 12 partições `dt`; 2022-01 = **2.463.931** linhas e os demais meses = `num_rows` do rodapé |
| [ ] 7 | Gabarito local: Q1–Q9 no DuckDB sobre 2022-01 (`uv add --dev duckdb`) | `tests/gabarito/` | não | arquivo com os resultados esperados |
| [ ] 8 | Dataform só com 2022-01: o load da `bronze` vira `operation`, depois `silver` → `gold` + assertions. Antes, decidir entre repositório ligado ao GitHub (token no Secret Manager + `secretAccessor` para o Dataform Service Agent, binding feito pelo usuário) e workspace. Hook novo: `dataform compile` ao editar `.sqlx` | `transformations/` | sim | compilação e assertions passam, e **Q1–Q9 batem com o gabarito do passo 7** |
| [ ] 9 | **Contrato de tipos no SQL para 2021+:** staging por mês com o schema do arquivo + `INSERT … SELECT CAST(...)` para o schema canônico (`docs/arquitetura.md`, seção 6) | `transformations/` | sim | 2022-12, 2023-02 e 2025-01 entram na `bronze` com o mesmo schema e o `COUNT(*)` igual ao rodapé |
| [ ] 10 | **Backfill 2021-01 → último mês publicado**: o mesmo job com `--inicio/--fim`, depois a bronze, a silver em lotes e a gold (cota de 50 GiB/dia) | nenhum código novo no job | sim | por `dt`: linhas da bronze = `num_rows` do footer de cada arquivo, e silver = bronze − duplicatas removidas (Q5), com dry-run informado antes |
| [ ] 11 | Workflow: job (aguarda) → compila e invoca o Dataform (aguarda), com `try/retry` | `scheduling/pipeline.yaml` | sim | `gcloud workflows run` manual com sucesso |
| [ ] 12 | Scheduler: cron OIDC com a `sa-scheduler` | `scheduling/scheduler.sh` | sim | `gcloud scheduler jobs run` dispara o Workflow, e ele termina com sucesso |
| [ ] 13 | Dashboard no Looker Studio sobre a `gold` | — | sim | relatório publicado |
| [ ] 14 | Nível 2: `cloudbuild.yaml` + trigger | `cloudbuild.yaml` | sim | um merge na `main` atualiza o job |

## Etapa 5: Apresentação
- [ ] Arquitetura, decisões, custos e perguntas sobre Python, Cloud Run, BigQuery e Logging

## Depois do MVP: nível 3
- [ ] Ampliar a janela de 2020 até 2011 (`data_inicio` no Dataform + backfill)
- [ ] Legado 2009–2010 (`raw/yellow_legacy/`): tradução do schema e decisão sobre LocationID (GIS ou validade pelas condições 1 a 4)
