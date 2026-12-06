#!/usr/bin/env bash
# Cria ou atualiza o Cloud Scheduler pipeline-yellow-cron (passo 12): dispara o Workflow
# pipeline-yellow com entrada {} uma vez por semana. O Workflow faz o catch-up pelo watermark:
# confere na TLC os meses seguintes ao último processado e roda só o lote novo (sem mês
# novo, encerra antes do job e do Dataform).
#
# Uso:  GCP_PROJECT=<projeto> bash scheduling/scheduler.sh          (cria/atualiza, ativo)
#       PAUSADO=1 GCP_PROJECT=<projeto> bash scheduling/scheduler.sh (cria/atualiza e pausa)
# Git Bash no Windows: GCLOUD="$LOCALAPPDATA/Google/Cloud SDK/google-cloud-sdk/bin/gcloud.cmd"
# PowerShell (equivalente): gcloud scheduler jobs create http mateus-pipeline-yellow-cron `
#   --location=us-central1 --schedule="0 6 * * 1" --time-zone=America/Sao_Paulo `
#   --uri=<URI abaixo> --http-method=POST --message-body-from-file=<arquivo com o corpo> `
#   --oauth-service-account-email=sa-scheduler-mateus@<projeto>.iam.gserviceaccount.com
#
# Autenticação: OAuth (--oauth-service-account-email). As APIs *.googleapis.com, como a
# workflowexecutions, recusam token OIDC com 401 (memoria/aprendizados.md).
set -euo pipefail

: "${GCP_PROJECT:?defina GCP_PROJECT}"
REGIAO="${GCP_REGION:-us-central1}"
# Padrões = produção do lab-da-academy (prefixo mateus), conferida em 2026-12-06.
WORKFLOW="${WORKFLOW_NAME:-mateus-pipeline-yellow}"
CRON_JOB="${SCHEDULER_JOB:-mateus-pipeline-yellow-cron}"
SCHEDULER_SA="${SCHEDULER_SA:-sa-scheduler-mateus@${GCP_PROJECT}.iam.gserviceaccount.com}"
# Segunda-feira, 6h em São Paulo. Uma publicação atrasada da TLC entra na semana seguinte:
# o watermark só avança depois do Dataform em SUCCEEDED.
AGENDA="${SCHEDULER_CRON:-0 6 * * 1}"
GCLOUD="${GCLOUD:-gcloud}"

URI="https://workflowexecutions.googleapis.com/v1/projects/${GCP_PROJECT}/locations/${REGIAO}/workflows/${WORKFLOW}/executions"

# Corpo por arquivo: no Windows, o cmd.exe estraga aspas e vírgulas na linha de comando.
# "argument" é o JSON da entrada do Workflow, como texto: {} = modo agendado (só mapa vazio).
corpo="$(mktemp)"
trap 'rm -f "$corpo"' EXIT
printf '%s' '{"argument": "{}"}' > "$corpo"

caminho() { if command -v cygpath >/dev/null; then cygpath -w "$1"; else echo "$1"; fi; }

# Content-Type JSON: com corpo por arquivo, o padrão do Scheduler é application/octet-stream.
if "$GCLOUD" scheduler jobs describe "$CRON_JOB" --project="$GCP_PROJECT" --location="$REGIAO" >/dev/null 2>&1; then
  acao=update
  cabecalho="--update-headers=Content-Type=application/json"
else
  acao=create
  cabecalho="--headers=Content-Type=application/json"
fi

"$GCLOUD" scheduler jobs "$acao" http "$CRON_JOB" \
  --project="$GCP_PROJECT" \
  --location="$REGIAO" \
  --schedule="$AGENDA" \
  --time-zone="America/Sao_Paulo" \
  --uri="$URI" \
  --http-method=POST   "$cabecalho" \
  --message-body-from-file="$(caminho "$corpo")" \
  --oauth-service-account-email="$SCHEDULER_SA" \
  --oauth-token-scope="https://www.googleapis.com/auth/cloud-platform"

if [ "${PAUSADO:-0}" = "1" ]; then
  "$GCLOUD" scheduler jobs pause "$CRON_JOB" --project="$GCP_PROJECT" --location="$REGIAO"
fi
