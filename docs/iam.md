# Arquitetura & Requisição de Permissões Mínimas (IAM)

Pipeline batch serverless na GCP (`us-central1`) para ingestão e modelagem dos dados **NYC Yellow Taxi**, desenhado sob **Menor Privilégio (Least Privilege)**, **zero chaves JSON** e **zero papéis básicos (`Owner`/`Editor`/`Viewer`)**. Os comandos prontos para aplicar esta matriz via CLI estão em **[iam-gcloud.md](./iam-gcloud.md)**.

## 1. Resumo da Arquitetura

```text
Cloud Scheduler (cron OAuth) ──▶ Cloud Workflows ──(1)──▶ Cloud Run Job (Python) ──▶ Bucket GCS
                                       │                                                        │
                                      (2)                                                       ▼
                                       └──────────▶ Dataform ──▶ BigQuery (bronze → silver → gold) ──▶ Looker Studio
```

- **Ingestão (`Cloud Run Job`):** baixa os Parquets mensais da TLC e grava no GCS sem alterar o arquivo. Não acessa o BigQuery.
- **Transformação (`Dataform` + `BigQuery`):** carrega o GCS na `bronze` nativa via `LOAD DATA` (com o contrato de tipos no SQL), trata/deduplica na `silver` e agrega na `gold`.
- **Orquestração (`Scheduler` + `Workflows`):** dispara o Job e, após sucesso, invoca o Dataform. Logs vão automaticamente ao Cloud Logging.

---

## 2. Contas de Serviço do Pipeline (Runtime & Build)

| Conta de Serviço | Papel (`Role`) | Escopo Exato | Por que é o mínimo necessário |
|---|---|---|---|
| **`sa-ingestao`**<br/>*(Cloud Run Job)* | `roles/storage.objectUser` | Bucket `<PROJECT_ID>-raw` | Lista, cria e sobrescreve Parquets (idempotência) sem permissão de alterar IAM (`setIamPolicy`). |
| **`sa-ingestao`** | `roles/logging.logWriter` | Projeto | Permite à SA customizada registrar logs de execução no Cloud Logging. |
| **`sa-dataform`**<br/>*(Queries Dataform)* | `roles/bigquery.jobUser` | Projeto | Permite submeter jobs de query no projeto (sem acesso a dados por si só). |
| **`sa-dataform`** | `roles/storage.objectViewer` | Bucket `<PROJECT_ID>-raw` | Exigido pelo BigQuery para ler os arquivos Parquet no `LOAD DATA` da `bronze` (e o CSV das zonas na tabela externa). |
| **`sa-dataform`** | `roles/bigquery.dataEditor` | Datasets `bronze`, `silver`, `gold`, `dataform_assertions` | Cria/atualiza views, tabelas incrementais e assertions apenas nesses 4 datasets. |
| **Dataform Service Agent**<br/>*(`service-<NUM>@gcp-sa-dataform...`)* | `roles/iam.serviceAccountTokenCreator` + `roles/iam.serviceAccountUser` | Na SA `sa-dataform` | Exigência do *Strict Act-As* da Google para o motor do Dataform executar SQL como `sa-dataform`. |
| **`sa-workflows`**<br/>*(Orquestrador)* | `roles/run.jobsExecutorWithOverrides` + `roles/run.viewer` | Job `ingestao-yellow` | Dispara o Cloud Run Job (com ou sem overrides de período para backfill) e monitora o término da execução, sem poder editar ou excluir o Job. |
| **`sa-workflows`** | `roles/dataform.editor` | Repositório Dataform *(ou Projeto)* | Menor papel nativo que inclui `compilationResults.create` e `workflowInvocations.create`. |
| **`sa-workflows`** | `roles/iam.serviceAccountUser` | Nas SAs `sa-dataform` e `sa-ingestao` | Autoriza o Workflows a acionar execuções do Dataform e overrides do Cloud Run Job sob essas contas (`actAs`). |
| **`sa-workflows`** | `roles/logging.logWriter` | Projeto | Registra logs das etapas do Workflow no Cloud Logging. |
| **`sa-scheduler`**<br/>*(Cron)* | `roles/workflows.invoker` | Projeto | Permite apenas disparar o Workflow com token OAuth (`--oauth-service-account-email`; a API `workflowexecutions` recusa OIDC). Workflows não suporta escopo menor via CLI. |
| **`sa-cloudbuild`**<br/>*(Build `--source`)* | `roles/storage.objectViewer` | Bucket `run-sources-<PROJECT_ID>-us-central1` | Lê apenas o pacote de código-fonte enviado no deploy (zero acesso ao bucket de dados!). |
| **`sa-cloudbuild`** | `roles/artifactregistry.writer` | Repo `cloud-run-source-deploy` | Publica a imagem Docker compilada apenas neste repositório. |
| **`sa-cloudbuild`** | `roles/logging.logWriter` | Projeto | Grava os logs de compilação da imagem. |

---

## 3. Permissões Solicitadas para o Desenvolvedor (`<USER_EMAIL>`)

Permissões estritamente operacionais para realizar deploy e validação, **sem `setIamPolicy`** (impede alterar permissões ou criar contas):

| Papel (`Role`) | Escopo Exato | Finalidade |
|---|---|---|
| `roles/serviceusage.serviceUsageConsumer` | Projeto | Usar APIs já habilitadas pelo administrador via `gcloud` CLI. |
| `roles/run.developer` + `roles/run.sourceDeveloper` | Projeto | Criar/atualizar o Cloud Run Job e acionar build `--source` (sem poder alterar IAM). |
| `roles/workflows.editor` + `roles/cloudscheduler.admin` | Projeto | Publicar o YAML do Workflow e configurar o agendamento cron. |
| `roles/dataform.editor` | Projeto / Repositório | Configurar e executar o repositório Dataform (sem poder deletar/alterar IAM). |
| `roles/bigquery.jobUser` + `roles/logging.viewer` | Projeto | Rodar consultas de validação e inspecionar logs de execução/erro. |
| `roles/bigquery.dataEditor` | Datasets `bronze`, `silver`, `gold`, `dataform_assertions` | Validar tabelas e conectar o Looker Studio na camada `gold`. |
| `roles/storage.objectUser` | Buckets `<PROJECT_ID>-raw` e `run-sources-...` | Enviar pacote de build `--source` e inspecionar arquivos ingeridos. |
| `roles/artifactregistry.reader` | Repo `cloud-run-source-deploy` | Conferir imagens geradas pelos deploys. |
| `roles/iam.serviceAccountUser` | Nas 5 SAs da Seção 2 | Anexar cada Service Account ao respectivo serviço durante o deploy (`actAs`). |

---

## 4. Salvaguardas Aplicadas
- **Zero chaves estáticas (`.json`):** autenticação apenas via OIDC interno, Metadata Server e Service Account Impersonation.
- **Sem Compute Default SA:** API do Compute Engine mantida desativada para evitar conta padrão com `roles/editor`.
- **Trava financeira:** cota dura de consulta no BigQuery limitada a **50 GiB/dia** + retenção máxima de 2 imagens no Artifact Registry (< 0,5 GiB grátis).
