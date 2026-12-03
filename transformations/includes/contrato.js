// Contrato da bronze: as 21 colunas canônicas da era 2011+ (docs/arquitetura.md, seção 6).
// É a fonte única usada pela tabela, pela procedure de carga e pela silver.
// Os nomes seguem a caixa do baseline de 2022 (VendorID, RatecodeID...), que já está
// carregado; no BigQuery a comparação de nomes não diferencia maiúsculas.
//
// Contrato híbrido: cada coluna é CRITICA ou OPCIONAL.
// - CRITICA (11): existe em toda a era 2011+ e sustenta a chave da Q5, as regras da
//   quarentena ou a gold. Se faltar no arquivo do mês, a carga para (ERRO_COLUNA_CRITICA).
// - OPCIONAL (10): depende da era (ex.: cbd_congestion_fee só existe desde 2025) ou não é
//   usada pela gold. Se faltar, vira NULL na bronze, sem erro.
// A bronze guarda as 21 (armazenamento colunar: coluna que ninguém lê não custa leitura, e
// assim nada precisa ser reingerido do GCS se uma opcional passar a ser usada).
const CRITICA = "critica";
const OPCIONAL = "opcional";

const COLUNAS_BRONZE = [
  ["VendorID", "INT64", CRITICA],
  ["tpep_pickup_datetime", "TIMESTAMP", CRITICA],
  ["tpep_dropoff_datetime", "TIMESTAMP", CRITICA],
  ["passenger_count", "FLOAT64", CRITICA],
  ["trip_distance", "FLOAT64", CRITICA],
  ["RatecodeID", "FLOAT64", OPCIONAL],
  ["store_and_fwd_flag", "STRING", OPCIONAL],
  ["PULocationID", "INT64", CRITICA],
  ["DOLocationID", "INT64", CRITICA],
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

// Colunas que surgiram depois do baseline de 2022 (ALTER TABLE ADD COLUMN IF NOT EXISTS).
const COLUNAS_NOVAS = ["cbd_congestion_fee", "request_source"];

// "CREATE TABLE" e "ALTER TABLE": lista de definições `nome TIPO`.
function definicoes(nomes) {
  return COLUNAS_BRONZE.filter(([nome]) => !nomes || nomes.includes(nome)).map(
    ([nome, tipo]) => `${nome} ${tipo}`
  );
}

// Literal SQL com o contrato, para a procedure cruzar com o INFORMATION_SCHEMA.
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
  COLUNAS_NOVAS,
  definicoes,
  contratoComoArray,
};
