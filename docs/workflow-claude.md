# Como trabalhar com o Claude neste projeto

## Dia a dia (leia só isto)

**Ao abrir:** rode `claude` na pasta. O hook mostra a branch e o `memoria/estado.md`, ou seja, onde você parou.

| Situação | Use | Exemplo |
|---|---|---|
| Pergunta, decisão, ajuste pequeno, escrever documento | **Sessão normal** | "monte o `docs/arquitetura.md`" |
| Fase de código com várias partes independentes | **Orquestrador** + `/goal` | `claude --agent orquestrador`, depois `/goal <critério do roadmap> ou pare após 25 turnos` |
| Implementar uma função | Sessão normal. A skill `tdd` entra sozinha | "implemente montar_url com tdd" |
| Terminou de implementar | `code-reviewer` ou `/code-review` | "revise o que mudou" |
| Mexeu em IAM, Docker ou segredos | `/security-review` | |
| Vai declarar algo pronto | skill `revisar-entrega` | "revise a entrega" |
| Deploy | `/deploy` | `/deploy 2009-09` |
| Mesma tarefa, contexto passando de cerca de 60% (`/context`) | `/compact mantenha: …` | |
| Trocou de etapa ou de assunto, ou o Claude está confuso | `/handoff`, depois `/clear` | |
| MCP | Ainda não usado. Só se a etapa 4 exigir explorar muitas tabelas | |

**Regra de bolso:**
- Mesmo assunto → `/compact`.
- Assunto novo → `/handoff` e depois `/clear`.
- Erro que se repetiu 2 vezes → vira regra.
- Procedimento repetido 3 vezes → vira skill.
- Precisa acontecer **sempre** → vira hook.

**Por etapa** (`docs/roadmap.md`):

| Etapa | Modo | Hook ou skill que entra |
|---|---|---|
| 1. Arquitetura | Sessão normal (documento e decisões) | nenhum novo |
| 2. IAM mínimo | Sessão normal + `/security-review` | `guard-iam.sh`: bloqueia owner, editor e chave JSON |
| 3. CI/CD | Sessão normal | nenhum novo: o hook `Stop` já roda o mesmo que o CI |
| 4. Código | **Orquestrador** + `/goal` por sub-etapa | `dataform compile` ao editar `.sqlx`, e `/deploy` |

**Como saber o que o Claude está fazendo:**
- Cada chamada de ferramenta aparece na tela.
- Chamadas a subagentes aparecem como "executor" ou "code-reviewer".
- Bloqueios de hook aparecem com o motivo.
- `/goal` mostra o progresso do objetivo, e `/context` mostra o uso de contexto.

---

# Referência

## Mapa do ecossistema

| Peça | Onde | Quando entra | Para quê |
|---|---|---|---|
| `CLAUDE.md` | raiz | toda sessão | o que o projeto é, comandos, convenções e regras de custo |
| Rules | `.claude/rules/*.md` | só quando os arquivos de `paths:` são tocados | detalhes de ingestão, BigQuery/Dataform, GCP e git, sem pesar o contexto o tempo todo |
| Skills | `.claude/skills/` | quando a tarefa combina com a descrição, ou quando você digita `/nome` | procedimentos: `tdd`, `revisar-entrega`, `/deploy`, `/handoff` |
| Subagentes | `.claude/agents/` | quando são chamados | `orquestrador` (Opus) planeja e verifica, `executor` (Sonnet) faz, `code-reviewer` (só leitura) revisa |
| Hooks | `.claude/settings.json` e `.claude/hooks/` | **sempre**, porque são determinísticos | formatar Python, barrar query cara, testar antes de parar e injetar o estado |
| Permissões | `.claude/settings.json` | sempre | **todo** comando na GCP (`gcloud`, `bq`, `gsutil`, inclusive leitura) pede a sua autorização. `git commit` e `git push` também pedem. Segredos são negados |
| Memória | `memoria/` | início e fim de sessão | `estado.md` diz onde paramos, `aprendizados.md` guarda as lições |

## Dois modos de trabalho

### 1. Sessão normal: perguntas, ajustes, exploração
```bash
claude
```
- Para economizar, use o Sonnet na sessão com `/model sonnet` e ligue o **advisor** com `/advisor opus`. O Sonnet trabalha e consulta o Opus nas decisões difíceis.
- O advisor só faz sentido quando o modelo principal é mais fraco que o advisor. Se a sessão já é Opus, ele não ajuda.
- O `/advisor` grava a escolha nas suas configurações de usuário. Para valer só neste projeto, use `"advisorModel": "opus"` em `.claude/settings.local.json`.

### 2. Orquestrador: uma fase do roadmap
```bash
claude --agent orquestrador
```
Depois, defina o objetivo **com uma prova que apareça na tela**:
```
/goal fase 1 do docs/roadmap.md pronta: `uv run pytest` passa, `uv run ruff check .` limpo e
`uv run python -m ingestion --inicio 2009-09 --fim 2009-09 --destino local` mostra o arquivo salvo. Ou pare após 25 turnos.
```
**Como funciona:**
- O orquestrador (Opus) quebra a fase em tarefas, chama vários `executor` (Sonnet) **em paralelo**, confere cada entrega rodando os comandos e devolve o que falhou.
- O `/goal` faz o Claude continuar turno após turno, sem você precisar mandar mensagem. Depois de cada turno, um modelo pequeno lê **a conversa** (não os arquivos) e decide se a condição foi cumprida.
- Por isso o critério precisa ser algo que o Claude mostra, como a saída de um comando.
- `/goal` sem argumento mostra o status. `/goal clear` para o loop.
- Sempre ponha um limite ("ou pare após N turnos"), porque cada turno custa tokens.

**Quando NÃO usar o orquestrador:** tarefa pequena ou de um arquivo só. O custo é várias vezes maior que o de uma sessão normal.

## Ciclo de uma tarefa
1. **Branch:** `git switch -c feat/<algo>` (ou peça ao Claude).
2. **Implementar com TDD.** O hook `PostToolUse` formata cada `.py` editado.
3. **O hook `Stop`** roda pytest e ruff se algum `.py` mudou. Se algo falhar, o Claude continua para corrigir.
4. **Revisar:** peça "use o code-reviewer" ou rode `/code-review`. Para mudanças em IAM, Docker ou segredos, rode também `/security-review`.
5. **Fechar:** a skill `revisar-entrega` monta a tabela de critérios com as provas.
6. **Commit e PR:** peça explicitamente. Use Conventional Commits (`.claude/rules/git.md`).
7. **Deploy:** só com `/deploy [AAAA-MM]`. A skill testa, mostra o plano, espera o seu ok, faz o deploy e roda o smoke test.

## Contexto: quando compactar, limpar ou trocar de chat

| Situação | Ação |
|---|---|
| Mesma tarefa, contexto passando de cerca de 50 a 60% (veja com `/context`) | `/compact mantenha: decisões X e Y, arquivos A e B, próximo passo Z` |
| Terminou uma fase, ou vai mudar de assunto | `/handoff <foco da próxima sessão>`, depois `/clear` |
| O Claude começa a esquecer regras ou repetir erros | É sinal de contexto poluído: faça `/handoff` e `/clear` |
| Voltar a uma conversa antiga | `claude --resume` |
| Investigação longa (ler logs, varrer código) | Delegue a um subagente, para o lixo não entrar no seu contexto |

O hook `SessionStart` roda em `startup`, `resume`, `clear` e `compact`. Ele injeta a branch, o `git status`, os últimos commits e o `memoria/estado.md`. Por isso o `/clear` depois do `/handoff` não perde o fio.

## Como o sistema melhora com o uso
- **Erro que se repetiu 2 vezes:** vira uma linha em `.claude/rules/` (ou no `CLAUDE.md`, se valer para tudo).
- **Procedimento repetido 3 vezes:** vira uma skill. Peça "use o skill-creator".
- **Algo que precisa acontecer sempre, sem exceção:** vira um hook.
- **Ao fim de cada fase:** o orquestrador escreve em `memoria/aprendizados.md` e atualiza as "Lições aprendidas" das skills.

## Próximos passos possíveis (fora do setup inicial)
- **MCP do BigQuery** (MCP Toolbox for Databases ou o endpoint remoto `bigquery.googleapis.com/mcp`). Vale quando a fase 4 exigir explorar muitos schemas. Hoje a CLI `bq` basta.
- **Agent teams** (experimental): várias instâncias do Claude conversando entre si. Subagentes em paralelo já cobrem este projeto.
- **Fase 8:** GitHub Actions rodando pytest e ruff nos PRs, e `/code-review` nos PRs.
