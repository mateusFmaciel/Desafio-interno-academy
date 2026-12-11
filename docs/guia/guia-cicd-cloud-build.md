# Guia de Configuração de CI/CD (`lab-da-academy`)

Passo a passo completo para configurar o **CD no Cloud Build**, conectar o **GitHub** e ativar a **política de retenção no Artifact Registry** (`mateus-docker`).

---

## 1. Visão Geral (CI × CD)

- **CI (já ativo no GitHub Actions — `.github/workflows/ci.yml`):**
  - Roda em todo Pull Request e em todo push na `main`, **sem credenciais da GCP**.
  - Executa `uv sync --locked`, `uv run ruff check .`, `uv run ruff format --check .` e `uv run pytest`.
- **CD (Cloud Build dentro da GCP — `cloudbuild.yaml`):**
  - Roda sob **`sa-cloudbuild-mateus@lab-da-academy.iam.gserviceaccount.com`** (zero chave JSON).
  - Constrói a imagem Docker, publica no `mateus-docker` e atualiza o Cloud Run Job `mateus-ingestao-yellow` mantendo a `sa-ingestao-mateus`.

---

## 2. Roteiro para o Admin (GCP)

> **Sobre o `cleanup.json` e o `pytest`:** o teste de segurança (`tests/test_orquestracao.py`) checa `.json` apenas dentro dos scripts de deploy em `scheduling/`, então um `cleanup.json` não quebraria o `pytest`. Ainda assim, como é um arquivo descartável de configuração única, o ideal é criá-lo em `/tmp/` (Linux/Cloud Shell) ou `$env:TEMP\` (Windows) e não versioná-lo no Git.

### Passo A · Ativar retenção de 2 imagens no Artifact Registry (`mateus-docker`)

Protege tags de versão (`v1`, `v2`...) para rollback instantâneo e mantém no máximo as **2 imagens mais recentes** geradas pelo CD (mantendo o repositório dentro dos 500 MB gratuitos).

```bash
cat <<'EOF' > /tmp/cleanup.json
[
  {
    "name": "proteger-tags-v",
    "action": { "type": "Keep" },
    "condition": { "tagState": "TAGGED", "tagPrefixes": ["v"] }
  },
  {
    "name": "manter-2-recentes",
    "action": { "type": "Keep" },
    "mostRecentVersions": { "keepCount": 2 }
  },
  {
    "name": "limpar-antigas",
    "action": { "type": "Delete" },
    "condition": { "olderThan": "1d" }
  }
]
EOF

gcloud artifacts repositories set-cleanup-policies mateus-docker \
  --project=lab-da-academy \
  --location=us-central1 \
  --policy=/tmp/cleanup.json \
  --no-dry-run
```

Conferir se aplicou:

```bash
gcloud artifacts repositories describe mateus-docker \
  --project=lab-da-academy \
  --location=us-central1 \
  --format="yaml(cleanupPolicies,cleanupPolicyDryRun)"
```

---

### Passo B · Conectar o GitHub ao Cloud Build (2ª geração)

1. **Criar a conexão GitHub na região `us-central1`:**
   ```bash
   gcloud builds connections create github conexao-github-mateus \
     --project=lab-da-academy \
     --region=us-central1
   ```
2. **Autorizar no GitHub (feito junto com o dono do repositório):**
   - O comando acima (ou `gcloud builds connections describe conexao-github-mateus --project=lab-da-academy --region=us-central1`) exibe uma URL de autorização (`actionUri`).
   - O dono do repositório no GitHub abre essa URL e aprova o aplicativo **Google Cloud Build** para o repositório `Desafio-interno-academy`.
3. **Vincular o repositório à conexão:**
   ```bash
   gcloud builds repositories create desafio-interno-academy \
     --project=lab-da-academy \
     --region=us-central1 \
     --connection=conexao-github-mateus \
     --remote-uri="https://github.com/<USUARIO_GITHUB>/Desafio-interno-academy.git"
   ```
   *(Alternativa pelo Console: **Cloud Build → Repositórios → Vincular repositório → GitHub**, que abre o fluxo de autorização direto na tela.)*

---

### Passo C · Criar o Trigger (Gatilho) de CD

Ajuste `--branch-pattern` para a branch desejada (`^main$` ou `^deploy/lab-da-academy$`):

```bash
gcloud builds triggers create github \
  --name="cd-mateus-ingestao" \
  --project=lab-da-academy \
  --region=us-central1 \
  --repository="projects/lab-da-academy/locations/us-central1/connections/conexao-github-mateus/repositories/desafio-interno-academy" \
  --branch-pattern="^main$" \
  --build-config="cloudbuild.yaml" \
  --included-files="ingestion/**,Dockerfile,pyproject.toml,uv.lock" \
  --substitutions="_TAG=\$SHORT_SHA" \
  --service-account="projects/lab-da-academy/serviceAccounts/sa-cloudbuild-mateus@lab-da-academy.iam.gserviceaccount.com"
```

---

## 3. O que fica no Repositório (`cloudbuild.yaml`)

Arquivo `cloudbuild.yaml` na raiz do projeto:

```yaml
substitutions:
  _TAG: "manual"
  _REGION: "us-central1"
  _REPO: "mateus-docker"
  _JOB: "mateus-ingestao-yellow"
  _IMAGE_NAME: "ingestao-yellow"

steps:
  - name: "gcr.io/cloud-builders/docker"
    args:
      - "build"
      - "-t"
      - "${_REGION}-docker.pkg.dev/$PROJECT_ID/${_REPO}/${_IMAGE_NAME}:${_TAG}"
      - "."

  - name: "gcr.io/cloud-builders/docker"
    args:
      - "push"
      - "${_REGION}-docker.pkg.dev/$PROJECT_ID/${_REPO}/${_IMAGE_NAME}:${_TAG}"

  - name: "gcr.io/google.com/cloudsdktool/cloud-sdk"
    entrypoint: "gcloud"
    args:
      - "run"
      - "jobs"
      - "update"
      - "${_JOB}"
      - "--image=${_REGION}-docker.pkg.dev/$PROJECT_ID/${_REPO}/${_IMAGE_NAME}:${_TAG}"
      - "--region=${_REGION}"

options:
  logging: CLOUD_LOGGING_ONLY
```

---

## 4. Como Testar e Validar

1. **Teste manual antes do Trigger (pela sua conta):**
   ```powershell
   gcloud builds submit --project=lab-da-academy --region=us-central1 `
     --config=cloudbuild.yaml `
     --gcs-source-staging-dir=gs://lab-da-academy-mateus-build/source `
     --service-account="projects/lab-da-academy/serviceAccounts/sa-cloudbuild-mateus@lab-da-academy.iam.gserviceaccount.com" `
     .
   ```
2. **Teste automático pelo Trigger:**
   - Faça um commit alterando um arquivo em `ingestion/` e dê `git push` na branch configurada.
   - Confira em **Cloud Build → Histórico** e valide a imagem ativa no Job:
     ```powershell
     gcloud run jobs describe mateus-ingestao-yellow `
       --project=lab-da-academy --region=us-central1 `
       --format="value(spec.template.spec.template.spec.containers[0].image)"
     ```
3. **Se precisar voltar para `:v1`:** siga o guia [rollback.md](rollback.md).
