// Lógica compartilhada da silver: tipagem, deduplicação da Q5 e regras de quarentena.
// silver.yellow_viagens fica com as corridas sem motivo; a quarentena, com as demais.
// Regras e números: docs/dashboard-spec.md, seção 2 (a regra 8, fare_invalido, NÃO rejeita: D3).

// As 11 regras ativas. Nas regras 1–7, nulo falha ("comparação com nulo não é verdadeira").
// A duração usa microssegundos para bater com o epoch() fracionário do gabarito DuckDB.
const REGRAS = [
  ["distancia", "NOT COALESCE(trip_distance > 0, FALSE)"],
  ["valor", "NOT COALESCE(total_amount > 0, FALSE)"],
  ["ordem", "NOT COALESCE(desembarque > embarque, FALSE)"],
  [
    "duracao",
    "NOT COALESCE(TIMESTAMP_DIFF(desembarque, embarque, MICROSECOND) BETWEEN 60000000 AND 10800000000, FALSE)",
  ],
  ["origem", "NOT COALESCE(pu_location_id BETWEEN 1 AND 263, FALSE)"],
  ["destino", "NOT COALESCE(do_location_id BETWEEN 1 AND 263, FALSE)"],
  [
    "outlier_data_dt",
    "NOT COALESCE(DATE(embarque) BETWEEN DATE_SUB(dt, INTERVAL 1 DAY) AND DATE_ADD(LAST_DAY(dt), INTERVAL 1 DAY), FALSE)",
  ],
  ["gorjeta_negativa", "COALESCE(tip_amount < 0, FALSE)"],
  ["distancia_extrema", "COALESCE(trip_distance > 150, FALSE)"],
  [
    "velocidade_extrema",
    "COALESCE(SAFE_DIVIDE(trip_distance, TIMESTAMP_DIFF(desembarque, embarque, MICROSECOND) / 3600000000) > 80, FALSE)",
  ],
  ["valor_extremo", "COALESCE(total_amount > 1000, FALSE)"],
];

// Colunas da silver, na ordem: as 21 do contrato tipadas + 2 derivadas.
const COLUNAS_SILVER = [
  "dt",
  "vendor_id",
  "embarque",
  "desembarque",
  "passenger_count",
  "trip_distance",
  "ratecode_id",
  "store_and_fwd_flag",
  "pu_location_id",
  "do_location_id",
  "payment_type",
  "fare_amount",
  "extra",
  "mta_tax",
  "tip_amount",
  "tolls_amount",
  "improvement_surcharge",
  "total_amount",
  "congestion_surcharge",
  "airport_fee",
  "cbd_congestion_fee",
  "request_source",
  "data_embarque",
  "duracao_segundos",
];

// data_inicio/data_fim precisam ser o 1º dia de um mês (o valor de dt). Falha na compilação,
// antes de chegar ao BigQuery: '2022-01-15' faria a silver filtrar uma janela vazia, e um
// valor com aspas viraria SQL.
function mesValido(valor, nome) {
  if (!/^\d{4}-\d{2}-01$/.test(String(valor))) {
    throw new Error(`${nome} precisa ser AAAA-MM-01 (1º dia do mês), recebido: ${valor}`);
  }
  return valor;
}

// ignorar_ausentes chega como texto ("true"/"false") do workflow_settings ou do Cloud
// Workflows. Outro valor falha na compilação (não vira SQL). Ausente = false (estrito).
function ignorarAusentes(valor) {
  if (valor === undefined) return false;
  if (!["true", "false"].includes(String(valor))) {
    throw new Error(`ignorar_ausentes precisa ser "true" ou "false", recebido: ${valor}`);
  }
  return String(valor) === "true";
}

function filtroJanela(coluna, inicio, fim) {
  mesValido(inicio, "data_inicio");
  mesValido(fim, "data_fim");
  if (inicio > fim) throw new Error(`data_inicio ${inicio} depois de data_fim ${fim}`);
  return `${coluna} BETWEEN DATE '${inicio}' AND DATE '${fim}'`;
}

// SELECT com todas as corridas deduplicadas da janela e o array motivos_quarentena.
function corridasClassificadas(bronze, inicio, fim) {
  const motivos = REGRAS.map(([nome, falha]) => `IF(${falha}, '${nome}', NULL)`).join(
    ",\n        "
  );
  return `
WITH tipadas AS (
  SELECT
    dt,
    SAFE_CAST(VendorID AS INT64) AS vendor_id,
    SAFE_CAST(tpep_pickup_datetime AS TIMESTAMP) AS embarque,
    SAFE_CAST(tpep_dropoff_datetime AS TIMESTAMP) AS desembarque,
    SAFE_CAST(passenger_count AS INT64) AS passenger_count,
    SAFE_CAST(trip_distance AS FLOAT64) AS trip_distance,
    SAFE_CAST(RatecodeID AS INT64) AS ratecode_id,
    SAFE_CAST(store_and_fwd_flag AS STRING) AS store_and_fwd_flag,
    SAFE_CAST(PULocationID AS INT64) AS pu_location_id,
    SAFE_CAST(DOLocationID AS INT64) AS do_location_id,
    SAFE_CAST(payment_type AS INT64) AS payment_type,
    SAFE_CAST(fare_amount AS FLOAT64) AS fare_amount,
    SAFE_CAST(extra AS FLOAT64) AS extra,
    SAFE_CAST(mta_tax AS FLOAT64) AS mta_tax,
    SAFE_CAST(tip_amount AS FLOAT64) AS tip_amount,
    SAFE_CAST(tolls_amount AS FLOAT64) AS tolls_amount,
    SAFE_CAST(improvement_surcharge AS FLOAT64) AS improvement_surcharge,
    SAFE_CAST(total_amount AS FLOAT64) AS total_amount,
    SAFE_CAST(congestion_surcharge AS FLOAT64) AS congestion_surcharge,
    SAFE_CAST(airport_fee AS FLOAT64) AS airport_fee,
    SAFE_CAST(cbd_congestion_fee AS FLOAT64) AS cbd_congestion_fee,
    SAFE_CAST(request_source AS STRING) AS request_source
  FROM ${bronze}
  WHERE ${filtroJanela("dt", inicio, fim)}
),
-- Q5 pura (D2-a): uma linha por chave, a de maior total_amount. Nulos na chave caem no
-- mesmo grupo. O fingerprint só desempata totais iguais, para o resultado ser estável.
deduplicadas AS (
  SELECT *
  FROM tipadas AS t
  QUALIFY ROW_NUMBER() OVER (
    PARTITION BY dt, vendor_id, embarque, desembarque, pu_location_id, do_location_id
    ORDER BY total_amount DESC NULLS LAST, FARM_FINGERPRINT(TO_JSON_STRING(t))
  ) = 1
)
SELECT
  *,
  DATE(embarque) AS data_embarque,
  TIMESTAMP_DIFF(desembarque, embarque, SECOND) AS duracao_segundos,
  ARRAY(
    SELECT motivo
    FROM UNNEST([
        ${motivos}
    ]) AS motivo
    WHERE motivo IS NOT NULL
  ) AS motivos_quarentena
FROM deduplicadas`;
}

module.exports = {
  REGRAS,
  COLUNAS_SILVER,
  mesValido,
  ignorarAusentes,
  filtroJanela,
  corridasClassificadas,
};
