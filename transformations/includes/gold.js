// Lógica compartilhada da gold: só lê a silver (Medallion estrito).
// Contrato: docs/dashboard-spec.md, seção 4, e decisões D3–D5 da seção 6.
//
// Regra de modelagem: a gold guarda só colunas ADITIVAS (contagens e somas). Médias e
// percentuais são campos calculados no Looker Studio, sempre como razão de somas
// (ex.: ticket médio = SUM(soma_total_amount) / SUM(qtd_corridas)). Assim qualquer filtro de
// período reagrega certo, sem média de médias. Percentuais na escala 0–100 (D5).
const { REGRAS } = require("./silver");

// As 6 regras da Q4 (corrida válida do enunciado), entre as 11 da silver.
const REGRAS_Q4 = ["distancia", "valor", "ordem", "duracao", "origem", "destino"];

// D4: VendorID fora do dicionário (4, 5 ou qualquer outro) vira "Outro", sem quarentena.
function rotuloFornecedor(coluna) {
  return `CASE ${coluna}
    WHEN 1 THEN 'Creative Mobile Technologies'
    WHEN 2 THEN 'Curb Mobility'
    WHEN 6 THEN 'Myle Technologies'
    WHEN 7 THEN 'Helix'
    ELSE 'Outro'
  END`;
}

// Legenda de payment_type no dicionário da TLC. Código fora dela mantém o grupo (Q3).
function rotuloPagamento(coluna) {
  return `CASE
    WHEN ${coluna} IS NULL THEN 'Não informado'
    ELSE CASE ${coluna}
    WHEN 0 THEN 'Flex Fare'
    WHEN 1 THEN 'Cartão de crédito'
    WHEN 2 THEN 'Dinheiro'
    WHEN 3 THEN 'Sem cobrança'
    WHEN 4 THEN 'Contestação'
    WHEN 5 THEN 'Desconhecido'
    WHEN 6 THEN 'Corrida anulada'
    ELSE 'Fora do dicionário'
    END
  END`;
}

// Aeroporto se o embarque OU o desembarque é aeroporto (eh_aeroporto vem só de dim_zonas).
function classeTrajeto(zonaEmbarque, zonaDesembarque) {
  return `IF(COALESCE(${zonaEmbarque}.eh_aeroporto, FALSE) OR COALESCE(${zonaDesembarque}.eh_aeroporto, FALSE), 'Aeroporto', 'Urbano')`;
}

// Métricas aditivas de corridas. `filtro` (opcional) restringe a soma a algumas linhas:
// na kpi_diario e na pagamentos_mensal, que também carregam a quarentena, é `aprovada`.
// A gorjeta só é registrada no cartão (payment_type 1), por isso o recorte "_cartao":
// gorjeta % = 100 * soma_tip_cartao / soma_fare_cartao.
function metricasCorridas(filtro) {
  const se = (condicao) => [filtro, condicao].filter(Boolean).join(" AND ") || "TRUE";
  // COALESCE: um grupo em que a coluna é toda nula (ex.: passenger_count no Flex Fare) soma 0.
  const soma = (expr, condicao) => `COALESCE(SUM(IF(${se(condicao)}, ${expr}, 0)), 0)`;
  return `
  COUNTIF(${se()}) AS qtd_corridas,
  ${soma("total_amount")} AS soma_total_amount,
  ${soma("trip_distance")} AS soma_trip_distance,
  ${soma("duracao_segundos")} / 60 AS soma_duracao_min,
  COUNTIF(${se("payment_type = 1")}) AS qtd_corridas_cartao,
  ${soma("tip_amount", "payment_type = 1")} AS soma_tip_cartao,
  ${soma("fare_amount", "payment_type = 1")} AS soma_fare_cartao,
  ${soma("passenger_count")} AS soma_passageiros,
  COUNTIF(${se("passenger_count IS NOT NULL")}) AS qtd_com_passageiros`;
}

// Aprovadas + quarentena da janela, com a flag `aprovada`. É o "todas as corridas" da
// Q1–Q5 depois da deduplicação física (ambas as tabelas são silver).
function corridasDaSilver({ aprovadas, quarentena, janela, colunas }) {
  const lista = colunas.join(", ");
  return `
  SELECT TRUE AS aprovada, ${lista} FROM ${aprovadas} WHERE ${janela}
  UNION ALL
  SELECT FALSE AS aprovada, ${lista} FROM ${quarentena} WHERE ${janela}`;
}

// Assertion de uma tabela da gold, só na janela (dt). Faz o mesmo que as built-in do Dataform
// (uniqueKey, nonNull e rowConditions), que varriam a tabela inteira a cada execução.
// Devolve uma linha por violação: a regra e a linha (ou a chave repetida) em JSON.
// Como nas built-in, uma condição que dá NULL não conta como violação.
function regrasDaJanela({ tabela, janela, chave, naoNulas, condicoes }) {
  // Literal SQL com o texto da regra (as regras têm aspas simples, ex.: papel IN ('embarque')).
  const texto = (sql) => `'${sql.replace(/\\/g, "\\\\").replace(/'/g, "\\'")}'`;
  const todas = [...naoNulas.map((coluna) => `${coluna} IS NOT NULL`), ...condicoes];
  const verificacoes = todas
    .map((condicao) => `IF(NOT (${condicao}), ${texto(condicao)}, NULL)`)
    .join(",\n    ");
  return `
WITH linhas AS (
  SELECT * FROM ${tabela} WHERE ${janela}
)
SELECT ${texto(`chave repetida: ${chave.join(", ")}`)} AS regra_violada,
  TO_JSON_STRING(STRUCT(${chave.join(", ")}, COUNT(*) AS ocorrencias)) AS linha
FROM linhas
GROUP BY ${chave.join(", ")}
HAVING COUNT(*) > 1
UNION ALL
SELECT regra_violada, TO_JSON_STRING(l) AS linha
FROM linhas AS l, UNNEST([
    ${verificacoes}
  ]) AS regra_violada
WHERE regra_violada IS NOT NULL`;
}

module.exports = {
  regrasDaJanela,
  REGRAS,
  REGRAS_Q4,
  rotuloFornecedor,
  rotuloPagamento,
  classeTrajeto,
  metricasCorridas,
  corridasDaSilver,
};
