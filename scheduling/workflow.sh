#!/usr/bin/env bash
# Deploy do Cloud Workflows pipeline-yellow (scheduling/pipeline.yaml), rodando sob a sa-workflows.
#
# Uso:  GCP_PROJECT=<projeto> bash scheduling/workflow.sh
# Git Bash no Windows: GCLOUD="$LOCALAPPDATA/Google/Cloud SDK/google-cloud-sdk/bin/gcloud.cmd"
# PowerShell (equivalente): gcloud workflows deploy mateus-pipeline-yellow --location=us-central1 `
#   --source=scheduling/pipeline.yaml --service-account=sa-workflows-mateus@<projeto>.iam.gserviceaccount.com `
#   --env-vars-file=<arquivo com as 5 variáveis abaixo> --call-log-level=log-none
#
# Nenhum nome fica no YAML: o Workflow lê estas variáveis com sys.get_env(). Os padrões
# seguem docs/arquitetura.md (seção 3) e qualquer um pode ser sobrescrito pelo ambiente.
set -euo pipefail

: "${GCP_PROJECT:?defina GCP_PROJECT}"
REGIAO="${GCP_REGION:-us-central1}"
# Padrões = produção do lab-da-academy (prefixo mateus), conferida em 2026-12-06.
WORKFLOW="${WORKFLOW_NAME:-mateus-pipeline-yellow}"
WORKFLOW_SA="${WORKFLOW_SA:-sa-workflows-mateus@${GCP_PROJECT}.iam.gserviceaccount.com}"
JOB="${JOB_NAME:-mateus-ingestao-yellow}"
REPO="${DATAFORM_REPO:-nyc-taxi-dataform-mateus}"
DATAFORM_SA="${DATAFORM_SA:-sa-dataform-mateus@${GCP_PROJECT}.iam.gserviceaccount.com}"
BUCKET="${GCS_BUCKET:-${GCP_PROJECT}-mateus-raw}"
# Ponto de partida do agendado enquanto o workspace estado-scheduler não tem o arquivo de watermark:
# o 1º mês que o cron procura é o seguinte a este.
WATERMARK_INICIAL="${WATERMARK_INICIAL:-2026-09}"
[[ "$WATERMARK_INICIAL" =~ ^[0-9]{4}-(0[1-9]|1[0-2])$ ]] || {
  echo "WATERMARK_INICIAL inválido (use AAAA-MM): $WATERMARK_INICIAL" >&2
  exit 1
}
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
WATERMARK_INICIAL: "${WATERMARK_INICIAL}"
VARIAVEIS

caminho() { if command -v cygpath >/dev/null; then cygpath -w "$1"; else echo "$1"; fi; }

"$GCLOUD" workflows deploy "$WORKFLOW" \
  --project="$GCP_PROJECT" \
  --location="$REGIAO" \
  --source="$(caminho "$pasta/pipeline.yaml")" \
  --service-account="$WORKFLOW_SA" \
  --env-vars-file="$(caminho "$variaveis")" \
  --call-log-level=log-none
# log-none e o log_noop do pipeline.yaml: a sa-workflows-mateus ainda não tem
# roles/logging.logWriter. Com o papel concedido, voltar a log-errors-only junto com o sys.log.
