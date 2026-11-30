# Origem

Adaptada de `mattpocock/skills`, em `skills/productivity/handoff/SKILL.md`, no commit `adadb05629fd2a12717e1db6b4aa698116b6c3c9` (auditado em 2026-11-30).

- **Auditoria:** são só instruções em Markdown, sem scripts, hooks ou acesso à rede. `disable-model-invocation: true`.
- **Mudanças:**
  - salva em `memoria/estado.md` em vez de `$TMPDIR`, para o hook `SessionStart` injetar o arquivo
  - estrutura de seções ligada ao `docs/roadmap.md`
  - tradução para o português
