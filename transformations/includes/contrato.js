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

// Eras legadas (nível 3): o schema dos arquivos de 2009 e de 2010 (DESCRIBE dos parquets de
// 2009-01 e 2010-12), já com as chaves em minúsculas. Sem LocationID: a zona sai das
// coordenadas (silver). Formato [chave, papel], sem tipo: só a auditoria usa estas listas.
// Críticas: as mesmas funções das 11 da era 2011+ (fornecedor, horários, passageiros,
// distância, local de embarque e desembarque, pagamento, tarifa, gorjeta e total).
const COLUNAS_ERA_2009 = [
  ["vendor_name", CRITICA],
  ["trip_pickup_datetime", CRITICA],
  ["trip_dropoff_datetime", CRITICA],
  ["passenger_count", CRITICA],
  ["trip_distance", CRITICA],
  ["start_lon", CRITICA],
  ["start_lat", CRITICA],
  ["rate_code", OPCIONAL],
  ["store_and_forward", OPCIONAL],
  ["end_lon", CRITICA],
  ["end_lat", CRITICA],
  ["payment_type", CRITICA],
  ["fare_amt", CRITICA],
  ["surcharge", OPCIONAL],
  ["mta_tax", OPCIONAL],
  ["tip_amt", CRITICA],
  ["tolls_amt", OPCIONAL],
  ["total_amt", CRITICA],
];

const COLUNAS_ERA_2010 = [
  ["vendor_id", CRITICA],
  ["pickup_datetime", CRITICA],
  ["dropoff_datetime", CRITICA],
  ["passenger_count", CRITICA],
  ["trip_distance", CRITICA],
  ["pickup_longitude", CRITICA],
  ["pickup_latitude", CRITICA],
  ["rate_code", OPCIONAL],
  ["store_and_fwd_flag", OPCIONAL],
  ["dropoff_longitude", CRITICA],
  ["dropoff_latitude", CRITICA],
  ["payment_type", CRITICA],
  ["fare_amount", CRITICA],
  ["surcharge", OPCIONAL],
  ["mta_tax", OPCIONAL],
  ["tip_amount", CRITICA],
  ["tolls_amount", OPCIONAL],
  ["total_amount", CRITICA],
];

// Era do mês, pela data da partição (premissa: a TLC troca o schema em 1º de janeiro).
function eraDoMes(coluna) {
  return `CASE
    WHEN ${coluna} < DATE '2010-01-01' THEN '2009'
    WHEN ${coluna} < DATE '2011-01-01' THEN '2010'
    ELSE '2011'
  END`;
}

// Literal SQL com os contratos das 3 eras, para a auditoria cruzar com JSON_KEYS(payload).
function contratosPorEra() {
  const eras = [
    ["2009", COLUNAS_ERA_2009.map(([nome, papel]) => [nome, papel])],
    ["2010", COLUNAS_ERA_2010.map(([nome, papel]) => [nome, papel])],
    ["2011", COLUNAS_BRONZE.map(([nome, , papel]) => [nome, papel])],
  ];
  const linhas = eras.flatMap(([era, colunas]) =>
    colunas.map(
      ([nome, papel], i) =>
        `STRUCT('${era}' AS era, ${i + 1} AS ordem, '${nome}' AS nome, ${papel === CRITICA} AS critica)`
    )
  );
  return `[${linhas.join(", ")}]`;
}

module.exports = {
  COLUNAS_BRONZE,
  COLUNAS_CRITICAS,
  COLUNAS_OPCIONAIS,
  COLUNAS_ERA_2009,
  COLUNAS_ERA_2010,
  eraDoMes,
  contratosPorEra,
};
