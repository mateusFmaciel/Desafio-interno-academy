-- OBSOLETO NA V2 NDJSON: NÃO RODAR. O OVERWRITE recriaria bronze.yellow_viagens com o schema
-- antigo (colunas tipadas) e quebraria a carga do job (payload JSON). Fica só como histórico.
--
-- Baseline 2022: carrega os 12 parquets brutos da TLC numa tabela nativa da bronze.
--
-- Temporário: no passo do Dataform, isto vira uma `operation` e ganha o contrato de
-- tipos para 2021+ (staging por mês + INSERT ... SELECT CAST). Em 2022 os 12 arquivos
-- têm o mesmo schema (as mudanças de tipo começam em 2023-02), então um LOAD basta.
--
-- `dt` vem do caminho hive (raw/yellow/dt=AAAA-MM-01/) e vira DATE. É o mês de
-- referência do arquivo, não a data da corrida: corridas fora do mês não se perdem.
--
-- Idempotente: OVERWRITE regrava a tabela inteira (no baseline, só 2022).
-- Load não cobra bytes processados. Rodar (o bucket não fica fixo no código):
--   sed "s/{{GCS_BUCKET}}/$GCS_BUCKET/g" sql/bronze_yellow_2022.sql \
--     | bq query --use_legacy_sql=false --dry_run      # primeiro o dry-run
--   sed "s/{{GCS_BUCKET}}/$GCS_BUCKET/g" sql/bronze_yellow_2022.sql \
--     | bq query --use_legacy_sql=false

LOAD DATA OVERWRITE bronze.yellow_viagens
PARTITION BY dt
FROM FILES (
  format = 'PARQUET',
  uris = ['gs://{{GCS_BUCKET}}/raw/yellow/dt=2022-*'],
  hive_partition_uri_prefix = 'gs://{{GCS_BUCKET}}/raw/yellow'
)
WITH PARTITION COLUMNS (dt DATE);
