---
paths:
  - "scheduling/**"
  - "infra/**"
  - "**/Dockerfile"
  - "**/cloudbuild*.yaml"
  - ".github/**"
---

# Infraestrutura GCP, IAM e Deploy

- **Configuração:** projeto, região (`us-central1`) e nomes de recursos vêm exclusivamente de variáveis de ambiente (`.env` / `.env.example`), nunca fixos no código. Nomes em `docs/claude/arquitetura.md` (seção 3).
- **Ambiente dev já provisionado:** o projeto `nyc-taxi-lab-dev`, as APIs, a cota, os buckets, os datasets e as 6 SAs existem e foram testados. **Não rode setup nem crie recursos base de novo.** Trabalhe no perfil `gcloud` `eu-restrito` (impersona `sa-dev-simulacao`). O `admin-pessoal` fica só para bindings de IAM, feitos pelo usuário (`docs/claude/iam-ambiente-simulado-dev.md`).
- **CI (GitHub Actions):** sem credenciais da GCP. Só `uv sync --locked`, `ruff` e `pytest`.
- **Segurança de Credenciais (Zero Chave JSON):**
  - Proibido criar chaves JSON de Service Account (`iam service-accounts keys create`) ou usar `roles/owner`, `roles/editor`, `roles/viewer` ou a Compute Engine Default Service Account.
  - Em desenvolvimento/teste local, autentique via impersonation (`gcloud auth application-default login --impersonate-service-account=...` e/ou perfil `gcloud` com `auth/impersonate_service_account`).
- **Service Accounts com Menor Privilégio (Nível 1 + Build — validado pelo `iam-reviewer`):**
  - `sa-ingestao` (Cloud Run Job): `roles/storage.objectUser` (apenas no bucket de dados; permite criar/listar/sobrescrever sem `setIamPolicy`) + `roles/logging.logWriter` (projeto).
  - `sa-dataform` (Custom SA do Dataform): `roles/bigquery.jobUser` (projeto) + `roles/storage.objectViewer` (no bucket de dados, obrigatório para ler a Tabela Externa `bronze`) + `roles/bigquery.dataEditor` (nos datasets `bronze`, `silver`, `gold`, `dataform_assertions`). O `Dataform Service Agent` (`service-<NUM>@gcp-sa-dataform...`) precisa de `roles/iam.serviceAccountTokenCreator` e `roles/iam.serviceAccountUser` sobre a `sa-dataform` (materializar antes com `gcloud beta services identity create --service=dataform.googleapis.com`).
  - `sa-workflows` (Cloud Workflows): `roles/run.invoker` + `roles/run.viewer` no Job `ingestao-yellow` (ou `roles/run.jobsExecutorWithOverrides` + `roles/run.viewer` se usar overrides, sem `run.developer`) + `roles/dataform.editor` (no repositório Dataform, ou projeto até o repo existir) + `roles/logging.logWriter` (projeto) + `roles/iam.serviceAccountUser` sobre `sa-dataform` (e sobre `sa-ingestao` apenas se usar overrides).
  - `sa-scheduler` (Cloud Scheduler): `roles/workflows.invoker` (nível de projeto — Workflows não aceita binding por recurso via CLI).
  - `sa-cloudbuild` (Build de imagem): **não** usar `roles/run.builder` no projeto (vaza `storage.objects.get` em todos os buckets!); usar apenas `roles/logging.logWriter` (projeto) + `roles/storage.objectViewer` (no bucket `run-sources-<proj>-<regiao>`) + `roles/artifactregistry.writer` (no repo `cloud-run-source-deploy`).
- **Controle de Custo em Containers:** use imagem base `python:3.12-slim` e mantenha Cleanup Policy no Artifact Registry retendo apenas as 2 últimas imagens (abaixo da cota grátis de 0,5 GiB).
- **Execução de Comandos GCP:** **qualquer** comando `gcloud`, `bq` ou `gsutil` (inclusive leitura) exige autorização explícita do usuário antes de rodar. Deploy pelo comando `/deploy`.
- **Orquestração:** Cloud Workflows executa sequencialmente (1) Cloud Run Job aguardando conclusão e (2) compilação + invocação do Dataform, com `try`/`retry`. Cloud Scheduler usa cron com fuso `America/Sao_Paulo`.
