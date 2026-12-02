// Contrato da bronze: as 21 colunas canônicas da era 2011+ (docs/arquitetura.md, seção 6).
// É a fonte única usada pela tabela, pela procedure de carga e pela silver.
// Os nomes seguem a caixa do baseline de 2022 (VendorID, RatecodeID...), que já está
// carregado; no BigQuery a comparação de nomes não diferencia maiúsculas.
const COLUNAS_BRONZE = [
  ["VendorID", "INT64"],
  ["tpep_pickup_datetime", "TIMESTAMP"],
  ["tpep_dropoff_datetime", "TIMESTAMP"],
  ["passenger_count", "FLOAT64"],
  ["trip_distance", "FLOAT64"],
  ["RatecodeID", "FLOAT64"],
  ["store_and_fwd_flag", "STRING"],
  ["PULocationID", "INT64"],
  ["DOLocationID", "INT64"],
  ["payment_type", "INT64"],
  ["fare_amount", "FLOAT64"],
  ["extra", "FLOAT64"],
  ["mta_tax", "FLOAT64"],
  ["tip_amount", "FLOAT64"],
  ["tolls_amount", "FLOAT64"],
  ["improvement_surcharge", "FLOAT64"],
  ["total_amount", "FLOAT64"],
  ["congestion_surcharge", "FLOAT64"],
  ["airport_fee", "FLOAT64"],
  ["cbd_congestion_fee", "FLOAT64"],
  ["request_source", "STRING"],
];

// Colunas que surgiram depois do baseline de 2022 (ALTER TABLE ADD COLUMN IF NOT EXISTS).
const COLUNAS_NOVAS = ["cbd_congestion_fee", "request_source"];

// "CREATE TABLE" e "ALTER TABLE": lista de definições `nome TIPO`.
function definicoes(nomes) {
  return COLUNAS_BRONZE.filter(([nome]) => !nomes || nomes.includes(nome))
    .map(([nome, tipo]) => `${nome} ${tipo}`);
}

// Literal SQL com o contrato, para a procedure cruzar com o INFORMATION_SCHEMA.
function contratoComoArray() {
  const linhas = COLUNAS_BRONZE.map(
    ([nome], i) => `STRUCT(${i + 1} AS ordem, '${nome}' AS nome)`
  );
  return `[${linhas.join(", ")}]`;
}

module.exports = { COLUNAS_BRONZE, COLUNAS_NOVAS, definicoes, contratoComoArray };
