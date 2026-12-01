---
paths:
  - "transformations/**"
  - "**/*.sql"
  - "**/*.sqlx"
---

# BigQuery e Dataform (Arquitetura Medallion)

- **Datasets e Camadas (`us-central1`):**
  - `bronze`: Tabela Externa Parquet com Hive partitioning (`gs://$GCS_BUCKET/raw/yellow/dt=AAAA-MM-01/`, `dt` vira DATE) lendo arquivos já com contrato físico alinhado pelo `PyArrow` (colunas em minúsculo) + tabela externa CSV `taxi_zone_lookup` (`raw/misc/taxi_zone_lookup.csv`, 265 zonas). Zero duplicação do bruto em armazenamento nativo. O legado `raw/yellow_legacy/` **não** entra na bronze no Nível 1.
  - `silver`: Tabela nativa incremental particionada pelo mês `dt`, reescrevendo as partições da janela a cada run (efeito de `insert_overwrite`; no Dataform, provavelmente `pre_operations` com `${when(incremental(), "DELETE … WHERE dt IN (…)")}` + insert incremental, usando a mesma variável de janela do `SELECT`; sem o `when`, o primeiro run e o `--full-refresh` quebram porque a tabela não existe — confirmar no passo 6). Clusterizada por `data_embarque, pulocationid`: o BigQuery não clusteriza por expressão, então materialize `data_embarque = DATE(tpep_pickup_datetime)`. Faz `SAFE_CAST` para os tipos semânticos finais, aplica a deduplicação da Q5 (`QUALIFY ROW_NUMBER() OVER (...) = 1`) e calcula as flags booleanas de **corrida válida** e de cada motivo de falha (`falha_distancia`, `falha_valor`, `falha_ordem`, `falha_duracao`, `falha_origem`, `falha_destino`). Mantenha essas flags na `silver` para atender tanto Q1–Q6 (todas as corridas) quanto Q7–Q9 (apenas corridas válidas).
  - `gold`: Tabelas agregadas leves de negócio (resumo diário, meios de pagamento, ranking de zonas/boroughs, horários de pico) que alimentam exclusivamente o Looker Studio (Data Studio).
  - `dataform_assertions`: Views de qualidade geradas pelas assertions do Dataform.
- **Regras de negócio:** a corrida válida e a deduplicação seguem exatamente `docs/contexto/desafio-sql.md` (Q4 e Q5). Na janela `2022-01`, os resultados devem bater com o gabarito DuckDB em `tests/gabarito/` (passo 3 do roadmap) (cuidado com datas outliers dentro do arquivo de jan/2022 ao particionar: particione pelo mês de referência `dt` para não perder linhas do arquivo nem estourar o limite de 4.000 partições).
- **Evolução de janelas:** a janela é a variável `data_inicio` no `workflow_settings.yaml` (Nível 1: `2021-01-01`), nunca fixa no SQL. Anos anteriores (`2020→2011` e legado `2009–2010` sem `LocationID`) entram no Nível 3 após validação do MVP.
- **Cota de 50 GiB/dia:** backfill completo da silver em lotes (ex.: por ano) e a gold depois, para não estourar a cota num dia só.
- **Diferenças entre DuckDB e BigQuery:**

  | DuckDB | BigQuery |
  |---|---|
  | `epoch(b - a)` | `TIMESTAMP_DIFF(b, a, SECOND)` |
  | `read_parquet` | Tabela Externa Parquet (`bronze`) |
  | `QUALIFY` | Também existe nativamente no BigQuery |

- **No Dataform:** sempre use `ref()`/`${ref(...)}`, nunca nome fixo de projeto/tabela. Use `assertions` (`uniqueKey`, `nonNull`, `rowConditions`).
- **Custo e Proteção:**
  - Toda query nova sobre tabelas grandes passa antes por `bq query --dry_run --use_legacy_sql=false '...'` (regra reforçada pelo hook `guard-bq.sh`). Informe os bytes estimados e peça confirmação.
  - **Atenção em Tabela Externa:** o `--dry_run` sobre tabela externa pode reportar `0 B` antes da execução; exija sempre filtro explícito na coluna de partição Hive (`dt`) e nunca faça `SELECT *`.
