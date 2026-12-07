# Lab de Engenharia de Dados: NYC Yellow Taxi na GCP

Pipeline de ponta a ponta com os dados Yellow Taxi da TLC (NYC), de 2009 até hoje.

Dados TLC → Cloud Run Job (Python) → Cloud Storage → BigQuery (Dataform) → Data Studio, orquestrado com Cloud Workflows e Cloud Scheduler.

1. Baixar os dados com Python
2. Armazenar os arquivos brutos no Cloud Storage
3. Carregar e tratar no BigQuery
4. Agendar a execução
5. Dashboard no Looker Studio
6. Documentar e apresentar

## Por onde começar

| Pasta | O que tem | Comece por |
|---|---|---|
| [`docs/arquitetura/`](docs/arquitetura/) | Como cada peça funciona e por quê: ingestão, Dataform (bronze, silver e gold), Workflows, Scheduler e IAM | [`overview.md`](docs/arquitetura/overview.md) |
| [`docs/apresentação/`](docs/apresentação/) | Slides, roteiro, perguntas da banca e guia do dashboard no Looker Studio | [`apresentacao-v1.html`](docs/apresentação/apresentacao-v1.html) |
| [`docs/guia/`](docs/guia/) | Comandos prontos para operar (usuário) e publicar (dev), em PowerShell e Linux | [`guia-user-power-shell.md`](docs/guia/guia-user-power-shell.md) |
| [`ingestion/`](ingestion/) | Cloud Run Job em Python: confere na TLC, baixa o parquet e grava no GCS sem alterar o arquivo | [`job.py`](ingestion/job.py) |
| [`transformations/`](transformations/) | Dataform (SQLX): `bronze` → `silver` → `gold`, com assertions | [`definitions/`](transformations/definitions/) |
| [`scheduling/`](scheduling/) | Cloud Workflows (orquestra Job + Dataform) e Cloud Scheduler (dispara semanalmente) | [`pipeline.yaml`](scheduling/pipeline.yaml) |

## Começar
```bash
uv sync
uv run pytest
cp .env.example .env   # preencha com o seu projeto GCP
```
