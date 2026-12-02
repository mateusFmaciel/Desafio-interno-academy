// Procedure mensal da bronze: carrega o parquet de cada mês da janela com o schema do
// próprio arquivo (staging) e grava a partição dt no contrato canônico (SAFE_CAST).
// Assim a variação de tipos entre eras (INT32 x INT64, DOUBLE x INT64, Airport_fee x
// airport_fee, colunas novas) fica resolvida no BigQuery, um mês por vez.
//
// ignorar_ausentes (janela móvel agendada): um mês que a TLC ainda não publicou não está no
// GCS, e o LOAD DATA falha com "Not found". Com a flag, a procedure pula esse mês; sem ela
// (backfill manual), a falha é estrita. Assim o Workflow não precisa ler o bucket (IAM).
// Proteções da flag: só "arquivo inexistente" é tolerado (bucket/dataset errado sobe), só no
// FIM da janela (a TLC publica em ordem; buraco no meio é erro) e pelo menos um mês precisa
// carregar (senão um bucket vazio passaria como "nada publicado").
const { contratoComoArray } = require("./contrato");

function procedimentoCarga({ procedure, alvo, dataset }) {
  // `alvo` e `dataset` chegam sem crases: `projeto.dataset[.tabela]`.
  const tabelaAlvo = alvo.split(".").pop();
  return `
CREATE OR REPLACE PROCEDURE \`${procedure}\`(data_inicio DATE, data_fim DATE, gcs_bucket STRING, ignorar_ausentes BOOL)
OPTIONS (description = 'Carrega na bronze cada mês de [data_inicio, data_fim] (1º dia do mês), com o contrato de 21 colunas. Com ignorar_ausentes, pula o mês cujo arquivo não está no GCS.')
BEGIN
  DECLARE mes DATE DEFAULT DATE_TRUNC(data_inicio, MONTH);
  DECLARE colunas_alvo STRING;
  DECLARE selecao STRING;
  DECLARE fora_do_contrato STRING;
  -- Uma staging por mês (_stg_yellow_AAAAMM): execuções que se sobrepõem (backfill e
  -- agendada) não leem a staging uma da outra.
  DECLARE tabela_staging STRING;
  DECLARE staging STRING;
  DECLARE carregado BOOL;
  DECLARE primeiro_ausente DATE;
  DECLARE meses_carregados INT64 DEFAULT 0;

  WHILE mes <= DATE_TRUNC(data_fim, MONTH) DO
    SET tabela_staging = FORMAT('_stg_yellow_%s', FORMAT_DATE('%Y%m', mes));
    SET staging = FORMAT('${dataset}.%s', tabela_staging);
    -- 1. Staging do mês com o schema do próprio arquivo (some sozinha em 1 h se algo falhar).
    SET carregado = TRUE;
    BEGIN
      EXECUTE IMMEDIATE FORMAT("""
        LOAD DATA OVERWRITE \`%s\`
        OPTIONS (expiration_timestamp = TIMESTAMP '%t')
        FROM FILES (
          format = 'PARQUET',
          uris = ['gs://%s/raw/yellow/dt=%t/yellow_tripdata_%s.parquet']
        )""",
        staging, TIMESTAMP_ADD(CURRENT_TIMESTAMP(), INTERVAL 1 HOUR), gcs_bucket, mes, FORMAT_DATE('%Y-%m', mes));
    EXCEPTION WHEN ERROR THEN
      -- Só "arquivo inexistente" é tolerado, e só com a flag. Permissão, schema ou qualquer
      -- outro erro sobe intacto (RAISE sem mensagem repassa o erro original).
      IF ignorar_ausentes AND REGEXP_CONTAINS(LOWER(@@error.message), r'not found: uris|matched no files|no such object') THEN
        SET carregado = FALSE;
        SET primeiro_ausente = COALESCE(primeiro_ausente, mes);
      ELSE
        RAISE;
      END IF;
    END;

    -- Mês ausente (só com ignorar_ausentes): nada a carregar, segue para o próximo.
    IF carregado AND primeiro_ausente IS NOT NULL THEN
      RAISE USING MESSAGE = FORMAT('Mês %t ausente no GCS, mas %t (posterior) existe: buraco no meio da janela', primeiro_ausente, mes);
    END IF;
    IF carregado THEN
      SET meses_carregados = meses_carregados + 1;
      -- 2. Coluna nova da TLC (fora do contrato) faz a carga falhar, em vez de sumir em silêncio.
      SET fora_do_contrato = (
        SELECT STRING_AGG(s.column_name, ', ')
        FROM \`${dataset}.INFORMATION_SCHEMA.COLUMNS\` AS s
        WHERE s.table_name = tabela_staging
          AND LOWER(s.column_name) NOT IN (SELECT LOWER(c.nome) FROM UNNEST(${contratoComoArray()}) AS c)
      );
      IF fora_do_contrato IS NOT NULL THEN
        RAISE USING MESSAGE = FORMAT('Colunas fora do contrato em %t: %s', mes, fora_do_contrato);
      END IF;

      -- 3. Para cada coluna canônica: o nome dela no arquivo (se existir) e o tipo da coluna
      --    de destino. Coluna ausente na era vira NULL.
      SET (colunas_alvo, selecao) = (
        SELECT AS STRUCT
          STRING_AGG(FORMAT('\`%s\`', a.column_name), ', ' ORDER BY c.ordem),
          STRING_AGG(
            IF(s.column_name IS NULL,
               FORMAT('CAST(NULL AS %s)', a.data_type),
               FORMAT('SAFE_CAST(\`%s\` AS %s)', s.column_name, a.data_type)),
            ', ' ORDER BY c.ordem)
        FROM UNNEST(${contratoComoArray()}) AS c
        JOIN \`${dataset}.INFORMATION_SCHEMA.COLUMNS\` AS a
          ON a.table_name = '${tabelaAlvo}' AND LOWER(a.column_name) = LOWER(c.nome)
        LEFT JOIN \`${dataset}.INFORMATION_SCHEMA.COLUMNS\` AS s
          ON s.table_name = tabela_staging AND LOWER(s.column_name) = LOWER(c.nome)
      );

      -- 4. Troca da partição dt: rodar o mesmo mês de novo não duplica nada.
      BEGIN TRANSACTION;
      DELETE FROM \`${alvo}\` WHERE dt = mes;
      EXECUTE IMMEDIATE FORMAT(
        'INSERT INTO \`${alvo}\` (%s, dt) SELECT %s, DATE \\'%t\\' FROM \`%s\`',
        colunas_alvo, selecao, mes, staging);
      COMMIT TRANSACTION;

      EXECUTE IMMEDIATE FORMAT('DROP TABLE IF EXISTS \`%s\`', staging);
    END IF;
    SET mes = DATE_ADD(mes, INTERVAL 1 MONTH);
  END WHILE;

  IF meses_carregados = 0 THEN
    RAISE USING MESSAGE = FORMAT('Nenhum mês de %t a %t encontrado no GCS (gs://%s): confira o bucket', data_inicio, data_fim, gcs_bucket);
  END IF;
END`;
}

module.exports = { procedimentoCarga };
