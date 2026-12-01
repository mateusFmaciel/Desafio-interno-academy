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
- [ ] Nível 2: `cloudbuild.yaml` com trigger no merge da `main` (passo 11 da etapa 4)
- [ ] (opcional) GitHub Actions com Workload Identity Federation, sem chave JSON
- **Pronto:** o check do PR está verde no GitHub (`gh pr checks`)

## Etapa 4: Pipeline nível 1 (janela 2021-01+)

A ordem segue o caminho do dado e vai do mais barato ao mais caro. Tudo que roda local vem antes do que toca a GCP. **Um mês (2022-01) passa de ponta a ponta antes do backfill.** O Workflow e o Scheduler vêm por último: eles só ligam peças que já foram provadas.

Os passos 0, 1, 10 (dashboard, que é trabalho visual) e 11 são feitos em sessão normal. Do passo 2 ao 9, use `claude --agent orquestrador` com **um `/goal` por passo**, com a coluna "Pronto" como critério. Os passos que tocam a GCP pedem autorização antes de cada `gcloud`/`bq`.

| # | Passo | Arquivos | GCP? | Pronto (prova) |
|---|---|---|---|---|
| [ ] 0 | Alinhar a documentação à arquitetura (`CLAUDE.md`, `docs/`, rules, `.env.example`). A infraestrutura já está provisionada | `docs/arquitetura.md`, `.env.example` | não | os docs não citam mais `raw/staging/trusted/marts` nem `year=/month=`, e o `.env.example` tem as variáveis de `docs/arquitetura.md` (**falta só ele**) |
| [x] 1 | CI no GitHub | `.github/workflows/ci.yml` | não | check verde no PR |
| [ ] 2 | Ingestão **local** com TDD: período e janela móvel de 5 meses, URL, download em streaming com retry, 403, **contrato PyArrow**, caminho `dt=AAAA-MM-01` e zonas. Adiciona `pyarrow` (sem polars). Remove a tolerância a "nenhum teste" do CI | `ingestion/`, `tests/` | não | `uv run python -m ingestion --inicio 2022-01 --fim 2022-01 --destino local` gera o arquivo. 2022-01, 2023-06 e 2025-01 saem com **schema idêntico** |
| [ ] 3 | Gabarito local: Q1–Q9 no DuckDB sobre 2022-01 (`uv add --dev duckdb`) | `tests/gabarito/` | não | arquivo com os resultados esperados |
| [ ] 4 | Upload para o GCS (`--destino gcs`), rodado local com ADC impersonando a `sa-ingestao` | `ingestion/` | sim | `gcloud storage ls -l gs://$GCS_BUCKET/raw/yellow/dt=2022-01-01/` e `raw/misc/taxi_zone_lookup.csv` |
| [ ] 5 | Container + Cloud Run Job via `/deploy` (+ binding da `sa-workflows` no job e cleanup policy do Artifact Registry) | `Dockerfile` | sim | `gcloud run jobs executions list` com sucesso e logs JSON no Cloud Logging |
| [ ] 6 | Dataform só com 2022-01: `bronze` → `silver` → `gold` + assertions. Antes, decidir entre repositório ligado ao GitHub (token no Secret Manager + `secretAccessor` para o Dataform Service Agent, binding feito pelo usuário) e workspace. Hook novo: `dataform compile` ao editar `.sqlx` | `transformations/` | sim | compilação e assertions passam, e **Q1–Q9 batem com o gabarito do passo 3** |
| [ ] 7 | **Backfill 2021-01 → último mês publicado**: o mesmo job com `--inicio/--fim`, depois a silver em lotes e a gold (cota de 50 GiB/dia) | nenhum código novo | sim | por `dt`: linhas da bronze = `num_rows` do footer de cada arquivo, e silver = bronze − duplicatas removidas (Q5), com dry-run informado antes |
| [ ] 8 | Workflow: job (aguarda) → compila e invoca o Dataform (aguarda), com `try/retry` | `scheduling/pipeline.yaml` | sim | `gcloud workflows run` manual com sucesso |
| [ ] 9 | Scheduler: cron OIDC com a `sa-scheduler` | `scheduling/scheduler.sh` | sim | `gcloud scheduler jobs run` dispara o Workflow, e ele termina com sucesso |
| [ ] 10 | Dashboard no Looker Studio sobre a `gold` | — | sim | relatório publicado |
| [ ] 11 | Nível 2: `cloudbuild.yaml` + trigger | `cloudbuild.yaml` | sim | um merge na `main` atualiza o job |

## Etapa 5: Apresentação
- [ ] Arquitetura, decisões, custos e perguntas sobre Python, Cloud Run, BigQuery e Logging

## Depois do MVP: nível 3
- [ ] Ampliar a janela de 2020 até 2011 (`data_inicio` no Dataform + backfill)
- [ ] Legado 2009–2010 (`raw/yellow_legacy/`): tradução do schema e decisão sobre LocationID (GIS ou validade pelas condições 1 a 4)
