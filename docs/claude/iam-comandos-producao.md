# Comandos Usados: Infraestrutura Base e IAM do Pipeline

Documento técnico de referência (para reprodução e contexto do Claude Code) registrando os comandos exatos executados para provisionar a fundação do projeto e as **5 Service Accounts do pipeline** sob menor privilégio.

---

## 1. Projeto, APIs e Trava de Cota Dura

```bash
P="nyc-taxi-lab-dev"
REGION="us-central1"

gcloud config set project "$P"

# Ativação apenas das APIs necessárias (compute.googleapis.com NÃO é ativada para evitar a Default SA com Editor)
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

# Materializa imediatamente o Service Agent gerenciado do Dataform (service-<PROJECT_NUMBER>@gcp-sa-dataform...)
PROJECT_NUMBER=$(gcloud projects describe "$P" --format="value(projectNumber)")
gcloud beta services identity create --service=dataform.googleapis.com --project="$P"

# Trava financeira dura no BigQuery: reduz de 200 TiB/dia para 50 GiB/dia (51200 MiB)
gcloud alpha services quota update \
  --service=bigquery.googleapis.com \
  --consumer="projects/${P}" \
  --metric=bigquery.googleapis.com/quota/query/usage \
  --unit="1/d/{project}" \
  --value=51200 \
  --force
```

---

## 2. Recursos Base Vazios (Para Ancorar IAM por Recurso)

Criados antes das permissões para evitar bindings amplos em nível de projeto:

```bash
# Bucket principal do Data Lake (Uniform Bucket-Level Access desativa ACLs legadas; bloqueio público ativo)
gcloud storage buckets create "gs://${P}-raw" \
  --location="$REGION" \
  --uniform-bucket-level-access \
  --public-access-prevention

# Bucket auxiliar usado pelo `gcloud run jobs deploy --source` para subir o tarball ao Cloud Build
gcloud storage buckets create "gs://run-sources-${P}-${REGION}" \
  --location="$REGION" \
  --uniform-bucket-level-access \
  --public-access-prevention

# Repositório Docker no Artifact Registry (configurar Cleanup Policy de 2 versões p/ ficar < 0,5 GiB grátis)
gcloud artifacts repositories create cloud-run-source-deploy \
  --repository-format=docker \
  --location="$REGION" \
  --description="Imagens do Cloud Run Job"

# Datasets da arquitetura Medallion + Assertions no BigQuery
for ds in bronze silver gold dataform_assertions; do
  bq --location="$REGION" mk --dataset "${P}:${ds}"
done
```

---

## 3. Criação das 5 Service Accounts do Pipeline (Zero Chaves JSON)

> **Nota operacional:** o GCP limita a criação a **5 Service Accounts por minuto** por projeto (`HTTP 429 RESOURCE_EXHAUSTED` a partir da 6ª). Em scripts automatizados, incluir `sleep 60` caso crie contas adicionais.

```bash
gcloud iam service-accounts create sa-ingestao   --display-name="Runtime Cloud Run Job Ingestao"
gcloud iam service-accounts create sa-dataform   --display-name="Execucao SQL Dataform"
gcloud iam service-accounts create sa-workflows  --display-name="Orquestracao Cloud Workflows"
gcloud iam service-accounts create sa-scheduler  --display-name="Gatilho Cloud Scheduler"
gcloud iam service-accounts create sa-cloudbuild --display-name="Build de imagem Cloud Run"
```

---

## 4. Permissões Concedidas e Tipo de Acesso de Cada Comando

### 4.1 Permissões em Nível de Projeto *(somente onde o GCP não aceita escopo menor)*
- `roles/logging.logWriter`: gravação de logs operacionais (`logging.logEntries.create`).
- `roles/bigquery.jobUser`: permissão para submeter jobs de query (`bigquery.jobs.create`), sem dar leitura em tabelas.
- `roles/dataform.editor`: permissão para o Workflows compilar e criar `workflowInvocations` *(pode ser movido para o escopo do Repositório via REST `:setIamPolicy` após criar o repo Dataform)*.
- `roles/workflows.invoker`: permissão para o Cloud Scheduler invocar o Workflow via OIDC.

```bash
for sa in sa-ingestao sa-workflows sa-cloudbuild; do
  gcloud projects add-iam-policy-binding "$P" \
    --member="serviceAccount:${sa}@${P}.iam.gserviceaccount.com" \
    --role="roles/logging.logWriter"
done

gcloud projects add-iam-policy-binding "$P" \
  --member="serviceAccount:sa-dataform@${P}.iam.gserviceaccount.com" \
  --role="roles/bigquery.jobUser"

gcloud projects add-iam-policy-binding "$P" \
  --member="serviceAccount:sa-workflows@${P}.iam.gserviceaccount.com" \
  --role="roles/dataform.editor"

gcloud projects add-iam-policy-binding "$P" \
  --member="serviceAccount:sa-scheduler@${P}.iam.gserviceaccount.com" \
  --role="roles/workflows.invoker"
```

### 4.2 Permissões em Nível de Bucket e Artifact Registry
- **Decisão importante de segurança (`sa-cloudbuild`):** **não** foi usado `roles/run.builder` no projeto porque ele embute `storage.objects.get` em todos os buckets do projeto (vazando leitura do bucket de dados). Em vez disso, `sa-cloudbuild` recebeu apenas leitura no bucket `run-sources-*` e escrita no repo `cloud-run-source-deploy`.
- **Decisão em `sa-ingestao`:** usado `roles/storage.objectUser` em vez de `objectAdmin` (permite `create`, `delete`, `get`, `list` para sobrescrita idempotente de Parquets, sem carregar `storage.objects.setIamPolicy`).

```bash
# Ingestão: leitura/escrita/sobrescrita apenas no bucket de dados
gcloud storage buckets add-iam-policy-binding "gs://${P}-raw" \
  --member="serviceAccount:sa-ingestao@${P}.iam.gserviceaccount.com" \
  --role="roles/storage.objectUser"

# Dataform: leitura no bucket de dados (obrigatório para consultar Tabela Externa na bronze)
gcloud storage buckets add-iam-policy-binding "gs://${P}-raw" \
  --member="serviceAccount:sa-dataform@${P}.iam.gserviceaccount.com" \
  --role="roles/storage.objectViewer"

# Cloud Build: lê apenas o código-fonte enviado pelo --source e grava apenas no repo Docker
gcloud storage buckets add-iam-policy-binding "gs://run-sources-${P}-${REGION}" \
  --member="serviceAccount:sa-cloudbuild@${P}.iam.gserviceaccount.com" \
  --role="roles/storage.objectViewer"

gcloud artifacts repositories add-iam-policy-binding cloud-run-source-deploy \
  --location="$REGION" \
  --member="serviceAccount:sa-cloudbuild@${P}.iam.gserviceaccount.com" \
  --role="roles/artifactregistry.writer"
```

### 4.3 Permissões em Nível de Dataset no BigQuery (via SQL DCL — 0 bytes cobrados)
- `roles/bigquery.dataEditor`: leitura, criação e atualização de tabelas/views restrita aos 4 schemas.

```bash
for ds in bronze silver gold dataform_assertions; do
  bq query --project_id="$P" --use_legacy_sql=false \
    "GRANT \`roles/bigquery.dataEditor\` ON SCHEMA \`${P}.${ds}\` TO \"serviceAccount:sa-dataform@${P}.iam.gserviceaccount.com\";"
done
```

### 4.4 Vínculos `actAs` e `TokenCreator` entre Serviços
- Permite ao `Dataform Service Agent` personificar `sa-dataform` (*Strict Act-As*) e ao `sa-workflows` disparar execuções associadas a `sa-dataform` (e `sa-ingestao` caso use overrides).

```bash
DATAFORM_AGENT="service-${PROJECT_NUMBER}@gcp-sa-dataform.iam.gserviceaccount.com"

for role in roles/iam.serviceAccountTokenCreator roles/iam.serviceAccountUser; do
  gcloud iam service-accounts add-iam-policy-binding "sa-dataform@${P}.iam.gserviceaccount.com" \
    --member="serviceAccount:${DATAFORM_AGENT}" \
    --role="$role"
done

for target_sa in sa-dataform sa-ingestao; do
  gcloud iam service-accounts add-iam-policy-binding "${target_sa}@${P}.iam.gserviceaccount.com" \
    --member="serviceAccount:sa-workflows@${P}.iam.gserviceaccount.com" \
    --role="roles/iam.serviceAccountUser"
done
```

### 4.5 Permissão Pendente para o 1º Deploy do Cloud Run Job
Assim que o job `ingestao-yellow` for criado no primeiro `gcloud run jobs deploy`, aplicar sobre o recurso do Job:

```bash
# Sem overrides de argumentos no cron:
for role in roles/run.invoker roles/run.viewer; do
  gcloud run jobs add-iam-policy-binding ingestao-yellow \
    --region="$REGION" \
    --member="serviceAccount:sa-workflows@${P}.iam.gserviceaccount.com" \
    --role="$role"
done
# (Se o Workflow passar overrides de args/env, substituir roles/run.invoker por roles/run.jobsExecutorWithOverrides)
```
