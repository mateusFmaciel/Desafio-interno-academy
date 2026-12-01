# Requisição de Infraestrutura e IAM — Pipeline NYC Yellow Taxi (v2)

Solicitação executiva para provisionamento em `us-central1` sob **Menor Privilégio** (zero chaves `.json`, zero papéis básicos `Owner`/`Editor`/`Viewer` e permissões restritas por recurso).

---

## 1. Recursos Base a Provisionar (`us-central1`)

- **Buckets GCS** *(Uniform Bucket-Level Access + bloqueio público)*: `<PROJECT_ID>-raw` e `run-sources-<PROJECT_ID>-us-central1`
- **Artifact Registry** *(Docker, retenção das 2 últimas imagens)*: `cloud-run-source-deploy`
- **Datasets BigQuery** *(+ trava de cota de query em 50 GiB/dia no projeto)*: `bronze`, `silver`, `gold`, `dataform_assertions`
- **Cloud Run Job** *(placeholder inicial vinculado à `sa-ingestao`)*: `ingestao-yellow`
- **Repositório Dataform** *(Git interno nativo vinculado à `sa-dataform`)*: `nyc-taxi-dataform`
- **Cloud Scheduler** *(cron semanal OAuth vinculado à `sa-scheduler` disparando o Workflow `pipeline-yellow`)*: `pipeline-yellow-cron`

---

## 2. Permissões das Service Accounts do Pipeline

> Em nível de **Projeto**, mantêm-se exclusivamente os 3 papéis nos quais a GCP não suporta escopo por recurso (`logging.logWriter`, `bigquery.jobUser` e `workflows.invoker`).

| Identidade | Papel (`Role`) | Escopo Exato | Finalidade |
|---|---|---|---|
| `sa-ingestao` | `roles/storage.objectUser` | Bucket `<PROJECT_ID>-raw` | Gravar Parquets brutos e checar existência (idempotência). |
| `sa-ingestao` | `roles/logging.logWriter` | Projeto | Enviar logs JSON do container ao Cloud Logging. |
| `sa-dataform` | `roles/storage.objectViewer` | Bucket `<PROJECT_ID>-raw` | Ler Parquets e CSV no `LOAD DATA` da camada `bronze`. |
| `sa-dataform` | `roles/bigquery.dataEditor` | Datasets `bronze`, `silver`, `gold`, `dataform_assertions` | Criar tabelas, procedures e views de qualidade nos 4 datasets. |
| `sa-dataform` | `roles/bigquery.jobUser` | Projeto | Submeter jobs de carga e consulta no BigQuery. |
| `service-<NUM>@gcp-sa-dataform...` | `roles/iam.serviceAccountUser` + `roles/iam.serviceAccountTokenCreator` | SA `sa-dataform` | Exigência *Strict Act-As* para o Dataform executar como `sa-dataform`. |
| `sa-workflows` | `roles/run.jobsExecutorWithOverrides` + `roles/run.viewer` | Job `ingestao-yellow` | Disparar o Job (rotina ou backfill) e aguardar conclusão. |
| `sa-workflows` | `roles/dataform.editor` | Repositório `nyc-taxi-dataform` | Compilar a branch `main` interna e invocar o Dataform. |
| `sa-workflows` | `roles/iam.serviceAccountUser` | SAs `sa-dataform` e `sa-ingestao` | Autorizar `actAs` ao invocar Dataform e overrides do Job. |
| `sa-workflows` | `roles/logging.logWriter` | Projeto | Registrar logs das etapas de orquestração. |
| `sa-scheduler` | `roles/workflows.invoker` | Projeto | Disparar o Workflow via OAuth *(Workflows não tem IAM por recurso)*. |
| `sa-cloudbuild` | `roles/storage.objectViewer` | Bucket `run-sources-<PROJECT_ID>-us-central1` | Ler código-fonte de build (sem acesso ao bucket de dados). |
| `sa-cloudbuild` | `roles/artifactregistry.writer` | Repo `cloud-run-source-deploy` | Publicar imagens Docker do Job. |
| `sa-cloudbuild` | `roles/run.developer` | Job `ingestao-yellow` | Atualizar a imagem apenas deste Cloud Run Job no CD. |
| `sa-cloudbuild` | `roles/iam.serviceAccountUser` | SA `sa-ingestao` | Manter `sa-ingestao` anexada ao atualizar o Job. |
| `sa-cloudbuild` | `roles/logging.logWriter` | Projeto | Gravar logs de compilação (`CLOUD_LOGGING_ONLY`). |

---

## 3. Permissões Operacionais do Desenvolvedor (`<DEV_EMAIL>`)

Acesso para deploy, validação e conexão do Looker Studio, **sem `setIamPolicy`**:

| Papel (`Role`) | Escopo Exato | Finalidade |
|---|---|---|
| `roles/storage.objectUser` | Buckets `<PROJECT_ID>-raw` e `run-sources-<PROJECT_ID>-us-central1` | Subir código de build e inspecionar arquivos ingeridos. |
| `roles/artifactregistry.reader` | Repo `cloud-run-source-deploy` | Conferir imagens geradas pelos builds. |
| `roles/run.developer` | Job `ingestao-yellow` | Atualizar e testar execuções do Job de ingestão. |
| `roles/dataform.editor` | Repositório `nyc-taxi-dataform` | Desenvolver e publicar modelos `.sqlx` no Git interno. |
| `roles/bigquery.dataEditor` | Datasets `bronze`, `silver`, `gold`, `dataform_assertions` | Validar camadas SQL e conectar o Looker Studio na `gold`. |
| `roles/iam.serviceAccountUser` | SAs `sa-ingestao`, `sa-dataform`, `sa-workflows`, `sa-cloudbuild` | Anexar cada SA ao seu respectivo serviço nos deploys *(exceto `sa-scheduler`, já anexada pelo Admin)*. |
| `roles/serviceusage.serviceUsageConsumer`, `roles/bigquery.jobUser`, `roles/cloudbuild.builds.editor`, `roles/workflows.editor`, `roles/cloudscheduler.jobRunner`, `roles/logging.viewer` | Projeto | Consumir APIs, rodar queries, publicar Build/Workflow, disparar teste no cron existente (sem poder criar/alterar/apagar agendamentos) e ler logs. |

---

<details>
<summary><strong>Anexo: Script gcloud/bq reproduzível (100% espelhado com as tabelas acima)</strong></summary>

```bash
export PROJECT_ID="ID_DO_PROJETO_CORPORATIVO"
export REGION="us-central1"
export DEV_EMAIL="SEU_EMAIL_CORPORATIVO"

gcloud config set project "$PROJECT_ID"

# 1. APIs, Service Agent do Dataform e cota de 50 GiB/dia no BigQuery
gcloud services enable \
  serviceusage.googleapis.com cloudresourcemanager.googleapis.com \
  iam.googleapis.com iamcredentials.googleapis.com \
  storage.googleapis.com bigquery.googleapis.com dataform.googleapis.com \
  run.googleapis.com cloudbuild.googleapis.com artifactregistry.googleapis.com \
  workflows.googleapis.com cloudscheduler.googleapis.com logging.googleapis.com

export PROJECT_NUMBER=$(gcloud projects describe "$PROJECT_ID" --format="value(projectNumber)")
gcloud beta services identity create --service=dataform.googleapis.com --project="$PROJECT_ID"

gcloud alpha services quota update \
  --service=bigquery.googleapis.com \
  --consumer="projects/${PROJECT_ID}" \
  --metric=bigquery.googleapis.com/quota/query/usage \
  --unit="1/d/{project}" \
  --value=51200 \
  --force

# 2. Service Accounts + Strict Act-As do Dataform
gcloud iam service-accounts create sa-ingestao   --display-name="Runtime Cloud Run Job Ingestao"
gcloud iam service-accounts create sa-dataform   --display-name="Execucao SQL Dataform"
gcloud iam service-accounts create sa-workflows  --display-name="Orquestracao Cloud Workflows"
gcloud iam service-accounts create sa-scheduler  --display-name="Gatilho Cloud Scheduler"
gcloud iam service-accounts create sa-cloudbuild --display-name="Build e CD Cloud Run Job"

DATAFORM_AGENT="service-${PROJECT_NUMBER}@gcp-sa-dataform.iam.gserviceaccount.com"
for role in roles/iam.serviceAccountTokenCreator roles/iam.serviceAccountUser; do
  gcloud iam service-accounts add-iam-policy-binding "sa-dataform@${PROJECT_ID}.iam.gserviceaccount.com" \
    --member="serviceAccount:${DATAFORM_AGENT}" \
    --role="$role"
done

# 3. Recursos base (criados antes do IAM para prender todas as permissões no recurso exato)
for bkt in "${PROJECT_ID}-raw" "run-sources-${PROJECT_ID}-${REGION}"; do
  gcloud storage buckets create "gs://${bkt}" \
    --location="$REGION" \
    --uniform-bucket-level-access \
    --public-access-prevention
done

gcloud artifacts repositories create cloud-run-source-deploy \
  --repository-format=docker \
  --location="$REGION" \
  --description="Imagens do Cloud Run Job ingestao-yellow"

cat << 'EOF' > /tmp/ar-cleanup-policy.json
[
  {"name": "delete-old-images", "action": {"type": "Delete"}, "condition": {"tagState": "ANY", "olderThan": "1d"}},
  {"name": "keep-2-most-recent", "action": {"type": "Keep"}, "mostRecentVersions": {"keepCount": 2}}
]
EOF
gcloud artifacts repositories set-cleanup-policies cloud-run-source-deploy \
  --location="$REGION" --policy=/tmp/ar-cleanup-policy.json --no-dry-run
rm -f /tmp/ar-cleanup-policy.json

for ds in bronze silver gold dataform_assertions; do
  bq --location="$REGION" mk --dataset "${PROJECT_ID}:${ds}"
done

gcloud run jobs create ingestao-yellow \
  --image=us-docker.pkg.dev/cloudrun/container/job:latest \
  --region="$REGION" \
  --service-account="sa-ingestao@${PROJECT_ID}.iam.gserviceaccount.com"

curl -s -X POST \
  -H "Authorization: Bearer $(gcloud auth print-access-token)" \
  -H "Content-Type: application/json" \
  "https://dataform.googleapis.com/v1/projects/${PROJECT_ID}/locations/${REGION}/repositories?repositoryId=nyc-taxi-dataform" \
  -d "{\"serviceAccount\": \"sa-dataform@${PROJECT_ID}.iam.gserviceaccount.com\"}"

gcloud scheduler jobs create http pipeline-yellow-cron \
  --location="$REGION" \
  --schedule="0 6 * * 1" \
  --time-zone="America/Sao_Paulo" \
  --uri="https://workflowexecutions.googleapis.com/v1/projects/${PROJECT_ID}/locations/${REGION}/workflows/pipeline-yellow/executions" \
  --http-method="POST" \
  --headers="Content-Type=application/json" \
  --message-body='{"argument": "{}"}' \
  --oauth-service-account-email="sa-scheduler@${PROJECT_ID}.iam.gserviceaccount.com" \
  --paused

# 4. IAM em nível de Projeto (somente o que a GCP não permite escopar em recurso)
for sa in sa-ingestao sa-workflows sa-cloudbuild; do
  gcloud projects add-iam-policy-binding "$PROJECT_ID" \
    --member="serviceAccount:${sa}@${PROJECT_ID}.iam.gserviceaccount.com" \
    --role="roles/logging.logWriter"
done

gcloud projects add-iam-policy-binding "$PROJECT_ID" \
  --member="serviceAccount:sa-dataform@${PROJECT_ID}.iam.gserviceaccount.com" \
  --role="roles/bigquery.jobUser"

gcloud projects add-iam-policy-binding "$PROJECT_ID" \
  --member="serviceAccount:sa-scheduler@${PROJECT_ID}.iam.gserviceaccount.com" \
  --role="roles/workflows.invoker"

for role in \
  roles/serviceusage.serviceUsageConsumer \
  roles/bigquery.jobUser \
  roles/cloudbuild.builds.editor \
  roles/workflows.editor \
  roles/cloudscheduler.jobRunner \
  roles/logging.viewer; do
  gcloud projects add-iam-policy-binding "$PROJECT_ID" \
    --member="user:${DEV_EMAIL}" \
    --role="$role"
done

# 5. IAM estritamente por Recurso (Buckets, Artifact Registry, Datasets, Cloud Run Job, Dataform e SAs)
gcloud storage buckets add-iam-policy-binding "gs://${PROJECT_ID}-raw" \
  --member="serviceAccount:sa-ingestao@${PROJECT_ID}.iam.gserviceaccount.com" \
  --role="roles/storage.objectUser"

gcloud storage buckets add-iam-policy-binding "gs://${PROJECT_ID}-raw" \
  --member="serviceAccount:sa-dataform@${PROJECT_ID}.iam.gserviceaccount.com" \
  --role="roles/storage.objectViewer"

gcloud storage buckets add-iam-policy-binding "gs://run-sources-${PROJECT_ID}-${REGION}" \
  --member="serviceAccount:sa-cloudbuild@${PROJECT_ID}.iam.gserviceaccount.com" \
  --role="roles/storage.objectViewer"

for bkt in "${PROJECT_ID}-raw" "run-sources-${PROJECT_ID}-${REGION}"; do
  gcloud storage buckets add-iam-policy-binding "gs://${bkt}" \
    --member="user:${DEV_EMAIL}" \
    --role="roles/storage.objectUser"
done

gcloud artifacts repositories add-iam-policy-binding cloud-run-source-deploy \
  --location="$REGION" \
  --member="serviceAccount:sa-cloudbuild@${PROJECT_ID}.iam.gserviceaccount.com" \
  --role="roles/artifactregistry.writer"

gcloud artifacts repositories add-iam-policy-binding cloud-run-source-deploy \
  --location="$REGION" \
  --member="user:${DEV_EMAIL}" \
  --role="roles/artifactregistry.reader"

for ds in bronze silver gold dataform_assertions; do
  bq query --project_id="$PROJECT_ID" --use_legacy_sql=false \
    "GRANT \`roles/bigquery.dataEditor\` ON SCHEMA \`${PROJECT_ID}.${ds}\` TO \"serviceAccount:sa-dataform@${PROJECT_ID}.iam.gserviceaccount.com\", \"user:${DEV_EMAIL}\";"
done

for role in roles/run.jobsExecutorWithOverrides roles/run.viewer; do
  gcloud run jobs add-iam-policy-binding ingestao-yellow \
    --region="$REGION" \
    --member="serviceAccount:sa-workflows@${PROJECT_ID}.iam.gserviceaccount.com" \
    --role="$role"
done

for member in "serviceAccount:sa-cloudbuild@${PROJECT_ID}.iam.gserviceaccount.com" "user:${DEV_EMAIL}"; do
  gcloud run jobs add-iam-policy-binding ingestao-yellow \
    --region="$REGION" \
    --member="$member" \
    --role="roles/run.developer"
done

curl -s -X POST \
  -H "Authorization: Bearer $(gcloud auth print-access-token)" \
  -H "Content-Type: application/json" \
  "https://dataform.googleapis.com/v1/projects/${PROJECT_ID}/locations/${REGION}/repositories/nyc-taxi-dataform:setIamPolicy" \
  -d "{
    \"policy\": {
      \"bindings\": [{
        \"role\": \"roles/dataform.editor\",
        \"members\": [
          \"serviceAccount:sa-workflows@${PROJECT_ID}.iam.gserviceaccount.com\",
          \"user:${DEV_EMAIL}\"
        ]
      }]
    }
  }"

for target_sa in sa-dataform sa-ingestao; do
  gcloud iam service-accounts add-iam-policy-binding "${target_sa}@${PROJECT_ID}.iam.gserviceaccount.com" \
    --member="serviceAccount:sa-workflows@${PROJECT_ID}.iam.gserviceaccount.com" \
    --role="roles/iam.serviceAccountUser"
done

gcloud iam service-accounts add-iam-policy-binding "sa-ingestao@${PROJECT_ID}.iam.gserviceaccount.com" \
  --member="serviceAccount:sa-cloudbuild@${PROJECT_ID}.iam.gserviceaccount.com" \
  --role="roles/iam.serviceAccountUser"

for sa in sa-ingestao sa-dataform sa-workflows sa-cloudbuild; do
  gcloud iam service-accounts add-iam-policy-binding "${sa}@${PROJECT_ID}.iam.gserviceaccount.com" \
    --member="user:${DEV_EMAIL}" \
    --role="roles/iam.serviceAccountUser"
done
```

</details>

