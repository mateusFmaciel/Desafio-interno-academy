# Dataset: NYC TLC Yellow Taxi

Exploração feita em 2026-11-30, só com metadados remotos (o rodapé do parquet e requisições HEAD), sem baixar os arquivos inteiros.

## Fonte
- Corridas: `https://d37ci6vzurychx.cloudfront.net/trip-data/yellow_tripdata_AAAA-MM.parquet`
- Zonas: `https://d37ci6vzurychx.cloudfront.net/misc/taxi_zone_lookup.csv` (tabela) e `misc/taxi_zones.zip` (shapefile)
- Dicionário de dados: `docs/contexto/data_dictionary_trip_records_yellow.md`

## Volume
- Há **213 meses** disponíveis (2009-01 a 2026-09), somando cerca de **32,4 GB** de parquet comprimido e cerca de 1,6 bilhão de linhas.
- **Mês ainda não publicado responde HTTP 403**, não 404.
- O CloudFront também devolveu **403 depois de várias leituras seguidas** (rate limit). Use retry com backoff e pouco paralelismo.

| Ano | GB no ano | Linhas por mês (amostra) | Tamanho por mês |
|---|---|---|---|
| 2009 | 5,7 | 14,1 M | cerca de 470 MB |
| 2010 | 5,7 | 14,9 M | cerca de 445 MB |
| 2011–2014 | cerca de 2,1 a 2,2 | 13,5 M | cerca de 170 MB |
| 2015–2019 | 2,0 → 1,2 | 12,7 M → 7,7 M | 175 → 110 MB |
| 2020–2026 | 0,4 a 0,8 | cerca de 3 a 4 M | cerca de 40 a 65 MB |

## As 3 eras de schema

| Era | Colunas-chave | Observações |
|---|---|---|
| **2009** | `vendor_name`, `Trip_Pickup_DateTime`, `Trip_Dropoff_DateTime` (string), `Passenger_Count`, `Trip_Distance`, `Start_Lon/Lat`, `End_Lon/Lat`, `Rate_Code`, `store_and_forward` (double), `Payment_Type` (string), `Fare_Amt`, `surcharge`, `mta_tax`, `Tip_Amt`, `Tolls_Amt`, `Total_Amt` | **Sem LocationID.** Datas e pagamento como texto |
| **2010** | `vendor_id`, `pickup_datetime`, `dropoff_datetime` (string), `pickup_longitude/latitude`, `dropoff_longitude/latitude`, `rate_code` (string), `store_and_fwd_flag`, `payment_type` (string), `fare_amount`, `surcharge`, `mta_tax`, `tip_amount`, `tolls_amount`, `total_amount` | **Sem LocationID** |
| **2011+** | Schema TPEP: `VendorID`, `tpep_pickup_datetime`, `tpep_dropoff_datetime` (timestamp), `PULocationID`, `DOLocationID`, `RatecodeID`, `payment_type` (int), `extra`, `improvement_surcharge`, `congestion_surcharge`, `airport_fee`… | É o schema do dicionário de dados |

### Mudanças de tipo e de nome dentro da era 2011+

| Coluna | Variação observada |
|---|---|
| `VendorID`, `PULocationID`, `DOLocationID` | INT64 (até 2022) → INT32 (2023+) |
| `passenger_count`, `RatecodeID` | INT64 (2011, 2015 e 2023+) e DOUBLE (2019 a 2022) |
| `congestion_surcharge` | INT32 (2015, nulo, porque a cobrança ainda não existia) → DOUBLE |
| `airport_fee` | INT32 ou DOUBLE, e o nome vira **`Airport_fee`** em 2023+ |
| `cbd_congestion_fee` | nova em 2025 |
| `request_source` | nova em 2026 (`large_string`) |
| `store_and_fwd_flag` | `string` até 2022 → `large_string` (2023+) |

Os rodapés de 2021-01 a 2026-06 foram conferidos no spike do passo 2 (2026-12-01): os timestamps são µs em todos eles.

## Consequências para o pipeline (decididas em `docs/arquitetura.md`)
1. **Camada bruta (GCS):** um objeto por mês, em `raw/yellow/dt=AAAA-MM-01/`. Arquivos com tipos diferentes quebram a tabela externa do BigQuery (erro `cpp_type`, `INT64` × `DOUBLE`). Por isso a ingestão aplica um **contrato físico em PyArrow**: nomes em minúsculo, um tipo por coluna (o mais largo) e `NULL` nas colunas ausentes. Ela não filtra linhas nem muda valores.
2. **Silver:** `SAFE_CAST` para os tipos finais, deduplicação e flags de corrida válida. Atenção: no BigQuery, os nomes de coluna não diferenciam maiúsculas de minúsculas. `airport_fee` e `Airport_fee` só convivem porque o contrato já unificou o nome.
3. **2009–2010:** a regra de corrida válida (LocationID entre 1 e 263) e o join com as zonas não funcionam sem geo. **Decisão:** essas eras ficam em um prefixo separado (`raw/yellow_legacy/`) e entram só no nível 3. Lá se decide entre point-in-polygon (`taxi_zones`, BigQuery GIS) e validade pelas condições 1 a 4.
4. **Custo:** são cerca de 32 GB comprimidos. No BigQuery, isso vira bem mais em bytes lógicos (cerca de 150 B por linha). O nível 1 carrega só de 2021-01 em diante (cerca de 230 M linhas, cerca de 32 GiB). Filtre pela partição `dt` e evite `SELECT *`.
5. **Zonas:** a ingestão grava `taxi_zone_lookup.csv` em `raw/misc/`, e a `bronze` lê esse arquivo como tabela externa.
