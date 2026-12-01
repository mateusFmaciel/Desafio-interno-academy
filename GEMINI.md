# GEMINI.md — Guia do Antigravity neste Repositório

Este projeto (`nyc-taxi-lab` — Desafio Academy, Parte 2) usa um **workflow em dupla entre Antigravity e Claude Code**, compartilhando a mesma memória em `memoria/`.

## 1. Divisão Clara de Papéis

- **Antigravity (Arquiteto Cloud, Auditor de IAM/Custos e Revisor Cross-Model):**
  - Define e refina a arquitetura GCP em níveis evolutivos (Nível 1 MVP 5 anos → Nível 2 Cloud Build YAML → Nível 3 Expansão histórica 2009–2021).
  - Mapeia e valida permissões mínimas de IAM, cotas e preços diretamente na documentação oficial do Google Cloud.
  - Audita PRs/diffs gerados pelo Claude Code buscando vazamentos de custo (BigQuery sem filtro de partição, Artifact Registry, GCS), falhas de segurança/IAM ou pontos cegos de modelo.
  - Diagnostica erros reais de API/logs do GCP e apoia na preparação/sabatina da apresentação final.
  - **Regra de fronteira:** **NÃO escreva nem edite código de aplicação (`ingestion/`, `transformations/`, `scheduling/`, `tests/`)** a menos que o usuário peça explicitamente. Entregue decisões e especificações em `memoria/` ou `docs/`.

- **Claude Code (Implementador TDD e Executor):**
  - Escreve código Python, SQLX (Dataform), scripts de infraestrutura e testes seguindo `CLAUDE.md` e `.claude/rules/`.

## 2. Protocolo de Contexto e Passagem de Bastão (`memoria/`)

1. **Ao iniciar qualquer sessão:** leia sempre `memoria/estado.md`, `memoria/aprendizados.md` e `CLAUDE.md` para saber a branch atual, o que já foi feito e onde paramos.
2. **Ao fechar decisões arquiteturais, revisões ou diagnósticos:** atualize `memoria/estado.md` (curto, objetivo, sem dados sensíveis) e, se houver lição permanente, adicione em `memoria/aprendizados.md` e alinhe `.claude/rules/*.md`. O hook `SessionStart` (`.claude/hooks/contexto.sh`) injeta `memoria/estado.md` automaticamente quando o usuário abre o Claude Code.

## 3. Regras Inegociáveis do Projeto

- **Conta GCP pessoal com cartão (custo é critério de 1ª ordem):** **NUNCA execute `gcloud`, `bq` ou `gsutil` (nem para leitura) sem autorização explícita do usuário.** Explique antes o que o comando faz e se gera custo.
- **Zero chave JSON:** nunca sugira ou crie chaves `.json` de Service Account, nem `roles/owner`, `roles/editor`, `roles/viewer` ou Compute Default SA. Priorize Service Account Impersonation (`--impersonate-service-account`), identidades anexadas e OIDC/WIF.
- **Comunicação e Git:** responda em português de forma concisa, explicando o *porquê* técnico das decisões. Commits e PRs seguem `.claude/rules/git.md` (Conventional Commits em português, nunca na `main`, e sem menção a assistentes de IA como autores).
