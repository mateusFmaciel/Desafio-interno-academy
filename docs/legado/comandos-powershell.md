# Guia Rápido de Comandos — Windows PowerShell (`lab-da-academy`)

Referência direta para executar, testar e auditar cada etapa do pipeline na GCP (**PowerShell** no Windows, região `us-central1`).

> [!IMPORTANT]
> **Antes de começar:** confira se está logado na conta corporativa (`gcloud auth list` deve mostrar `mateus.maciel@ipnet.cloud` ativa e `gcloud config get-value project` = `lab-da-academy`).

---

## 1. Apenas Extração (Cloud Run Job → GCS)

Baixa os Parquets brutos da NYC TLC e o lookup de zonas para `gs://lab-da-academy-mateus-raw/` (idempotente: pula arquivos já existentes). **Custo BigQuery: 0 B.**

```powershell
gcloud run jobs execute mateus-ingestao-yellow `
  --project=lab-da-academy `
  --region=us-central1 `
  --args="--inicio=2026-08,--fim=2026-09" `
  --wait
```

---

## 2. Apenas Transformação (Dataform → BigQuery)

Publica alterações locais em `transformations/` (se houver) e executa o grafo SQL (`bronze → silver → gold` + assertions) sob a `sa-dataform-mateus`.

### 2.1 Sincronizar alterações locais para a `main` interna do Dataform (Custo: \$0)
```powershell
$env:DATAFORM_TOKEN = gcloud auth print-access-token

uv run python -m scripts.dataform_api `
  --projeto lab-da-academy `
  --regiao us-central1 `
  --repositorio nyc-taxi-dataform-mateus `
  sincronizar `
  --autor-nome "Mateus Maciel" `
  --autor-email "mateus.maciel@ipnet.cloud"
```

### 2.2 Executar grafo Dataform para um período (~1,2 GiB/mês recente na V2)
```powershell
$env:DATAFORM_TOKEN = gcloud auth print-access-token

uv run python -m scripts.dataform_api `
  --projeto lab-da-academy `
  --regiao us-central1 `
  --repositorio nyc-taxi-dataform-mateus `
  executar `
  --inicio 2026-08-01 `
  --fim 2026-09-01 `
  --service-account "sa-dataform-mateus@lab-da-academy.iam.gserviceaccount.com" `
  --tags bronze silver gold
```
*(Para rodar apenas uma camada, troque `--tags`, por exemplo `--tags gold`.)*

---

## 3. Pipeline Completo via Cloud Workflows (`mateus-pipeline-yellow`)

> [!NOTE]
> No Windows PowerShell, o `gcloud.cmd` exige escapar aspas duplas com `\"` dentro de `--data`.

### 3.1 Modo Agendado / Catch-up (`{}` — **0 B no BQ** se não houver mês novo)
Lê o `watermark` (`2026-09`), confere meses novos via `HEAD` na TLC e só aciona Job + Dataform se houver publicação nova.
```powershell
gcloud workflows run mateus-pipeline-yellow `
  --project=lab-da-academy `
  --location=us-central1 `
  --data='{}'
```

### 3.2 Modo Manual / Backfill (`{"inicio","fim"}`)
Executa exatamente o período informado sem alterar o `watermark` do agendamento (máx. 12 meses por execução, apenas `2011-01` em diante).
```powershell
gcloud workflows run mateus-pipeline-yellow `
  --project=lab-da-academy `
  --location=us-central1 `
  --data='{\"inicio\":\"2026-09\",\"fim\":\"2026-09\"}'
```

### 3.3 Teste de Falha Controlada / *Circuit Breaker* (**0 B no BQ**)
Usa um mês futuro não publicado (`2026-12`): o Job falha no `HEAD` e o Workflow aborta antes de tocar no BigQuery.
```powershell
gcloud workflows run mateus-pipeline-yellow `
  --project=lab-da-academy `
  --location=us-central1 `
  --data='{\"inicio\":\"2026-12\",\"fim\":\"2026-12\"}'
```

---

## 4. Cloud Scheduler (`mateus-pipeline-yellow-cron`)

Agenda semanal (`0 6 * * 1`, segunda às 6h SP) enviando `{"argument": "{}"}` via OAuth da `sa-scheduler-mateus`.

```powershell
# Ver status (ENABLED ou PAUSED)
gcloud scheduler jobs describe mateus-pipeline-yellow-cron `
  --project=lab-da-academy `
  --location=us-central1

# Disparar o agendamento manualmente agora (0 B se não houver mês novo)
gcloud scheduler jobs run mateus-pipeline-yellow-cron `
  --project=lab-da-academy `
  --location=us-central1

# Ativar (despausar) ou pausar o cron
gcloud scheduler jobs resume mateus-pipeline-yellow-cron --project=lab-da-academy --location=us-central1
gcloud scheduler jobs pause  mateus-pipeline-yellow-cron --project=lab-da-academy --location=us-central1
```

---

## 5. Auditoria Rápida Pós-Execução (Custo \$0 / 0 B)

### 5.1 Conferir objetos no Cloud Storage
```powershell
gcloud storage ls -r gs://lab-da-academy-mateus-raw/
```

### 5.2 Conferir partições e contagem de linhas no BigQuery (0 B processados)
```powershell
bq query --project_id=lab-da-academy --use_legacy_sql=false 'SELECT table_schema, table_name, partition_id, total_rows FROM `lab-da-academy.mateus_bronze.INFORMATION_SCHEMA.PARTITIONS` UNION ALL SELECT table_schema, table_name, partition_id, total_rows FROM `lab-da-academy.mateus_silver.INFORMATION_SCHEMA.PARTITIONS` UNION ALL SELECT table_schema, table_name, partition_id, total_rows FROM `lab-da-academy.mateus_gold.INFORMATION_SCHEMA.PARTITIONS` ORDER BY 1, 2, 3'
```

### 5.3 Ver histórico recente de execuções do Workflow
```powershell
gcloud workflows executions list mateus-pipeline-yellow `
  --project=lab-da-academy `
  --location=us-central1 `
  --limit=5
```
