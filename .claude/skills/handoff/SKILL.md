---
name: handoff
description: Compacta a conversa atual num documento de handoff em memoria/estado.md para a próxima sessão continuar o trabalho.
argument-hint: "Para que a próxima sessão vai ser usada?"
disable-model-invocation: true
---

Escreva um documento de handoff que resuma a conversa atual, para que um agente novo continue o trabalho.
Salve em `memoria/estado.md`, **substituindo** o conteúdo anterior. O hook `SessionStart` injeta esse arquivo no início de cada sessão.

Estrutura:
- **Atualizado em:** data e branch atual
- **Fase atual:** qual item de `docs/roadmap.md`
- **Feito nesta sessão:** os itens, com referência a commits e arquivos (sem copiar o conteúdo deles)
- **Em andamento / próximo passo:** o que exatamente fazer a seguir, e o critério de pronto sugerido para o `/goal`
- **Decisões tomadas:** e o porquê
- **Decisões em aberto:** perguntas para o usuário
- **Skills sugeridas:** quais skills o próximo agente deve chamar
- **Armadilhas encontradas:** se valerem para sempre, mova também para `memoria/aprendizados.md` ou `.claude/rules/`

Não duplique o que já está em outros artefatos (roadmap, docs, commits, diffs): referencie pelo caminho.
Remova informação sensível (chaves, senhas, IDs de conta de faturamento, e-mails).
Se o usuário passou argumentos, eles descrevem o foco da próxima sessão: adapte o documento a isso.
Seja curto. Abaixo de 60 linhas é o ideal.
