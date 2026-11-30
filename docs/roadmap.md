# Roadmap

Cada etapa tem um **critério de pronto com prova visível**, que pode ser usado direto no `/goal`. Marque os `[x]` ao concluir.
O que entra em cada etapa (hooks, skills, modo de trabalho) está em `docs/workflow-claude.md`.

## Etapa 0: Ambiente Claude
- [x] CLAUDE.md, rules, subagentes, skills e hooks
- [x] Commit inicial (branch `chore/setup-claude`)
- [ ] Push para o `origin`

## Etapa 1: Arquitetura cloud (sessão normal)
- [ ] `docs/arquitetura.md`: componentes, fluxo de dados, nomes dos recursos, região e estimativa de custo
- [ ] Diagrama atualizado em `docs/`
- [ ] Decidir como tratar 2009–2010 sem LocationID (`docs/dataset.md`)
- **Pronto:** você revisou e aprovou o documento

## Etapa 2: IAM mínimo (sessão normal)
- [ ] `docs/iam.md`: tabela de papel → service account ou pessoa → por quê
- [ ] `infra/iam.sh` com os comandos (reproduzível)
- [ ] Acesso do colega (leitura ou revisão, sem poder de alterar o projeto)
- [ ] Hook novo: `guard-iam.sh` (bloqueia `roles/owner`, `roles/editor` e a criação de chave JSON de service account)
- **Pronto:** `gcloud projects get-iam-policy $GCP_PROJECT` mostra só os papéis da tabela

## Etapa 3: CI/CD (sessão normal)
- [ ] `.github/workflows/ci.yml`: `uv sync`, `ruff check`, `ruff format --check` e `pytest` em cada PR
- [ ] (opcional) `deploy.yml`: GitHub Actions autentica via Workload Identity Federation (sem chave JSON) e roda `gcloud run jobs deploy --source .`, que usa o Cloud Build por baixo
- **Pronto:** o check do PR está verde no GitHub (`gh pr checks`)

## Etapa 4: Código (orquestrador + `/goal` em cada sub-etapa)
- [ ] 4.1 Ingestão local de um mês (download em streaming, 403 = sem dados, CLI `--inicio/--fim`)
  - **Pronto:** `uv run pytest` passa e `uv run python -m ingestion --inicio 2009-09 --fim 2009-09 --destino local` mostra o arquivo salvo
- [ ] 4.2 Upload para o GCS (`raw/yellow/year=/month=`, idempotente)
  - **Pronto:** `gcloud storage ls -l gs://$GCS_BUCKET/raw/yellow/year=2009/month=09/` mostra o objeto
- [ ] 4.3 Cloud Run Job + `/deploy`
  - **Pronto:** `gcloud run jobs executions list` mostra uma execução bem-sucedida
- [ ] 4.4 BigQuery + Dataform: `raw` → `staging` (3 eras) → `trusted` (corrida válida e dedup) → `marts`, com assertions. Hook novo: `dataform compile` ao editar `.sqlx`
  - **Pronto:** a compilação e as assertions passam, e Q1–Q3 de 2022-01 batem com o DuckDB
- [ ] 4.5 Workflows + Scheduler
  - **Pronto:** `gcloud workflows executions list` mostra um sucesso disparado pelo Scheduler
- [ ] 4.6 Dashboard no Data Studio sobre os `marts`

## Etapa 5: Apresentação
- [ ] Arquitetura, decisões, custos e perguntas sobre Python, Cloud Run, BigQuery e Logging
