// Procedure mensal da bronze: carrega o parquet de cada mês da janela com o schema do
// próprio arquivo (staging) e grava a partição dt no contrato canônico (SAFE_CAST).
// Assim a variação de tipos entre eras (INT32 x INT64, DOUBLE x INT64, Airport_fee x
// airport_fee, colunas novas) fica resolvida no BigQuery, um mês por vez.
//
// Schema drift (contrato híbrido, includes/contrato.js), registrado em auditoria_schema_drift:
// - falta coluna CRÍTICA: ERRO_COLUNA_CRITICA e a carga para (RAISE);
// - vem coluna fora do contrato: AVISO_COLUNA_EXTRA e a carga segue com as 21 conhecidas;
// - falta coluna OPCIONAL: normal entre eras, vira NULL sem registro.
//
// ignorar_ausentes (janela móvel agendada): um mês que a TLC ainda não publicou não está no
// GCS, e o LOAD DATA falha com "Not found". Com a flag, a procedure pula esse mês; sem ela
// (backfill manual), a falha é estrita. Assim o Workflow não precisa ler o bucket (IAM).
// Proteções da flag: só "arquivo inexistente" é tolerado (bucket/dataset errado sobe), só no
// FIM da janela (a TLC publica em ordem; buraco no meio é erro) e pelo menos um mês precisa
// carregar (senão um bucket vazio passaria como "nada publicado").
const { contratoComoArray } = require("./contrato");

function procedimentoCarga({ procedure, alvo, dataset, auditoria }) {
  // `alvo`, `dataset` e `auditoria` chegam sem crases: `projeto.dataset[.tabela]`.
  const tabelaAlvo = alvo.split(".").pop();
  return `
CREATE OR REPLACE PROCEDURE \`${procedure}\`(data_inicio DATE, data_fim DATE, gcs_bucket STRING, ignorar_ausentes BOOL)
OPTIONS (description = 'Carrega na bronze cada mês de [data_inicio, data_fim] (1º dia do mês), com o contrato de 21 colunas (11 críticas, 10 opcionais). Com ignorar_ausentes, pula o mês cujo arquivo não está no GCS.')
BEGIN
  DECLARE mes DATE DEFAULT DATE_TRUNC(data_inicio, MONTH);
  DECLARE colunas_alvo STRING;
  DECLARE selecao STRING;
  DECLARE contrato ARRAY<STRUCT<ordem INT64, nome STRING, critica BOOL>> DEFAULT ${contratoComoArray()};
  DECLARE colunas ARRAY<STRUCT<tabela STRING, nome STRING, chave STRING, tipo STRING>>;
  DECLARE criticas_faltantes STRING;
  DECLARE colunas_extras STRING;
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
      -- 2. Uma única leitura do INFORMATION_SCHEMA (staging do mês + tabela alvo); o resto
      --    do cruzamento com o contrato é feito sobre o array em memória.
      SET colunas = ARRAY(
        SELECT AS STRUCT table_name AS tabela, column_name AS nome, LOWER(column_name) AS chave, data_type AS tipo
        FROM \`${dataset}.INFORMATION_SCHEMA.COLUMNS\`
        WHERE table_name IN (tabela_staging, '${tabelaAlvo}')
      );
      -- Sem nenhuma coluna da staging no INFORMATION_SCHEMA, todas as críticas pareceriam
      -- ausentes: para com um erro próprio, sem registrar drift falso.
      IF NOT EXISTS (SELECT 1 FROM UNNEST(colunas) AS s WHERE s.tabela = tabela_staging) THEN
        RAISE USING MESSAGE = FORMAT('Staging %s sem colunas no INFORMATION_SCHEMA (mês %t)', tabela_staging, mes);
      END IF;
      SET (criticas_faltantes, colunas_extras, colunas_alvo, selecao) = (
        SELECT AS STRUCT
          -- Crítica do contrato que o arquivo não trouxe.
          (SELECT STRING_AGG(c.nome, ', ' ORDER BY c.ordem)
           FROM UNNEST(contrato) AS c
           WHERE c.critica
             AND LOWER(c.nome) NOT IN (SELECT s.chave FROM UNNEST(colunas) AS s WHERE s.tabela = tabela_staging)),
          -- Coluna do arquivo que o contrato não conhece.
          (SELECT STRING_AGG(s.nome, ', ' ORDER BY s.nome)
           FROM UNNEST(colunas) AS s
           WHERE s.tabela = tabela_staging
             AND s.chave NOT IN (SELECT LOWER(c.nome) FROM UNNEST(contrato) AS c)),
          -- 3. Para cada coluna canônica: o nome dela no arquivo (se existir) e o tipo da
          --    coluna de destino. Opcional ausente na era vira NULL.
          (SELECT STRING_AGG(FORMAT('\`%s\`', a.nome), ', ' ORDER BY c.ordem)
           FROM UNNEST(contrato) AS c
           JOIN UNNEST(colunas) AS a ON a.tabela = '${tabelaAlvo}' AND a.chave = LOWER(c.nome)),
          (SELECT STRING_AGG(
             IF(s.nome IS NULL,
                FORMAT('CAST(NULL AS %s)', a.tipo),
                FORMAT('SAFE_CAST(\`%s\` AS %s)', s.nome, a.tipo)),
             ', ' ORDER BY c.ordem)
           FROM UNNEST(contrato) AS c
           JOIN UNNEST(colunas) AS a ON a.tabela = '${tabelaAlvo}' AND a.chave = LOWER(c.nome)
           LEFT JOIN UNNEST(colunas) AS s ON s.tabela = tabela_staging AND s.chave = LOWER(c.nome))
      );

      -- Crítica ausente: registra (fora de transação, então persiste) e para. Nada é gravado
      -- na bronze, a silver e a gold não rodam e o Workflow não avança o watermark.
      IF criticas_faltantes IS NOT NULL THEN
        INSERT INTO \`${auditoria}\` (dt, status, colunas_faltantes, colunas_extras, detectado_em)
        SELECT mes, 'ERRO_COLUNA_CRITICA', criticas_faltantes, colunas_extras, CURRENT_TIMESTAMP()
        FROM UNNEST([1])
        WHERE NOT EXISTS (
          SELECT 1 FROM \`${auditoria}\` AS a
          WHERE a.dt = mes AND a.status = 'ERRO_COLUNA_CRITICA'
            AND a.colunas_faltantes IS NOT DISTINCT FROM criticas_faltantes
            AND a.colunas_extras IS NOT DISTINCT FROM colunas_extras
        );
        RAISE USING MESSAGE = FORMAT('Colunas críticas ausentes em %t: %s (ver ${auditoria})', mes, criticas_faltantes);
      END IF;
      -- Coluna nova da TLC: registra o aviso e segue; a bronze grava só as 21 do contrato.
      -- O valor da coluna nova continua no parquet do GCS, que é a cópia fiel.
      IF colunas_extras IS NOT NULL THEN
        INSERT INTO \`${auditoria}\` (dt, status, colunas_faltantes, colunas_extras, detectado_em)
        SELECT mes, 'AVISO_COLUNA_EXTRA', CAST(NULL AS STRING), colunas_extras, CURRENT_TIMESTAMP()
        FROM UNNEST([1])
        WHERE NOT EXISTS (
          SELECT 1 FROM \`${auditoria}\` AS a
          WHERE a.dt = mes AND a.status = 'AVISO_COLUNA_EXTRA'
            AND a.colunas_faltantes IS NOT DISTINCT FROM CAST(NULL AS STRING)
            AND a.colunas_extras IS NOT DISTINCT FROM colunas_extras
        );
      END IF;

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
