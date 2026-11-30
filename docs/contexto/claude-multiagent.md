CLAUDE CODE · OPUS + HAIKU

Orquestrador e subagentes

## O Modo Deus do Claude

O Opus pensa, o Haiku executa e um loop só para quando o objetivo é cumprido. Como montar, arquivo por arquivo.

Siga @fernandobiagioni.ia no Instagram


## O modelo caro pensa. Os baratos executam.

"Modo Deus" é um apelido, não um botão escondido. É um jeito de montar o Claude Code: um agente Opus com esforço extra alto vira o chefe e comanda um time de agentes Haiku.

01

02

03

## Opus planeja

Entende o objetivo e quebra em tarefas pequenas, cada uma com um critério de pronto.

→

→

## Haiku executa

Lê, escreve, roda comandos e pesquisa. Rápido, barato e em paralelo.

## Opus confere

Verifica cada entrega. O que falhou volta para correção, até bater o /goal.


## As 6 peças, em ordem

Antes de começar você precisa do Claude Code instalado e logado, num plano com acesso ao Opus, e de uma pasta de projeto aberta no terminal.

01

02

03

04

05

06

## CLAUDE.md e skills

As regras e a memória que melhoram a cada uso.

## Configurações

Chefe por padrão e compactação em 40% ou 60%.

## Estrutura de pastas

Onde cada arquivo mora.

## Orquestrador

O chefe no Opus, esforço xhigh.

## Objetivo

O /goal que fecha o loop.

Executor

O time no Haiku.


## @fernandobiagioni.ia

01 · ESTRUTURA DE PASTAS

```
meu-projeto/
```

## Tudo no seu lugar

Dentro da pasta do projeto, a estrutura final fica assim. Já tem um projeto com Claude Code? Só acrescente o que falta.

NO TERMINAL · MAC, LINUX OU GIT BASH

```
├─ CLAUDE.md regras
├─ .claude/
│ ├─ agents/
│ │ ├─ orquestrador.md opus
│ │ └─ executor.md haiku
│ ├─ skills/
│ │ └─ revisar-entrega/SKILL.md
```

CRIA TUDO

```
│ └─ settings.json 40% / 60%
cd meu-projeto └─ memoria/
mkdir -p .claude/agents .claude/skills memoria
└─ aprendizados.md o que aprendeu
touch CLAUDE.md memoria/aprendizados.md
.claude/settings.json
```


## @fernandobiagioni.ia

02 · ORQUESTRADOR

[code.claude.com/docs/en/sub-agents](https://code.claude.com/docs/en/sub-agents)

documentação oficial

## O chefe no Opus, esforço extra alto

Um subagente é um arquivo .md em .claude/agents/. O cabeçalho entre os --- é a configuração. O texto abaixo dele (próxima página) é o manual do chefe.

.claude/agents/orquestrador.md

\---

CABEÇALHO

```
name: orquestrador
description: Chefe do Modo Deus. Planeja, delega ao executor e confere tudo antes de dar como pronto.
model: opus
effort: xhigh
tools: Agent(executor) , Read, Glob, Grep, Bash, Edit, Write, Skill
---
```

## model: opus

Coloca o chefe no modelo mais inteligente.

## effort: xhigh

O "extra alto". Os níveis vão de low a max. Se o seu modelo não aceitar, use high.

## Agent(executor)

Deixa o chefe chamar só o executor. Vale quando ele é o agente principal (passo 4).


## @fernandobiagioni.ia

02 · ORQUESTRADOR logo abaixo do cabeçalho

[code.claude.com/docs/en/sub-agents](https://code.claude.com/docs/en/sub-agents)

## O loop que ele segue

.claude/agents/orquestrador.md

Você é o ORQUESTRADOR. Seu trabalho é pensar, não fazer o trabalho braçal.

- 1. ENTENDA: leia o CLAUDE.md, a pasta memoria/ e a skill ligada à tarefa.

- 2. PLANEJE: quebre o objetivo em tarefas pequenas, cada uma com critério de pronto.

- 3. DELEGUE: mande cada tarefa ao agente "executor". Tarefas independentes vão em paralelo.

Toda ordem leva: contexto, arquivos envolvidos, o que fazer e como provar que ficou pronto.

- 4. VERIFIQUE: confira cada entrega (leia os arquivos, rode testes ou comandos de checagem).

- 5. CORRIJA: se falhou, devolva ao executor com o erro exato. Repita 3 a 5 até passar.

- 6. REGISTRE: no fim, anote em memoria/aprendizados.md o que funcionou e o que evitar,

e atualize a seção "Lições aprendidas" da skill usada.

Regras: não escreva código ou textos grandes, delegue. Nunca diga que terminou sem verificar. Se faltar uma informação que só o usuário tem, pergunte antes de seguir.

COLE ABAIXO DO SEGUNDO ---


## @fernandobiagioni.ia

03 · EXECUTOR

o time

[code.claude.com/docs/en/sub-agents](https://code.claude.com/docs/en/sub-agents)

## Haiku: rápido, barato e obediente

É ele que faz o trabalho pesado. Como roda num modelo bem mais barato que o Opus, o grosso do trabalho sai por uma fração do custo.

.claude/agents/executor.md

\---

```
name: executor
```

ARQUIVO COMPLETO

```
description: Executa tarefas delegadas pelo orquestrador: editar arquivos, rodar comandos, pesquisar e escrever.
model: haiku
effort: medium
tools: Read, Glob, Grep, Bash, Edit, Write, WebFetch, WebSearch
---
Você é o EXECUTOR. Faça exatamente a tarefa recebida, nada além dela.
Siga o CLAUDE.md. Antes de responder, rode a checagem pedida e confirme que passou.
Responda curto: o que fez, arquivos alterados e a prova. Se faltar informação, pare e diga o que falta.
```


## @fernandobiagioni.ia

04 · CONFIGURAÇÕES

```
{
```

## Chefe por padrão e compactação em 40%

Com isso, toda vez que você abrir o Claude nessa pasta ele já começa como o orquestrador. Quando a conversa chega a 40% do limite, ele resume a sessão sozinho e o chefe trabalha com a cabeça limpa.

```
"agent": "orquestrador" ,
"env":
{
"CLAUDE_AUTOCOMPACT_PCT_OVERRIDE": "40"
}
}
```

TAREFA GRANDE · 60%

NO TERMINAL

```
claude --settings '{"env":
{"CLAUDE_AUTOCOMPACT_PCT_OVERRIDE":" 60 "}}'
Bom saber: essa variável só consegue antecipar a compactação. Ela
não deixa compactar mais tarde que o padrão. JSON não aceita
comentário nem vírgula sobrando.
```

Por que 60% em tarefa grande?

A tarefa precisa lembrar de mais coisas antes de resumir.


05 · CLAUDE.MD E SKILLS

## Skills que se aprimoram sozinhas

Ninguém treina o modelo: quem melhora são os seus arquivos. O CLAUDE.md é lido pelo chefe e pelo time em toda sessão. Cole este bloco no seu, abaixo do que já existir sobre o projeto.

Sem CLAUDE.md? Rode /init dentro do Claude Code para gerar um inicial.

## \# Modo Deus

- \- orquestrador (Opus): pensa, delega e confere.

- \- executor (Haiku): executa uma tarefa por vez.

## \## Loop

EXECUTA → VERIFICA → CORRIGE até o /goal. Nada é pronto sem prova: teste, comando ou arquivo.

## \## Memória

- \- No início: leia memoria/aprendizados.md.

- \- No fim: anote data, o que funcionou e o que evitar.

- \- Erro que se repetiu 2 vezes vira regra aqui.

## \## Skills

- \- Existe skill em .claude/skills/? Use.

- \- Depois de usar, atualize "Lições aprendidas".

- \- Fez a mesma coisa 3 vezes sem skill? Crie uma.


## @fernandobiagioni.ia

05 · SUA PRIMEIRA SKILL

uma pasta com um SKILL.md

## A skill que confere tudo

Uma skill é uma receita que o Claude segue sempre que a tarefa combina com a descrição. Comece por esta e adapte.

.claude/skills/revisar-entrega/SKILL.md

\---

name:

description: Use antes de dar qualquer tarefa como concluída, para conferir se cumpre o objetivo.

\---

ARQUIVO COMPLETO

revisar-entrega

## \## Passos

- 1. Releia o objetivo e liste os critérios de pronto.

- 2. Para cada critério, mostre a prova (teste, saída de comando ou trecho do arquivo).

- 3. Critério sem prova volta para o executor com o que falta.

## \## Lições aprendidas

(o orquestrador acrescenta aqui depois de cada uso)


## @fernandobiagioni.ia

[code.claude.com/docs/en/goal](https://code.claude.com/docs/en/goal)

06 · OBJETIVO

## O /goal fecha o loop

Você define uma condição de pronto e o Claude continua trabalhando, turno após turno, sem você precisar mandar mensagem. Depois de cada turno, outro modelo confere se a condição já foi cumprida.

Importante: quem confere não abre arquivos. Ele só lê a conversa. Então peça uma prova que apareça na tela: "o npm test passa", "o git status está limpo".

LIGUE O MODO DEUS

NO TERMINAL

```
cd meu-projeto
claude # já abre como @orquestrador
```

DEFINA O OBJETIVO

NO CLAUDE CODE

/goal a página de login funciona, o npm test passa e o README explica como rodar. ou pare depois de 20 turnos

## /goal sem nada

Mostra a condição, o tempo, os turnos e os tokens gastos.

## /goal clear

Para antes da hora.


## @fernandobiagioni.ia

ATALHO · TUDO DE UMA VEZ

## Ou peça para o Claude Code montar tudo

Abra o Claude Code na pasta do projeto e cole o prompt. Depois, confira se os arquivos ficaram iguais aos deste guia.

COLE NO CLAUDE CODE

Monte o "Modo Deus" neste projeto, seguindo code.claude.com/docs/en/sub-agents:

- 1. .claude/agents/orquestrador.md: model opus, effort xhigh, tools Agent(executor), Read, Glob, Grep, Bash, Edit, Write, Skill. Ele planeja, delega ao executor, verifica cada entrega e registra aprendizados.

- 2. .claude/agents/executor.md: model haiku, effort medium, tools Read, Glob, Grep, Bash, Edit, Write, WebFetch, WebSearch. Executa só a tarefa recebida e prova que ficou pronta.

- 3. .claude/settings.json com "agent": "orquestrador" e env CLAUDE_AUTOCOMPACT_PCT_OVERRIDE = "40". Mantenha o que já existir.

- 4. No CLAUDE.md: loop executa → verifica → corrige, memoria/aprendizados.md lida no início e atualizada no fim, skills com "Lições aprendidas" atualizadas depois do uso.

- 5. Crie memoria/aprendizados.md e a skill .claude/skills/revisar-entrega/SKILL.md. Mostre a árvore final de pastas quando terminar.

PROMPT DE MONTAGEM


DE ONDE VEM Anthropic · jun. 2025

## Não fui eu que inventei: é o padrão da Anthropic

No artigo "How we built our multi-agent research system", a Anthropic descreve o mesmo desenho: um agente líder planeja e distribui o trabalho para subagentes que rodam em paralelo.

+90,2%

de desempenho

Opus como líder e Sonnet nos subagentes, contra um Opus sozinho, na avaliação interna de pesquisa.

~15×

Haiku

mais tokens que um chat

a nossa troca

Vale a pena em tarefas grandes, que dá para dividir. Para pergunta simples, use o Claude normal.

Aqui o time roda no Haiku para baixar o custo. Se a qualidade cair numa tarefa, suba o executor para sonnet.


## Confira se ligou

- Ao abrir o claude, o topo mostra @orquestrador.

- /status lista as configurações do projeto.

- /effort status mostra o nível de esforço.

- Numa tarefa, aparecem chamadas ao agente executor.

- Depois da 1ª tarefa, memoria/aprendizados.md ganhou linhas.

## Não abre como @orquestrador

Abra o claude dentro da pasta do projeto e rode claude doctor para achar erro no JSON.

## O agente é ignorado

Erro no cabeçalho: os campos são name, description, model, effort e tools, entre ---.

## O Opus está fazendo tudo sozinho

Reforce no CLAUDE.md: "o orquestrador não faz trabalho braçal, delega ao executor".


@fernandobiagioni.ia

## Para ir mais fundo

[O artigo da Anthropic sobre multiagentes](https://www.anthropic.com/research/multi-agent-research-system)

[01](https://www.anthropic.com/research/multi-agent-research-system)

[anthropic.com/research/multi-agent-research-system](https://www.anthropic.com/research/multi-agent-research-system)

[Como criar subagentes no Claude Code](https://code.claude.com/docs/en/sub-agents)

[02](https://code.claude.com/docs/en/sub-agents)

[code.claude.com/docs/en/sub-agents](https://code.claude.com/docs/en/sub-agents)

[Como usar o /goal](https://code.claude.com/docs/en/goal)

[code.claude.com/docs/en/goal](https://code.claude.com/docs/en/goal)

Mais conteúdo de IA aplicada, toda semana no Instagram:

@fernandobiagioni.ia
