#!/usr/bin/env bash
# PostToolUse (Edit|Write): ao editar o projeto Dataform (.sqlx, includes/*.js ou
# workflow_settings.yaml), roda `dataform compile` (no Docker, via transformations/dataform.sh).
# Erro de compilação volta para o Claude na hora (exit 2 + stderr), antes de chegar à GCP.
set -u
# Python em vez de jq: o jq não vem instalado no Git Bash do Windows.
arquivo=$(python -c 'import json,sys; print(json.load(sys.stdin).get("tool_input",{}).get("file_path",""))' | tr '\\' '/')
case "$arquivo" in
  *.sqlx | */transformations/includes/*.js | */transformations/workflow_settings.yaml) ;;
  *) exit 0 ;;
esac
cd "$CLAUDE_PROJECT_DIR" || exit 0
if ! saida=$(bash transformations/dataform.sh compile 2>&1); then
  {
    echo "dataform compile falhou depois de editar $arquivo:"
    grep -v '^npm \(warn\|notice\)' <<<"$saida" | tail -n 30
  } >&2
  exit 2
fi
exit 0
