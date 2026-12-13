# CLAUDE.md

# nyc-taxi-lab (Desafio Academy, parte 2)

Pipeline de engenharia de dados na GCP com os dados Yellow Taxi da TLC (NYC), de 2009 até hoje.
É um desafio interno de treinamento. O "cliente" é quem propôs o desafio, e o projeto termina numa apresentação.
O dono do projeto é engenheiro de dados e está aprendendo GCP, CI/CD e o workflow do Claude Code. Explique o *porquê* das mudanças, em português.

## Arquitetura (definida em `docs/claude/arquitetura.md`; não rediscutir sem o usuário pedir)
Dados TLC → **Cloud Run Job** (Python: cópia fiel do parquet no GCS e, na V2, carga do NDJSON na bronze) → **GCS** (bruto da TLC sem alteração, `raw/yellow/dt=AAAA-MM-01/`) → **BigQuery** (`bronze.yellow_viagens` com `dt`, `data_ingestao` e `payload JSON`, gravada pelo job; o contrato de tipos fica na entrada da `silver`) → `silver` → `gold` (transformações no **Dataform**) → **Looker Studio**.
Orquestração: **Cloud Workflows + Cloud Scheduler**. Observabilidade: Cloud Logging. Região `us-central1`. Dev: projeto `nyc-taxi-lab-dev`, **já provisionado (não rode setup)**.
**Nível 1** (MVP): janela **2021-01+**, com validação em 2022-01. Nível 2: Cloud Build. Nível 3: 2020 → 2011 e depois o legado 2009–2010 (em `raw/yellow_legacy/`).

| Pasta | Conteúdo |
|---|---|
| `ingestion/` | Python do Cloud Run Job (conferir na TLC → baixar parquet → GCS, sem alterar o arquivo) |
| `sql/` | SQL avulso até o Dataform (ex.: `LOAD DATA` do baseline 2022) |
| `transformations/` | Dataform (SQLX) |
| `scheduling/` | Workflow e Scheduler |
| `tests/` | pytest (e o gabarito DuckDB de 2022-01) |
| `docs/` | `arquitetura/` (módulos técnicos da arquitetura), `guia/` (operação dev/usuário), `apresentação/` (handoff, dashboard e sabatina), `informacao-dataset/` (dicionário TLC), `claude/` (contexto dos agentes: `arquitetura.md`, `roadmap.md`, `dataset.md`, `iam.md`, `testes.md`, `workflow-claude.md`), `legado/` (histórico) |
| `memoria/` | `estado.md` (onde paramos, injetado no início da sessão) e `aprendizados.md` (lições) |

**Antes de mexer na ingestão ou no SQL, leia `docs/claude/dataset.md` e `docs/claude/arquitetura.md`.** Há 3 eras de schema, os tipos variam dentro de 2011+, e 2009–2010 não têm LocationID.

## Comandos
- Instalar: `uv sync` (rode tudo via `uv run`)
- Testes: `uv run pytest` · um teste: `uv run pytest tests/test_x.py::test_y`
- Lint e formatação: `uv run ruff check .` · `uv run ruff format .`
- **Pronto** = `uv run pytest`, `uv run ruff check .` e `uv run ruff format --check .` passando, com a saída mostrada.

## Convenções
- TDD (skill `tdd`): primeiro um teste falhando. Testes nunca tocam a GCP ou a internet real. Os clients (HTTP, `storage.Client`, `bigquery.Client`) são injetáveis.
- Ingestão idempotente: rodar o mesmo mês duas vezes não duplica dados. O período vem por argumento ou variável de ambiente.
- Configuração por variável de ambiente (`.env.example`). Credenciais nunca vão no código, e nunca há chave JSON: o ADC local usa impersonation (`gcloud auth application-default login --impersonate-service-account=sa-ingestao@...`, ver `docs/claude/iam-ambiente-simulado-dev.md`).
- Dependências: na produção, `httpx`, `google-cloud-storage`, `google-cloud-bigquery` e `duckdb` (V2: o job converte o parquet em NDJSON para a bronze `payload JSON`, ver `memoria/v2.md`). Sem pyarrow e sem polars.
- Nomes de domínio em português são permitidos. As colunas seguem o dicionário da TLC.

## GCP: segurança e custo (conta pessoal, com cartão)
- **Todo comando que toca a GCP (`gcloud`, `bq`, `gsutil`), inclusive leitura, exige autorização explícita do usuário.** Leituras também podem gerar custo. Antes de pedir, diga o que o comando faz e por que ele é necessário. Prefira resolver lendo código e documentação locais.
- Deploy só pela skill `/deploy`.
- Antes de uma query sobre dados grandes: peça para rodar `bq query --dry_run`, informe os bytes e filtre pela partição de data.

## Workflow com agentes (detalhes em `docs/claude/workflow-claude.md`)
- Tarefa grande e divisível: `claude --agent orquestrador`, que delega ao `executor`. Perguntas e ajustes: sessão normal.
- Depois de implementar: subagente `code-reviewer`. Antes de dizer que terminou: skill `revisar-entrega`.
- Ao trocar de fase ou de assunto: `/handoff` e depois `/clear`.
- Erro repetido 2 vezes vira regra em `.claude/rules/`. Procedimento repetido 3 vezes vira skill.
- O Antigravity (`GEMINI.md`) é o arquiteto e auditor de IAM e custo. As decisões dele chegam por `memoria/` e `docs/`. Mudança em IAM, Workflow ou deploy passa pelo subagente `iam-reviewer`.
