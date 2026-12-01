---
name: commitar
description: Organiza as mudanças em branches e commits no padrão do projeto (Conventional Commits em português, uma branch por mudança lógica, nada na main). Use quando o usuário pedir para commitar, separar commits ou abrir branches.
argument-hint: "[descrição opcional do que commitar]"
---

# Commitar no padrão do projeto

As regras ficam em `.claude/rules/git.md`. Esta skill é o procedimento.

## 1. Levantar
- Rode `git status --short` e `git diff --stat`.
- Agrupe os arquivos em **mudanças lógicas**. Cada grupo vira uma branch `<tipo>/<descricao-com-hifens>`, criada a partir da `main`. Dentro de cada branch, cada commit é uma mudança lógica.
- Tipos: `feat`, `fix`, `test`, `docs`, `refactor`, `chore`, `ci`, `build`, `infra`. Escopos: `ingestion`, `dataform`, `scheduling`, `dashboard`, `claude`, `docs`.
- Arquivos que dependem um do outro (por exemplo, um código e o teste dele) ficam no mesmo grupo.
- **Nunca inclua** `.env`, chaves `*.json` de service account ou credenciais. Se aparecer algum, pare e avise.

## 2. Mostrar o plano e esperar o "ok"
Mostre uma tabela com a branch, o commit (a mensagem) e os arquivos de cada um. Diga também a ordem sugerida de merge, se as branches citam umas às outras.

## 3. Checar
- `uv run pytest`, `uv run ruff check .` e `uv run ruff format --check .`, com a saída mostrada.
- O exit code 5 do pytest ("nenhum teste") só é aceito enquanto não houver testes.

## 4. Executar
Para cada grupo, a partir de uma árvore com as mudanças ainda não commitadas:
```bash
git switch main
git switch -c <tipo>/<descricao>
git add <arquivos do grupo>
git commit -m "<tipo>(<escopo>): <descrição no imperativo, minúscula, até ~72 caracteres>" -m "<corpo: o porquê>"
```
- As mudanças não commitadas acompanham o `git switch` enquanto os arquivos forem iguais nas duas branches. Se o switch recusar, pare e explique.
- **Nunca** adicione `Co-Authored-By`, "Generated with Claude Code" nem nenhuma menção a assistente de IA.
- **Não faça push nem abra PR** sem o usuário pedir.

## 5. Relatório
Mostre `git log --oneline main..<branch>` de cada branch, e `git status --short` no final para provar que nada ficou de fora.

## Lições aprendidas
- 2026-12-01 · criada depois de separar a etapa 1 em três branches (docs, config do Claude e CI).
