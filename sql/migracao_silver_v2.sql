-- Migração única da silver para a V2 do Dataform (projeção de 15 colunas).
--
-- Por quê: a V2 deixou de levar para a silver as 9 colunas opcionais que a gold não usa.
-- Numa tabela incremental que JÁ EXISTE, o Dataform 3.1.10 monta o INSERT com as colunas
-- da tabela de destino (onSchemaChange padrão = IGNORE), não com as da query. Sem esta
-- migração, a primeira execução falha com "Unrecognized name: ratecode_id".
--
-- Quando rodar: uma vez, ANTES da primeira execução da V2, e só se as tabelas já existirem
-- no projeto. Num projeto em que a silver ainda não foi criada, não precisa (o Dataform cria
-- as tabelas já com as 15 colunas), e aqui daria erro: o BigQuery não aceita
-- ALTER TABLE IF EXISTS com DROP COLUMN. Idempotente (DROP COLUMN IF EXISTS); só mexe em
-- metadados, sem ler dados (0 B processados). As partições antigas perdem essas 9 colunas, que continuam
-- intactas na bronze (21 colunas) e no parquet do GCS.
--
-- O projeto não fica no SQL (DROP COLUMN não tem volta): ele vem só do --project_id.
--   bq query --project_id=lab-da-academy --use_legacy_sql=false --dry_run < sql/migracao_silver_v2.sql
--   bq query --project_id=lab-da-academy --use_legacy_sql=false < sql/migracao_silver_v2.sql

ALTER TABLE mateus_silver.yellow_viagens
  DROP COLUMN IF EXISTS ratecode_id,
  DROP COLUMN IF EXISTS store_and_fwd_flag,
  DROP COLUMN IF EXISTS extra,
  DROP COLUMN IF EXISTS mta_tax,
  DROP COLUMN IF EXISTS tolls_amount,
  DROP COLUMN IF EXISTS improvement_surcharge,
  DROP COLUMN IF EXISTS congestion_surcharge,
  DROP COLUMN IF EXISTS airport_fee,
  DROP COLUMN IF EXISTS request_source;

ALTER TABLE mateus_silver.yellow_viagens_quarentena
  DROP COLUMN IF EXISTS ratecode_id,
  DROP COLUMN IF EXISTS store_and_fwd_flag,
  DROP COLUMN IF EXISTS extra,
  DROP COLUMN IF EXISTS mta_tax,
  DROP COLUMN IF EXISTS tolls_amount,
  DROP COLUMN IF EXISTS improvement_surcharge,
  DROP COLUMN IF EXISTS congestion_surcharge,
  DROP COLUMN IF EXISTS airport_fee,
  DROP COLUMN IF EXISTS request_source;
