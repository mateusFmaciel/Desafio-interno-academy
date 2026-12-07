# Roteiro & Especificação Visual da Apresentação V1 — NYC Yellow Taxi

> **Audiência:** Cliente da área de TI da **NYC TLC**  
> **Formato:** Deck em **HTML interativo** (navegação `←`/`→`, clique na rota do táxi e diagramas interativos)  
> **Duração máxima:** **30 minutos** (apresentação + demo ao vivo + Q&A)  
> **Escopo apresentado:** **V1 do Produto** em operação (`lab-da-academy`, `us-central1`) + **Roadmap V2** no final

---

## 1. Diretriz Visual (Anti-Poluição & Identidade)

- **Paleta oficial:**
  - Escuros de fundo/título: `#1A351F` (verde escuro profundo), `#315932` (verde floresta)
  - Verdes de dados e destaque: `#82D400` (marca), `#AED74B` (apoio), `#DAFF71` (números/KPIs **somente sobre fundo `#1A351F` ou `#111315`**)
  - Roxos de orquestração e governança: `#660099` (marca sobre fundo claro), `#BD4AFF` (acento sobre fundo escuro)
  - Base clara dos slides de conteúdo: `#F4F5F7` (fundo) e `#FFFFFF` (cards com borda `#E3E6EA`)
- **Tipografia (máximo 2 fontes):**
  - Principal (títulos, subtítulos e corpo): `Inter` (fallback `Segoe UI, system-ui, sans-serif`)
  - Pontual (apenas nomes de tabelas, datasets e comandos): `JetBrains Mono` (fallback `Consolas, monospace`)
- **Fio condutor (Trajeto do Táxi):**
  - Barra fixa discreta no topo/rodapé dos slides 2 a 9 com 6 paradas: `1. Origem TLC` → `2. Orquestração` → `3. Ingestão GCS` → `4. Dataform Medallion` → `5. Segurança & Custo` → `6. Looker Studio`.
  - O ícone `yellow-taxi.png` percorre a trilha conforme o slide ativo, mas **cada slide dá protagonismo aos logos reais dos serviços** (`NYC TLC`, `Cloud Workflows`, `Cloud Run`, `GCS`, `Dataform`, `BigQuery`, `Looker Studio`).
- **Carga cognitiva:**
  - Slides padrão: **1 ideia central + no máximo 3 bullets curtos** (ou 3 métricas/cards curtos). Sem parágrafos corridos.
  - **Exceções com diagrama denso:** apenas **Slide 4 (Cloud Workflows)** e **Slide 6 (Dataform Medallion)**, adaptados de `FLUXOS.wf` e `FLUXOS.dataform` em `docs/arquitetura/overview-diagrama.html`.

---

## 2. Mapa Slide a Slide + Falas Curtas (30 min)

### Slide 1 · Capa — NYC Yellow Taxi Data Platform (V1) `[00:00 – 01:00 | 1 min]`
- **Tela:** Fundo `Wallpaper-logo.png` (ou `#1A351F`), logos `NYC TLC logo.png` + `google cloud platagorm logo.png`, destaque sutil com `yellow-taxi.png`. Título curto + subtítulo: *Pipeline Serverless Batch na Google Cloud Platform*.
- **Fala curta:**
  - "Hoje vamos apresentar a **V1** da nossa plataforma de dados para as corridas Yellow Taxi da TLC."
  - "A ideia é acompanhar a viagem do dado — do arquivo Parquet publicado por vocês até o painel executivo no Looker Studio — com foco em confiabilidade, segurança e custo previsível."

---

### Slide 2 · Parada 1: Origem TLC — O Desafio Técnico `[01:00 – 03:00 | 2 min]`
- **Tela:** Logo `NYC TLC logo.png` em primeiro plano + ícones `parquet.png` e `csv logo.png`. Três números grandes:
  - **27 eras** de schema (2011–2026) — tipos mudam entre meses (`INT64 × INT32`, `DOUBLE × INT64`)
  - **12M+ linhas/mês** (histórico e volume recente)
  - **~2 meses** de defasagem na publicação mensal
- **Fala curta:**
  - "Quem já consumiu os Parquets da TLC sabe que o maior risco não é só o volume: são as **27 variações de schema** ao longo do tempo e a publicação sem calendário fixo."
  - "Se você aponta uma tabela externa direto para todos os meses, uma única troca de tipo quebra a leitura inteira. A V1 foi desenhada para absorver isso sem intervenção manual."

---

### Slide 3 · Visão Geral — Arquitetura Ponta a Ponta (V1) `[03:00 – 05:30 | 2,5 min]`
- **Tela:** Fluxo horizontal limpo (sem poluição de detalhes) usando os logos reais em primeiro plano:
  - Controle (roxo `#660099`): `scheduler logo.png` → `workflows logo.png`
  - Dados (verde `#82D400`): `NYC TLC` → `cloud run job logo.png` → `gcs logo.png` → `dataform logo.png` + `BigQuery logo.png` → `datastudio logo.png`
  - Transversal: `logging logo.png` + `artifact registry logo.png`
- **Fala curta:**
  - "Toda a V1 é **100% serverless**: nada fica ligado 24/7 esperando arquivo novo."
  - "Na linha roxa temos o controle (Scheduler e Workflows); na linha verde, o dado puro (Cloud Run Job, GCS, Dataform/BigQuery e Looker Studio). Cada etapa tem responsabilidade única."

---

### Slide 4 · Parada 2: Orquestração — Cloud Workflows `[05:30 – 09:30 | 4 min]`
- **Tela (Diagrama 1 — Complexidade Permitida):** `workflows logo.png` + `scheduler logo.png` no cabeçalho. Diagrama interativo de decisão baseado em `FLUXOS.wf` (`overview-diagrama.html`), destacando 3 pontos:
  1. **Modo agendado `{}`** (semanal) vs **Modo manual `{"inicio","fim"}`** (backfill isolado, trava `< 2011-01`).
  2. **Checagem `HEAD` antes de subir container:** sem mês novo = `0 s` de Job e `0 B` de BigQuery.
  3. **Two-phase commit no `watermark.json`:** só avança após `SUCCEEDED` do Dataform.
- **Fala curta:**
  - "Este é o primeiro dos dois fluxos mais densos da arquitetura: o **Cloud Workflows**."
  - "Como a TLC costuma atrasar cerca de 2 meses e sem calendário fixo, um cron simples deixaria buracos se vocês publicassem `2026-10` e `2026-11` juntos."
  - "No disparo semanal com `{}` vazio, ele lê o último mês concluído, faz `HEAD` mês a mês (até 6 por lote) e **para no primeiro ausente** para nunca pular um mês. Se não houver novidade, encerra em **zero bytes** sem sequer ligar o Cloud Run."
  - "Se houver meses novos, ele roda a ingestão e o Dataform e só avança o ponteiro no final (*two-phase commit*) — entregando um *catch-up* nível Airflow/Composer a custo serverless, enquanto backfills manuais rodam isolados sem bagunçar o cron."

---

### Slide 5 · Parada 3: Ingestão Fiel — Cloud Run Job + GCS `[09:30 – 12:00 | 2,5 min]`
- **Tela:** `cloud run job logo.png`, `gcs logo.png` e `parquet.png` em primeiro plano. 3 cards curtos:
  - **Cópia fiel:** Python 3.12 em streaming (`1 MiB`), sem PyArrow, sem alterar o Parquet.
  - **Idempotente:** checa se `raw/yellow/dt=AAAA-MM-01/` já existe antes de baixar.
  - **Atômico:** retry com backoff para 403/5xx; objeto só aparece completo no bucket.
- **Fala curta:**
  - "O **Cloud Run Job** faz uma coisa só: garantir que o Parquet da TLC chegue intacto ao GCS."
  - "Fazemos download em streaming para rodar enxuto em 512 MiB, sem PyArrow. O bucket vira nossa fonte da verdade imutável: se amanhã quisermos uma nova regra de negócio, reprocessamos direto do GCS sem baixar nada de novo."

---

### Slide 6 · Parada 4: Transformação & Qualidade — Dataform Medallion `[12:00 – 17:00 | 5 min]`
- **Tela (Diagrama 2 — Complexidade Permitida):** `dataform logo.png` + `BigQuery logo.png` no cabeçalho. Diagrama Medallion interativo baseado em `FLUXOS.dataform` (`overview-diagrama.html`), mostrando:
  - **Bronze (`mateus_bronze`):** Procedure mensal com `SAFE_CAST` para 21 colunas canônicas; 11 críticas obrigatórias (`ERRO_COLUNA_CRITICA`), 10 opcionais e registro de novas colunas em `auditoria_schema_drift` (`AVISO_COLUNA_EXTRA`).
  - **Silver (`mateus_silver`):** `_stg_classificado` lê a Bronze **1 única vez** (12 colunas), deduplica e aplica 11 regras → separa `yellow_viagens` (aprovadas) e `yellow_viagens_quarentena` (com motivo).
  - **Portão de Assertions (3 na Silver + 6 na Gold):** se o invariante `bronze = aprovadas + quarentena + duplicatas` não fechar em `0`, **a Gold não atualiza**.
  - **Gold (`mateus_gold`):** 5 tabelas incrementais 100% aditivas por partição `dt`.
- **Fala curta:**
  - "Aqui está o coração analítico da V1: o **Dataform** orquestrando a arquitetura Medallion no BigQuery."
  - "Na **Bronze**, carregamos mês a mês com uma Stored Procedure: se faltar coluna crítica, ela barra na hora; se surgir coluna nova, registra na auditoria e não quebra o pipeline."
  - "Na **Silver**, lemos a Bronze uma única vez para economizar custo, removemos duplicatas e mandamos corridas anômalas para a **quarentena** com o motivo exato — nada é jogado fora às escuras."
  - "Antes de atualizar a **Gold**, rodam **assertions bloqueantes**: o número de linhas precisa fechar exatamente. Se não fechar, o dashboard continua exibindo o último dado íntegro."

---

### Slide 7 · Parada 5: Segurança (IAM) & FinOps `[17:00 – 19:30 | 2,5 min]`
- **Tela:** 2 colunas limpas (`IAM` em `#660099` vs `FinOps` em `#82D400`) + `logging logo.png`.
  - **IAM:** Zero chaves `.json` · Zero `Owner/Editor/Viewer` · **5 Service Accounts** isoladas por etapa (`sa-scheduler`, `sa-workflows`, `sa-ingestao`, `sa-dataform`, `sa-cloudbuild`).
  - **FinOps:** Poda por partição `dt` + leitura única na Silver → execução completa de `2026-09` consome **~1,2 GiB** no BigQuery; semana sem arquivo novo = **0 B**.
- **Fala curta:**
  - "Em segurança, eliminamos qualquer chave `.json` estática e papéis amplos. São **5 Service Accounts** isoladas: quem baixa da internet não acessa o BigQuery, e quem transforma no BigQuery não pode apagar o dado bruto."
  - "Em custo, todas as tabelas e assertions são filtradas por partição `dt`. Um mês completo ponta a ponta lê cerca de **1,2 GiB** no BigQuery, protegendo folgadamente nossa cota."

---

### Slide 8 · Parada 6: Looker Studio & Demo ao Vivo `[19:30 – 25:00 | 5,5 min]`
- **Tela:** `datastudio logo.png` + resumo visual das **4 páginas** sobre `mateus_gold` (recorte padrão `2026-08`–`2026-09`: **6.572.048 corridas aprovadas** / **US$ 203,14M**):
  1. **Pulso Executivo** (`kpi_diario`, `pagamentos_mensal`)
  2. **Ritmo & Mobilidade** (`perfil_horario`)
  3. **Geografia & Aeroportos** (`zonas_mensal`)
  4. **Governança & Qualidade** (`qualidade_mensal` — check invariante = `0`)
- **Demo ao Vivo (3–4 min dentro deste bloco):**
  1. Abrir o Looker Studio e navegar rapidamente pelas 4 páginas (destacando a página de Qualidade com invariante `0`).
  2. Rodar o short-circuit no terminal (`0 B` no BigQuery):
     ```powershell
     gcloud workflows run mateus-pipeline-yellow --project=lab-da-academy --location=us-central1 --data='{}'
     ```
- **Fala curta:**
  - "Na camada Gold entregamos apenas somas e contagens — as médias e percentuais são calculados no Looker como razão de somas, evitando distorções em qualquer filtro."
  - "Vou mostrar agora o painel funcionando ao vivo com os dados de agosto e setembro de 2026 e disparar uma execução do Workflow para vocês verem o curto-circuito de zero bytes na prática."

---

### Slide 9 · Próxima Corrida: Roadmap Pós-V1 (V2) `[25:00 – 26:30 | 1,5 min]`
- **Tela:** Fundo `Wallpaper gradiente.png` (ou `#1A351F` com acentos `#BD4AFF` / `#DAFF71`). 3 cards objetivos do que evolui após a V1:
  1. **Legado 2009–2010:** *point-in-polygon* na Bronze usando o shapefile das zonas (eras sem `LocationID`).
  2. **Mapa por Polígonos:** coluna `GEOGRAPHY` das 263 zonas no Looker Studio.
  3. **Automação de Deploy (CD):** já temos **CI** rodando testes e lint; o próximo passo é ativar o **CD automático** via trigger do Cloud Build no merge, além do `logging.logWriter` no Workflows.
- **Fala curta:**
  - "Tudo o que mostramos até aqui já está operando na V1. Como evolução natural para a V2, temos três frentes mapeadas: incorporar o histórico 2009–2010 via *point-in-polygon*, levar os polígonos exatos das zonas para o mapa do Looker e plugar o **CD automático** no Cloud Build sobre o **CI** que já temos rodando."

---

### Slide 10 · Chegada: Encerramento & Perguntas `[26:30 – 30:00 | 3,5 min]`
- **Tela:** Fundo `Wallpaper-preto.png`, `yellow-taxi.png` + `NYC TLC logo.png`, frase curta: *"Dados confiáveis, auditáveis e sob demanda."* + espaço aberto para Q&A.
- **Fala curta:**
  - "Com isso concluímos a apresentação da V1. Ficamos à disposição para dúvidas técnicas sobre arquitetura, qualidade dos dados ou operação na nuvem."
