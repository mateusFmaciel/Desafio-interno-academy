# Guia de Comandos `gcloud` — Provisionamento de IAM

Script de referência acoplado ao [iam.md](./iam.md) para o administrador do projeto criar os recursos base, as **5 Service Accounts do pipeline** e conceder as permissões operacionais mínimas ao desenvolvedor.

---

## 1. Variáveis do Ambiente

```bash
export PROJECT_ID="ID_DO_PROJETO"
export REGION="us-central1"
export DEV_EMAIL="EMAIL_DO_DESENVOLVEDOR"

gcloud config set project "$PROJECT_ID"
```

---

## 2. APIs, Identidade do Dataform e Cota de Segurança (50 GiB/dia)

```bash
gcloud services enable \
  serviceusage.googleapis.com \
  cloudresourcemanager.googleapis.com \
  iam.googleapis.com \
  iamcredentials.googleapis.com \
  storage.googleapis.com \
  bigquery.googleapis.com \
  dataform.googleapis.com \
  run.googleapis.com \
  cloudbuild.googleapis.com \
  artifactregistry.googleapis.com \
  workflows.googleapis.com \
  cloudscheduler.googleapis.com \
  logging.googleapis.com

export PROJECT_NUMBER=$(gcloud projects describe "$PROJECT_ID" --format="value(projectNumber)")
gcloud beta services identity create --service=dataform.googleapis.com --project="$PROJECT_ID"

gcloud alpha services quota update \
  --service=bigquery.googleapis.com \
  --consumer="projects/${PROJECT_ID}" \
  --metric=bigquery.googleapis.com/quota/query/usage \
  --unit="1/d/{project}" \
  --value=51200 \
  --force
```

---

## 3. Recursos Base Vazios (Buckets, Repo Docker e Datasets)

```bash
gcloud storage buckets create "gs://${PROJECT_ID}-raw" \
  --location="$REGION" \
  --uniform-bucket-level-access \
  --public-access-prevention

gcloud storage buckets create "gs://run-sources-${PROJECT_ID}-${REGION}" \
  --location="$REGION" \
  --uniform-bucket-level-access \
  --public-access-prevention

gcloud artifacts repositories create cloud-run-source-deploy \
  --repository-format=docker \
  --location="$REGION" \
  --description="Imagens do Cloud Run Job"

for ds in bronze silver gold dataform_assertions; do
  bq --location="$REGION" mk --dataset "${PROJECT_ID}:${ds}"
done
```

---

## 4. Criação e Permissões das 5 Service Accounts do Pipeline ([Seção 2 do iam.md](./iam.md#2-contas-de-serviço-do-pipeline-runtime--build))

```bash
gcloud iam service-accounts create sa-ingestao   --display-name="Runtime Cloud Run Job Ingestao"
gcloud iam service-accounts create sa-dataform   --display-name="Execucao SQL Dataform"
gcloud iam service-accounts create sa-workflows  --display-name="Orquestracao Cloud Workflows"
gcloud iam service-accounts create sa-scheduler  --display-name="Gatilho Cloud Scheduler"
gcloud iam service-accounts create sa-cloudbuild --display-name="Build de imagem Cloud Run"

# Escopo de Projeto
for sa in sa-ingestao sa-workflows sa-cloudbuild; do
  gcloud projects add-iam-policy-binding "$PROJECT_ID" \
    --member="serviceAccount:${sa}@${PROJECT_ID}.iam.gserviceaccount.com" \
    --role="roles/logging.logWriter"
done

gcloud projects add-iam-policy-binding "$PROJECT_ID" \
  --member="serviceAccount:sa-dataform@${PROJECT_ID}.iam.gserviceaccount.com" \
  --role="roles/bigquery.jobUser"

gcloud projects add-iam-policy-binding "$PROJECT_ID" \
  --member="serviceAccount:sa-workflows@${PROJECT_ID}.iam.gserviceaccount.com" \
  --role="roles/dataform.editor"

gcloud projects add-iam-policy-binding "$PROJECT_ID" \
  --member="serviceAccount:sa-scheduler@${PROJECT_ID}.iam.gserviceaccount.com" \
  --role="roles/workflows.invoker"

# Escopo de Bucket e Artifact Registry
gcloud storage buckets add-iam-policy-binding "gs://${PROJECT_ID}-raw" \
  --member="serviceAccount:sa-ingestao@${PROJECT_ID}.iam.gserviceaccount.com" \
  --role="roles/storage.objectUser"

gcloud storage buckets add-iam-policy-binding "gs://${PROJECT_ID}-raw" \
  --member="serviceAccount:sa-dataform@${PROJECT_ID}.iam.gserviceaccount.com" \
  --role="roles/storage.objectViewer"

gcloud storage buckets add-iam-policy-binding "gs://run-sources-${PROJECT_ID}-${REGION}" \
  --member="serviceAccount:sa-cloudbuild@${PROJECT_ID}.iam.gserviceaccount.com" \
  --role="roles/storage.objectViewer"

gcloud artifacts repositories add-iam-policy-binding cloud-run-source-deploy \
  --location="$REGION" \
  --member="serviceAccount:sa-cloudbuild@${PROJECT_ID}.iam.gserviceaccount.com" \
  --role="roles/artifactregistry.writer"

# Escopo de Dataset no BigQuery
for ds in bronze silver gold dataform_assertions; do
  bq query --project_id="$PROJECT_ID" --use_legacy_sql=false \
    "GRANT \`roles/bigquery.dataEditor\` ON SCHEMA \`${PROJECT_ID}.${ds}\` TO \"serviceAccount:sa-dataform@${PROJECT_ID}.iam.gserviceaccount.com\";"
done

# Vínculos actAs / TokenCreator entre os serviços
DATAFORM_AGENT="service-${PROJECT_NUMBER}@gcp-sa-dataform.iam.gserviceaccount.com"

for role in roles/iam.serviceAccountTokenCreator roles/iam.serviceAccountUser; do
  gcloud iam service-accounts add-iam-policy-binding "sa-dataform@${PROJECT_ID}.iam.gserviceaccount.com" \
    --member="serviceAccount:${DATAFORM_AGENT}" \
    --role="$role"
done

for target_sa in sa-dataform sa-ingestao; do
  gcloud iam service-accounts add-iam-policy-binding "${target_sa}@${PROJECT_ID}.iam.gserviceaccount.com" \
    --member="serviceAccount:sa-workflows@${PROJECT_ID}.iam.gserviceaccount.com" \
    --role="roles/iam.serviceAccountUser"
done
```

---

## 5. Permissões Operacionais para o Desenvolvedor ([Seção 3 do iam.md](./iam.md#3-permissões-solicitadas-para-o-desenvolvedor-user_email))

```bash
# Projeto (deploy e operação, sem setIamPolicy)
for role in \
  roles/serviceusage.serviceUsageConsumer \
  roles/run.developer \
  roles/run.sourceDeveloper \
  roles/workflows.editor \
  roles/cloudscheduler.admin \
  roles/dataform.editor \
  roles/bigquery.jobUser \
  roles/logging.viewer; do
  gcloud projects add-iam-policy-binding "$PROJECT_ID" \
    --member="user:${DEV_EMAIL}" \
    --role="$role"
done

# Buckets, Artifact Registry e Datasets
for bkt in "${PROJECT_ID}-raw" "run-sources-${PROJECT_ID}-${REGION}"; do
  gcloud storage buckets add-iam-policy-binding "gs://${bkt}" \
    --member="user:${DEV_EMAIL}" \
    --role="roles/storage.objectUser"
done

gcloud artifacts repositories add-iam-policy-binding cloud-run-source-deploy \
  --location="$REGION" \
  --member="user:${DEV_EMAIL}" \
  --role="roles/artifactregistry.reader"

for ds in bronze silver gold dataform_assertions; do
  bq query --project_id="$PROJECT_ID" --use_legacy_sql=false \
    "GRANT \`roles/bigquery.dataEditor\` ON SCHEMA \`${PROJECT_ID}.${ds}\` TO \"user:${DEV_EMAIL}\";"
done

# Permissão de anexar (actAs) as 5 SAs durante os deploys
for sa in sa-ingestao sa-dataform sa-workflows sa-scheduler sa-cloudbuild; do
  gcloud iam service-accounts add-iam-policy-binding "${sa}@${PROJECT_ID}.iam.gserviceaccount.com" \
    --member="user:${DEV_EMAIL}" \
    --role="roles/iam.serviceAccountUser"
done
```

---

## 6. Binding Único Pós-1º Deploy do Cloud Run Job

Assim que o desenvolvedor publicar pela primeira vez o job `ingestao-yellow`, executar para autorizar o disparo pelo `Cloud Workflows`:

```bash
for role in roles/run.jobsExecutorWithOverrides roles/run.viewer; do
  gcloud run jobs add-iam-policy-binding ingestao-yellow \
    --region="$REGION" \
    --member="serviceAccount:sa-workflows@${PROJECT_ID}.iam.gserviceaccount.com" \
    --role="$role"
done
```
