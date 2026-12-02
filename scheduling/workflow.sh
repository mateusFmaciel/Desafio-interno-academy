#!/usr/bin/env bash
# Deploy do Cloud Workflows pipeline-yellow (scheduling/pipeline.yaml), rodando sob a sa-workflows.
#
# Uso:  GCP_PROJECT=<projeto> bash scheduling/workflow.sh
# Git Bash no Windows: GCLOUD="$LOCALAPPDATA/Google/Cloud SDK/google-cloud-sdk/bin/gcloud.cmd"
# PowerShell (equivalente): gcloud workflows deploy pipeline-yellow --location=us-central1 `
#   --source=scheduling/pipeline.yaml --service-account=sa-workflows@<projeto>.iam.gserviceaccount.com `
#   --env-vars-file=<arquivo com as 4 variáveis abaixo>
#
# Nenhum nome fica no YAML: o Workflow lê estas variáveis com sys.get_env(). Os padrões
# seguem docs/arquitetura.md (seção 3) e qualquer um pode ser sobrescrito pelo ambiente.
set -euo pipefail

: "${GCP_PROJECT:?defina GCP_PROJECT}"
REGIAO="${GCP_REGION:-us-central1}"
WORKFLOW="${WORKFLOW_NAME:-pipeline-yellow}"
WORKFLOW_SA="${WORKFLOW_SA:-sa-workflows@${GCP_PROJECT}.iam.gserviceaccount.com}"
JOB="${JOB_NAME:-ingestao-yellow}"
REPO="${DATAFORM_REPO:-nyc-taxi-dataform}"
DATAFORM_SA="${DATAFORM_SA:-sa-dataform@${GCP_PROJECT}.iam.gserviceaccount.com}"
BUCKET="${GCS_BUCKET:-${GCP_PROJECT}-raw}"
GCLOUD="${GCLOUD:-gcloud}"

pasta="$(cd "$(dirname "$0")" && pwd)"
# Variáveis por arquivo: no Windows, o gcloud.cmd passa pelo cmd.exe, que quebra a lista
# "A=1,B=2" de --set-env-vars na vírgula.
variaveis="$(mktemp)"
trap 'rm -f "$variaveis"' EXIT
cat > "$variaveis" <<VARIAVEIS
JOB_INGESTAO: "${JOB}"
DATAFORM_REPO: "${REPO}"
DATAFORM_SA: "${DATAFORM_SA}"
GCS_BUCKET: "${BUCKET}"
VARIAVEIS

caminho() { if command -v cygpath >/dev/null; then cygpath -w "$1"; else echo "$1"; fi; }

"$GCLOUD" workflows deploy "$WORKFLOW" \
  --project="$GCP_PROJECT" \
  --location="$REGIAO" \
  --source="$(caminho "$pasta/pipeline.yaml")" \
  --service-account="$WORKFLOW_SA" \
  --env-vars-file="$(caminho "$variaveis")" \
  --call-log-level=log-errors-only
