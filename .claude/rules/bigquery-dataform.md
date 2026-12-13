---
paths:
  - "transformations/**"
  - "**/*.sql"
  - "**/*.sqlx"
---

# BigQuery e Dataform (Arquitetura Medallion)

- **Datasets e Camadas (`us-central1`):**
  - `bronze` (V2 NDJSON): tabela **nativa** `yellow_viagens` com só 3 colunas, `dt DATE` (partição **diária**, sempre dia 01), `data_ingestao TIMESTAMP` e `payload JSON` (todas as colunas do arquivo, **chaves em minúsculas**, porque o JSON é case-sensitive). **Quem cria e carrega é o Cloud Run Job** (`ingestion/bronze.py`, `WRITE_TRUNCATE` em `yellow_viagens$AAAAMM01`); no Dataform ela é só `declaration`. A operação `bronze.auditoria_schema_drift` compara `JSON_KEYS(payload)` de cada mês da janela com o contrato da **era do mês** (`includes/contrato.js`: `eraDoMes`, `< 2010-01-01` = 2009, `< 2011-01-01` = 2010, senão 2011+) e **só registra** (`ERRO_COLUNA_CRITICA` ou `AVISO_COLUNA_EXTRA`, sem travar a bronze nem a silver). A assertion `bronze_sem_coluna_critica_ausente` falha com `ERRO_COLUNA_CRITICA` na janela, e as 5 tabelas da `gold` a listam em `dependencies` (o `dependOnDependencyAssertions` não basta: a gold não lê a auditoria). Também na bronze: as tabelas externas `taxi_zone_lookup` (CSV, 265 zonas) e `taxi_zones` (NDJSON com WKT). O bucket guarda o parquet da TLC **sem alteração**. Migração única da tabela V1 (21 colunas) em `sql/migracao_bronze_ndjson.sql`. O legado 2009–2010 (`raw/yellow_legacy/`) entra na mesma bronze (nível 3).
  - **Entrada da `silver` (V2):** `silver._stg_classificado` extrai as 12 chaves do `payload` com funções tolerantes (`EXTRACAO` em `includes/silver.js`): `LAX_INT64(payload.x)`, `LAX_FLOAT64(payload.x)` e `SAFE_CAST(JSON_VALUE(payload.x) AS TIMESTAMP)`. Tipo errado ou chave ausente vira `NULL`, que as regras mandam para a quarentena. Use notação de ponto estática (`payload.vendorid`): o BigQuery lê só essas subcolunas. **Legado 2009–2010:** `COALESCE` das chaves antigas depois da extração (`CHAVES_LEGADO`), fornecedor e pagamento em texto mapeados (`FORNECEDOR_LEGADO`, `PAGAMENTO_LEGADO`: `CR%`→1, `CA%`/`CSH`→2, `NO%`→3, `DIS%`→4, outro texto→5, nulo continua nulo) e a zona por point-in-polygon: pontos distintos dentro da caixa de NYC, `ST_CONTAINS` contra `dim_zonas.geometria` e **uma zona por ponto** (`MIN`), para nunca duplicar a corrida.
  - `silver`: Tabela nativa incremental particionada pelo mês `dt`, reescrevendo apenas as partições do intervalo `[data_inicio, data_fim]` a cada run (`pre_operations` com `${when(incremental(), "DELETE … WHERE dt BETWEEN …")}` + insert incremental, usando as mesmas variáveis do `SELECT`; sem o `when`, o primeiro run e o `--full-refresh` quebram porque a tabela não existe). Clusterizada por `data_embarque, pulocationid`: o BigQuery não clusteriza por expressão, então materialize `data_embarque = DATE(tpep_pickup_datetime)`. Faz `SAFE_CAST` para os tipos semânticos finais, aplica a deduplicação da Q5 (`QUALIFY ROW_NUMBER() OVER (...) = 1`) e calcula as flags booleanas de **corrida válida** e de cada motivo de falha (`falha_distancia`, `falha_valor`, `falha_ordem`, `falha_duracao`, `falha_origem`, `falha_destino`). Mantenha essas flags na `silver` para atender tanto Q1–Q6 (todas as corridas) quanto Q7–Q9 (apenas corridas válidas).
  - `gold`: 5 tabelas agregadas leves de negócio (`kpi_diario`, `qualidade_mensal`, `pagamentos_mensal`, `perfil_horario`, `zonas_mensal`), que alimentam exclusivamente o Looker Studio. Como a `silver`: `type: "incremental"`, `partitionBy: "dt"`, `protected: true`, `DELETE` da janela no `pre_operations` com `when(incremental())`, e mais `dependOnDependencyAssertions: true`. Só colunas **aditivas** (somas e contagens): médias e % são razão de somas no Looker Studio. Lógica comum em `includes/gold.js`. A conferência de Q1–Q9 é `scripts/conferir_gold.py`, contra `tests/gabarito/esperado_2022_01_dedup.json`.
  - `dataform_assertions`: Views de qualidade geradas pelas assertions do Dataform.
- **Regras de negócio e Reconciliação:** a corrida válida e a deduplicação seguem `docs/contexto/desafio-sql.md` (Q4 e Q5). **Decisão inegociável:** a `silver` deduplica fisicamente mantendo **apenas 1 linha** (`QUALIFY ROW_NUMBER() ... = 1`, sem criar flag de duplicata). Logo, em `2022-01`, `bronze` = `2.463.931` (Q1), `silver` = `2.452.562` e soma `47.411.294,73` (Q5), e as tabelas da `gold` (derivadas da `silver` limpa) reconciliam contra o DuckDB aplicado sobre a base já deduplicada da Q5. Particione `bronze` e `silver` sempre pelo mês de referência do arquivo `dt` (o arquivo de jan/2022 tem outliers de `2008-12-31` a `2022-05-18`).
- **Evolução de janelas:** a janela usa as variáveis `data_inicio` e `data_fim` no `workflow_settings.yaml` (sobrescritas em runtime pelo Cloud Workflows via `codeCompilationConfig.vars` tanto na janela móvel quanto em backfills), nunca fixas no SQL. Anos anteriores (`2020→2011` e legado `2009–2010` sem `LocationID`) entram no Nível 3 após validação do MVP.
- **Cota de 50 GiB/dia:** backfill completo da silver em lotes (ex.: por ano) e a gold depois, para não estourar a cota num dia só.
- **Diferenças entre DuckDB e BigQuery:**

  | DuckDB | BigQuery |
  |---|---|
  | `epoch(b - a)` | `TIMESTAMP_DIFF(b, a, SECOND)` |
  | `read_parquet` | `bronze` nativa com `payload JSON`, carregada pelo job |
  | `QUALIFY` | Também existe nativamente no BigQuery |

- **No Dataform:**
  - Sempre use `ref()`/`${ref(...)}`, nunca nome fixo de projeto/tabela.
  - **Repositório Git interno nativo da GCP:** código versionado localmente em `transformations/` (validado com `dataform compile`), enviado ao workspace do Dataform e promovido com *Push to default branch* (branch interna `main`, compilada pelo Workflows com `"gitCommitish": "main"`, sem GitHub remoto nem Secret Manager).
  - **Assertions e bloqueio de falhas:** por padrão, uma assertion que falha na `silver` **não** impede a execução da `gold`. Configure `dependOnDependencyAssertions: true` no `config` das tabelas da `gold` (e `dependencies` quando aplicável) para travar o pipeline antes de sujar o Looker Studio.
  - **Proteção de custo nas Assertions:** assertions built-in (`uniqueKey`, `nonNull`, `rowConditions`) varrem a tabela inteira — use-as livremente apenas na `gold` (pequena/agregada). Em tabelas grandes (`bronze`/`silver`), escreva assertions customizadas (`type: "assertion"`) **sempre filtrando `dt` na janela ativa** para não estourar a cota de 50 GiB/dia.
- **Custo e Proteção:**
  - Toda query nova sobre tabelas grandes passa antes por `bq query --dry_run --use_legacy_sql=false '...'` (regra reforçada pelo hook `guard-bq.sh`). Informe os bytes estimados e peça confirmação.
  - **Load:** `LOAD DATA` não cobra bytes processados, mas o armazenamento nativo conta (10 GiB grátis). Rode o `--dry_run` antes mesmo assim.
  - **Atenção em Tabela Externa (zonas):** o `--dry_run` sobre tabela externa pode reportar `0 B` antes da execução. Na `bronze`, sempre filtre `dt` e nunca faça `SELECT *`.
