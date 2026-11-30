#!/usr/bin/env bash
# Stop: antes do Claude encerrar o turno, se algum .py mudou, roda testes e lint.
# Se falhar, exit 2 devolve o erro e o Claude continua para corrigir.
set -u
entrada=$(cat)
# stop_hook_active=true significa que já estamos num ciclo de correção: não bloqueia de novo (evita loop infinito).
[[ "$(jq -r '.stop_hook_active // false' <<<"$entrada")" == "true" ]] && exit 0
cd "$CLAUDE_PROJECT_DIR" || exit 0

# Mudanças em .py ainda não commitadas (modificadas, staged ou novas).
mudou=$( { git diff --name-only HEAD 2>/dev/null; git ls-files --others --exclude-standard; } | grep -E '\.py$' )
[[ -z "$mudou" ]] && exit 0

if ! saida=$(uv run --quiet pytest -q 2>&1); then
  # Exit 5 do pytest = nenhum teste coletado: ainda não é erro neste início de projeto.
  if ! grep -q "no tests ran" <<<"$saida"; then
    { echo "Testes falhando (hook Stop). Corrija antes de encerrar:"; tail -n 30 <<<"$saida"; } >&2
    exit 2
  fi
fi
if ! saida=$(uv run --quiet ruff check . 2>&1); then
  { echo "ruff check falhando (hook Stop):"; tail -n 30 <<<"$saida"; } >&2
  exit 2
fi
exit 0
