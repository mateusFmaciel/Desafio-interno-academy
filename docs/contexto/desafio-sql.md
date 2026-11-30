# Desafio: Academy 1

Você recebeu corridas de táxi amarelo da cidade de Nova York e uma tabela de zonas. No final do carregamento existem duas tabelas: `trips` e `zones`.

Você tem aproximadamente 40 minutos a partir do momento em que as duas tabelas já forem carregadas.

## Regras

- Individual. Sem colega, sem ChatGPT, Copilot, Claude, Gemini ou outro assistente.  
- Sem Python e sem notebook. Só SQL, no DBeaver ou na sessão que o avaliador deixou aberta.  
- As questões são independentes. Se travar numa, siga para a próxima.  
- Entregue um arquivo `.sql` com cada resposta precedida de um comentário `-- Q1`, `-- Q2`, e assim por diante.

## Carregar no DBeaver

Você recebe dois arquivos:

- `yellow_tripdata_2022-01.parquet`, as corridas  
- `taxi_zone_lookup.csv`, as zonas

No DBeaver: Nova conexão, driver DuckDB, e um arquivo de banco novo na mesma pasta (por exemplo `nyc_trips.duckdb`). Na primeira vez o DBeaver baixa o drive. Abra um editor SQL nessa conexão e rode, trocando a pasta:

```sql
SET file_search_path = '/caminho/da/pasta';

CREATE OR REPLACE TABLE trips AS
SELECT * FROM read_parquet('yellow_tripdata_2022-01.parquet');

CREATE OR REPLACE TABLE zones AS
SELECT * FROM read_csv('taxi_zone_lookup.csv', header = true);
```

## O que está nas tabelas

`trips` é o extrato de corridas. `zones` descreve as regiões. O código da região de embarque está em `PULocationID` e o de desembarque em `DOLocationID`. Os nomes das outras colunas você descobre com `DESCRIBE` e com um `SELECT` de amostra.

`payment_type` é o meio de pagamento. A legenda é contexto. Se a coluna tiver um código fora desta lista, mantenha o grupo.

| Código | Significado |
| :---- | :---- |
| 1 | cartão de crédito |
| 2 | dinheiro |
| 3 | sem cobrança |
| 4 | disputa |
| 5 | desconhecido |
| 6 | anulado |

## Corrida válida

Use esta definição só quando a questão pedir corrida válida. Nas outras, use a tabela como está.

Uma corrida é válida quando todas as condições são verdadeiras:

1. `trip_distance > 0`  
2. `total_amount > 0`  
3. `tpep_dropoff_datetime > tpep_pickup_datetime`  
4. a duração cabe entre 1 minuto e 3 horas, inclusive. Em segundos: `epoch(tpep_dropoff_datetime - tpep_pickup_datetime)` entre 60 e 10800  
5. `PULocationID` entre 1 e 263, inclusive  
6. `DOLocationID` entre 1 e 263, inclusive

Comparação com nulo não é verdadeira. Uma corrida com campo nulo falha a regra correspondente.

## Questões

### Q1. Exploração

Quantas linhas tem `trips`? Qual o menor e o maior `tpep_pickup_datetime`? Liste o nome das colunas de `trips`, na ordem da tabela.

### Q2. Um dia

No dia 15/01/2022, calcule o número de corridas, a soma de `total_amount` e a média de `trip_distance`. Use todas as corridas desse dia, sem a regra de corrida válida.

### Q3. Por meio de pagamento

Na tabela inteira, para cada `payment_type` não nulo, calcule o número de corridas, a soma de `total_amount` e o ticket médio. O ticket médio é `AVG(total_amount)`. Ordene do maior número de corridas para o menor.

### Q4. Corridas que quebram a regra

Na tabela inteira:

- quantas corridas são inválidas (falham pelo menos uma das seis condições)  
- quantas corridas falham cada condição

Uma corrida pode falhar mais de uma condição e, nesse caso, entra em cada contagem de falha. A contagem de inválidas é de corridas distintas.

Devolva uma linha, com estas colunas:

- `corridas_invalidas`  
- `falha_distancia`  
- `falha_valor`  
- `falha_ordem` (falha a condição 3\)  
- `falha_duracao` (falha a condição 4\)  
- `falha_origem`  
- `falha_destino`

### Q5. Duplicidade

Uma corrida está duplicada quando outra linha coincide em `VendorID`, `tpep_pickup_datetime`, `tpep_dropoff_datetime`, `PULocationID` e `DOLocationID`.

Fique com uma linha de cada combinação. Se houver mais de uma, fique com a de maior `total_amount`.

Calcule o número de corridas que sobram e a soma de `total_amount`. Use todas as corridas, sem a regra de corrida válida.

### Q6. Destinos

Quais são as 5 zonas de destino com mais corridas? Devolva o nome da zona, o borough e a quantidade. Use todas as corridas, válidas ou não. Deixe de fora os destinos `264` e `265`. Ordene da maior quantidade para a menor.

### Q7. Dia e hora de pico

Entre as corridas válidas, qual o dia com mais embarques, e quantos embarques ele tem? Nesse dia, qual a hora (0 a 23\) com mais embarques, e quantos embarques ela tem? A hora é a do `tpep_pickup_datetime`.

### Q8. Participação por borough

Para cada borough de embarque, calcule o número de corridas válidas e o percentual sobre o total de corridas válidas. Ordene do maior percentual para o menor.

### Q9. Extra

Entre as corridas válidas, olhe a zona de destino. Fique só com zonas que tenham pelo menos 50 corridas válidas. Em cada borough, escolha a zona com a maior média de `total_amount`. Se empatar, fique com a de maior número de corridas. Se ainda empatar, fique com o menor `LocationID`.

Devolva uma linha por borough, com borough, `LocationID`, nome da zona, número de corridas e média de `total_amount`.