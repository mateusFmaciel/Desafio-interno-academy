# Guia de desenvolvimento — Windows PowerShell

Como publicar (deploy) cada componente do pipeline em `lab-da-academy`, a partir de um clone do repositório
(branch `deploy/lab-da-academy`, tag `v1`). A operação do dia a dia está em `guia-user-power-shell.md`.
Fontes: `PS` = `docs/legado/comandos-powershell.md`, e os scripts citados linha a linha.

---

## 0. Variáveis de ambiente

São as mesmas do `guia-user-power-shell.md` (seção 0), mais estas:

```powershell
$env:JOB_INGESTAO         = "mateus-ingestao-yellow"                                      # scheduling/workflow.sh:19
$env:WORKFLOW_SA          = "sa-workflows-mateus@lab-da-academy.iam.gserviceaccount.com"  # scheduling/workflow.sh:18
$env:DATAFORM_REPO        = "nyc-taxi-dataform-mateus"                                    # scheduling/workflow.sh:20, scripts/dataform_api.py:192
$env:DATAFORM_SA          = "sa-dataform-mateus@lab-da-academy.iam.gserviceaccount.com"   # scheduling/workflow.sh:21, scripts/dataform_api.py:205
$env:WATERMARK_INICIAL    = "2026-09"                                                     # scheduling/workflow.sh:25
$env:SCHEDULER_SA         = "sa-scheduler-mateus@lab-da-academy.iam.gserviceaccount.com"  # scheduling/scheduler.sh:24
$env:DATAFORM_AUTOR_NOME  = "Mateus Maciel"                                               # scripts/dataform_api.py:199 (valor em PS:37)
$env:DATAFORM_AUTOR_EMAIL = "mateus.maciel@ipnet.cloud"                                   # scripts/dataform_api.py:200 (valor em PS:38)
$env:DATAFORM_TOKEN       = gcloud auth print-access-token                                # scripts/dataform_api.py:170, PS:30 (vale ~1 h)
$env:JOB_SA               = "sa-ingestao-mateus@lab-da-academy.iam.gserviceaccount.com"   # runtime do Cloud Run Job
$env:BUILD_SA             = "sa-cloudbuild-mateus@lab-da-academy.iam.gserviceaccount.com" # SA do Cloud Build
$env:BUILD_BUCKET         = "lab-da-academy-mateus-build"                                 # bucket de staging do build
$env:AR_IMAGE             = "us-central1-docker.pkg.dev/lab-da-academy/mateus-docker/ingestao-yellow:v1"
```

---

## 1. Pré-checagem (`.claude/skills/deploy/SKILL.md:15`)

```powershell
uv sync
uv run pytest
uv run ruff check .
uv run ruff format --check .
```

---

## 2. Dataform

```powershell
# Publicar transformations/ na main interna do Dataform (US$ 0)       PS:30-38
uv run python -m scripts.dataform_api `
  --projeto $env:GCP_PROJECT --regiao $env:GCP_REGION --repositorio $env:DATAFORM_REPO `
  sincronizar --autor-nome $env:DATAFORM_AUTOR_NOME --autor-email $env:DATAFORM_AUTOR_EMAIL

# Executar só a transformação para um período (~1,2 GiB/mês)            PS:43-53
uv run python -m scripts.dataform_api `
  --projeto $env:GCP_PROJECT --regiao $env:GCP_REGION --repositorio $env:DATAFORM_REPO `
  executar --inicio 2026-08-01 --fim 2026-09-01 `
  --service-account $env:DATAFORM_SA `
  --tags bronze silver gold
```
Para rodar uma camada só, troque as tags: `--tags gold` (PS:55).

---

## 3. Workflow (equivalente em PowerShell de `scheduling/workflow.sh:6-8`)

```powershell
@"
JOB_INGESTAO: "$env:JOB_INGESTAO"
DATAFORM_REPO: "$env:DATAFORM_REPO"
DATAFORM_SA: "$env:DATAFORM_SA"
GCS_BUCKET: "$env:GCS_BUCKET"
WATERMARK_INICIAL: "$env:WATERMARK_INICIAL"
"@ | Set-Content -Path "$env:TEMP\wf-env-academy.yaml" -Encoding ASCII

gcloud workflows deploy $env:WORKFLOW_NAME `
  --project=$env:GCP_PROJECT `
  --location=$env:GCP_REGION `
  --source="scheduling\pipeline.yaml" `
  --service-account=$env:WORKFLOW_SA `
  --env-vars-file="$env:TEMP\wf-env-academy.yaml" `
  --call-log-level=log-none
```
A alternativa pelo Git Bash exige exportar as variáveis da seção 0 antes de chamar `workflow.sh`:
`GCLOUD="$LOCALAPPDATA/Google/Cloud SDK/google-cloud-sdk/bin/gcloud.cmd" bash scheduling/workflow.sh`.

---

## 4. Scheduler (equivalente em PowerShell de `scheduling/scheduler.sh:10-13`)

```powershell
'{"argument": "{}"}' | Set-Content -Path "$env:TEMP\scheduler-body.json" -Encoding ASCII -NoNewline

gcloud scheduler jobs create http $env:SCHEDULER_JOB `
  --project=$env:GCP_PROJECT `
  --location=$env:GCP_REGION `
  --schedule="0 6 * * 1" `
  --time-zone="America/Sao_Paulo" `
  --uri="https://workflowexecutions.googleapis.com/v1/projects/$env:GCP_PROJECT/locations/$env:GCP_REGION/workflows/$env:WORKFLOW_NAME/executions" `
  --http-method=POST `
  --headers="Content-Type=application/json" `
  --message-body-from-file="$env:TEMP\scheduler-body.json" `
  --oauth-service-account-email=$env:SCHEDULER_SA `
  --oauth-token-scope="https://www.googleapis.com/auth/cloud-platform"

# Pausar logo após criar (equivalente a PAUSADO=1)
gcloud scheduler jobs pause $env:SCHEDULER_JOB --project=$env:GCP_PROJECT --location=$env:GCP_REGION
```
*(Se o job já existir, troque `create` por `update` e `--headers=...` por `--update-headers=Content-Type=application/json`.)*
A alternativa pelo Git Bash (com as variáveis da seção 0 exportadas): `PAUSADO=1 bash scheduling/scheduler.sh`.

---

## 5. Cloud Run Job (ingestão)

No `lab-da-academy`, `gcloud builds submit` direto falha com `403` (`storage.buckets.get` ausente no bucket de build). O procedimento validado envia `src.tgz` com `gcloud storage cp` e dispara a API REST do Cloud Build sob `sa-cloudbuild-mateus`:

```powershell
# 1. Empacota apenas os arquivos usados pelo Dockerfile e envia ao bucket de build
tar -czf "$env:TEMP\src.tgz" Dockerfile pyproject.toml uv.lock .python-version ingestion
gcloud storage cp "$env:TEMP\src.tgz" "gs://$env:BUILD_BUCKET/source/src.tgz"

# 2. Dispara o Cloud Build via API REST (CLOUD_LOGGING_ONLY + sa-cloudbuild-mateus)
$token = gcloud auth print-access-token
$body = @{
  source = @{ storageSource = @{ bucket = $env:BUILD_BUCKET; object = "source/src.tgz" } }
  steps = @(@{ name = "gcr.io/cloud-builders/docker"; args = @("build", "-t", $env:AR_IMAGE, ".") })
  images = @($env:AR_IMAGE)
  serviceAccount = "projects/$env:GCP_PROJECT/serviceAccounts/$env:BUILD_SA"
  options = @{ logging = "CLOUD_LOGGING_ONLY" }
} | ConvertTo-Json -Depth 6

$resp = Invoke-RestMethod -Method Post `
  -Uri "https://cloudbuild.googleapis.com/v1/projects/$env:GCP_PROJECT/locations/$env:GCP_REGION/builds" `
  -Headers @{ Authorization = "Bearer $token"; "Content-Type" = "application/json" } `
  -Body $body

$buildId = $resp.metadata.build.id
gcloud builds log --stream $buildId --project=$env:GCP_PROJECT --region=$env:GCP_REGION

# 3. Cria/atualiza o Cloud Run Job apontando para a imagem compilada
gcloud run jobs deploy $env:JOB_NAME `
  --project=$env:GCP_PROJECT `
  --region=$env:GCP_REGION `
  --image=$env:AR_IMAGE `
  --service-account=$env:JOB_SA `
  --set-env-vars="GCS_BUCKET=$env:GCS_BUCKET" `
  --memory=512Mi --cpu=1 --task-timeout=30m --max-retries=0
```

### Smoke test (`.claude/skills/deploy/SKILL.md:35-37`, com a quebra de linha do PowerShell)
```powershell
gcloud run jobs execute $env:JOB_NAME --project=$env:GCP_PROJECT --region=$env:GCP_REGION "--args=--inicio=<mes>,--fim=<mes>" --wait
gcloud logging read "resource.type=cloud_run_job AND resource.labels.job_name=$env:JOB_NAME" --project=$env:GCP_PROJECT --limit 30 --freshness 15m
gcloud storage ls -l "gs://$env:GCS_BUCKET/raw/yellow/dt=<AAAA>-<MM>-01/"
```

---

## 6. Inconsistências conhecidas no repositório
- `.env.example` é citado em `CLAUDE.md` e em `SKILL.md:10`, mas não existe no repositório.
- `SKILL.md:28` usa `--max-retries 1`, mas o Job em produção usa `--max-retries=0`.
