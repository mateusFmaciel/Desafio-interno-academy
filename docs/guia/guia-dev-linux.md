# Guia de desenvolvimento — Linux / WSL (Bash)

Como publicar (deploy) cada componente do pipeline em `lab-da-academy`, a partir de um clone do repositório
(branch `deploy/lab-da-academy`, tag `v1`). A operação do dia a dia está em `guia-user-linux.md`.
Fontes: `WSL` = `docs/legado/comandos-ubuntu-wsl.md`, e os scripts citados linha a linha.

---

## 0. Variáveis de ambiente

São as mesmas do `guia-user-linux.md` (seção 0), mais estas:

```bash
export JOB_INGESTAO=mateus-ingestao-yellow                                   # scheduling/workflow.sh:19
export WORKFLOW_SA=sa-workflows-mateus@$GCP_PROJECT.iam.gserviceaccount.com    # scheduling/workflow.sh:18
export DATAFORM_REPO=nyc-taxi-dataform-mateus                                  # scheduling/workflow.sh:20, scripts/dataform_api.py:192
export DATAFORM_SA=sa-dataform-mateus@$GCP_PROJECT.iam.gserviceaccount.com     # scheduling/workflow.sh:21, scripts/dataform_api.py:205
export WATERMARK_INICIAL=2026-09                                               # scheduling/workflow.sh:25
export SCHEDULER_SA=sa-scheduler-mateus@$GCP_PROJECT.iam.gserviceaccount.com   # scheduling/scheduler.sh:24
export SCHEDULER_CRON="0 6 * * 1"                                              # scheduling/scheduler.sh:27
export PAUSADO=1                                                               # scheduling/scheduler.sh:60 (1 = cria e deixa pausado)
export DATAFORM_AUTOR_NOME="Mateus Maciel"                                     # scripts/dataform_api.py:199 (valor em WSL:39)
export DATAFORM_AUTOR_EMAIL="mateus.maciel@ipnet.cloud"                        # scripts/dataform_api.py:200 (valor em WSL:40)
export DATAFORM_TOKEN="$(gcloud auth print-access-token)"                      # scripts/dataform_api.py:170, WSL:34 (vale ~1 h)
export JOB_SA=sa-ingestao-mateus@$GCP_PROJECT.iam.gserviceaccount.com          # runtime do Cloud Run Job
export BUILD_SA=sa-cloudbuild-mateus@$GCP_PROJECT.iam.gserviceaccount.com      # SA do Cloud Build
export BUILD_BUCKET=lab-da-academy-mateus-build                                # bucket de staging do build
export AR_IMAGE="us-central1-docker.pkg.dev/$GCP_PROJECT/mateus-docker/ingestao-yellow:v1"
```

---

## 1. Pré-checagem (`.claude/skills/deploy/SKILL.md:15`)

```bash
uv sync
uv run pytest
uv run ruff check .
uv run ruff format --check .
```

---

## 2. Dataform

```bash
# Publicar transformations/ na main interna do Dataform (US$ 0)       WSL:34-40
uv run python -m scripts.dataform_api \
  --projeto $GCP_PROJECT --regiao $GCP_REGION --repositorio $DATAFORM_REPO \
  sincronizar --autor-nome "$DATAFORM_AUTOR_NOME" --autor-email "$DATAFORM_AUTOR_EMAIL"

# Executar só a transformação para um período (~1,2 GiB/mês)            WSL:45-53
uv run python -m scripts.dataform_api \
  --projeto $GCP_PROJECT --regiao $GCP_REGION --repositorio $DATAFORM_REPO \
  executar --inicio 2026-08-01 --fim 2026-09-01 \
  --service-account "$DATAFORM_SA" \
  --tags bronze silver gold
```
Para rodar uma camada só, troque as tags: `--tags gold` (WSL:55).

---

## 3. Workflow (`scheduling/workflow.sh:4`)

Com as variáveis da seção 0 exportadas (necessário para não cair nos padrões sem `-mateus`):

```bash
bash scheduling/workflow.sh
```
O script publica `scheduling/pipeline.yaml` sob a `WORKFLOW_SA`. Ele leva `JOB_INGESTAO`, `DATAFORM_REPO`, `DATAFORM_SA`, `GCS_BUCKET` e `WATERMARK_INICIAL` por arquivo (`workflow.sh:37-43`) e usa `--call-log-level=log-none` (`workflow.sh:53`).

---

## 4. Scheduler (`scheduling/scheduler.sh:7-8`)

Com as variáveis da seção 0 exportadas (`SCHEDULER_JOB`, `WORKFLOW_NAME`, `SCHEDULER_SA`):

```bash
PAUSADO=1 bash scheduling/scheduler.sh   # cria/atualiza e deixa pausado
PAUSADO=0 bash scheduling/scheduler.sh   # cria/atualiza ativo
```

---

## 5. Cloud Run Job (ingestão)

No `lab-da-academy`, tanto `gcloud run jobs deploy --source .` quanto `gcloud builds submit` direto falham com `403` (falta `storage.buckets.get` no bucket de build). O deploy validado sobe o pacote via `gcloud storage cp` e dispara a API REST do Cloud Build sob `sa-cloudbuild-mateus`:

```bash
# 1. Empacota apenas os arquivos usados pelo Dockerfile e envia ao bucket de build
tar -czf /tmp/src.tgz Dockerfile pyproject.toml uv.lock .python-version ingestion
gcloud storage cp /tmp/src.tgz "gs://$BUILD_BUCKET/source/src.tgz"

# 2. Dispara o Cloud Build via API REST (CLOUD_LOGGING_ONLY + sa-cloudbuild-mateus)
TOKEN="$(gcloud auth print-access-token)"
BUILD_ID="$(curl -sS -X POST \
  -H "Authorization: Bearer $TOKEN" \
  -H "Content-Type: application/json" \
  "https://cloudbuild.googleapis.com/v1/projects/$GCP_PROJECT/locations/$GCP_REGION/builds" \
  -d "{
    \"source\": {\"storageSource\": {\"bucket\": \"$BUILD_BUCKET\", \"object\": \"source/src.tgz\"}},
    \"steps\": [{\"name\": \"gcr.io/cloud-builders/docker\", \"args\": [\"build\", \"-t\", \"$AR_IMAGE\", \".\"]}],
    \"images\": [\"$AR_IMAGE\"],
    \"serviceAccount\": \"projects/$GCP_PROJECT/serviceAccounts/$BUILD_SA\",
    \"options\": {\"logging\": \"CLOUD_LOGGING_ONLY\"}
  }" | python3 -c "import sys,json; print(json.load(sys.stdin)['metadata']['build']['id'])")"

gcloud builds log --stream "$BUILD_ID" --project="$GCP_PROJECT" --region="$GCP_REGION"

# 3. Cria/atualiza o Cloud Run Job apontando para a imagem compilada
gcloud run jobs deploy "$JOB_NAME" \
  --project="$GCP_PROJECT" \
  --region="$GCP_REGION" \
  --image="$AR_IMAGE" \
  --service-account="$JOB_SA" \
  --set-env-vars="GCS_BUCKET=$GCS_BUCKET" \
  --memory=512Mi --cpu=1 --task-timeout=30m --max-retries=0
```

### Smoke test (`.claude/skills/deploy/SKILL.md:35-37`)
```bash
gcloud run jobs execute "$JOB_NAME" --project="$GCP_PROJECT" --region="$GCP_REGION" "--args=--inicio=<mes>,--fim=<mes>" --wait
gcloud logging read "resource.type=cloud_run_job AND resource.labels.job_name=$JOB_NAME" --project="$GCP_PROJECT" --limit 30 --freshness 15m
gcloud storage ls -l "gs://$GCS_BUCKET/raw/yellow/dt=<AAAA>-<MM>-01/"
```

---

## 6. Inconsistências conhecidas no repositório
- `.env.example` é citado em `CLAUDE.md` e em `SKILL.md:10`, mas não existe no repositório.
- `SKILL.md:28` usa `--max-retries 1`, mas o Job em produção usa `--max-retries=0`.
