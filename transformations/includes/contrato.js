// Contrato: as 21 colunas canônicas da era 2011+ (docs/arquitetura.md, seção 6).
// É a fonte única usada pela auditoria de schema drift (includes/bronze.js) e pela silver.
// Na bronze NDJSON (V2) cada corrida é um `payload JSON`, e os nomes aqui são as CHAVES
// desse JSON: em minúsculas, como o job grava (ingestion/bronze.py). O tipo JSON do
// BigQuery é case-sensitive, então `VendorID` não acharia a chave `vendorid`.
//
// Contrato híbrido: cada coluna é CRITICA ou OPCIONAL.
// - CRITICA (11): existe em toda a era 2011+ e sustenta a chave da Q5, as regras da
//   quarentena ou a gold. Se faltar no mês, a auditoria registra ERRO_COLUNA_CRITICA (sem
//   travar: a execução segue, e a silver recebe NULL nesse campo).
// - OPCIONAL (10): depende da era (ex.: cbd_congestion_fee só existe desde 2025) ou não é
//   usada pela gold. Se faltar, vira NULL na silver, sem registro.
// O tipo é o da extração na silver (LAX_INT64, LAX_FLOAT64...). O payload guarda todas as
// chaves do arquivo, inclusive as que estão fora do contrato.
const CRITICA = "critica";
const OPCIONAL = "opcional";

const COLUNAS_BRONZE = [
  ["vendorid", "INT64", CRITICA],
  ["tpep_pickup_datetime", "TIMESTAMP", CRITICA],
  ["tpep_dropoff_datetime", "TIMESTAMP", CRITICA],
  ["passenger_count", "FLOAT64", CRITICA],
  ["trip_distance", "FLOAT64", CRITICA],
  ["ratecodeid", "FLOAT64", OPCIONAL],
  ["store_and_fwd_flag", "STRING", OPCIONAL],
  ["pulocationid", "INT64", CRITICA],
  ["dolocationid", "INT64", CRITICA],
  ["payment_type", "INT64", CRITICA],
  ["fare_amount", "FLOAT64", CRITICA],
  ["extra", "FLOAT64", OPCIONAL],
  ["mta_tax", "FLOAT64", OPCIONAL],
  ["tip_amount", "FLOAT64", CRITICA],
  ["tolls_amount", "FLOAT64", OPCIONAL],
  ["improvement_surcharge", "FLOAT64", OPCIONAL],
  ["total_amount", "FLOAT64", CRITICA],
  ["congestion_surcharge", "FLOAT64", OPCIONAL],
  ["airport_fee", "FLOAT64", OPCIONAL],
  ["cbd_congestion_fee", "FLOAT64", OPCIONAL],
  ["request_source", "STRING", OPCIONAL],
];

const COLUNAS_CRITICAS = COLUNAS_BRONZE.filter(([, , papel]) => papel === CRITICA).map(([n]) => n);
const COLUNAS_OPCIONAIS = COLUNAS_BRONZE.filter(([, , papel]) => papel === OPCIONAL).map(([n]) => n);

// Literal SQL com o contrato, para a auditoria cruzar com JSON_KEYS(payload).
function contratoComoArray() {
  const linhas = COLUNAS_BRONZE.map(
    ([nome, , papel], i) =>
      `STRUCT(${i + 1} AS ordem, '${nome}' AS nome, ${papel === CRITICA} AS critica)`
  );
  return `[${linhas.join(", ")}]`;
}

module.exports = {
  COLUNAS_BRONZE,
  COLUNAS_CRITICAS,
  COLUNAS_OPCIONAIS,
  contratoComoArray,
};
