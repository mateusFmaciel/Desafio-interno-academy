# Guia do usuário — Windows PowerShell

Como operar o pipeline `lab-da-academy` de outro computador, só com o `gcloud` e o `bq` (sem clonar o repositório).
Cada comando cita de onde veio: `PS` = `docs/legado/comandos-powershell.md`, `HO` = `docs/apresentação/handoff-apresentacao.md`.

> **Lacuna:** ainda não há a lista dos papéis mínimos de quem só opera. `docs/claude/iam.md:41-55` lista os do desenvolvedor.

---

## 0. Login e variáveis de ambiente

```powershell
gcloud auth login <sua-conta>                 # HO:33
gcloud config set project lab-da-academy      # HO:32
gcloud auth list                              # PS:6 (conferir a conta ativa)
gcloud config get-value project               # PS:6 (deve mostrar lab-da-academy)
```

Variáveis usadas nos passos seguintes (nomes e valores tirados dos scripts de `scheduling/`):

```powershell
$env:GCP_PROJECT   = "lab-da-academy"                # scheduling/workflow.sh:14
$env:GCP_REGION    = "us-central1"                   # scheduling/workflow.sh:15
$env:WORKFLOW_NAME = "mateus-pipeline-yellow"        # scheduling/workflow.sh:17
$env:SCHEDULER_JOB = "mateus-pipeline-yellow-cron"   # scheduling/scheduler.sh:23
$env:JOB_NAME      = "mateus-ingestao-yellow"        # scheduling/workflow.sh:19
$env:GCS_BUCKET    = "lab-da-academy-mateus-raw"     # scheduling/workflow.sh:22
```

---

## 1. Ativar o scheduler (extrai sozinho quando a TLC publica)

> **Não é preciso reativar o scheduler para operar o pipeline**: os passos 2 e 3 funcionam sem ele.
> Esta seção só mostra como ativá-lo (e pausá-lo), caso se queira o modo automático.

**Como funciona** (HO:14, HO:17, PS:65, PS:95):
- A agenda é `0 6 * * 1` (segunda às 6h, `America/Sao_Paulo`).
- A cada disparo, ele lê o watermark e confere na TLC (`HEAD`) até 6 meses à frente.
- Sem mês novo, termina sem custo (0 B no BigQuery).
- O watermark só avança depois que o Dataform termina em `SUCCEEDED`.

```powershell
# Ver o estado (ENABLED ou PAUSED)                              PS:99-101, HO:98
gcloud scheduler jobs describe $env:SCHEDULER_JOB --project=$env:GCP_PROJECT --location=$env:GCP_REGION

# Ativar                                                        PS:109, HO:92
gcloud scheduler jobs resume $env:SCHEDULER_JOB --project=$env:GCP_PROJECT --location=$env:GCP_REGION

# (Opcional) disparar agora, sem esperar a segunda-feira        PS:104-106, HO:95
gcloud scheduler jobs run $env:SCHEDULER_JOB --project=$env:GCP_PROJECT --location=$env:GCP_REGION

# Pausar de novo                                                PS:110, HO:101
gcloud scheduler jobs pause $env:SCHEDULER_JOB --project=$env:GCP_PROJECT --location=$env:GCP_REGION
```

Para mudar o dia ou a hora (HO:81-89), use o formato `minuto hora * * dia_da_semana`, com `0` = domingo … `6` = sábado:
```powershell
gcloud scheduler jobs update http $env:SCHEDULER_JOB `
  --project=$env:GCP_PROJECT `
  --location=$env:GCP_REGION `
  --schedule="30 14 * * 4" `
  --time-zone="America/Sao_Paulo"
```

---

## 2. Rodar manualmente o pipeline inteiro (extração + Dataform)

Roda exatamente o período informado. As regras estão em PS:74 e HO:18:
- o watermark não muda;
- são no máximo 12 meses por execução;
- só períodos a partir de `2011-01`.

Custo: ~1,2 GiB por mês recente (HO:60).
**No PowerShell, as aspas dentro de `--data` precisam de `\"`** (PS:62).

```powershell
# PS:76-79, HO:63
gcloud workflows run $env:WORKFLOW_NAME `
  --project=$env:GCP_PROJECT `
  --location=$env:GCP_REGION `
  --data='{\"inicio\":\"2026-09\",\"fim\":\"2026-09\"}'

# Acompanhar as últimas execuções                                PS:129-132
gcloud workflows executions list $env:WORKFLOW_NAME --project=$env:GCP_PROJECT --location=$env:GCP_REGION --limit=5
```

Rodar o modo do scheduler na hora (0 B se não houver mês novo), como alternativa ao `jobs run` (PS:67-70, HO:58):
```powershell
gcloud workflows run $env:WORKFLOW_NAME --project=$env:GCP_PROJECT --location=$env:GCP_REGION --data='{}'
```

---

## 3. Só a extração (Cloud Run Job → GCS): **sim**

- Baixa os parquets da TLC para o bucket, sem alterar os arquivos. Não lê nada no BigQuery (0 B).
- É idempotente: o mês que já está no bucket é pulado (PS:12).
- Não há variável extra a definir aqui, porque o bucket já está configurado no próprio Job (`ingestion/cli.py:35`).

```powershell
# PS:15-19, HO:38-42
gcloud run jobs execute $env:JOB_NAME `
  --project=$env:GCP_PROJECT `
  --region=$env:GCP_REGION `
  --args="--inicio=2026-09,--fim=2026-09" `
  --wait

# Conferir o que está no bucket                                   PS:119, HO:107
gcloud storage ls -r "gs://$env:GCS_BUCKET/"
```
Use sempre `--inicio=<mês>,--fim=<mês>` **entre aspas**, mesmo para um mês só. Há dois motivos:
- o `gcloud` recusa um item repetido;
- o `cmd.exe` quebra o argumento na vírgula.

Fonte: `.claude/skills/deploy/SKILL.md:46`.

---

## 4. Pipeline sem a extração: **não via CLI sem clonar (mas possível pelo Console Web)**

- O Workflow não tem um modo "só Dataform". No modo manual, ele sempre chama o Job antes.
- Mesmo assim, se o mês já está no bucket, o Job pula o download (PS:12). Rodar o passo 2 nesse caso, na prática, só executa a transformação.
- Sem clonar o repositório, é possível rodar **só o Dataform** pelo Console Web da GCP (**Dataform → `nyc-taxi-dataform-mateus` → Start execution**). Via CLI (`scripts.dataform_api`), exige o repositório clonado e o `uv` (`guia-dev-power-shell.md`).

---

## 5. Auditoria rápida (0 B)

```powershell
# Partições e linhas por camada                                   PS:124, HO:111
bq query --project_id=lab-da-academy --use_legacy_sql=false 'SELECT table_schema, table_name, partition_id, total_rows FROM `lab-da-academy.mateus_bronze.INFORMATION_SCHEMA.PARTITIONS` UNION ALL SELECT table_schema, table_name, partition_id, total_rows FROM `lab-da-academy.mateus_silver.INFORMATION_SCHEMA.PARTITIONS` UNION ALL SELECT table_schema, table_name, partition_id, total_rows FROM `lab-da-academy.mateus_gold.INFORMATION_SCHEMA.PARTITIONS` ORDER BY 1, 2, 3'
```
