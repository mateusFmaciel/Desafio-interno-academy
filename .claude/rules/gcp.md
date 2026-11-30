---
paths:
  - "scheduling/**"
  - "**/Dockerfile"
  - "**/cloudbuild*.yaml"
  - ".github/**"
---

# Infraestrutura GCP

- O projeto, a região e os nomes vêm de variáveis de ambiente (`.env.example`): `GCP_PROJECT`, `GCP_REGION`, `GCS_BUCKET`, `BQ_DATASET`. Nunca escreva esses valores fixos no código.
- **Service accounts com menor privilégio:**
  - A do job de ingestão precisa só de `storage.objectAdmin` no bucket.
  - A do Workflow precisa de `run.invoker` e das roles de job no BigQuery.
  - Não use a service account padrão do Compute.
- **Qualquer** comando `gcloud`, `bq` ou `gsutil` (inclusive leitura) só roda com autorização explícita do usuário. Deploy é feito pela skill `/deploy`, que valida antes e verifica depois.
- **Workflows:** cada passo tem tratamento de erro (`try`/`retry`) e registra o mês processado. O Scheduler usa uma expressão cron com fuso `America/Sao_Paulo`.
- Ao criar um recurso novo, registre o comando ou o arquivo de configuração em `scheduling/` ou em `docs/`, para dar para recriar e apresentar depois.
