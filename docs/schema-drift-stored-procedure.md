# Tratamento de Schema Drift no BigQuery com Stored Procedure (Dataform)

Documento objetivo explicando **por que** o schema drift dos Parquets da TLC (NYC Yellow Taxi) quebra cargas tradicionais no BigQuery e **como** nossa *Stored Procedure* na camada `bronze` resolve cada caso em SQL puro.

---

## 1. O Problema

O Cloud Run Job grava no GCS o arquivo `.parquet` **exatamente como a TLC publica** (cópia fiel, sem reescrever em Python). Porém, entre 2021 e 2026 a TLC alterou o schema dos Parquets várias vezes:
- **Tipos diferentes:** `VendorID`/`PULocationID`/`DOLocationID` eram `INT64` e viraram `INT32` em `2023-02`; `passenger_count`/`RatecodeID` eram `DOUBLE` e viraram `INT64`.
- **Maiúsculas/minúsculas:** `airport_fee` virou `Airport_fee` em `2023-02`.
- **Colunas novas:** `cbd_congestion_fee` surgiu em `2025-01` e `request_source` em `2026-06`.

No BigQuery, **Tabela Externa** ou **`LOAD DATA` com curinga (`dt=*`)** não fazem coerção automática `INT64 ↔ FLOAT64` e falham na hora (`Field has changed type from FLOAT to INTEGER`).

---

## 2. A Lógica da Solução (em 4 passos)

Em vez de carregar vários meses juntos, a *Stored Procedure* `bronze.carregar_yellow_viagens` (acionada pelo Dataform) processa **1 mês por vez** dentro do intervalo `[data_inicio, data_fim]`:

```mermaid
flowchart LR
    GCS["1 Parquet do mês<br/>(GCS raw/)"] -->|"LOAD DATA OVERWRITE<br/>(grátis · schema do arquivo)"| STG["_stg_yellow_AAAAMM<br/>(staging efêmera · TTL 1h)"]
    STG -->|"1. Valida contrato<br/>2. Mapeia colunas"| META["INFORMATION_SCHEMA.COLUMNS<br/>(alvo × staging)"]
    META -->|"SQL dinâmico<br/>SAFE_CAST / NULL"| TX["BEGIN TRANSACTION<br/>DELETE dt + INSERT<br/>COMMIT"]
    TX --> BRZ["bronze.yellow_viagens<br/>(nativa · 21 cols · PARTITION BY dt)"]
    TX -->|"DROP TABLE"| END["Staging removida"]
```

Como **um único arquivo Parquet** tem schema interno 100% homogêneo, o `LOAD DATA` na staging efêmera **sempre funciona** — e o motor SQL do BigQuery (`SAFE_CAST`) faz a padronização que o `LOAD DATA` não suporta.

---

## 3. Como Cada Caso de Schema Drift é Tratado (com o Trecho Exato)

### A. Mudança de tipo (`INT64 ↔ INT32`, `DOUBLE ↔ INT64`, `STRING ↔ large_string`)
- **Como resolve:** o `LOAD DATA` carrega o mês na staging `_stg_yellow_AAAAMM` com o tipo nativo daquele arquivo. Depois, a SP consulta o tipo de destino em `INFORMATION_SCHEMA.COLUMNS` e gera dinamicamente `SAFE_CAST(coluna AS <TIPO_ALVO>)`.
- **Trecho que faz isso:**
```sql
FORMAT('SAFE_CAST(`%s` AS %s)', s.column_name, a.data_type)
```

### B. Mudança de maiúsculas/minúsculas (`airport_fee` vs `Airport_fee`)
- **Como resolve:** o cruzamento entre o contrato canônico (21 colunas), a tabela de destino (`a`) e a staging do mês (`s`) compara nomes com `LOWER(...)`. Assim `Airport_fee` (2023-02) e `airport_fee` (2022-01) caem automaticamente na mesma coluna de destino.
- **Trecho que faz isso:**
```sql
FROM UNNEST(contrato_21_colunas) AS c
JOIN `projeto.bronze.INFORMATION_SCHEMA.COLUMNS` AS a
  ON a.table_name = 'yellow_viagens' AND LOWER(a.column_name) = LOWER(c.nome)
LEFT JOIN `projeto.bronze.INFORMATION_SCHEMA.COLUMNS` AS s
  ON s.table_name = tabela_staging AND LOWER(s.column_name) = LOWER(c.nome)
```

### C. Coluna ausente em meses antigos (`cbd_congestion_fee` antes de 2025, `request_source` antes de 2026)
- **Como resolve:** graças ao `LEFT JOIN` acima, quando a coluna não existe na staging daquele mês (`s.column_name IS NULL`), a SP injeta `CAST(NULL AS <TIPO_ALVO>)` na posição exata da coluna.
- **Trecho que faz isso:**
```sql
IF(
  s.column_name IS NULL,
  FORMAT('CAST(NULL AS %s)', a.data_type),
  FORMAT('SAFE_CAST(`%s` AS %s)', s.column_name, a.data_type)
)
```

### D. Coluna nova inesperada no futuro (Contrato *Fail-Fast*)
- **Como resolve:** antes de inserir, a SP verifica se a staging trouxe alguma coluna fora do contrato de 21 colunas. Se sim, interrompe com `RAISE` explícito informando o mês e o nome da coluna nova, evitando perda silenciosa de dados.
- **Trecho que faz isso:**
```sql
SET fora_do_contrato = (
  SELECT STRING_AGG(s.column_name, ', ')
  FROM `projeto.bronze.INFORMATION_SCHEMA.COLUMNS` AS s
  WHERE s.table_name = tabela_staging
    AND LOWER(s.column_name) NOT IN (
      SELECT LOWER(c.nome) FROM UNNEST(contrato_21_colunas) AS c
    )
);
IF fora_do_contrato IS NOT NULL THEN
  RAISE USING MESSAGE = FORMAT('Colunas fora do contrato em %t: %s', mes, fora_do_contrato);
END IF;
```

### E. Idempotência e segurança contra duplicação (reprocessamento do mesmo mês)
- **Como resolve:** a substituição da partição `dt` roda dentro de uma transação atômica (`BEGIN TRANSACTION ... COMMIT`). O `DELETE WHERE dt = mes` é uma operação de metadado (0 bytes cobrados), e se o `INSERT` falhar, o `DELETE` sofre rollback. Ao final, a staging é apagada (`DROP TABLE`) — e já nasce com `expiration_timestamp` de 1 hora caso ocorra falha no meio.
- **Trecho que faz isso:**
```sql
BEGIN TRANSACTION;
DELETE FROM `projeto.bronze.yellow_viagens` WHERE dt = mes;
EXECUTE IMMEDIATE FORMAT(
  'INSERT INTO `projeto.bronze.yellow_viagens` (%s, dt) SELECT %s, DATE \'%t\' FROM `%s`',
  colunas_alvo, selecao, mes, staging
);
COMMIT TRANSACTION;

EXECUTE IMMEDIATE FORMAT('DROP TABLE IF EXISTS `%s`', staging);
```

### F. Meses ainda não publicados na rotina agendada (`ignorar_ausentes`)
- **Como resolve:** no cron semanal (janela móvel de 5 meses), os meses mais recentes ainda não existem no GCS. Com `ignorar_ausentes = TRUE`, o bloco `EXCEPTION WHEN ERROR` tolera exclusivamente erros de arquivo inexistente no **final** da janela (barrando buracos no meio e falhando se nenhum mês carregar). No backfill manual (`FALSE`), qualquer ausência falha imediatamente.
- **Trecho que faz isso:**
```sql
EXCEPTION WHEN ERROR THEN
  IF ignorar_ausentes
     AND REGEXP_CONTAINS(LOWER(@@error.message), r'not found: uris|matched no files|no such object') THEN
    SET carregado = FALSE;
    SET primeiro_ausente = COALESCE(primeiro_ausente, mes);
  ELSE
    RAISE;
  END IF;
```



---

<details>
<summary><strong>5. Código SQL Completo — <code>bronze.carregar_yellow_viagens</code></strong></summary>

```sql
CREATE OR REPLACE PROCEDURE `projeto.bronze.carregar_yellow_viagens`(
  data_inicio DATE,
  data_fim DATE,
  gcs_bucket STRING,
  ignorar_ausentes BOOL
)
OPTIONS (
  description = 'Carrega na bronze cada mês de [data_inicio, data_fim] (1º dia do mês), com o contrato de 21 colunas. Com ignorar_ausentes, pula o mês cujo arquivo não está no GCS.'
)
BEGIN
  DECLARE mes DATE DEFAULT DATE_TRUNC(data_inicio, MONTH);
  DECLARE colunas_alvo STRING;
  DECLARE selecao STRING;
  DECLARE fora_do_contrato STRING;
  DECLARE tabela_staging STRING;
  DECLARE staging STRING;
  DECLARE carregado BOOL;
  DECLARE primeiro_ausente DATE;
  DECLARE meses_carregados INT64 DEFAULT 0;

  WHILE mes <= DATE_TRUNC(data_fim, MONTH) DO
    SET tabela_staging = FORMAT('_stg_yellow_%s', FORMAT_DATE('%Y%m', mes));
    SET staging = FORMAT('projeto.bronze.%s', tabela_staging);
    SET carregado = TRUE;

    -- 1. Staging do mês com o schema do próprio arquivo (expira em 1h se algo falhar)
    BEGIN
      EXECUTE IMMEDIATE FORMAT("""
        LOAD DATA OVERWRITE `%s`
        OPTIONS (expiration_timestamp = TIMESTAMP '%t')
        FROM FILES (
          format = 'PARQUET',
          uris = ['gs://%s/raw/yellow/dt=%t/yellow_tripdata_%s.parquet']
        )""",
        staging,
        TIMESTAMP_ADD(CURRENT_TIMESTAMP(), INTERVAL 1 HOUR),
        gcs_bucket,
        mes,
        FORMAT_DATE('%Y-%m', mes)
      );
    EXCEPTION WHEN ERROR THEN
      IF ignorar_ausentes
         AND REGEXP_CONTAINS(LOWER(@@error.message), r'not found: uris|matched no files|no such object') THEN
        SET carregado = FALSE;
        SET primeiro_ausente = COALESCE(primeiro_ausente, mes);
      ELSE
        RAISE;
      END IF;
    END;

    -- Só tolera meses ausentes no FIM da janela (buraco no meio é erro)
    IF carregado AND primeiro_ausente IS NOT NULL THEN
      RAISE USING MESSAGE = FORMAT(
        'Mês %t ausente no GCS, mas %t (posterior) existe: buraco no meio da janela',
        primeiro_ausente, mes
      );
    END IF;

    IF carregado THEN
      SET meses_carregados = meses_carregados + 1;

      -- 2. Fail-fast: falha explicitamente se surgir coluna nova fora do contrato
      SET fora_do_contrato = (
        SELECT STRING_AGG(s.column_name, ', ')
        FROM `projeto.bronze.INFORMATION_SCHEMA.COLUMNS` AS s
        WHERE s.table_name = tabela_staging
          AND LOWER(s.column_name) NOT IN (
            SELECT LOWER(c.nome)
            FROM UNNEST([
              STRUCT(1 AS ordem, 'VendorID' AS nome),
              STRUCT(2, 'tpep_pickup_datetime'),
              STRUCT(3, 'tpep_dropoff_datetime'),
              STRUCT(4, 'passenger_count'),
              STRUCT(5, 'trip_distance'),
              STRUCT(6, 'RatecodeID'),
              STRUCT(7, 'store_and_fwd_flag'),
              STRUCT(8, 'PULocationID'),
              STRUCT(9, 'DOLocationID'),
              STRUCT(10, 'payment_type'),
              STRUCT(11, 'fare_amount'),
              STRUCT(12, 'extra'),
              STRUCT(13, 'mta_tax'),
              STRUCT(14, 'tip_amount'),
              STRUCT(15, 'tolls_amount'),
              STRUCT(16, 'improvement_surcharge'),
              STRUCT(17, 'total_amount'),
              STRUCT(18, 'congestion_surcharge'),
              STRUCT(19, 'airport_fee'),
              STRUCT(20, 'cbd_congestion_fee'),
              STRUCT(21, 'request_source')
            ]) AS c
          )
      );
      IF fora_do_contrato IS NOT NULL THEN
        RAISE USING MESSAGE = FORMAT('Colunas fora do contrato em %t: %s', mes, fora_do_contrato);
      END IF;

      -- 3. Alinhamento dinâmico: SAFE_CAST nas presentes, CAST(NULL AS tipo) nas ausentes
      SET (colunas_alvo, selecao) = (
        SELECT AS STRUCT
          STRING_AGG(FORMAT('`%s`', a.column_name), ', ' ORDER BY c.ordem),
          STRING_AGG(
            IF(
              s.column_name IS NULL,
              FORMAT('CAST(NULL AS %s)', a.data_type),
              FORMAT('SAFE_CAST(`%s` AS %s)', s.column_name, a.data_type)
            ),
            ', ' ORDER BY c.ordem
          )
        FROM UNNEST([
          STRUCT(1 AS ordem, 'VendorID' AS nome),
          STRUCT(2, 'tpep_pickup_datetime'),
          STRUCT(3, 'tpep_dropoff_datetime'),
          STRUCT(4, 'passenger_count'),
          STRUCT(5, 'trip_distance'),
          STRUCT(6, 'RatecodeID'),
          STRUCT(7, 'store_and_fwd_flag'),
          STRUCT(8, 'PULocationID'),
          STRUCT(9, 'DOLocationID'),
          STRUCT(10, 'payment_type'),
          STRUCT(11, 'fare_amount'),
          STRUCT(12, 'extra'),
          STRUCT(13, 'mta_tax'),
          STRUCT(14, 'tip_amount'),
          STRUCT(15, 'tolls_amount'),
          STRUCT(16, 'improvement_surcharge'),
          STRUCT(17, 'total_amount'),
          STRUCT(18, 'congestion_surcharge'),
          STRUCT(19, 'airport_fee'),
          STRUCT(20, 'cbd_congestion_fee'),
          STRUCT(21, 'request_source')
        ]) AS c
        JOIN `projeto.bronze.INFORMATION_SCHEMA.COLUMNS` AS a
          ON a.table_name = 'yellow_viagens' AND LOWER(a.column_name) = LOWER(c.nome)
        LEFT JOIN `projeto.bronze.INFORMATION_SCHEMA.COLUMNS` AS s
          ON s.table_name = tabela_staging AND LOWER(s.column_name) = LOWER(c.nome)
      );

      -- 4. Substituição atômica e idempotente da partição dt + limpeza da staging
      BEGIN TRANSACTION;
      DELETE FROM `projeto.bronze.yellow_viagens` WHERE dt = mes;
      EXECUTE IMMEDIATE FORMAT(
        'INSERT INTO `projeto.bronze.yellow_viagens` (%s, dt) SELECT %s, DATE \'%t\' FROM `%s`',
        colunas_alvo, selecao, mes, staging
      );
      COMMIT TRANSACTION;

      EXECUTE IMMEDIATE FORMAT('DROP TABLE IF EXISTS `%s`', staging);
    END IF;

    SET mes = DATE_ADD(mes, INTERVAL 1 MONTH);
  END WHILE;

  IF meses_carregados = 0 THEN
    RAISE USING MESSAGE = FORMAT(
      'Nenhum mês de %t a %t encontrado no GCS (gs://%s): confira o bucket',
      data_inicio, data_fim, gcs_bucket
    );
  END IF;
END;
```

</details>
