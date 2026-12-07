# Lab de Engenharia de Dados: NYC Yellow Taxi na GCP

Pipeline de ponta a ponta com os dados Yellow Taxi da TLC (NYC), de 2009 até hoje.

Dados TLC → Cloud Run Job (Python) → Cloud Storage → BigQuery (Dataform) → Data Studio, orquestrado com Cloud Workflows e Cloud Scheduler.

1. Baixar os dados com Python
2. Armazenar os arquivos brutos no Cloud Storage
3. Carregar e tratar no BigQuery
4. Agendar a execução
5. Dashboard no Looker Studio
6. Documentar e apresentar

## Começar
```bash
uv sync
uv run pytest
cp .env.example .env   # preencha com o seu projeto GCP
```

## Documentação
- [Roadmap e critérios de pronto](docs/claude/roadmap.md)
- [Dataset: volume, schemas e armadilhas](docs/claude/dataset.md)
- [Como trabalhar com o Claude Code neste repositório](docs/claude/workflow-claude.md)
- [Enunciado e materiais do desafio](docs/contexto/)
