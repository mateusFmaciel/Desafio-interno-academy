# Estado

- **Atualizado em:** 2026-12-01, branch `feat/gabarito-duckdb` (pronta para commit e PR).
- **Fase atual:** etapa 4. **Passos 0 a 7 concluídos** (PR #5 da ingestão mergeado; gabarito DuckDB de `2022-01` pronto com 30 testes verdes). **Prazo alvo do usuário: quinta-feira às 13h.** Próximo: commitar/mergear `feat/gabarito-duckdb` → **unificar Passos 8 + 9 numa única entrega definitiva do Dataform** (`bronze` já com Stored Procedure dinâmica multi-era + `silver` deduplicada + `gold` + assertions).

## Mudança de plano (decisão do usuário, 2026-12-01)
- **O Cloud Run Job só ingere.** O parquet vai para o bucket byte a byte como a TLC publica (o layout `raw/yellow/dt=AAAA-MM-01/` não mudou). `ingestion/contrato.py` e o `pyarrow` saíram (o pyarrow pode voltar no futuro, se o usuário pedir).
- **O contrato de tipos foi para o BigQuery.** A `bronze` virou tabela **nativa** carregada por `LOAD DATA`. Em 2022 os 12 meses têm o mesmo schema, então um único load basta (`sql/bronze_yellow_2022.sql`). Para 2021+ (passo 9): staging por mês + `INSERT … SELECT CAST`. Um segundo Cloud Run Job para o contrato só volta se esse SQL não der conta.
- **Mês ausente no site:**
  - Com período informado à mão: `HEAD` em todos os meses pendentes; se algum faltar (ou não der para conferir), `ERROR` com a lista e exit 1 **antes de baixar qualquer coisa**.
  - Na janela móvel: "ainda não publicado" vira `INFO` (exit 0), e "não deu para conferir" vira falha, mas não trava os outros meses.
- **Mês já no destino:** `INFO` e pula, sem consultar o site. Período parcial: só o que falta é baixado.

## Feito nesta sessão
- `download.py`: retry compartilhado (`_requisitar`) + `existe_na_origem` (HEAD). `job.py`: pendentes → HEAD → download, com o resumo `gravados/ja_existiam/nao_publicados/falhas`. `cli.py`: `exigir_publicados = --inicio informado`. O `eh_recente` saiu.
- **20 testes offline** (`docs/testes.md` atualizado). O `TlcFake` anota `(método, url)`, e `tlc.downloads()` mostra só os GETs.
- **Smokes reais (sem GCP):** 2026-11/12 → exit 1, nada gravado; 2022-01 gravado com 38.139.949 bytes (= `Content-Length`), e a 2ª execução pulou. A **imagem Docker** foi construída e rodada local: os mesmos dois resultados.
- `Dockerfile` (`python:3.12-slim` + uv 0.13.3, `uv sync --locked --no-dev`, `USER nobody`) e `.gcloudignore` em lista de permissão (só Dockerfile, pyproject, uv.lock, .python-version e `ingestion/`).
- `sql/bronze_yellow_2022.sql` (`LOAD DATA OVERWRITE bronze.yellow_viagens PARTITION BY dt ... WITH PARTITION COLUMNS (dt DATE)`, com o bucket como placeholder `{{GCS_BUCKET}}`). A **sintaxe não foi conferida na doc** (WebFetch bloqueado nesta sessão): o `--dry_run` do passo 6 valida. Fallback: `bq load --source_format=PARQUET --hive_partitioning_mode=CUSTOM`.
- Docs alinhados: `arquitetura.md` (seções 1, 4, 5, 6 e custo), `CLAUDE.md`, as rules `ingestion.md` e `bigquery-dataform.md`, `iam.md` (só o texto), `dataset.md` e `roadmap.md`.
- Revisão (agente genérico com as instruções do `code-reviewer`; o subagente do projeto não estava registrado na extensão do VS Code): sem crítico. Corrigidos: falha de HEAD na janela móvel não trava mais os outros meses, log separando `nao_publicados` e `nao_conferidos`, teste do ramo 5xx e as zonas na janela móvel.

## Passo 7: gabarito DuckDB (2026-12-01, branch `feat/gabarito-duckdb`, sem commit)
- `tests/gabarito/desafio.sql` (Q1–Q9, decisões de desempate comentadas), `gabarito.py` (separa por `-- Qn` e executa), `gerar_esperado.py` (CLI) e `esperado_2022_01.json` (gerado com `SET threads = 1`: duas gerações idênticas). 8 testes sintéticos em `tests/test_gabarito.py`.
- Dados reais em `dados/` (ignorado), baixados com a própria ingestão (`--destino local`). Para regenerar: `uv run python -m tests.gabarito.gerar_esperado --parquet dados/raw/yellow/dt=2022-01-01/yellow_tripdata_2022-01.parquet --zonas dados/raw/misc/taxi_zone_lookup.csv`.
- Armadilha: o DuckDB lê `dt=2022-01-01/` do caminho como partição hive e cria uma 20ª coluna `dt`. O gerador usa `hive_partitioning = false`. **No BigQuery, a `bronze` tem `dt` de propósito**: a Q1 do passo 8 deve listar as colunas sem a `dt`.
- Q6 agrupa por `LocationID`, porque os IDs 103–105 têm o mesmo nome de zona.
- **Decisões fechadas pelo usuário para EDA + Passo 8+9 (Dataform):**
  - **Medallion estrito (zero pulo `bronze → gold`):** `bronze.taxi_zone_lookup` → `silver.dim_zonas` (265 linhas com fallback); contagem pré/pós-dedup da Q5 fica em `silver.auditoria_deduplicacao`. A `gold` lê exclusivamente a `silver`.
  - **Deduplicação física + Tabela de Quarentena na `silver`:** após deduplicação da Q5 (`QUALIFY ROW_NUMBER() ... = 1` pelo maior `total_amount`, sem flag de duplicata), corridas aprovadas vão para `silver.yellow_viagens` e rejeitadas vão para `silver.yellow_viagens_quarentena` (com `motivos_quarentena` em `ARRAY<STRING>`). Catálogo proposto de **12 regras** (6 obrigatórias Q4 + 6 extras justificadas), a serem medidas na EDA local antes da confirmação final do usuário.
  - **Looker Studio em 2 relatórios separados:** Relatório 1 (Negócio — 3 páginas: Executiva, Padrões Temporais/Mobilidade, Geografia/Aeroportos) e Relatório 2 (Governança/Qualidade — 1 página sobre `gold.qualidade_mensal` + quarentena por `VendorID`).
  - **EDA local 2011–2026 concluída e aprovada (`docs/dashboard-spec.md`, 2026-12-01):** D1–D5 fechadas (11 regras de quarentena: 1–7 e 9–12; regra 8 `fare_invalido` só como contador em `gold.qualidade_mensal`; Q5 pura; VendorID 4/5 = `"Outro"`; percentuais 0–100; colunas aditivas obrigatórias na `gold`; filtro global = período e `borough`/`classe_trajeto` locais na Página 3). Próximo passo: mergear `feat/gabarito-duckdb` + `docs/eda-dashboard-spec` na `main` e abrir branch `feat/dataform-medallion` para executar os Passos 8 + 9 unificados.
  - **Partição pelo mês de referência do arquivo (`dt`):** confirmado pelos outliers reais de `2022-01` (`2008-12-31` e `2022-05-18` na Q1). `bronze` e `silver` particionam por `dt` (mês da extração/arquivo) e a `silver` clusteriza por `data_embarque, pulocationid`.
  - **Zero retrabalho (Passos 8 e 9 unificados):** implementar direto a *Stored Procedure* dinâmica na `bronze` (`LOAD DATA OVERWRITE` mensal em staging + `INFORMATION_SCHEMA.COLUMNS` + `SAFE_CAST`) junto com `silver` (+ quarentena), `gold` e `assertions`.
  - **Escopo do Backfill MVP ajustado para `2022-01 → 2026-09` (5 anos, decisão do usuário em 2026-12-02):** como `2022` já está ingerido no GCS e na `bronze`, a ingestão do backfill cobre apenas `2023-01 → 2026-09` (45 meses), economizando tempo e cota diária. `2021` e `2011–2020` ficam para evolução posterior.
  - **Pós-MVP (sem lock-in):** `cloudbuild.yaml` + GitHub Actions, shapefile (`taxi_zones.zip` via join em `silver.dim_zonas`) e legado `2009–2010` (`raw/yellow_legacy/` via procedure dedicada inserindo na mesma `bronze.yellow_viagens`) ficam como evolução pós-entrega.
  - **Comparação com o BigQuery:** igualdade exata em contagens e textos, e tolerância relativa (`pytest.approx(rel=1e-9)`) em somas e médias de FLOAT64. O percentual da Q8 fica na escala 0–100.
  - Verificado: 2022-01 não tem fração de segundo nos timestamps, então `epoch` (DuckDB) e `TIMESTAMP_DIFF` (BigQuery) dão a mesma duração.

## EDA dos meses-sentinela (2026-12-01, branch `docs/eda-dashboard-spec`, sem commit)
- Branch criada **a partir da `feat/gabarito-duckdb`** (o PR do gabarito ainda não estava na `main`). Depois do merge dele, o PR desta mostra só os commits da EDA.
- Dados em `dados/` (fora do Git): 2011-01, 2015-06, 2019-06, 2022-01, 2023-02, 2025-01 e 2026-09 (último publicado; 2026-10 ainda dá 403). O script da EDA ficou no scratchpad da sessão (temporário); a reprodução está no anexo do `docs/dashboard-spec.md`.
- Conferência: em 2022-01, as 6 regras da Q4 antes da deduplicação batem exatamente com o gabarito (89.926), e a deduplicação dá 2.452.562.
- **`docs/dashboard-spec.md`** tem os achados, as 12 regras com os números reais, o contrato da `silver` (4 tabelas) e da `gold` (5 tabelas) e os 2 relatórios do Looker Studio.
- **Decisões pendentes do usuário (D1–D5 da seção 6 da spec):**
  - D1: aprovar as 12 regras.
  - D2: desempate da deduplicação no reenvio CMT/Flex Fare de 2026-09. Recomendação: manter a Q5 pura.
  - D3: `fare <= 0` com `total > 0` (Flex Fare do Curb em 2025-01, 2,7%). Recomendação: aprovar e só contar.
  - D4: VendorID 4 e 5 como "Outro".
  - D5: percentual na escala 0–100.
- Achados-chave: Flex Fare (`payment_type 0`) chega a 31% em 2026-09, com `passenger_count`/`RatecodeID` nulos. Helix (7) é 100% rejeitada (duração 0), e Myle (6) também (PU 265). CBD é cobrado em 65,6% → 75,6% das corridas, a US$ 0,75.
- Máquina com cerca de 6 GB de RAM: o `QUALIFY ROW_NUMBER()` do DuckDB estoura em meses de 13 M de linhas. Use `arg_max(rowid, total_amount)`, equivalente e conferido.

## Dataform bronze -> silver (2026-12-02, branch `feat/dataform-bronze-silver`)
- **Local pronto:** `transformations/` (9 ações: 2 operations da bronze, 4 tabelas da silver, 3 assertions; **sem gold**), `dataform compile` verde. CLI via Docker (`bash transformations/dataform.sh compile`, `@dataform/cli` 3.1.10); hook `.claude/hooks/dataform-compile.sh` ao editar `.sqlx`/`includes/*.js`/`workflow_settings.yaml`.
- `scripts/dataform_api.py` (sincronizar: reset -> pull -> writeFile -> commit -> push; executar: compilation da `main` + invocation sob a `sa-dataform`, só com `--tags bronze silver` para não rodar o `smoke_2022_01`). 37 testes.
- Revisão aplicada: staging por mês (`_stg_yellow_AAAAMM`), `protected: true` nas 3 incrementais, invariante parte do calendário da janela, janela validada na compilação (`AAAA-MM-01`), timeout na espera, sem nome pessoal no código.
- **Pendências da revisão (não aplicadas):**
  - Mês ainda não publicado derruba a procedure (o `LOAD DATA` não acha o arquivo). Resolver no Workflow (passo 11): limitar `data_fim` aos meses que existem no GCS.
  - O sync não remove arquivo apagado/renomeado na `main` do Dataform (evitado de propósito para não apagar o `smoke_2022_01` do usuário).
  - `SAFE_CAST` silencioso na bronze (mudança de tipo da TLC vira NULL sem aviso); dedup calculada 2x (silver e quarentena); regras SQL sem teste automático (o gabarito de 2022-01 na GCP é a prova).
- **Docker:** com o Airflow rodando, o container do Dataform morre por memória (`unexpected EOF`). Cache npm corrompido: `docker volume rm dataform-npm`.
- **⚠️ `jq` não instalado nesta máquina:** `guard-bq.sh`, `format.sh` e `verify.sh` saem sem fazer nada. Decidir: `winget install jqlang.jq` ou trocar por Python.
- **Validado na GCP em 2026-12-02 (2022-01):** repositório Dataform estava sem commits (o `smoke_2022_01` só existe no workspace `dev`); o 1º `sincronizar` criou a `main` (13 arquivos). Invocação sob a `sa-dataform` com `--tags bronze silver`: **SUCCEEDED**, 3 assertions verdes (LOAD DATA dentro de EXECUTE IMMEDIATE e transação na procedure funcionam). Conferência (60 MB): bronze 2.463.931, duplicatas 11.369, aprovadas 2.373.555 + quarentena 79.007 = **2.452.562**, soma Q5 **47.411.294,73**, rejeitadas pela Q4 78.559 e as 11 regras iguais à EDA, linha por linha; `dim_zonas` 265 (3 aeroportos).
- **Multi-era validada em 2026-12-02:** 2023-02 e 2025-01 ingeridos pelo Cloud Run Job (`"--args=--inicio=AAAA-MM,--fim=AAAA-MM"`: o `--args` recusa valor repetido) e processados pelo Dataform (SUCCEEDED, assertions verdes). Conferência dos 3 meses (238 MB): `bronze` = rodapé (2.463.931 / 2.913.955 / 3.475.226), duplicatas = EDA (11.369 / 21.825 / 52.539), rejeitadas pela Q4 = EDA (78.559 / 100.259 / 134.642), invariante 0 nos 3; `airport_fee` de 2023-02 preenchido em 2.837.138 (= total − Flex Fare); `cbd_congestion_fee` cobrado em 2.246.495 corridas de 2025-01 (receita na bronze US$ 1.679.956,50, abaixo da EDA porque a bronze ainda tem os estornos de −0,75).
- **Próximo:** desenhar e implementar a `gold` (passo 8) e a 2ª referência do gabarito (Q1–Q9 sobre a base deduplicada).
- **Passo 6 (histórico do plano, já executado):** (1) usuário: ADC impersonando `sa-dev-simulacao`; (2) dry-run da silver 2022-01; (3) `sincronizar`; (4) `executar` 2022-01 e conferir 2.463.931 / 2.452.562 / 47.411.294,73; (5) `gcloud run jobs execute` para 2023-02 e 2025-01; (6) `executar` nesses meses e conferir footer (2.913.955 e 3.475.226), invariante e `cbd_congestion_fee`.

## Próximo passo (baseline 2022; cada comando GCP pede autorização)
1. Commitar esta mudança (skill `commitar`) e abrir o PR de `feat/ingestao-local`. O CI precisa de `pass` explícito.
2. **Passo 4:** ADC impersonando a `sa-ingestao` → `uv run python -m ingestion --inicio 2022-01 --fim 2022-06 --destino gcs` (precisa de `GCS_BUCKET`).
3. **Passo 5:** `/deploy` (digitado pelo usuário) e execução com `--args=--inicio,2022-01,--fim,2022-12`: 6 meses "já existe" e 6 "gravado".
4. **Passo 6:** dry-run e depois o `LOAD DATA`. Conferir `COUNT(*)` por `dt` (2022-01 = 2.463.931) e o schema (19 colunas + `dt`).

## Pendências da ingestão
- **Refazer meses já gravados:** "pular se existe" não regrava quando a TLC republica um mês. Proposta: `--forcar` / `INGESTAO_FORCAR` ou comparar o ETag/`Content-Length` da origem.
- **Pré-checagem lenta para mês ausente:** cerca de 30 s por mês (5 tentativas com backoff). Dá para reduzir as tentativas do HEAD, se incomodar.
- **Janela móvel:** qualquer mês da janela de 5 ausente vira `INFO` (igual ao comportamento antigo do `eh_recente`). O revisor sugeriu tolerar só os 2–3 mais recentes. Decisão do usuário, ainda não tomada.
- **Upload no GCS:** definir `timeout`/`retry` explícitos em `DestinoGcs.enviar`. O `DestinoGcs` só é coberto pelo smoke.
- `INGESTAO_INICIO=""` (string vazia) no ambiente vira "período informado" e falha com exit 2. Isso só importa se o Workflow passar a variável vazia.
- Testes opcionais: retry em `httpx.TransportError` (rede caindo no meio do stream).

## Pendências fora da ingestão (retomar no passo indicado)
- **Mapa das zonas (shapefile):** entrou no planejamento (`docs/roadmap.md`, "Planejado: mapa das zonas"). O usuário pediu para **não criar nada** sobre isso por enquanto. Lookup e shapefile são estáticos (carga única).
- **`.env.example` (passo 0, bloqueia o passo 4):** ainda tem `BQ_DATASET` e faltam `JOB_SA`, `BUILD_SA`, `DATAFORM_REPO`, `WORKFLOW_NAME` e as variáveis da ingestão (`INGESTAO_INICIO`, `INGESTAO_FIM`, `INGESTAO_DESTINO`, `INGESTAO_RAIZ_LOCAL`, `GCS_BUCKET`). A leitura é bloqueada para o Claude (regra deny `Read(./.env.*)`), então o usuário aplica à mão.
- **Dataform, Contrato de Tipos e Orquestração Híbrida (decisão consolidada em 2026-12-01):**
  - **Git interno nativo da GCP** (sem GitHub remoto e sem Secret Manager): repositório já criado, testado sob `sa-dataform` (*Strict Act-As* validado com `smoke_2022_01`) e promovido para a branch interna `main` (`"gitCommitish": "main"`). Código-fonte também fica versionado localmente em `transformations/`.
  - **Stored Procedure mensal na `bronze` (Passo 9):** acionada por `operation` do Dataform para o intervalo `[data_inicio, data_fim]` — faz `LOAD DATA OVERWRITE` de 1 mês por vez em staging efêmera, lê `bronze.INFORMATION_SCHEMA.COLUMNS` e faz `DELETE` por `dt` + `INSERT … SELECT SAFE_CAST(...)` para o schema canônico.
  - **Cloud Workflows híbrido (`scheduling/pipeline.yaml`, Passo 11):** centraliza a janela `[data_inicio, data_fim]`. Se disparado vazio `{}` (Scheduler), chama o Job **sem overrides** (preservando `exigir_publicados=False` da janela móvel em `cli.py`) e passa a janela de 5 meses ao Dataform; se disparado manual `{"inicio", "fim"}` (backfill), injeta `INGESTAO_INICIO`/`INGESTAO_FIM` via `containerOverrides` no Job e repassa a mesma janela em `codeCompilationConfig.vars` ao Dataform, aguardando polling até `SUCCEEDED`. IAM da `sa-workflows` atualizado nos docs para `roles/run.jobsExecutorWithOverrides` + `roles/run.viewer` + `actAs` em `sa-ingestao` e `sa-dataform`.
  - **Assertions seguras em custo e bloqueantes:** `dependOnDependencyAssertions: true` nas tabelas da `gold`; assertions built-in apenas na `gold`, e `type: "assertion"` sempre filtrando `dt` na `bronze`/`silver` (proteção dos 50 GiB/dia).
  - **Looker Studio:** credencial do próprio desenvolvedor (sem `sa-bi-reader`). Especificação atualizada em `docs/requisicao-iam-corporativo.md`.
- **Etapa 2, antes da apresentação:** acesso do colega (cliente), só leitura ou revisão, e o hook `guard-iam.sh`.
- **Frequência do cron (passo 12):** semanal ou quinzenal.
- **Build/Deploy do Cloud Run Job (passo 5 → passo 14):** `gcloud run jobs deploy --source . --build-service-account` (GA e beta) não é reconhecida no `gcloud` do ambiente atual, e `gcloud builds submit --tag` falha com 403 no bucket padrão de logs (`*.cloudbuild-logs.googleusercontent.com`) porque `sa-cloudbuild` só tem `roles/logging.logWriter`. **Portanto, sempre será necessário usar um `cloudbuild-tmp.yaml` temporário (`options: { logging: CLOUD_LOGGING_ONLY }`) + `--gcs-source-staging-dir` + `gcloud run jobs deploy --image ...` até criarmos o `cloudbuild.yaml` definitivo (passo 14).**
- **Teste de ingestão no bucket (2026-12-01):** `2022-01` → `2022-12` já gravado em `gs://nyc-taxi-lab-dev-raw` rodando local com ADC impersonando `sa-ingestao` e `GOOGLE_CLOUD_PROJECT=nyc-taxi-lab-dev`.
- O commit do subagente `iam-reviewer` cita "Claude Code como implementador" no corpo. O usuário pode querer um amend.

## Máquina nova (o usuário trocou de computador em 2026-12-01)
- **Git:** só a conta `mateusFmaciel`, com o e-mail noreply (`git config --global user.email 356227373+mateusFmaciel@users.noreply.github.com`). Sem o `gh`, o push precisa de chave SSH ou HTTPS com token (PAT).
- **Python:** `uv sync` (3.12 + `uv.lock`). Prova: `uv run pytest` com 20 testes. **Docker** instalado (29.8).
- **gcloud (a partir do passo 4):** `docs/claude/iam-ambiente-simulado-dev.md`, com o perfil `eu-restrito` e o ADC impersonando a `sa-ingestao`.

## Armadilhas
- **Qualquer `gcloud`, `bq` ou `gsutil`, inclusive leitura, exige autorização explícita** (conta pessoal com cartão).
- Commits e PRs sem `Co-Authored-By` nem menção ao Claude (`.claude/rules/git.md`).
- Testes nunca usam rede: clientes fakes injetados e `DestinoLocal` em `tmp_path`.
- No Git Bash, `docker run`/`gcloud --args` com caminho `/tmp/...` precisam de `MSYS_NO_PATHCONV=1`.
