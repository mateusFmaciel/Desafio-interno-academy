#!/usr/bin/env bash
# PostToolUse (Edit|Write): formata e corrige o lint do arquivo Python que o Claude acabou de editar.
# Por que hook e não regra no CLAUDE.md? Porque hook é determinístico: o modelo não consegue "esquecer".
set -u
arquivo=$(jq -r '.tool_input.file_path // empty')
[[ "$arquivo" == *.py && -f "$arquivo" ]] || exit 0
cd "$CLAUDE_PROJECT_DIR" || exit 0
uv run --quiet ruff format "$arquivo" >/dev/null 2>&1
# O que o ruff não consegue corrigir sozinho volta para o Claude ver (exit 2 + stderr).
if ! saida=$(uv run --quiet ruff check --fix "$arquivo" 2>&1); then
  echo "ruff encontrou problemas em $arquivo:" >&2
  echo "$saida" >&2
  exit 2
fi
exit 0
