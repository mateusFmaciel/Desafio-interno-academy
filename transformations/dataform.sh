#!/usr/bin/env bash
# Roda o Dataform CLI num container node:22-slim, sem instalar Node na máquina.
# Uso: transformations/dataform.sh compile   (qualquer subcomando do CLI)
# O cache do npm fica no volume `dataform-npm`, então só a primeira execução baixa pacotes.
set -euo pipefail
VERSAO_CLI="3.1.10"
pasta="$(cd "$(dirname "$0")" && (pwd -W 2>/dev/null || pwd))"
# MSYS_NO_PATHCONV: no Git Bash do Windows, impede que /projeto vire C:/Program Files/...
MSYS_NO_PATHCONV=1 exec docker run --rm \
  -v "${pasta}:/projeto" \
  -v dataform-npm:/root/.npm \
  -w /projeto \
  node:22-slim \
  npx --yes "@dataform/cli@${VERSAO_CLI}" "$@"
