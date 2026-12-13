-- Migração única da bronze para a V2 NDJSON: de 21 colunas tipadas para o envelope JSON.
--
-- Por quê: na V2 quem grava a bronze é o Cloud Run Job (ingestion/bronze.py), com
-- `load_table_from_file` em `yellow_viagens$AAAAMM01` (WRITE_TRUNCATE, schema dt DATE,
-- data_ingestao TIMESTAMP, payload JSON, partição DAY em dt). Numa tabela com o schema de
-- 21 colunas esse load falha, e o Dataform (bronze como `declaration`) não cria nem altera a
-- tabela. A partição precisa ser DIÁRIA em dt: com outra, o load falha por particionamento
-- incompatível. As colunas ficam NULLABLE, como no schema do load (REQUIRED aqui faria o
-- load falhar por mudança de modo).
--
-- Quando rodar: uma vez, à mão, DEPOIS do IAM da sa-ingestao no BigQuery e ANTES da primeira
-- execução da V2 (job + Dataform). A tabela antiga não é apagada: vira yellow_viagens_v1,
-- para comparar a V1 com a V2 e voltar atrás se preciso. Os dois comandos só mexem em
-- metadados (0 B processados); a cobrança de armazenamento da _v1 continua até ela ser
-- apagada. Depois da migração, os meses que já estão no GCS precisam ser recarregados pelo
-- job (hoje ele pula o mês que já tem parquet no bucket: ver o resumo da entrega).
--
-- ANTES: pause o Scheduler e só o reative depois de recarregar os meses e conferir 2022-01.
-- Com a bronze vazia, uma execução do Dataform apagaria a janela da silver e da gold
-- (DELETE da janela + INSERT de zero linhas). Rode com o perfil eu-restrito (sa-dev-simulacao).
-- Rollback (antes da recarga): DROP da tabela nova e RENAME de yellow_viagens_v1 de volta.
--
-- O projeto não fica no SQL: ele vem só do --project_id.
--   bq query --project_id=nyc-taxi-lab-dev --use_legacy_sql=false --dry_run < sql/migracao_bronze_ndjson.sql
--   bq query --project_id=nyc-taxi-lab-dev --use_legacy_sql=false < sql/migracao_bronze_ndjson.sql

ALTER TABLE bronze.yellow_viagens RENAME TO yellow_viagens_v1;

CREATE TABLE bronze.yellow_viagens (
  dt DATE,
  data_ingestao TIMESTAMP,
  payload JSON
)
PARTITION BY dt
OPTIONS (
  description = 'Corridas brutas da TLC (V2 NDJSON): dt, data_ingestao e payload JSON com as chaves em minúsculas. Carregada pelo Cloud Run Job, uma partição por mês.'
);
