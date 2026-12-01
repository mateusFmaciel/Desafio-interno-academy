# Requisição de Infraestrutura Base e Permissões Mínimas (IAM) — Pipeline NYC Yellow Taxi

Documento de solicitação para o Administrador do projeto corporativo na Google Cloud Platform (`us-central1`).

A arquitetura segue o princípio do **Menor Privilégio (Least Privilege)**:
- **Zero chaves estáticas (`.json`)** de Service Account (uso exclusivo de identidades anexadas, OIDC e Service Account Impersonation).
- **Zero papéis básicos amplos** (`roles/owner`, `roles/editor`, `roles/viewer`).
- **Isolamento por etapa e por recurso:** cada componente possui sua própria Service Account restrita apenas aos buckets, datasets ou repositórios estritamente necessários.

---

## 1. Visão Geral do Pipeline por Etapa

```mermaid
flowchart LR
  S["1. Cloud Scheduler<br/>(sa-scheduler)"] -->|OIDC| W["2. Cloud Workflows<br/>(sa-workflows)"]
  W -->|Executa e aguarda| R["3. Cloud Run Job<br/>(sa-ingestao)"]
  R -->|Parquet + CSV| G[("Bucket GCS Raw")]
  W -->|Compila main interna e invoca| D["4. Dataform + BigQuery<br/>(sa-dataform)"]
  G -->|Somente leitura| D
  D -->|Tabelas agregadas Gold| L["5. Looker Studio<br/>(Conta do Dev)"]
```

- **Build & Deploy Contínuo (GitHub → Cloud Run Job):** Pull Requests rodam lint e testes unitários isolados no GitHub Actions (sem tocar na GCP). Push/merge na branch `main` aciona um Trigger do **Cloud Build** (`sa-cloudbuild`), que compila a imagem Docker no **Artifact Registry** e atualiza o **Cloud Run Job**.
- **Versionamento SQL nativo:** o **Dataform** utiliza seu próprio repositório Git interno na GCP (sem conexão externa com GitHub, eliminando necessidade de Secret Manager ou tokens externos).

---

## 2. Por Que Existem 5 Service Accounts e o Que Cada Uma Precisa

### 2.1 `sa-ingestao` — Execução do Cloud Run Job (`ingestao-yellow`)
Responsável exclusivamente por baixar os arquivos mensais Parquet e o CSV de zonas da fonte pública (TLC) e gravá-los particionados no Cloud Storage. Não possui nenhum acesso ao BigQuery.

| Papel (`Role`) | Escopo | Justificativa Técnica |
|---|---|---|
| `roles/storage.objectUser` | Bucket `<PROJECT_ID>-raw` | Precisa consultar se cada arquivo já existe no bucket (`storage.objects.get`/`list`, garantindo idempotência sem rebaixar meses já processados) e gravar/sobrescreve objetos (`create`/`delete`), sem permissão de alterar políticas IAM (`setIamPolicy`). *(Nota: `objectCreator` isolado falharia por não permitir `objects.get`.)* |
| `roles/logging.logWriter` | Projeto | Permite enviar os eventos estruturados JSON (`stdout`/`stderr`) do container Python ao Cloud Logging. |

---

### 2.2 `sa-dataform` (+ Agente Nativo do Dataform) — Transformações SQL no BigQuery
Responsável por carregar os arquivos brutos na camada `bronze` (`LOAD DATA`), aplicar deduplicação e regras de negócio na `silver`, gerar agregações na `gold` e validar *assertions* de qualidade.

| Identidade | Papel (`Role`) | Escopo | Justificativa Técnica |
|---|---|---|---|
| `sa-dataform` | `roles/storage.objectViewer` | Bucket `<PROJECT_ID>-raw` | Somente leitura dos arquivos Parquet e do CSV de zonas durante o `LOAD DATA` da camada `bronze` (sem poder alterar ou apagar arquivos brutos). |
| `sa-dataform` | `roles/bigquery.jobUser` | Projeto | Autoriza submeter jobs de carga e consulta no BigQuery (não concede leitura nem escrita em dados por si só). |
| `sa-dataform` | `roles/bigquery.dataEditor` | Datasets `bronze`, `silver`, `gold`, `dataform_assertions` | Cria e atualiza tabelas particionadas e views de qualidade estritamente dentro dos 4 datasets do pipeline. |
| `service-<PROJECT_NUMBER>@gcp-sa-dataform.iam.gserviceaccount.com` *(Agente Nativo)* | `roles/iam.serviceAccountTokenCreator` + `roles/iam.serviceAccountUser` | Sobre a SA `sa-dataform` | Exigência obrigatória do modo *Strict Act-As* da GCP para que o motor gerenciado do Dataform possa personificar a `sa-dataform` ao executar queries no BigQuery. |

---

### 2.3 `sa-workflows` — Orquestração Serverless (Cloud Workflows)
Coordena a ordem de execução e os *retries*: inicia o Cloud Run Job, aguarda o término com sucesso e só então aciona a compilação e execução do Dataform. Não lê arquivos do bucket nem tabelas do BigQuery.

| Papel (`Role`) | Escopo | Justificativa Técnica |
|---|---|---|
| `roles/run.jobsExecutorWithOverrides` + `roles/run.viewer` | Job `ingestao-yellow` *(ou Projeto antes do 1º deploy)* | `jobsExecutorWithOverrides` inicia o Job tanto no modo agendado padrão (`run.jobs.run`) quanto em backfills parametrizados via `containerOverrides` (`run.jobs.runWithOverrides`), e `run.viewer` consulta o status até concluir (`run.executions.get`), sem poder editar ou excluir o Job. |
| `roles/dataform.editor` | Repositório `nyc-taxi-dataform` *(ou Projeto)* | Menor papel predefinido que inclui `compilationResults.create` (compilar a `main` interna do Dataform) e `workflowInvocations.create` (executar o grafo SQL). |
| `roles/iam.serviceAccountUser` | Sobre as SAs `sa-dataform` e `sa-ingestao` | Autoriza o Workflows a disparar o Dataform sob a `sa-dataform` e o Cloud Run Job com overrides de período sob a `sa-ingestao` (`actAs`). |
| `roles/logging.logWriter` | Projeto | Registra o histórico de passos, esperas e tentativas da orquestração no Cloud Logging. |

---

### 2.4 `sa-scheduler` — Agendamento Cron (Cloud Scheduler)
Responsável apenas pelo disparo periódico autenticado via token OIDC interno.

| Papel (`Role`) | Escopo | Justificativa Técnica |
|---|---|---|
| `roles/workflows.invoker` | Workflow *(ou Projeto)* | Concede exclusivamente o direito de iniciar a execução do Cloud Workflows, sem acesso a nenhum outro recurso. |

---

### 2.5 `sa-cloudbuild` — Build da Imagem Docker e Deploy Contínuo (Cloud Build)
Empacota o `Dockerfile` no Artifact Registry e, quando acionada pelo Trigger da branch `main` do GitHub, atualiza a revisão do Cloud Run Job. Fica completamente isolada do bucket de dados `<PROJECT_ID>-raw`.

| Papel (`Role`) | Escopo | Justificativa Técnica |
|---|---|---|
| `roles/storage.objectViewer` | Bucket `run-sources-<PROJECT_ID>-us-central1` | Lê apenas o pacote temporário de código-fonte enviado para compilação (zero acesso ao bucket de dados brutos). |
| `roles/artifactregistry.writer` | Repo `cloud-run-source-deploy` | Publica novas versões da imagem Docker exclusivamente neste repositório. |
| `roles/logging.logWriter` | Projeto | Grava os logs de compilação diretamente no Cloud Logging (`CLOUD_LOGGING_ONLY`), evitando criar ou liberar buckets extras de log. |
| `roles/run.developer` | Job `ingestao-yellow` *(ou Projeto)* | Permite ao Trigger automático da branch `main` atualizar a imagem do Cloud Run Job após o build. |
| `roles/iam.serviceAccountUser` | Sobre a SA `sa-ingestao` | Obrigatório para manter a identidade de runtime `sa-ingestao` associada ao Cloud Run Job ao publicar nova revisão. |

---

## 3. Permissões Operacionais Solicitadas para o Desenvolvedor (`<DEV_EMAIL>`)

Permissões para implantar, testar, auditar custos e conectar o painel analítico, **sem `setIamPolicy`** (sem poder criar contas nem alterar permissões IAM):

| Papel (`Role`) | Escopo | Justificativa Técnica |
|---|---|---|
| `roles/serviceusage.serviceUsageConsumer` | Projeto | Utilizar comandos `gcloud` e `bq` consumindo as APIs já habilitadas no projeto. |
| `roles/cloudbuild.builds.editor` | Projeto | Submeter builds (`gcloud builds submit`) e configurar o Trigger da branch `main` conectado ao GitHub. |
| `roles/artifactregistry.reader` | Repo `cloud-run-source-deploy` | Inspecionar imagens compiladas e referenciá-las na implantação do Cloud Run Job. |
| `roles/run.developer` | Projeto | Criar, atualizar e executar manualmente (`execute`) o Cloud Run Job `ingestao-yellow`. |
| `roles/storage.objectUser` | Buckets `<PROJECT_ID>-raw` e `run-sources-<PROJECT_ID>-us-central1` | Enviar pacote de código-fonte ao bucket de staging durante builds manuais e inspecionar os Parquets ingeridos no bucket Raw. |
| `roles/bigquery.jobUser` | Projeto | Rodar estimativas prévias de custo (`--dry_run`), auditorias de contagem e consultas do Looker Studio. |
| `roles/bigquery.dataEditor` | Datasets `bronze`, `silver`, `gold`, `dataform_assertions` | Validar transformações SQL e conectar o painel do Looker Studio às tabelas agregadas da camada `gold`. |
| `roles/dataform.editor` | Repositório `nyc-taxi-dataform` *(ou Projeto)* | Desenvolver e commitar os scripts `.sqlx` no Git interno do Dataform *(como o Admin já cria o repositório vazio abaixo, não é necessário conceder `dataform.admin`)*. |
| `roles/workflows.editor` | Projeto | Publicar e testar manualmente o arquivo de orquestração no Cloud Workflows. |
| `roles/cloudscheduler.admin` | Projeto | Configurar e testar o job cron OIDC *(a GCP não possui um papel intermediário `cloudscheduler.editor`)*. |
| `roles/logging.viewer` | Projeto | Consultar logs estruturados de execução e diagnosticar falhas em todos os serviços. |
| `roles/iam.serviceAccountUser` | Sobre as **5 SAs da Seção 2** | Permitir anexar (`actAs`) cada Service Account ao seu respectivo recurso durante os deploys, sem acesso a outras contas do projeto. |
| *(Opcional)* `roles/iam.serviceAccountTokenCreator` | Apenas sobre `sa-ingestao` | Necessário apenas se desejar testar o código Python localmente via ADC (`--impersonate-service-account`) sem chave `.json`. |

---

## 4. Comandos `gcloud` / `bq` para Execução pelo Administrador

Os blocos abaixo estão ordenados para execução direta do início ao fim (criando primeiro as APIs, as 5 SAs e os recursos vazios para poder aplicar os vínculos IAM restritos a cada recurso).

### 4.1 Variáveis, APIs, Service Agent do Dataform e Trava de Cota (50 GiB/dia)

```bash
export PROJECT_ID="ID_DO_PROJETO_CORPORATIVO"
export REGION="us-central1"
export DEV_EMAIL="SEU_EMAIL_CORPORATIVO"

gcloud config set project "$PROJECT_ID"

# 1. Habilitar apenas as APIs necessárias ao pipeline (sem Compute Engine Default SA)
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

# 2. Provisionar imediatamente a identidade interna do Dataform
export PROJECT_NUMBER=$(gcloud projects describe "$PROJECT_ID" --format="value(projectNumber)")
gcloud beta services identity create --service=dataform.googleapis.com --project="$PROJECT_ID"

# 3. (Recomendado) Trava dura de segurança financeira no BigQuery: máx. 50 GiB/dia (51200 MiB)
gcloud alpha services quota update \
  --service=bigquery.googleapis.com \
  --consumer="projects/${PROJECT_ID}" \
  --metric=bigquery.googleapis.com/quota/query/usage \
  --unit="1/d/{project}" \
  --value=51200 \
  --force
```

### 4.2 Criação das 5 Service Accounts e Vínculo *Strict Act-As* do Dataform

```bash
gcloud iam service-accounts create sa-ingestao   --display-name="Runtime Cloud Run Job Ingestao"
gcloud iam service-accounts create sa-dataform   --display-name="Execucao SQL Dataform"
gcloud iam service-accounts create sa-workflows  --display-name="Orquestracao Cloud Workflows"
gcloud iam service-accounts create sa-scheduler  --display-name="Gatilho Cloud Scheduler"
gcloud iam service-accounts create sa-cloudbuild --display-name="Build e CD Cloud Run Job"

# Autorizar o Dataform Service Agent a personificar a sa-dataform (necessário antes de criar o repositório Dataform)
DATAFORM_AGENT="service-${PROJECT_NUMBER}@gcp-sa-dataform.iam.gserviceaccount.com"

for role in roles/iam.serviceAccountTokenCreator roles/iam.serviceAccountUser; do
  gcloud iam service-accounts add-iam-policy-binding "sa-dataform@${PROJECT_ID}.iam.gserviceaccount.com" \
    --member="serviceAccount:${DATAFORM_AGENT}" \
    --role="$role"
done
```

### 4.3 Criação dos Recursos Base Vazios (Buckets, Artifact Registry, Datasets e Dataform)

```bash
# 1. Buckets GCS (Uniform Bucket-Level Access e bloqueio público)
gcloud storage buckets create "gs://${PROJECT_ID}-raw" \
  --location="$REGION" \
  --uniform-bucket-level-access \
  --public-access-prevention

gcloud storage buckets create "gs://run-sources-${PROJECT_ID}-${REGION}" \
  --location="$REGION" \
  --uniform-bucket-level-access \
  --public-access-prevention

# 2. Repositório Docker no Artifact Registry + Política de retenção de apenas 2 versões (< 0,5 GiB grátis)
gcloud artifacts repositories create cloud-run-source-deploy \
  --repository-format=docker \
  --location="$REGION" \
  --description="Imagens do Cloud Run Job ingestao-yellow"

cat << 'EOF' > /tmp/ar-cleanup-policy.json
[
  {
    "name": "delete-old-images",
    "action": { "type": "Delete" },
    "condition": { "tagState": "ANY", "olderThan": "1d" }
  },
  {
    "name": "keep-2-most-recent",
    "action": { "type": "Keep" },
    "mostRecentVersions": { "keepCount": 2 }
  }
]
EOF

gcloud artifacts repositories set-cleanup-policies cloud-run-source-deploy \
  --location="$REGION" \
  --project="$PROJECT_ID" \
  --policy=/tmp/ar-cleanup-policy.json \
  --no-dry-run

rm -f /tmp/ar-cleanup-policy.json

# 3. Datasets Medallion + Assertions no BigQuery
for ds in bronze silver gold dataform_assertions; do
  bq --location="$REGION" mk --dataset "${PROJECT_ID}:${ds}"
done

# 4. Repositório vazio do Dataform (Git interno da GCP, vinculado à sa-dataform)
curl -s -X POST \
  -H "Authorization: Bearer $(gcloud auth print-access-token)" \
  -H "Content-Type: application/json" \
  "https://dataform.googleapis.com/v1/projects/${PROJECT_ID}/locations/${REGION}/repositories?repositoryId=nyc-taxi-dataform" \
  -d "{\"serviceAccount\": \"sa-dataform@${PROJECT_ID}.iam.gserviceaccount.com\"}"
```

### 4.4 Permissões das 5 Service Accounts do Pipeline

```bash
# --- Escopo de Projeto (apenas onde o GCP não possui escopo menor ou antes do 1º deploy do Job) ---
for sa in sa-ingestao sa-workflows sa-cloudbuild; do
  gcloud projects add-iam-policy-binding "$PROJECT_ID" \
    --member="serviceAccount:${sa}@${PROJECT_ID}.iam.gserviceaccount.com" \
    --role="roles/logging.logWriter"
done

gcloud projects add-iam-policy-binding "$PROJECT_ID" \
  --member="serviceAccount:sa-dataform@${PROJECT_ID}.iam.gserviceaccount.com" \
  --role="roles/bigquery.jobUser"

for role in roles/dataform.editor roles/run.jobsExecutorWithOverrides roles/run.viewer; do
  gcloud projects add-iam-policy-binding "$PROJECT_ID" \
    --member="serviceAccount:sa-workflows@${PROJECT_ID}.iam.gserviceaccount.com" \
    --role="$role"
done

gcloud projects add-iam-policy-binding "$PROJECT_ID" \
  --member="serviceAccount:sa-scheduler@${PROJECT_ID}.iam.gserviceaccount.com" \
  --role="roles/workflows.invoker"

gcloud projects add-iam-policy-binding "$PROJECT_ID" \
  --member="serviceAccount:sa-cloudbuild@${PROJECT_ID}.iam.gserviceaccount.com" \
  --role="roles/run.developer"

# --- Escopo de Buckets e Artifact Registry ---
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

# --- Escopo de Datasets no BigQuery ---
for ds in bronze silver gold dataform_assertions; do
  bq query --project_id="$PROJECT_ID" --use_legacy_sql=false \
    "GRANT \`roles/bigquery.dataEditor\` ON SCHEMA \`${PROJECT_ID}.${ds}\` TO \"serviceAccount:sa-dataform@${PROJECT_ID}.iam.gserviceaccount.com\";"
done

# --- Vínculos actAs entre Service Accounts ---
for target_sa in sa-dataform sa-ingestao; do
  gcloud iam service-accounts add-iam-policy-binding "${target_sa}@${PROJECT_ID}.iam.gserviceaccount.com" \
    --member="serviceAccount:sa-workflows@${PROJECT_ID}.iam.gserviceaccount.com" \
    --role="roles/iam.serviceAccountUser"
done

gcloud iam service-accounts add-iam-policy-binding "sa-ingestao@${PROJECT_ID}.iam.gserviceaccount.com" \
  --member="serviceAccount:sa-cloudbuild@${PROJECT_ID}.iam.gserviceaccount.com" \
  --role="roles/iam.serviceAccountUser"
```

### 4.5 Permissões Operacionais para o Desenvolvedor (`$DEV_EMAIL`)

```bash
# 1. Papéis operacionais em nível de Projeto (sem Owner/Editor e sem setIamPolicy)
for role in \
  roles/serviceusage.serviceUsageConsumer \
  roles/cloudbuild.builds.editor \
  roles/run.developer \
  roles/dataform.editor \
  roles/workflows.editor \
  roles/cloudscheduler.admin \
  roles/bigquery.jobUser \
  roles/logging.viewer; do
  gcloud projects add-iam-policy-binding "$PROJECT_ID" \
    --member="user:${DEV_EMAIL}" \
    --role="$role"
done

# 2. Acesso aos 2 Buckets e leitura no Repositório Docker
for bkt in "${PROJECT_ID}-raw" "run-sources-${PROJECT_ID}-${REGION}"; do
  gcloud storage buckets add-iam-policy-binding "gs://${bkt}" \
    --member="user:${DEV_EMAIL}" \
    --role="roles/storage.objectUser"
done

gcloud artifacts repositories add-iam-policy-binding cloud-run-source-deploy \
  --location="$REGION" \
  --member="user:${DEV_EMAIL}" \
  --role="roles/artifactregistry.reader"

# 3. Edição nos 4 Datasets do BigQuery (desenvolvimento + conexão Looker Studio na gold)
for ds in bronze silver gold dataform_assertions; do
  bq query --project_id="$PROJECT_ID" --use_legacy_sql=false \
    "GRANT \`roles/bigquery.dataEditor\` ON SCHEMA \`${PROJECT_ID}.${ds}\` TO \"user:${DEV_EMAIL}\";"
done

# 4. Permissão actAs restrita apenas às 5 Service Accounts do pipeline
for sa in sa-ingestao sa-dataform sa-workflows sa-scheduler sa-cloudbuild; do
  gcloud iam service-accounts add-iam-policy-binding "${sa}@${PROJECT_ID}.iam.gserviceaccount.com" \
    --member="user:${DEV_EMAIL}" \
    --role="roles/iam.serviceAccountUser"
done

# 5. (Opcional) Impersonation apenas na sa-ingestao para testes locais via ADC sem chave JSON
gcloud iam service-accounts add-iam-policy-binding "sa-ingestao@${PROJECT_ID}.iam.gserviceaccount.com" \
  --member="user:${DEV_EMAIL}" \
  --role="roles/iam.serviceAccountTokenCreator"
```

