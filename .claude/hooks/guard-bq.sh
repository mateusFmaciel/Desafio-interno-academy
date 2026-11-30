#!/usr/bin/env bash
# PreToolUse (Bash): protege o cartão. Bloqueia `bq query` sem --dry_run quando:
#  - usa SELECT * (lê todas as colunas, e o BigQuery cobra por coluna lida), ou
#  - não tem WHERE (sem filtro de partição, lê a tabela inteira).
# exit 2 = bloqueia a chamada e manda o stderr como motivo para o Claude.
set -u
cmd=$(jq -r '.tool_input.command // empty')
# Só dispara quando `bq query` é o comando executado (início de linha ou depois de ; & |),
# e não quando o texto aparece dentro de outra coisa (ex.: mensagem de commit).
grep -qE '(^|[;&|])[[:space:]]*bq[[:space:]]+query' <<<"$cmd" || exit 0
[[ "$cmd" == *--dry_run* ]] && exit 0

motivo=""
if grep -qiE 'select[[:space:]]+\*' <<<"$cmd"; then
  motivo="usa SELECT * (o BigQuery cobra por coluna lida)"
elif ! grep -qiE '[[:space:]]where[[:space:]]' <<<"$cmd"; then
  motivo="não tem WHERE (sem filtro de partição, lê a tabela inteira)"
fi

if [[ -n "$motivo" ]]; then
  {
    echo "Bloqueado pelo guard-bq: a query $motivo."
    echo "Rode antes com --dry_run, informe os bytes ao usuário e ajuste a query (colunas explícitas + filtro na partição)."
    echo "Se o usuário confirmar que é intencional, ele pode rodar o comando com '! bq query ...'."
  } >&2
  exit 2
fi
exit 0
