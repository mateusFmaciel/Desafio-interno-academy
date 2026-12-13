// Lógica compartilhada da silver: tipagem, deduplicação da Q5 e regras de quarentena.
// A bronze é lida UMA vez por execução, em silver._stg_classificado (deduplica e classifica a
// janela); yellow_viagens (sem motivo), a quarentena (com motivo) e auditoria_deduplicacao
// leem só dessa staging.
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

// Tipagem semântica da silver: [chave do payload, coluna da silver, tipo]. Só as 11 críticas
// do contrato + cbd_congestion_fee (a única opcional que a gold usa). As outras chaves ficam
// só na bronze: a silver lê 12 subcolunas do payload, não o JSON inteiro.
const TIPAGEM_SILVER = [
  ["vendorid", "vendor_id", "INT64"],
  ["tpep_pickup_datetime", "embarque", "TIMESTAMP"],
  ["tpep_dropoff_datetime", "desembarque", "TIMESTAMP"],
  ["passenger_count", "passenger_count", "INT64"],
  ["trip_distance", "trip_distance", "FLOAT64"],
  ["pulocationid", "pu_location_id", "INT64"],
  ["dolocationid", "do_location_id", "INT64"],
  ["payment_type", "payment_type", "INT64"],
  ["fare_amount", "fare_amount", "FLOAT64"],
  ["tip_amount", "tip_amount", "FLOAT64"],
  ["total_amount", "total_amount", "FLOAT64"],
  ["cbd_congestion_fee", "cbd_congestion_fee", "FLOAT64"],
];

// Extração tolerante do payload JSON, por tipo: valor de tipo errado ou chave ausente vira
// NULL (e cai na quarentena pelas regras), em vez de derrubar a execução. LAX_INT64 arredonda
// um número fracionário, como o SAFE_CAST(FLOAT64 AS INT64) da V1 (passenger_count).
// Timestamps chegam como texto AAAA-MM-DDTHH:MM:SS (ingestion/bronze.py).
const EXTRACAO = {
  INT64: (chave) => `LAX_INT64(payload.${chave})`,
  FLOAT64: (chave) => `LAX_FLOAT64(payload.${chave})`,
  TIMESTAMP: (chave) => `SAFE_CAST(JSON_VALUE(payload.${chave}) AS TIMESTAMP)`,
  STRING: (chave) => `JSON_VALUE(payload.${chave})`,
};

// Legado 2009–2010 (nível 3): as chaves de cada campo nas eras antigas, tentadas depois da
// chave da era 2011+ (TIPAGEM_SILVER). O COALESCE é sobre os valores já extraídos (SQL NULL):
// sobre o JSON cru, uma chave presente com JSON null pararia o COALESCE.
const CHAVES_LEGADO = {
  embarque: ["pickup_datetime", "trip_pickup_datetime"],
  desembarque: ["dropoff_datetime", "trip_dropoff_datetime"],
  fare_amount: ["fare_amt"],
  tip_amount: ["tip_amt"],
  total_amount: ["total_amt"],
};

// Fornecedor em texto no legado (vendor_id em 2010, vendor_name em 2009). Texto desconhecido
// vira NULL. DDS (3) não está no dicionário atual: a gold o rotula como "Outro" (D4).
const FORNECEDOR_LEGADO = [["CMT", 1], ["VTS", 2], ["DDS", 3]];

// Pagamento em texto no legado, por padrão LIKE sobre UPPER(TRIM(...)), na ordem:
// 2009 usa palavras (CASH, Credit, No Charge, Dispute); 2010 usa códigos (CSH, CRD, NOC, DIS,
// e às vezes CAS/CRE). Outro texto vira 5 (Desconhecido); texto nulo continua NULL.
const PAGAMENTO_LEGADO = [["CR%", 1], ["CA%", 2], ["CSH", 2], ["NO%", 3], ["DIS%", 4]];

// Caixa de NYC + EWR, com folga: coordenada fora dela (0,0, sinal trocado) nem chega ao
// point-in-polygon e a corrida fica sem zona (quarentena por origem/destino).
const CAIXA_NYC = "lat BETWEEN 40.4 AND 41.0 AND lon BETWEEN -74.3 AND -73.6";

function fornecedor() {
  const casos = FORNECEDOR_LEGADO.map(([texto, codigo]) => `WHEN '${texto}' THEN ${codigo}`).join(" ");
  return `COALESCE(LAX_INT64(payload.vendorid), CASE UPPER(TRIM(COALESCE(JSON_VALUE(payload.vendor_id), JSON_VALUE(payload.vendor_name)))) ${casos} END)`;
}

function pagamento() {
  const texto = "UPPER(TRIM(JSON_VALUE(payload.payment_type)))";
  const casos = PAGAMENTO_LEGADO.map(
    ([padrao, codigo]) => `WHEN ${texto} LIKE '${padrao}' THEN ${codigo}`
  ).join(" ");
  return `COALESCE(LAX_INT64(payload.payment_type), CASE WHEN ${texto} IS NULL THEN NULL ${casos} ELSE 5 END)`;
}

// Um campo da silver: a chave da era 2011+ e, se houver, as do legado.
function extrair([chave, nome, tipo]) {
  if (nome === "vendor_id") return fornecedor();
  if (nome === "payment_type") return pagamento();
  const chaves = [chave, ...(CHAVES_LEGADO[nome] || [])];
  if (chaves.length === 1) return EXTRACAO[tipo](chave);
  return `COALESCE(${chaves.map((chave) => EXTRACAO[tipo](chave)).join(", ")})`;
}

// Colunas da silver (aprovadas e quarentena), na ordem: dt + as 12 tipadas + 2 derivadas.
const COLUNAS_SILVER = [
  "dt",
  ...TIPAGEM_SILVER.map(([, silver]) => silver),
  "data_embarque",
  "duracao_segundos",
];

// Chave da Q5 (deduplicação física).
const CHAVE_Q5 = ["dt", "vendor_id", "embarque", "desembarque", "pu_location_id", "do_location_id"];

// Desempate entre linhas da mesma chave: maior total_amount (D2-a) e, nos empates, as demais
// colunas não-chave da silver. Se todas empatam, as linhas são idênticas no que a silver
// guarda, e tanto faz qual fica: o resultado é determinístico sem o hash da linha inteira.
const DESEMPATE_Q5 = [
  "total_amount DESC NULLS LAST",
  "fare_amount DESC NULLS LAST",
  "trip_distance DESC NULLS LAST",
  "tip_amount DESC NULLS LAST",
  "cbd_congestion_fee DESC NULLS LAST",
  "passenger_count DESC NULLS LAST",
  "payment_type ASC NULLS LAST",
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

// SELECT da staging da silver: as corridas deduplicadas da janela, já com
// motivos_quarentena, a flag aprovada e linhas_na_chave (quantas linhas da bronze a chave da
// Q5 tinha, para a auditoria_deduplicacao). A bronze é lida uma vez só, com 12 chaves do payload.
function corridasClassificadas(bronze, zonas, inicio, fim) {
  const motivos = REGRAS.map(([nome, falha]) => `IF(${falha}, '${nome}', NULL)`).join(
    ",\n        "
  );
  const LOCAIS = ["pu_location_id", "do_location_id"];
  const tipagem = TIPAGEM_SILVER.filter(([, nome]) => !LOCAIS.includes(nome))
    .map((coluna) => `${extrair(coluna)} AS ${coluna[1]}`)
    .join(",\n    ");
  return `
WITH brutas AS (
  SELECT
    dt,
    ${tipagem},
    LAX_INT64(payload.pulocationid) AS pu_id,
    LAX_INT64(payload.dolocationid) AS do_id,
    -- Legado 2009–2010: coordenadas no lugar do LocationID (2010, depois 2009).
    COALESCE(LAX_FLOAT64(payload.pickup_longitude), LAX_FLOAT64(payload.start_lon)) AS pu_lon,
    COALESCE(LAX_FLOAT64(payload.pickup_latitude), LAX_FLOAT64(payload.start_lat)) AS pu_lat,
    COALESCE(LAX_FLOAT64(payload.dropoff_longitude), LAX_FLOAT64(payload.end_lon)) AS do_lon,
    COALESCE(LAX_FLOAT64(payload.dropoff_latitude), LAX_FLOAT64(payload.end_lat)) AS do_lat
  FROM ${bronze}
  WHERE ${filtroJanela("dt", inicio, fim)}
),
-- Pontos distintos sem LocationID e dentro da caixa de NYC (embarque e desembarque juntos).
pontos AS (
  SELECT DISTINCT lon, lat
  FROM brutas,
    UNNEST([
      STRUCT(pu_id AS id, pu_lon AS lon, pu_lat AS lat),
      STRUCT(do_id AS id, do_lon AS lon, do_lat AS lat)
    ])
  -- lat/lon são os campos do STRUCT acima (CAIXA_NYC usa esses nomes).
  WHERE id IS NULL AND ${CAIXA_NYC}
),
-- Point-in-polygon: uma zona por ponto (MIN), para um polígono sobreposto nunca duplicar a
-- corrida (o que quebraria a Q5 e o invariante bronze = silver + quarentena + duplicatas).
zona_do_ponto AS (
  SELECT p.lon, p.lat, MIN(z.location_id) AS location_id
  -- O ponto vira coluna GEOGRAPHY antes do JOIN: com ST_CONTAINS entre duas colunas, o
  -- BigQuery usa o spatial join (índice S2). A caixa de NYC já garante lat/lon válidos.
  FROM (SELECT lon, lat, ST_GEOGPOINT(lon, lat) AS ponto FROM pontos) AS p
  JOIN (SELECT location_id, geometria FROM ${zonas} WHERE geometria IS NOT NULL) AS z
    ON ST_CONTAINS(z.geometria, p.ponto)
  GROUP BY p.lon, p.lat
),
-- Sem zona (coordenada inválida ou fora de todos os polígonos), o ID fica NULL e a corrida
-- vai para a quarentena pelas regras de origem/destino.
tipadas AS (
  SELECT
    b.* EXCEPT (pu_id, do_id, pu_lon, pu_lat, do_lon, do_lat),
    COALESCE(b.pu_id, zpu.location_id) AS pu_location_id,
    COALESCE(b.do_id, zdo.location_id) AS do_location_id
  FROM brutas AS b
  LEFT JOIN zona_do_ponto AS zpu
    ON b.pu_id IS NULL AND zpu.lon = b.pu_lon AND zpu.lat = b.pu_lat
  LEFT JOIN zona_do_ponto AS zdo
    ON b.do_id IS NULL AND zdo.lon = b.do_lon AND zdo.lat = b.do_lat
),
-- Q5 pura (D2-a): uma linha por chave, a de maior total_amount. Nulos na chave caem no
-- mesmo grupo. linhas_na_chave conta a chave antes do filtro (duplicatas = linhas - 1).
deduplicadas AS (
  SELECT *, COUNT(*) OVER chave AS linhas_na_chave
  FROM tipadas
  QUALIFY ROW_NUMBER() OVER (chave ORDER BY ${DESEMPATE_Q5.join(", ")}) = 1
  WINDOW chave AS (PARTITION BY ${CHAVE_Q5.join(", ")})
),
classificadas AS (
  SELECT
    *,
    DATE(embarque) AS data_embarque,
    TIMESTAMP_DIFF(desembarque, embarque, SECOND) AS duracao_segundos,
    ARRAY(
      SELECT motivo
      FROM UNNEST([
          ${motivos}
      ]) AS motivo WITH OFFSET AS posicao
      WHERE motivo IS NOT NULL
      ORDER BY posicao
    ) AS motivos_quarentena
  FROM deduplicadas
)
SELECT
  ${COLUNAS_SILVER.join(", ")},
  motivos_quarentena,
  ARRAY_LENGTH(motivos_quarentena) = 0 AS aprovada,
  linhas_na_chave
FROM classificadas`;
}

// Descrição da staging com a janela: é por ela que as tabelas da silver conferem a staging.
function descricaoStaging(inicio, fim) {
  return `Staging da silver (janela ${mesValido(inicio, "data_inicio")} a ${mesValido(fim, "data_fim")}). Expira em 1 h.`;
}

// Trava que roda ANTES do DELETE da janela nas tabelas da silver: a staging existe (não
// expirou) e foi criada para esta mesma janela. Sem ela, uma staging expirada ou de outra
// execução (backfill e agendada ao mesmo tempo) faria o DELETE apagar a janela e o INSERT
// gravar nada. Lê só metadados (INFORMATION_SCHEMA), sem ler dados.
function travaStaging(staging, inicio, fim) {
  const [projeto, dataset, tabela] = staging.replace(/`/g, "").split(".");
  return `ASSERT EXISTS (
  SELECT 1
  FROM \`${projeto}.${dataset}.INFORMATION_SCHEMA.TABLE_OPTIONS\`
  WHERE table_name = '${tabela}'
    AND option_name = 'description'
    AND STRPOS(option_value, '${descricaoStaging(inicio, fim)}') > 0
) AS 'A staging ${tabela} não existe (expirou) ou é de outra janela: rode a silver inteira (tag silver), que recria a staging antes de apagar a janela.'`;
}

module.exports = {
  REGRAS,
  descricaoStaging,
  travaStaging,
  TIPAGEM_SILVER,
  COLUNAS_SILVER,
  CHAVE_Q5,
  DESEMPATE_Q5,
  mesValido,
  ignorarAusentes,
  filtroJanela,
  corridasClassificadas,
};
