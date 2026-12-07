# Exploração: shapefile `taxi_zones` e o legado 2009–2010

Exploração **só local** feita em 2026-12-03 com DuckDB + extensão `spatial`, sem GCP e sem mudar o Dataform. Script: `scripts/explorar_taxi_zones.py` (`uv run python scripts/explorar_taxi_zones.py`, cerca de 10 min). Todos os números abaixo saíram dele.

## Resumo

1. **O shapefile funciona e é leve.** São 263 polígonos válidos, cerca de 1,8 MB em WGS84. A reprojeção foi conferida: JFK cai em (-73,79; 40,65) e EWR em NJ.
2. **Ele destrava o legado 2009–2010.** Na amostra, o point-in-polygon deu `LocationID` a **97–98% das corridas**. Comparado com o `PULocationID` oficial da TLC no mês seguinte, a distribuição por zona tem **correlação de 0,9991**.
3. **Veredito sobre o contrato:**
   - **2011–2026: aguenta o schema drift** (nome com outra caixa, tipo diferente, coluna nova, coluna opcional ausente).
   - **2009–2010: não estraga a base, mas também não carrega.** O contrato percebe que faltam colunas críticas e para. Ele não sabe traduzir os nomes nem calcular o `LocationID`.
4. **Brecha que vale para todas as eras:** o contrato confere *nomes*, mas não confere o *conteúdo* depois da conversão. Em 2009–2010, o `payment_type` é texto, e o `SAFE_CAST` para INT64 vira `NULL` em **100%** das linhas, sem nenhum aviso.

## 1. O que é o shapefile

| Item | Valor |
|---|---|
| Zonas (polígonos) | 263 (`LocationID` 1 a 263), 0 inválidas, `POLYGON` e `MULTIPOLYGON` |
| Projeção de origem | `NAD_1983_StatePlane_New_York_Long_Island_FIPS_3104_Feet` (EPSG:2263, em pés) |
| Atributos (`.dbf`) | `OBJECTID`, `Shape_Leng`, `Shape_Area`, `zone`, `LocationID`, `borough` |
| Área total | 792,9 km² |
| Vértices | 98.192 no total; o maior é a 154 (Marine Park/Floyd Bennett Field, 7.814) |
| Vizinhança | 648 pares de zonas que se tocam; 6 zonas "ilha" |

**Comparação com o `taxi_zone_lookup.csv` (265 linhas):** os nomes e boroughs batem em todas as 263 zonas. As únicas sem polígono são a **264 (Unknown)** e a **265 (Outside of NYC)**, que são códigos, não lugares. Há nomes repetidos com IDs diferentes: `Corona` (56, 57) e `Governor's Island/Ellis Island/Liberty Island` (103, 104, 105). No mapa, agrupe por `location_id`, não pelo nome.

**Os arquivos em `dados/raw/taxi_zones/` estão com as extensões trocadas**, e falta o índice `.shx`:

| Nome no disco | Conteúdo real |
|---|---|
| `taxi_zones.shx` | `.shp` (geometrias) |
| `taxi_zones.prj` | `.dbf` (atributos) |
| `taxi_zones.shp` | `.prj` (projeção) |
| `.dbf` e `.cpg` | `.cpg` (`UTF-8`) |

O script reconhece cada arquivo pelo conteúdo e copia para `dados/processed/taxi_zones/shapefile/` com o nome certo. Também recria o `.shx`, que é só um índice de offsets. Os originais não foram alterados.

**Reprojeção para WGS84** (o formato do `GEOGRAPHY` do BigQuery): `ST_Transform(geom, 'EPSG:2263', 'EPSG:4326', always_xy := true)`. Sem o `always_xy`, a saída vem como (lat, lon) e o mapa fica espelhado.

**Simplificação (peso no mapa):**

| Tolerância (graus) | Vértices | Erro de área |
|---|---|---|
| sem simplificar | 98.192 | 0 |
| 0,00001 (~1 m) | 38.724 | 0,009% |
| 0,0001 (~10 m) | 14.401 | 0,105% |
| 0,0005 (~50 m) | 6.609 | 0,631% |

A exportação usa 0,00001: corta 60% dos vértices sem diferença visível.

**Saídas** (em `dados/processed/taxi_zones/`, fora do git):
- `zonas_wgs84.geojson` (1,8 MB): abre direto em geojson.io;
- `zonas_wkt.csv` (1,5 MB): `location_id, zona, borough, area_km2, centroide_lon, centroide_lat, geom_wkt`, pronto para um futuro `bq load` + `ST_GEOGFROMTEXT`;
- `fluxos_od_2026-09.csv`: os 4.174 pares origem→destino com 100 corridas ou mais, com a linha em WKT.

## 2. O que os polígonos acrescentam ao dashboard (2026-09)

Base: 3.634.951 corridas aprovadas. É uma aproximação das regras 1–6 da `silver`, sem a deduplicação Q5. Aqui interessa a forma do mapa, não reconciliar números.

**a) Mapa de áreas preenchidas por zona.** Hoje a Página 3 usa bolhas por borough (`local_mapa`). Com o polígono, cada uma das 263 zonas vira uma área pintada pela métrica escolhida.

**b) Densidade (embarques por km²).** O lookup não tem área, o shapefile tem. A densidade mostra onde a demanda é mais concentrada, e não só onde ela é maior:

| Zona | Embarques | km² | Embarques/km² |
|---|---|---|---|
| Penn Station/Madison Sq West | 114.034 | 0,35 | 327.978 |
| Midtown East | 105.616 | 0,45 | 235.164 |
| Midtown North | 86.612 | 0,38 | 226.091 |
| Midtown Center | 138.008 | 0,67 | 204.656 |
| Upper East Side South | 164.679 | 0,90 | 182.987 |

Em volume absoluto, a Upper East Side South lidera. Por km², a Penn Station tem quase o dobro.

**c) Saldo por borough (desembarques − embarques):** Queens perde 111 mil corridas no mês, puxado pelos aeroportos. Brooklyn ganha 98 mil, porque o táxi amarelo leva gente para lá, mas pouco busca. EWR tem 13 embarques e 6.156 desembarques.

**d) Fluxos OD ("caminhos").** Há 34.782 pares origem→destino distintos. Os **4.174 pares com 100 corridas ou mais cobrem 90,4% das corridas**, então um mapa de linhas com esses pares é leve e representativo. Os maiores fluxos são de curta distância dentro do Upper East Side (cerca de 25 mil corridas, 0,9 mi em linha reta). O maior fluxo longo é JFK → Times Sq (6.790 corridas, ticket de US$ 97, 13 mi).

> Limite: o dado da TLC só diz a **zona** de origem e de destino, não o trajeto. A linha é centroide→centroide, um "fluxo", não a rota percorrida. Antes de prometer o mapa de linhas, confira se o Looker Studio desenha `LINESTRING` de um `GEOGRAPHY`. Se não desenhar, a alternativa é uma tabela OD com bolhas de origem e destino.

**e) Regra de qualidade candidata: `distancia_impossivel`.** Uma corrida entre duas zonas nunca pode ser mais curta que a menor distância em linha reta entre as bordas delas (`ST_Distance` em EPSG:2263, em pés → milhas):

| Corridas entre zonas diferentes | Abaixo da distância mínima | % | Abaixo da **metade** da mínima |
|---|---|---|---|
| 3.516.835 | 37.712 | 1,07% | 25.057 |

Quase todos os casos são vizinhos próximos de Manhattan, com `trip_distance` só um pouco abaixo da distância mínima (ex.: Midtown North → Penn Station, mínima 0,99 mi e mediana de 0,92 mi). Isso parece erro de borda do GPS ou do taxímetro, não fraude. Se virar regra, use uma folga: com "menos da metade da distância mínima" ainda sobram 25 mil corridas (0,7%), e essas são sinal forte de erro.

## 3. Legado 2009–2010: o point-in-polygon funciona?

Meses baixados para `dados/raw/yellow_legacy/` (fora do git): **2009-01** (14,1 M corridas) e **2010-12** (13,8 M, vizinho de 2011-01).

Cada arquivo do legado tem **um único row group** de cerca de 14 M linhas e 450–540 MB. Não dá para ler "só um pedaço" pela rede: qualquer leitura das coordenadas baixa a coluna inteira.

**Coordenadas.** Os 24 meses têm lat/lon (conferido no rodapé, sem baixar), mas com lixo nos extremos (longitude 3.555, latitude −3.538):

| Mês | Coordenada (0,0) | Embarque na "caixa" de NYC | Desembarque na "caixa" |
|---|---|---|---|
| 2009-01 | 1,51% | 98,26% | 98,29% |
| 2010-12 | 2,29% | 97,62% | 97,63% |

**Point-in-polygon** (amostra de 2%, cerca de 280 mil corridas por mês, `ST_Within` contra os 263 polígonos):

| Mês | Papel | Ganhou `LocationID` | Fora da caixa | Na caixa, mas sem zona (água, fora de NYC) | Ponto em 2 zonas |
|---|---|---|---|---|---|
| 2009-01 | embarque | **97,87%** | 1,73% | 0,40% | 0 |
| 2009-01 | desembarque | **97,84%** | 1,70% | 0,45% | 0 |
| 2010-12 | embarque | **97,23%** | 2,37% | 0,41% | 0 |
| 2010-12 | desembarque | **97,16%** | 2,35% | 0,49% | 0 |

Os 2–3% sem zona fariam o papel da 264/265 e cairiam na quarentena pelas regras `origem` e `destino`, que já existem. Nenhum ponto caiu em duas zonas, então os polígonos não se sobrepõem.

**Isso é confiável? A prova de continuidade.** Comparando o borough de embarque de 2010-12 (calculado aqui pelo GIS) com o de 2011-01 (calculado pela TLC no `PULocationID`):

| Borough | 2010-12 (GIS) | 2011-01 (TLC) |
|---|---|---|
| Manhattan | 93,32% | 93,36% |
| Queens | 4,68% | 4,59% |
| Brooklyn | 1,88% | 1,92% |
| Bronx | 0,10% | 0,12% |

Por zona, a correlação entre os dois meses é de **0,9991** (241 zonas em comum). O top 10 de zonas é praticamente o mesmo, com diferenças de 0,1 a 0,2 ponto. O point-in-polygon reproduz o que a TLC entrega a partir de 2011.

## 4. Veredito: o contrato aguenta schema drift?

O contrato (`transformations/includes/contrato.js` + procedure em `includes/bronze.js`):
- compara cada coluna do arquivo com as 21 do contrato **pelo nome, sem diferenciar maiúsculas**;
- converte com `SAFE_CAST`;
- para com `ERRO_COLUNA_CRITICA` se faltar uma das **11 colunas críticas**;
- registra `AVISO_COLUNA_EXTRA` para coluna nova e segue;
- preenche com `NULL` a opcional que falta.

| Era | Nomes batem? | Tipos | Resultado hoje |
|---|---|---|---|
| 2011-01 → 2023-01 | sim | INT64/DOUBLE | **carrega** |
| 2023-02 → | sim (`Airport_fee` maiúsculo) | INT32, INT64, `large_string` | **carrega** (`SAFE_CAST` absorve) |
| 2025-01 → | sim + `cbd_congestion_fee` | — | **carrega** |
| 2026-06 → | sim + `request_source` | — | **carrega** |
| **2010** | 6 de 11 críticas (`passenger_count`, `trip_distance`, `payment_type`, `fare_amount`, `tip_amount`, `total_amount`) | datas e `payment_type` em **texto** | **para** (`ERRO_COLUNA_CRITICA`: faltam `VendorID`, `tpep_*`, `PU/DOLocationID`) |
| **2009** | 3 de 11 (`Passenger_Count`, `Trip_Distance`, `Payment_Type`) | datas, vendor e pagamento em texto | **para** (faltam 8 críticas) |

Além do contrato, o legado é barrado antes de chegar à `bronze` em mais dois pontos: o Workflow recusa início antes de `2011-01`, e a procedure só lê `raw/yellow/` (o legado fica em `raw/yellow_legacy/`).

### Simulação local do contrato, um mês por era (`scripts/simular_contrato.py`)

O script lê as 21 colunas direto do `contrato.js` e repete a lógica da procedure em DuckDB, sobre os arquivos locais. Custo: 0 B.

| Mês | Linhas | Críticas casadas | Resultado | Valor perdido no `SAFE_CAST` |
|---|---|---|---|---|
| 2009-01 | 14.092.413 | 3/11 | **para** (`ERRO_COLUNA_CRITICA`) | `payment_type` texto → 100% `NULL` |
| 2010-12 | 13.819.322 | 6/11 | **para** (`ERRO_COLUNA_CRITICA`) | `payment_type` texto → 100% `NULL` |
| 2011-01 | 13.464.997 | 11/11 | carrega | 0 |
| 2015-06 | 12.324.936 | 11/11 | carrega* | 0 |
| 2019-06 | 6.971.560 | 11/11 | carrega* | 0 |
| 2022-01 | 2.463.931 | 11/11 | carrega | 0 |
| 2023-02 | 2.913.955 | 11/11 | carrega (`Airport_fee`, INT32) | 0 |
| 2025-01 | 3.475.226 | 11/11 | carrega | 0 |
| 2026-09 | 3.876.044 | 11/11 | carrega (`request_source` incluída) | 0 |

\* **Validado no BigQuery em 2026-12-06 (`lab-da-academy`, Workflow manual de 2015-06):** em 2015-06, `airport_fee` e `congestion_surcharge` vêm como **INT32 com tipo lógico `NullType`** (colunas 100% nulas), e o `LOAD DATA` do BigQuery aceitou sem erro. A `auditoria_schema_drift` ficou vazia, e os números fecham: `bronze` 12.324.936 (= rodapé do arquivo), 4.435 duplicatas removidas, 12.004.570 aprovadas e 315.931 na quarentena (2,6%), invariante 0. A `airport_fee` de 2019-06 tem o mesmo `NullType`, ainda sem execução própria no BigQuery.

Em 2009 e 2010, o valor perdido nunca chega a ser gravado, porque a procedure para antes por falta de colunas críticas. Nos meses que carregam, a conversão não perde nenhum valor.

**Conclusão:** o pipeline **aguenta o drift de 2011 a 2026** e **detecta o de 2009–2010** sem estragar nada, mas não sabe carregar esses dois anos. Para isso faltam três coisas que o contrato não tem hoje:
1. **Apelidos de nome por era** (`Trip_Pickup_DateTime`/`pickup_datetime` → `tpep_pickup_datetime`, `Fare_Amt` → `fare_amount`…);
2. **Tradução de valor**, e não só de tipo. A data em texto `'2009-01-04 02:52:00'` converte direto (0% de `NULL`). Já o pagamento e o vendor precisam de de-para:

   | Origem | Valores reais | Código TLC |
   |---|---|---|
   | pagamento 2009 | `CASH`/`Cash`, `Credit`/`CREDIT`, `No Charge`, `Dispute` (com caixa misturada) | 2, 1, 3, 4 |
   | pagamento 2010 | `CSH`/`CAS`, `CRD`/`CRE` | 2, 1 |
   | vendor | `VTS`, `CMT`, `DDS` | VTS=2; CMT=1; DDS não existe no dicionário atual |
3. **Colunas derivadas**: `PU/DOLocationID` não existem no arquivo e precisam ser calculadas pelo point-in-polygon.

**A brecha de drift semântico, para qualquer era:** se uma coluna crítica continuar com o mesmo nome mas mudar de conteúdo (como o `payment_type` de número para texto), o `SAFE_CAST` grava `NULL` sem avisar. No legado isso daria **100% de `NULL`** no `payment_type`, e a `gold` de pagamentos ficaria vazia sem nenhum erro. Uma correção barata, que não precisa ler a `bronze` de novo, é a procedure medir a % de `NULL` depois do `SAFE_CAST` em cada crítica, na própria staging do mês, e gravar `AVISO_CAST_NULO` (ou parar acima de um limite).

## 5. Fase 3 (desenho, não implementado)

Ordem sugerida, se o usuário decidir implementar:
1. **Zonas com polígono no BigQuery** (vale também para 2011+): carregar `zonas_wkt.csv` no GCS (`raw/misc/`) e criar a `bronze.taxi_zones` com `ST_GEOGFROMTEXT(geom_wkt, planar => TRUE, make_valid => TRUE)`. O `planar => TRUE` respeita as arestas retas do shapefile, enquanto o padrão do BigQuery usa arestas geodésicas, o que muda a borda por alguns metros. Depois, juntar o polígono à `dim_zonas` → mapa de áreas no Looker Studio. Custo: 263 linhas, perto de 0 B.
2. **Taxa de `NULL` pós-cast** na procedure da `bronze` (seção 4). Pequena, e protege 2011+ também.
3. **Legado na `bronze`:** um contrato com `aliases` por coluna e uma expressão de tradução (de-para de pagamento e vendor, `CAST` da data em texto), lendo de `raw/yellow_legacy/`. Mantém lat/lon como colunas opcionais novas.
4. **`LocationID` do legado na `silver`:** um join `ST_CONTAINS(z.geom, ST_GEOGPOINT(lon, lat))` contra a `bronze.taxi_zones`, só para `dt < 2011-01`, com filtro da caixa de NYC antes. Sem zona → 264, e a quarentena (`origem`/`destino`) já trata.
5. **Liberar no Workflow** `inicio >= 2009-01` só quando 3 e 4 estiverem prontos.

**Custo do backfill do legado (estimativa por proporção, corrigida em 2026-12-04; confirmar com dry-run):** 24 meses, cerca de 340 M corridas. O pipeline mediu cerca de 1,2 GiB para 2026-09 (3,9 M corridas). Um mês do legado, com cerca de 14 M corridas e lat/long, fica em **5 a 6 GiB**, e os 24 meses em **cerca de 130 GiB**. Com a cota de 10 GiB/dia do `lab-da-academy`, isso é um mês por dia, ou seja, **cerca de 24 dias**. O armazenamento de `bronze` + `silver` cresce na ordem de 100 GiB (cerca de US$ 2/mês).

## Lições da exploração

- **DuckDB 2.0:** um objeto de consulta (relation) não tem mais `fetchone()`; use `con.execute(sql).fetchall()`. Um resultado de `execute` não lido até o fim bloqueia a conexão. `SET geometry_always_xy = true` é obrigatório para funções sensíveis à ordem lon/lat, e só existe **depois** de `LOAD spatial`.
- Agrupar por uma coluna de geometria estoura a memória: agregue antes e junte a geometria depois.
