---
paths:
  - "transformations/**"
  - "**/*.sql"
  - "**/*.sqlx"
---

# BigQuery e Dataform

- **Camadas:**
  - `raw`: tabela externa ou carga do parquet como veio.
  - `staging`: nomes e tipos padronizados entre as 3 eras de schema.
  - `trusted`: regra de corrida válida e deduplicação.
  - `marts`: agregações para o dashboard.
- A **corrida válida** e a **deduplicação** seguem exatamente `docs/contexto/desafio-sql.md` (Q4 e Q5). Reaproveite essa lógica.
- 2009 e 2010 **não têm** `PULocationID`/`DOLocationID`, só latitude e longitude. Não aplique a condição de LocationID entre 1 e 263 sem decidir com o usuário como tratar essa era (geo com `taxi_zones` ou separar a era).
- **Diferenças entre DuckDB e BigQuery:**

  | DuckDB | BigQuery |
  |---|---|
  | `epoch(b - a)` | `TIMESTAMP_DIFF(b, a, SECOND)` |
  | `read_parquet` | tabela externa ou `LOAD DATA` |
  | `QUALIFY` | também existe no BigQuery |
- **Tabelas grandes:** `PARTITION BY DATE(tpep_pickup_datetime)` e `CLUSTER BY PULocationID`.
- **No Dataform:** sempre `ref()`, nunca nome de tabela fixo. Use `assertions` (`uniqueKey`, `nonNull`, `rowConditions`) para a qualidade dos dados.
- **Custo:** query nova sobre dados grandes passa antes por `bq query --dry_run --use_legacy_sql=false '...'`. Informe os bytes processados e peça confirmação. O hook `guard-bq.sh` reforça essa regra.
