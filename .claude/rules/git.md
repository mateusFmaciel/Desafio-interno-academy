# Git: remotes, branches e commits

Sem `paths:`, então vale em toda sessão.

## Remote
- Só existe `origin` = `mateusFmaciel/Desafio-interno-academy`, o repositório do usuário. Não adicione outros remotes.

## Commits: Conventional Commits
`<tipo>(<escopo>): <descrição>`. Descrição em português, no imperativo, em minúscula, com até cerca de 72 caracteres. O corpo explica o *porquê*.
- Tipos: `feat`, `fix`, `test`, `docs`, `refactor`, `chore`, `ci`, `build`, `infra`
- Escopos: `ingestion`, `dataform`, `scheduling`, `dashboard`, `claude`, `docs`
- Um commit = uma mudança lógica.
- **Nunca** adicione `Co-Authored-By: Claude`, "Generated with Claude Code" ou qualquer menção ao Claude como autor ou colaborador, seja em commits, PRs ou issues. O autor é só o usuário.

## Branches
- Nada direto na `main`. Use `<tipo>/<descricao-com-hifens>`, por exemplo `feat/ingestao-local`.
- Só commite ou faça push quando o usuário pedir, e com os testes e o lint passando.

## Procedimento
Para commitar, use a skill `commitar`: ela agrupa as mudanças em branches e commits, mostra o plano e roda os checks.
