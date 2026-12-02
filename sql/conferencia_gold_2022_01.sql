-- Conferência de Q1–Q9 de 2022-01 na gold (scripts/conferir_gold.py), contra
-- tests/gabarito/esperado_2022_01_dedup.json. Mesmos nomes de coluna e mesma ordem do
-- desafio.sql. Cada consulta lê só a gold, filtrada pela partição dt.
-- Q1–Q5: todas as corridas deduplicadas (aprovadas + quarentena). Q6–Q9: só aprovadas.

-- Q1. Linhas depois da deduplicação, menor e maior embarque (sem a lista de colunas).
SELECT
    SUM(qtd_aprovadas + qtd_quarentena) AS linhas,
    FORMAT_TIMESTAMP('%Y-%m-%dT%H:%M:%S', MIN(min_embarque)) AS menor_embarque,
    FORMAT_TIMESTAMP('%Y-%m-%dT%H:%M:%S', MAX(max_embarque)) AS maior_embarque
FROM gold.qualidade_mensal
WHERE dt = DATE '2022-01-01';

-- Q2. 15/01/2022, todas as corridas do dia. Média = soma / contagem: o AVG do gabarito ignora
-- nulos, mas 2022-01 não tem trip_distance nulo (conferido no parquet).
SELECT
    qtd_corridas_todas AS corridas,
    soma_total_amount_todas AS soma_total_amount,
    soma_trip_distance_todas / qtd_corridas_todas AS media_trip_distance
FROM gold.kpi_diario
WHERE dt = DATE '2022-01-01' AND data_embarque = DATE '2022-01-15';

-- Q3. Por meio de pagamento não nulo, todas as corridas.
SELECT
    payment_type,
    qtd_corridas_todas AS corridas,
    soma_total_amount_todas AS soma_total_amount,
    soma_total_amount_todas / qtd_corridas_todas AS ticket_medio
FROM gold.pagamentos_mensal
WHERE dt = DATE '2022-01-01' AND payment_type IS NOT NULL
ORDER BY corridas DESC, payment_type;

-- Q4. Inválidas pelas 6 regras do enunciado e a contagem de cada falha.
SELECT
    SUM(qtd_invalidas_q4) AS corridas_invalidas,
    SUM(qtd_falha_distancia) AS falha_distancia,
    SUM(qtd_falha_valor) AS falha_valor,
    SUM(qtd_falha_ordem) AS falha_ordem,
    SUM(qtd_falha_duracao) AS falha_duracao,
    SUM(qtd_falha_origem) AS falha_origem,
    SUM(qtd_falha_destino) AS falha_destino
FROM gold.qualidade_mensal
WHERE dt = DATE '2022-01-01';

-- Q5. Depois da deduplicação: corridas e soma de total_amount.
SELECT
    SUM(qtd_corridas_todas) AS corridas,
    SUM(soma_total_amount_todas) AS soma_total_amount
FROM gold.kpi_diario
WHERE dt = DATE '2022-01-01';

-- Q6. Top 5 zonas de destino (sem 264 e 265), corridas aprovadas.
SELECT location_id, zona, borough, SUM(qtd_corridas) AS corridas
FROM gold.zonas_mensal
WHERE dt = DATE '2022-01-01' AND papel = 'desembarque' AND location_id NOT IN (264, 265)
GROUP BY location_id, zona, borough
ORDER BY corridas DESC, location_id
LIMIT 5;

-- Q7. Dia de pico (kpi_diario) e, dentro dele, a hora de pico (perfil_horario).
WITH pico_dia AS (
    SELECT data_embarque AS dia, qtd_corridas AS embarques
    FROM gold.kpi_diario
    WHERE dt = DATE '2022-01-01'
    ORDER BY qtd_corridas DESC, data_embarque
    LIMIT 1
),
pico_hora AS (
    SELECT h.hora_embarque AS hora, h.qtd_corridas AS embarques
    FROM gold.perfil_horario AS h
    JOIN pico_dia AS d ON h.data_embarque = d.dia
    WHERE h.dt = DATE '2022-01-01'
    ORDER BY h.qtd_corridas DESC, h.hora_embarque
    LIMIT 1
)
SELECT d.dia, d.embarques AS embarques_dia, h.hora, h.embarques AS embarques_hora
FROM pico_dia AS d
CROSS JOIN pico_hora AS h;

-- Q8. Participação (0–100) por borough de embarque.
SELECT
    borough,
    SUM(qtd_corridas) AS corridas_validas,
    100 * SUM(qtd_corridas) / SUM(SUM(qtd_corridas)) OVER () AS percentual
FROM gold.zonas_mensal
WHERE dt = DATE '2022-01-01' AND papel = 'embarque'
GROUP BY borough
ORDER BY percentual DESC, borough;

-- Q9. Por borough, a zona de destino (>= 50 corridas) de maior ticket médio.
WITH por_zona AS (
    SELECT
        borough,
        location_id,
        zona,
        SUM(qtd_corridas) AS corridas,
        SUM(soma_total_amount) / SUM(qtd_corridas) AS media_total_amount
    FROM gold.zonas_mensal
    WHERE dt = DATE '2022-01-01' AND papel = 'desembarque'
    GROUP BY borough, location_id, zona
    HAVING SUM(qtd_corridas) >= 50
)
SELECT borough, location_id, zona, corridas, media_total_amount
FROM por_zona
QUALIFY ROW_NUMBER() OVER (
    PARTITION BY borough
    ORDER BY media_total_amount DESC, corridas DESC, location_id
) = 1
ORDER BY borough;
