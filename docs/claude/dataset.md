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

De 2011 em diante não há quebra estrutural: só mudam tipos, a caixa de um nome e surgem colunas novas. O contrato de tipos no BigQuery (staging por mês + `CAST`, `docs/arquitetura.md` seção 6) absorve as três.

**Janela do nível 1 (2021+), fronteiras exatas** (rodapés dos meses vizinhos conferidos em 2026-12-01):

| Período | Schema |
|---|---|
| 2021-01 → 2023-01 | Estável: `VendorID`/`PULocationID`/`DOLocationID` INT64, `passenger_count`/`RatecodeID` DOUBLE, `store_and_fwd_flag` string, `airport_fee` |
| **2023-02** → | IDs viram **INT32**, `passenger_count`/`RatecodeID` viram **INT64**, `store_and_fwd_flag` vira **large_string** e `airport_fee` vira **`Airport_fee`** |
| **2025-01** → | Coluna nova **`cbd_congestion_fee`** (DOUBLE) |
| **2026-06** → | Coluna nova **`request_source`** (large_string) |

**2011–2020 (nível 3), por amostragem, sem fronteiras exatas:** os tipos variam até dentro do mesmo ano. `passenger_count`/`RatecodeID` são INT64 em 2011, 2014, 2015, 2017 e 2018-01, e DOUBLE em 2018-12, 2019 e 2020. `congestion_surcharge` e `airport_fee` vêm com tipo `null` (colunas vazias) em 2014-06 a 2018-12 e DOUBLE em 2011-01 e 2018-01. `airport_fee` volta a ser `null` em 2019–2020. As 14 amostras de 2011 a 2020 passaram pelo contrato sem erro de nome ou tipo (os valores não foram testados). **Atualização (2026-12-06):** a varredura dos rodapés de todos os 189 meses (2011-01 a 2026-09) deu as fronteiras exatas (27 eras) e confirmou que todos são compatíveis com o contrato. Ver `docs/validacao-contrato-metadados.md`.

Os timestamps são µs em todas as amostras, de 2011 a 2026.

## Consequências para o pipeline (decididas em `docs/arquitetura.md`)
1. **Camada bruta (GCS):** um objeto por mês, em `raw/yellow/dt=AAAA-MM-01/`. O arquivo fica **exatamente como a TLC publica** (a ingestão não reescreve nada). Arquivos com tipos diferentes quebram uma tabela externa sobre todos os meses (erro `cpp_type`, `INT64` × `DOUBLE`). Por isso a `bronze` é **nativa**: cada mês entra por `LOAD DATA` e o contrato de tipos (um tipo por coluna, o mais largo, e `NULL` nas colunas ausentes) é aplicado no SQL, sem filtrar linhas nem mudar valores. Em 2022 os 12 meses têm o mesmo schema.
2. **Silver:** `SAFE_CAST` para os tipos finais, deduplicação e flags de corrida válida. Atenção: no BigQuery, os nomes de coluna não diferenciam maiúsculas de minúsculas. Por isso `airport_fee` e `Airport_fee` caem na mesma coluna no load, sem tratamento extra.
3. **2009–2010:** a regra de corrida válida (LocationID entre 1 e 263) e o join com as zonas não funcionam sem geo. **Decisão:** essas eras ficam em um prefixo separado (`raw/yellow_legacy/`) e entram no nível 3 na mesma bronze `payload JSON`. **Decidido (2026-12-13): point-in-polygon** na silver, contra `dim_zonas.geometria` (`taxi_zones`), com pré-filtro da caixa de NYC. Atenção ao pagamento: 2009 usa palavras (`CASH`, `Credit`, `No Charge`, `Dispute`) e 2010 usa códigos (`CSH`, `CRD`, raramente `CAS`/`CRE`).
4. **Custo:** são cerca de 32 GB comprimidos. No BigQuery, isso vira bem mais em bytes lógicos (cerca de 150 B por linha). O nível 1 carrega só de 2021-01 em diante (cerca de 230 M linhas, cerca de 32 GiB). Filtre pela partição `dt` e evite `SELECT *`.
5. **Zonas:** a ingestão grava `taxi_zone_lookup.csv` em `raw/misc/`, e a `bronze` lê esse arquivo como tabela externa.
