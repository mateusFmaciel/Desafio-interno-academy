#!/usr/bin/env bash
# SessionStart (startup|resume|clear|compact): o que este script imprime entra no contexto do Claude.
# Assim, depois de /clear ou de uma compactação, o Claude sabe onde paramos sem você repetir.
cd "$CLAUDE_PROJECT_DIR" || exit 0
echo "## Estado do repositório (hook SessionStart)"
echo "Branch: $(git branch --show-current 2>/dev/null)"
echo "Mudanças não commitadas:"
git status -s 2>/dev/null | head -20
echo "Últimos commits:"
git log --oneline -5 2>/dev/null
if [[ -f memoria/estado.md ]]; then
  echo
  echo "## memoria/estado.md"
  cat memoria/estado.md
fi
exit 0
