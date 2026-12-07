# Prompt para o Claude Code: apresentação V1 em HTML interativo

Este arquivo tem duas partes: o **passo a passo** de uso e o **prompt** para colar.
O prompt foi escrito para rodar no Claude Code, dentro deste repositório. Ele usa estas skills: `dataviz`, `ui-design-review`, `revisar-entrega` e um subagente `Explore`.

---

## Passo a passo

| # | O que você faz | O que o Claude faz | Você confere |
|---|---|---|---|
| 0 | Abra uma sessão limpa (`/clear`). Se quiser, ative o **plan mode** com `Shift+Tab`. | Nada ainda. | O contexto está vazio, então o prompt precisa se bastar sozinho. Ele foi escrito para isso. |
| 1 | Cole o **prompt** abaixo inteiro. | **Fase 1:** lê as fontes e devolve um esboço por slide (título, 3 itens, visual, fonte de cada número), mais a lista de números sem fonte. **Não escreve HTML.** | Ajuste textos, cortes e a ordem dos slides. É a fase mais barata para mudar de ideia. |
| 2 | Responda `Aprovado, siga para a fase 2` (ou mande as correções). | **Fase 2:** escreve `docs/apresentação/apresentacao-v1.html`, usando a skill `dataviz` nos KPIs e reaproveitando o `FLUXOS` nos diagramas. | Abra o arquivo no navegador e teste `←`, `→`, `N`, `F` e o clique na barra de progresso. |
| 3 | Nada; a fase 3 vem em seguida. | **Fase 3:** abre o arquivo no Chrome sem janela, tira uma captura de cada slide e confere se não há erro de JS e se todas as imagens carregaram. | As capturas de tela que ele mostrar. |
| 4 | Digite `/ui-design-review:review docs/apresentação/apresentacao-v1.html`. | Lista os problemas visuais, do mais importante para o menos. | Escolha o que corrigir. |
| 5 | Digite `/ui-design-review:polish` com os itens escolhidos. | Corrige e captura as telas de novo. | Compare as telas antes e depois. |
| 6 | Peça: `Rode um subagente Explore para conferir cada número do HTML contra os documentos`. | Devolve uma tabela com o número, a fonte e se ele confere. | Nenhum número pode ficar sem fonte. |
| 7 | Digite `/revisar-entrega`. | Confere os critérios de pronto (seção 7 do prompt) com prova. | Todos os itens aprovados. |
| 8 (opcional) | Peça: `Crie um subagente que leia o HTML e o sabatina-banca.md e me faça as 10 perguntas mais difíceis do time da TLC`. | Faz uma sabatina simulada, com um olhar de fora. | Treine as respostas usando as notas (`N`). |
| 9 (opcional) | Digite `/commitar`. | Separa os commits e as branches. | Confira o plano antes de confirmar. |

**Por que não usar o orquestrador e o executor:** a apresentação precisa de uma voz e de um estilo só. Dividir os slides entre agentes gera inconsistência. Os subagentes ficam só onde um olhar de fora ajuda: a checagem dos números (passo 6) e a sabatina (passo 8).

---

## Prompt (copie da linha abaixo até o fim)

```markdown
Quero que você monte uma apresentação em **HTML interativo** (navegação por setas `←`/`→`, barra de progresso clicável e diagramas interativos) apresentando a **V1 do produto NYC Yellow Taxi Data Platform**.

Trabalhe em 3 fases e **pare ao fim da Fase 1** para eu aprovar (ver seção 6).

### 1. Contexto e Audiência
- **Público-alvo:** Time técnico / TI do cliente **NYC TLC**. Linguagem de engenharia de dados, arquitetura cloud, confiabilidade, segurança e FinOps. Não use termos internos como "desafio", "academy", "lab", "banca" ou "treinamento".
- **Escopo:** o que está em produção hoje como **V1 do produto**, e no fim um slide curto de **Roadmap V2**: legado 2009–2010 com *point-in-polygon*, mapa por polígonos `GEOGRAPHY` e **CD automático** via Cloud Build. O **CI já existe** (`.github/workflows/ci.yml`, testes e lint); o que falta é só o **CD**.
- **Fontes obrigatórias (leia antes de tudo):**
  - `docs/arquitetura/overview-diagrama.html`: estilo, e os fluxos `FLUXOS.wf` e `FLUXOS.dataform`, que são a base dos diagramas dos slides 4 e 6. **Não altere este arquivo**; copie e adapte o código.
  - `docs/apresentação/roteiro-apresentacao-v1.md`: os 10 slides, os tempos e as falas curtas.
  - `docs/apresentação/assets/handoff-apresentacao.md`: métricas reais validadas. **Atenção: o arquivo está dentro de `assets/`.**
  - `docs/apresentação/sabatina-banca.md`: perguntas prováveis, para as notas do slide 10.

### 2. Identidade Visual e Assets
- **Paleta oficial (uso estrito):**
  - Verdes escuros (fundos escuros, capa, trilha): `#1A351F`, `#315932`
  - Verdes claros (fluxo de dados, KPIs, destaques): `#DAFF71`, `#AED74B`, `#82D400`
  - Roxos (orquestração, controle, IAM, governança): `#BD4AFF`, `#660099`
  - Base clara dos slides de conteúdo: `#F4F5F7` (fundo) e `#FFFFFF` (cards com borda `#E3E6EA`)
- **Regras de contraste:**
  - `#DAFF71`, `#AED74B` e `#82D400` **nunca como cor de texto sobre fundo claro** (o `#82D400` sobre branco dá 1,85:1). Sobre fundo claro, eles entram só como preenchimento, borda, linha ou ícone. Como texto, só sobre `#1A351F` ou `#111315`.
  - Texto sobre fundo claro: `#1A351F`, `#111315` ou `#660099`.
  - Valide as cores dos KPIs e dos diagramas com o método da skill `dataviz`.
- **Tipografia (anti-poluição):**
  - 1 fonte principal: `Inter`, com fallback `Segoe UI, system-ui, sans-serif`.
  - Só pontualmente `JetBrains Mono` (fallback `Consolas, monospace`), para nomes de tabelas, datasets e flags (`mateus_gold`, `dt`, `{}`).
  - **Sem CDN** (a sala pode estar sem internet): use a fonte se estiver instalada; senão, o fallback.
- **Assets em `docs/apresentação/assets/`:**
  - Salve o HTML em `docs/apresentação/` e use **caminhos relativos** (`assets/...`). Os nomes têm espaços e acentos: escape com `%20` / `encodeURI` e confirme que **toda** imagem carrega.
  - Fundos em `assets/fundos de slide/` (`Wallpaper-logo.png`, `Wallpaper gradiente.png`, `Wallpaper-preto.png`), para a capa, o roadmap e o encerramento.
  - Logos: `NYC TLC logo.png`, `google cloud platagorm logo.png`, `scheduler logo.png`, `workflows logo.png`, `cloud run job logo.png`, `gcs logo.png`, `parquet.png`, `csv logo.png`, `dataform logo.png`, `BigQuery logo.png`, `datastudio logo.png`, `logging logo.png`, `artifact registry logo.png`, `yellow-taxi.png`.

### 3. Narrativa: Trajeto do Táxi + Carga Cognitiva Controlada
- **Trajeto do Táxi:** nos slides 2 a 9, uma trilha horizontal discreta com 6 paradas (`1. Origem TLC` → `2. Orquestração` → `3. Ingestão GCS` → `4. Dataform Medallion` → `5. Segurança & Custo` → `6. Looker Studio`), com o `yellow-taxi.png` avançando (com animação suave) conforme o slide.
- **Palco principal:** destaque os logos reais dos serviços. O táxi fica só na trilha.
- **Pouco texto, sem cara de IA:**
  - Slides padrão: 1 título curto + no máximo 3 cards/bullets, com ~8–10 palavras por item. Sem parágrafos, sem emojis decorativos, sem frases de efeito genéricas.
  - **Exceções de densidade:** só os slides 4 (Cloud Workflows) e 6 (Dataform Medallion) têm diagramas completos e interativos. Adapte `FLUXOS.wf` e `FLUXOS.dataform` para a paleta acima. Clique ou hover num nó destaca o nó e suas arestas, e mostra uma legenda curta.

### 4. Estrutura dos 10 Slides e Números Reais (30 min no total)
1. **Capa:** NYC Yellow Taxi Data Platform (V1)
2. **Origem TLC:** 27 eras de schema (2011–2026), 12M+ linhas/mês, ~2 meses de defasagem na publicação
3. **Arquitetura Ponta a Ponta (V1):** 100% serverless (linha roxa de controle + linha verde de dados)
4. **Cloud Workflows (Diagrama 1):** `{}` agendado vs manual, `HEAD` antes do Job (`0 s` e `0 B` sem mês novo), two-phase commit em `watermark.json`
5. **Ingestão GCS:** Cloud Run Job Python 3.12 em streaming (`1 MiB`), sem PyArrow, cópia fiel, idempotente e atômica
6. **Dataform & BigQuery (Diagrama 2):** Bronze (SP mensal, 21 cols, 11 críticas, `auditoria_schema_drift`) → Silver (`_stg_classificado` lê a Bronze 1x com 12 cols, dedup, quarentena com 11 regras) → Portão de Assertions (invariante = `0`) → Gold (5 tabelas aditivas)
7. **IAM & FinOps:** 5 Service Accounts isoladas, 0 chaves `.json`, 0 papéis básicos (`Owner/Editor/Viewer`), leitura ponta a ponta de `2026-09` ~`1,2 GiB` (`0 B` sem mês novo)
8. **Looker Studio & Demo ao Vivo:** 4 páginas em `mateus_gold` (`2026-08`–`2026-09`: `6.572.048` corridas aprovadas / `US$ 203,14M`), razão de somas + comando de demo `{}` (`0 B`). Inclua um botão que abre o relatório: `https://datastudio.google.com/u/0/reporting/fd2f9128-dba2-48f7-a6c7-fa4f15e38221/page/p_g6a28d5x9d/edit`
9. **Roadmap Pós-V1 (V2):** legado 2009–2010 (*point-in-polygon*), mapa `GEOGRAPHY` das 263 zonas, **CD automático** (sobre o **CI** já existente) e `logging.logWriter` no Workflows
10. **Encerramento & Q&A**

**Regra dos números:** todo número precisa vir das fontes da seção 1. Nas notas do apresentador, cite o arquivo de origem de cada um. Se um número da lista acima não estiver em nenhuma fonte, **não use**: liste-o para mim.

### 5. Entregável
- Um arquivo único: `docs/apresentação/apresentacao-v1.html` (CSS e JS embutidos; imagens via `assets/`).
- Teclas: `←`/`→` (navegar), `N` (Notas do Apresentador: painel discreto, oculto por padrão, com as falas curtas e o tempo de cada slide, somando **30 min** com demo e Q&A), `F` (tela cheia), `Home`/`End`.
- Barra de progresso clicável e número do slide.
- Funciona offline (abrindo o arquivo com dois cliques).

### 6. Como executar
- **Fase 1 (esboço):** leia as fontes e me mostre, por slide: título, os até 3 itens, o visual (logos/diagrama), o tempo, e a fonte de cada número. Liste números sem fonte e dúvidas. **Pare e espere minha aprovação.**
- **Fase 2 (construção):** use a skill `dataviz` para os KPI tiles; reaproveite o código de roteamento de `FLUXOS.wf` e `FLUXOS.dataform` para os diagramas.
- **Fase 3 (verificação):** abra no Chrome headless (`C:/Program Files/Google/Chrome/Application/chrome.exe`), tire uma captura de cada slide, confira zero erro de JS e todas as imagens carregadas (`naturalWidth > 0`). Mostre as capturas e corrija o que estiver sobreposto ou cortado.

### 7. Critérios de pronto
- Os 10 slides capturados sem erro de JS e com todas as imagens carregadas.
- `←`, `→`, `N`, `F` e o clique na barra de progresso funcionando.
- Slides padrão com no máximo 3 itens; diagramas só nos slides 4 e 6, interativos.
- Nenhum texto em verde claro sobre fundo claro.
- Todo número com fonte nas notas; notas somando ~30 min.

### Restrições
- Não rode `gcloud`, `bq` ou `gsutil`.
- Escreva **só** em `docs/apresentação/` (não altere `overview-diagrama.html`, `ingestion/`, `transformations/`, `scheduling/` nem `tests/`).
- Não commite.
```
