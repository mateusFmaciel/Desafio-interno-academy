// Auditoria de schema drift da bronze NDJSON (V2): compara as chaves do payload de cada mês
// da janela com o contrato da ERA do mês (2009, 2010 ou 2011+, includes/contrato.js) e
// registra em
// bronze.auditoria_schema_drift. Quem grava a bronze é o Cloud Run Job (ingestion/bronze.py).
//
// - falta chave CRÍTICA: ERRO_COLUNA_CRITICA. Não trava: a execução segue, e a silver recebe
//   NULL nesse campo. Quem olha o registro decide (governança, Looker).
// - vem chave fora do contrato: AVISO_COLUNA_EXTRA. O valor dela fica guardado no payload.
// - falta chave OPCIONAL: normal entre eras, sem registro.
//
// Custo: JSON_KEYS lê o payload inteiro de cada partição da janela (~0,6 GiB por mês pelas
// contas de memoria/v2.md). LIMIT não reduziria os bytes cobrados. As chaves são as mesmas em
// toda linha do mês (o DuckDB grava todas, até as nulas), então TABLESAMPLE é uma otimização
// possível, a validar com --dry_run no dev.
const { contratosPorEra, eraDoMes } = require("./contrato");

function auditoriaSchemaDrift({ bronze, auditoria, janela }) {
  return `
INSERT INTO ${auditoria} (dt, status, colunas_faltantes, colunas_extras, detectado_em)
WITH chaves AS (
  -- Uma linha por mês presente na bronze: um mês ausente não gera drift falso.
  SELECT dt, ARRAY_AGG(DISTINCT chave) AS chaves
  FROM ${bronze}, UNNEST(JSON_KEYS(payload, 1)) AS chave
  WHERE ${janela}
  GROUP BY dt
),
drift AS (
  SELECT
    k.dt,
    (SELECT STRING_AGG(c.nome, ', ' ORDER BY c.ordem)
     FROM UNNEST(${contratosPorEra()}) AS c
     WHERE c.era = k.era AND c.critica AND c.nome NOT IN UNNEST(k.chaves)) AS criticas_faltantes,
    (SELECT STRING_AGG(chave, ', ' ORDER BY chave)
     FROM UNNEST(k.chaves) AS chave
     WHERE chave NOT IN (
       SELECT c.nome FROM UNNEST(${contratosPorEra()}) AS c WHERE c.era = k.era
     )) AS colunas_extras
  -- Cada mês é cobrado pelo contrato da sua era: 2009 e 2010 não têm as chaves de 2011+.
  FROM (SELECT *, ${eraDoMes("dt")} AS era FROM chaves) AS k
),
registros AS (
  SELECT dt, 'ERRO_COLUNA_CRITICA' AS status, criticas_faltantes AS colunas_faltantes, colunas_extras
  FROM drift WHERE criticas_faltantes IS NOT NULL
  UNION ALL
  SELECT dt, 'AVISO_COLUNA_EXTRA', CAST(NULL AS STRING), colunas_extras
  FROM drift WHERE criticas_faltantes IS NULL AND colunas_extras IS NOT NULL
)
SELECT r.dt, r.status, r.colunas_faltantes, r.colunas_extras, CURRENT_TIMESTAMP()
FROM registros AS r
-- Rodar a mesma janela de novo com o mesmo drift não duplica: fica a primeira detecção.
WHERE NOT EXISTS (
  SELECT 1 FROM ${auditoria} AS a
  WHERE a.dt = r.dt AND a.status = r.status
    AND a.colunas_faltantes IS NOT DISTINCT FROM r.colunas_faltantes
    AND a.colunas_extras IS NOT DISTINCT FROM r.colunas_extras
)`;
}

module.exports = { auditoriaSchemaDrift };
