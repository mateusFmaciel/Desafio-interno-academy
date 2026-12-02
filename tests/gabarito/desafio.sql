-- Gabarito do desafio SQL (docs/contexto/desafio-sql.md), em DuckDB, sobre `trips` e `zones`.
-- Cada resposta começa com `-- Qn` (o formato de entrega do desafio); o gabarito.py separa
-- as questões por esse marcador. Por isso, nenhum outro comentário começa com "-- Q".
--
-- Corrida válida (Q4, Q7, Q8, Q9): as seis condições do enunciado. "Comparação com nulo não
-- é verdadeira": no WHERE, uma condição nula já filtra a linha; na Q4, cada falha é
-- `NOT COALESCE(condição, FALSE)`, então um campo nulo conta como falha.
-- Desempates não pedidos pelo enunciado (para o resultado ser determinístico) ficam
-- comentados na própria questão.

-- Q1. Exploração: linhas, menor e maior embarque e as colunas na ordem da tabela.
SELECT
    COUNT(*) AS linhas,
    MIN(tpep_pickup_datetime) AS menor_embarque,
    MAX(tpep_pickup_datetime) AS maior_embarque,
    (
        SELECT list(column_name ORDER BY ordinal_position)
        FROM information_schema.columns
        WHERE table_name = 'trips' AND table_schema = current_schema()
    ) AS colunas
FROM trips;

-- Q2. Um dia: 15/01/2022 pela data de embarque, sem a regra de corrida válida.
SELECT
    COUNT(*) AS corridas,
    SUM(total_amount) AS soma_total_amount,
    AVG(trip_distance) AS media_trip_distance
FROM trips
WHERE CAST(tpep_pickup_datetime AS DATE) = DATE '2022-01-15';

-- Q3. Por meio de pagamento (não nulo). Empate no número de corridas: menor código primeiro.
SELECT
    payment_type,
    COUNT(*) AS corridas,
    SUM(total_amount) AS soma_total_amount,
    AVG(total_amount) AS ticket_medio
FROM trips
WHERE payment_type IS NOT NULL
GROUP BY payment_type
ORDER BY corridas DESC, payment_type;

-- Q4. Corridas que quebram a regra. Uma linha pode falhar várias condições; inválidas são distintas.
WITH falhas AS (
    SELECT
        NOT COALESCE(trip_distance > 0, FALSE) AS distancia,
        NOT COALESCE(total_amount > 0, FALSE) AS valor,
        NOT COALESCE(tpep_dropoff_datetime > tpep_pickup_datetime, FALSE) AS ordem,
        NOT COALESCE(
            epoch(tpep_dropoff_datetime - tpep_pickup_datetime) BETWEEN 60 AND 10800, FALSE
        ) AS duracao,
        NOT COALESCE(PULocationID BETWEEN 1 AND 263, FALSE) AS origem,
        NOT COALESCE(DOLocationID BETWEEN 1 AND 263, FALSE) AS destino
    FROM trips
)
SELECT
    COUNT(*) FILTER (WHERE distancia OR valor OR ordem OR duracao OR origem OR destino)
        AS corridas_invalidas,
    COUNT(*) FILTER (WHERE distancia) AS falha_distancia,
    COUNT(*) FILTER (WHERE valor) AS falha_valor,
    COUNT(*) FILTER (WHERE ordem) AS falha_ordem,
    COUNT(*) FILTER (WHERE duracao) AS falha_duracao,
    COUNT(*) FILTER (WHERE origem) AS falha_origem,
    COUNT(*) FILTER (WHERE destino) AS falha_destino
FROM falhas;

-- Q5. Duplicidade: uma linha por combinação, a de maior total_amount (o mesmo QUALIFY do
-- BigQuery). Nulos na chave caem no mesmo grupo, como no PARTITION BY.
WITH unicas AS (
    SELECT total_amount
    FROM trips
    QUALIFY ROW_NUMBER() OVER (
        PARTITION BY VendorID, tpep_pickup_datetime, tpep_dropoff_datetime,
            PULocationID, DOLocationID
        ORDER BY total_amount DESC NULLS LAST
    ) = 1
)
SELECT
    COUNT(*) AS corridas,
    SUM(total_amount) AS soma_total_amount
FROM unicas;

-- Q6. Destinos: top 5 zonas de destino, sem 264 e 265, todas as corridas.
-- Agrupa por LocationID (não pelo nome): os IDs 103 a 105 dividem o mesmo nome de zona.
-- Empate na quantidade: menor LocationID primeiro.
SELECT
    z.LocationID AS location_id,
    z.Zone AS zona,
    z.Borough AS borough,
    COUNT(*) AS corridas
FROM trips AS t
JOIN zones AS z ON z.LocationID = t.DOLocationID
WHERE t.DOLocationID NOT IN (264, 265)
GROUP BY z.LocationID, z.Zone, z.Borough
ORDER BY corridas DESC, location_id
LIMIT 5;

-- Q7. Dia e hora de pico entre as corridas válidas. Empate: o dia e a hora menores.
WITH validas AS (
    SELECT tpep_pickup_datetime AS embarque
    FROM trips
    WHERE trip_distance > 0
        AND total_amount > 0
        AND tpep_dropoff_datetime > tpep_pickup_datetime
        AND epoch(tpep_dropoff_datetime - tpep_pickup_datetime) BETWEEN 60 AND 10800
        AND PULocationID BETWEEN 1 AND 263
        AND DOLocationID BETWEEN 1 AND 263
),
pico_dia AS (
    SELECT CAST(embarque AS DATE) AS dia, COUNT(*) AS embarques
    FROM validas
    GROUP BY dia
    ORDER BY embarques DESC, dia
    LIMIT 1
),
pico_hora AS (
    SELECT hour(v.embarque) AS hora, COUNT(*) AS embarques
    FROM validas AS v
    JOIN pico_dia AS d ON CAST(v.embarque AS DATE) = d.dia
    GROUP BY hora
    ORDER BY embarques DESC, hora
    LIMIT 1
)
SELECT
    d.dia,
    d.embarques AS embarques_dia,
    h.hora,
    h.embarques AS embarques_hora
FROM pico_dia AS d
CROSS JOIN pico_hora AS h;

-- Q8. Participação por borough de embarque, sobre o total de corridas válidas.
-- Percentual na escala 0–100, sem arredondar (o BigQuery deve devolver a mesma escala).
-- LEFT JOIN: nenhuma corrida válida some do total, mesmo sem zona correspondente.
WITH validas AS (
    SELECT PULocationID
    FROM trips
    WHERE trip_distance > 0
        AND total_amount > 0
        AND tpep_dropoff_datetime > tpep_pickup_datetime
        AND epoch(tpep_dropoff_datetime - tpep_pickup_datetime) BETWEEN 60 AND 10800
        AND PULocationID BETWEEN 1 AND 263
        AND DOLocationID BETWEEN 1 AND 263
)
SELECT
    z.Borough AS borough,
    COUNT(*) AS corridas_validas,
    100.0 * COUNT(*) / SUM(COUNT(*)) OVER () AS percentual
FROM validas AS v
LEFT JOIN zones AS z ON z.LocationID = v.PULocationID
GROUP BY z.Borough
ORDER BY percentual DESC, borough;

-- Q9. Extra: por borough, a zona de destino (com pelo menos 50 corridas válidas) de maior
-- média de total_amount; desempate pelo maior número de corridas e depois pelo menor LocationID.
WITH validas AS (
    SELECT DOLocationID, total_amount
    FROM trips
    WHERE trip_distance > 0
        AND total_amount > 0
        AND tpep_dropoff_datetime > tpep_pickup_datetime
        AND epoch(tpep_dropoff_datetime - tpep_pickup_datetime) BETWEEN 60 AND 10800
        AND PULocationID BETWEEN 1 AND 263
        AND DOLocationID BETWEEN 1 AND 263
),
por_zona AS (
    SELECT
        z.Borough AS borough,
        z.LocationID AS location_id,
        z.Zone AS zona,
        COUNT(*) AS corridas,
        AVG(v.total_amount) AS media_total_amount
    FROM validas AS v
    JOIN zones AS z ON z.LocationID = v.DOLocationID
    GROUP BY z.Borough, z.LocationID, z.Zone
    HAVING COUNT(*) >= 50
)
SELECT borough, location_id, zona, corridas, media_total_amount
FROM por_zona
QUALIFY ROW_NUMBER() OVER (
    PARTITION BY borough
    ORDER BY media_total_amount DESC, corridas DESC, location_id
) = 1
ORDER BY borough;
