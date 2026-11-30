# CLAUDE.md

# nyc-taxi-lab (Desafio Academy, parte 2)

Pipeline de engenharia de dados na GCP com os dados Yellow Taxi da TLC (NYC), de 2009 até hoje.
É um desafio interno de treinamento. O "cliente" é quem propôs o desafio, e o projeto termina numa apresentação.
O dono do projeto é engenheiro de dados e está aprendendo GCP, CI/CD e o workflow do Claude Code. Explique o *porquê* das mudanças, em português.

## Arquitetura (definida; não rediscutir sem o usuário pedir)
Dados TLC → **Cloud Run Job** (ingestão em Python) → **GCS** (bruto) → **BigQuery** (DW, transformações no **Dataform**) → **Data Studio/Looker**.
Orquestração: **Cloud Workflows + Cloud Scheduler**. Observabilidade: Cloud Logging/Monitoring. Extras fora do entregável principal: GitHub Actions e Cloud Build.

| Pasta | Conteúdo |
|---|---|
| `ingestion/` | Python do Cloud Run Job (baixar parquet → GCS) |
| `transformations/` | Dataform (SQLX) e SQL do BigQuery |
| `scheduling/` | Workflow e Scheduler |
| `tests/` | pytest |
| `docs/` | `roadmap.md` (fases), `dataset.md` (schemas e armadilhas), `workflow-claude.md` (como trabalhar com agentes), `contexto/` (enunciado, desafio SQL e dicionário de dados) |
| `memoria/` | `estado.md` (onde paramos, injetado no início da sessão) e `aprendizados.md` (lições) |

**Antes de mexer na ingestão ou no SQL, leia `docs/dataset.md`.** Há 3 eras de schema, e 2009 e 2010 não têm LocationID.

## Comandos
- Instalar: `uv sync` (rode tudo via `uv run`)
- Testes: `uv run pytest` · um teste: `uv run pytest tests/test_x.py::test_y`
- Lint e formatação: `uv run ruff check .` · `uv run ruff format .`
- **Pronto** = `uv run pytest`, `uv run ruff check .` e `uv run ruff format --check .` passando, com a saída mostrada.

## Convenções
- TDD (skill `tdd`): primeiro um teste falhando. Testes nunca tocam a GCP ou a internet real. Os clients (HTTP, `storage.Client`, `bigquery.Client`) são injetáveis.
- Ingestão idempotente: rodar o mesmo mês duas vezes não duplica dados. O período vem por argumento ou variável de ambiente.
- Configuração por variável de ambiente (`.env.example`). Credenciais nunca vão no código: use ADC (`gcloud auth application-default login`).
- Nomes de domínio em português são permitidos. As colunas seguem o dicionário da TLC.

## GCP: segurança e custo (conta pessoal, com cartão)
- **Todo comando que toca a GCP (`gcloud`, `bq`, `gsutil`), inclusive leitura, exige autorização explícita do usuário.** Leituras também podem gerar custo. Antes de pedir, diga o que o comando faz e por que ele é necessário. Prefira resolver lendo código e documentação locais.
- Deploy só pela skill `/deploy`.
- Antes de uma query sobre dados grandes: peça para rodar `bq query --dry_run`, informe os bytes e filtre pela partição de data.

## Workflow com agentes (detalhes em `docs/workflow-claude.md`)
- Tarefa grande e divisível: `claude --agent orquestrador`, que delega ao `executor`. Perguntas e ajustes: sessão normal.
- Depois de implementar: subagente `code-reviewer`. Antes de dizer que terminou: skill `revisar-entrega`.
- Ao trocar de fase ou de assunto: `/handoff` e depois `/clear`.
- Erro repetido 2 vezes vira regra em `.claude/rules/`. Procedimento repetido 3 vezes vira skill.
