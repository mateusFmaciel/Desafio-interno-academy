# Especificação analítica: silver, gold, quarentena e Looker Studio

Proposta para aprovação antes de codificar o Dataform (passos 8 e 9). Os números vêm de uma EDA local em DuckDB sobre **7 meses-sentinela** (2011-01, 2015-06, 2019-06, 2022-01, 2023-02, 2025-01 e 2026-09, o último publicado), feita em 2026-12-01 sem tocar na GCP (custo zero).

## Como ler este documento
- **Seção 1:** os achados que mudam decisões.
- **Seção 2:** as 12 regras de quarentena, com os números reais, para aprovar **uma por uma**.
- **Seções 3 e 4:** o contrato da `silver` e da `gold`.
- **Seção 5:** os dois relatórios do Looker Studio.
- **Seção 6:** as decisões que ainda dependem de você.

**Método:**
- Cada mês foi lido com as 21 colunas canônicas da `bronze` e deduplicado pela regra da Q5. **Todas as métricas são sobre a base já deduplicada**, que é o que a `silver` terá.
- **Conferência:** em 2022-01, antes da deduplicação, as 6 regras da Q4 reproduzem exatamente o gabarito do passo 7 (89.926 inválidas e as 6 contagens de falha), e a deduplicação dá 2.452.562 linhas.

## 1. Achados que mudam decisões

1. **O contrato de 21 colunas da `bronze` absorve 2011–2026 sem perda.**
   - Nenhum mês tem coluna fora do contrato, e o `TRY_CAST` não perdeu nenhum valor em nenhuma coluna.
   - As colunas só existem a partir da era delas:
     - `congestion_surcharge`: a partir de 2019.
     - `airport_fee`: a partir de 2022 (antes vem 100% nula).
     - `cbd_congestion_fee`: a partir de 2025-01.
     - `request_source`: só em 2026-09 entre as sentinelas; a coluna surgiu em 2026-06.
2. **`payment_type = 0` (Flex Fare) não é erro, e é cada vez maior.**
   - A fatia vai de 0,44% (2019-06) para 2,9% (2022-01), 15,8% (2025-01) e **31,3% (2026-09)**.
   - Nessas linhas, `passenger_count`, `RatecodeID`, `store_and_fwd_flag`, `congestion_surcharge` e `airport_fee` vêm **sempre** nulos.
   - Em 2026-09, `request_source` só vem preenchido nelas (HV0003, HV0005, A, EH0004, CC, EH0010).
   - **Consequência:** "passageiros por corrida" e "tarifa por rate code" precisam excluir ou rotular o Flex Fare, senão a média cai artificialmente.
3. **A deduplicação da Q5 esconde dois fenômenos diferentes:**
   - **Estornos (Curb, 2025-01):** 51.838 dos 52.537 grupos duplicados têm totais espelhados (+x e −x), e a regra "maior total" fica com a linha positiva. Funciona bem.
   - **Reenvio CMT em Flex Fare (2026-09):** 112.068 linhas do CMT com `payment_type 0` repetem uma corrida que também veio com outro pagamento. Em 80% dos grupos, a regra "maior total" fica com a versão Flex Fare, e a corrida perde `passenger_count` e `RatecodeID`. → **Decisão D2.**
   - A deduplicação remove de 0,04% (2015-06) a **3,23% (2026-09)** das linhas.
4. **Dois fornecedores são 100% rejeitados:**
   - **Helix (7):** em 2025-01 e 2026-09, todas as corridas têm desembarque igual ao embarque. São 47.893 linhas em 2026-09, e explicam a regra `ordem` saltar para 1,29%.
   - **Myle (6):** em 2022-01 e 2023-02, todo `PULocationID` é 265 (fora de NYC).
   - O relatório de governança precisa mostrar a quarentena **por fornecedor**.
   - Também aparecem VendorIDs fora do dicionário: 4 e 5, em 2019-06 e 2022-01.
5. **As 6 regras extras quase não mudam o volume, exceto em 2025-01.**
   - Fora de 2025-01, elas rejeitam sozinhas de 0,004% a 0,043% das corridas.
   - Em 2025-01 a regra `fare_invalido` rejeita 2,7%: o Curb mandou cerca de 84,8 mil corridas Flex Fare com `fare_amount < 0` e `total_amount > 0` (por exemplo, tarifa −2,35 e total 5,80). → **Decisão D3.**
6. **Poucos outliers estragam médias.**
   - Em 2015-06, a distância máxima é 10.083.318 milhas, e 42 linhas somam 108,6 milhões de milhas. A distância média urbana vira 10,7 mi, contra 2,2 a 5,2 mi nos outros meses.
   - As regras `distancia_extrema` e `velocidade_extrema` pegam poucas linhas, mas protegem todas as médias do dashboard.
7. **CBD (pedágio de congestionamento, desde 05/01/2025):**
   - Cobrado em **65,6%** das corridas em 2025-01 e **75,6%** em 2026-09, sempre US$ 0,75.
   - Receita do mês: US$ 1,68 M e US$ 2,13 M.
   - Manhattan concentra cerca de 93–95% dessa receita, mas há cobrança em embarques no Queens (34–43%) e no Brooklyn (17–47%): são corridas que **entram** na zona.
8. **Aeroportos (JFK 132, LaGuardia 138 e EWR 1) × Urbano:**
   - Os aeroportos são 4,6% (2011) a 9,5% (2023-02) das corridas.
   - O ticket é 3 a 4 vezes maior: em 2026-09, US$ 79,11 contra US$ 28,25.
   - As corridas são 3 vezes mais longas: em 2026-09, 13,4 mi e 40 min contra 4,3 mi e 17 min.
   - A gorjeta agregada é menor: 21,1% contra 23,6%.
   - O `airport_fee` médio sobe de 1,25 (2022) para 1,75 (2025-01) e 2,04 (2026-09).
9. **Outliers de data fora do mês `dt` são raríssimos** (0 a 167 linhas por mês). Particionar por `dt` (o mês do arquivo) continua sendo a decisão certa, e a regra 7 serve mais como alarme do que como filtro.

## 2. As 12 regras de quarentena (para aprovar uma por uma)

Uma corrida vai para `silver.yellow_viagens_quarentena` se falhar **qualquer** regra aprovada. `motivos_quarentena` guarda todas as regras que ela quebrou. Nulo conta como falha nas regras 1–8, como manda o enunciado: "comparação com nulo não é verdadeira".

Base: as corridas deduplicadas de cada mês. Os valores mostram a quantidade e o % do mês.

| # | Regra | Condição de falha | 2011-01 | 2015-06 | 2019-06 | 2022-01 | 2023-02 | 2025-01 | 2026-09 | Recomendação | Aprovada? |
|---|---|---|---|---|---|---|---|---|---|---|---|
| 1 | distancia | `trip_distance > 0` não é verdadeiro | 75.684 (0,57%) | 74.816 (0,61%) | 60.856 (0,87%) | 27.883 (1,14%) | 38.303 (1,32%) | 86.741 (2,53%) | 143.403 (3,82%) | Manter (Q4) | [x] |
| 2 | valor | `total_amount > 0` não é verdadeiro | 0 | 519 (0,004%) | 2.693 (0,04%) | 2.042 (0,08%) | 3.649 (0,13%) | 11.065 (0,32%) | 2.121 (0,06%) | Manter (Q4) | [x] |
| 3 | ordem | desembarque não é posterior ao embarque | 22.956 (0,17%) | 15.913 (0,13%) | 8.968 (0,13%) | 2.447 (0,10%) | 1.261 (0,04%) | 2.049 (0,06%) | 48.201 (1,29%) | Manter (Q4) | [x] |
| 4 | duracao | duração fora de 60 s a 3 h | 59.003 (0,44%) | 110.324 (0,90%) | 89.938 (1,29%) | 30.278 (1,24%) | 30.675 (1,06%) | 35.570 (1,04%) | 82.973 (2,21%) | Manter (Q4) | [x] |
| 5 | origem | `PULocationID` fora de 1–263 | 335.126 (2,51%) | 185.778 (1,51%) | 62.617 (0,90%) | 29.586 (1,21%) | 37.098 (1,28%) | 9.367 (0,27%) | 5.216 (0,14%) | Manter (Q4) | [x] |
| 6 | destino | `DOLocationID` fora de 1–263 | 343.803 (2,57%) | 203.070 (1,65%) | 84.546 (1,22%) | 25.792 (1,05%) | 35.902 (1,24%) | 23.433 (0,68%) | 23.019 (0,61%) | Manter (Q4) | [x] |
| 7 | outlier_data_dt | data de embarque fora de [`dt` − 1 dia, último dia do mês + 1 dia] | 0 | 0 | 167 | 22 | 22 | 0 | 15 | Manter: custo zero e funciona como alarme de arquivo trocado | [x] |
| 8 | fare_invalido | `fare_amount <= 0` ou nulo | 0 | 3.046 (0,02%) | 3.890 (0,06%) | 2.526 (0,10%) | 3.995 (0,14%) | **92.982 (2,72%)** | 3.504 (0,09%) | **Só indicador na governança (D3-b)** | [ ] *(contador)* |
| 9 | gorjeta_negativa | `tip_amount < 0` (nulo não falha) | 0 | 0 | 7 | 9 | 11 | 12 | 18 | Manter: impacto desprezível, mas valor impossível | [x] |
| 10 | distancia_extrema | `trip_distance > 150` | 0 | 145 | 7 | 101 | 77 | 129 | 68 | Manter: protege as médias (2015-06 tem 10 M de milhas numa linha) | [x] |
| 11 | velocidade_extrema | velocidade média acima de 80 mph (só quando a duração é > 0) | 3.015 (0,02%) | 9.903 (0,08%) | 6.605 (0,09%) | 3.336 (0,14%) | 1.637 (0,06%) | 972 (0,03%) | 795 (0,02%) | Manter | [x] |
| 12 | valor_extremo | `total_amount > 1000` | 0 | 7 | 5 | 1 | 1 | 3 | 4 | Manter: impacto desprezível, protege a receita média | [x] |

**Totais por mês** (corridas distintas):
| | 2011-01 | 2015-06 | 2019-06 | 2022-01 | 2023-02 | 2025-01 | 2026-09 |
|---|---|---|---|---|---|---|---|
| Linhas na `bronze` | 13.464.997 | 12.324.936 | 6.971.560 | 2.463.931 | 2.913.955 | 3.475.226 | 3.876.044 |
| Removidas na deduplicação (Q5) | 86.714 (0,64%) | 4.435 (0,04%) | 13.269 (0,19%) | 11.369 (0,46%) | 21.825 (0,75%) | 52.539 (1,51%) | 125.094 (3,23%) |
| Em quarentena: 6 regras da Q4 | 439.650 (3,29%) | 315.141 (2,56%) | 178.737 (2,57%) | 78.559 (3,20%) | 100.259 (3,47%) | 134.642 (3,93%) | 225.512 (6,01%) |
| Em quarentena: 12 regras | 440.246 (3,29%) | 316.512 (2,57%) | 179.799 (2,58%) | 79.197 (3,23%) | 100.609 (3,48%) | 206.394 (6,03%) | 227.115 (6,06%) |
| Só pelas 6 extras | 596 | 1.371 | 1.062 | 638 | 350 | **71.752 (2,10%)** | 1.603 |

**Motivos mais comuns:**
- **Até 2023:** a combinação origem + destino domina, porque as corridas com 264/265 trazem as duas pontas desconhecidas. Ela chega a 2,3% em 2011-01.
- **2025-01:** domina `fare_invalido`.
- **2026-09:** dominam `distancia` sozinha (3,1%, puxada pelo Curb) e `ordem + duracao` (1,3%, a Helix inteira).

**Invariante para as assertions**, por `dt`:
`linhas da bronze = aprovadas (silver) + quarentena + removidas na deduplicação`.

## 3. Contrato da `silver` (Medallion estrito: a `gold` só lê a `silver`)

Todas as tabelas de corridas são particionadas por **`dt`** (o mês do arquivo). As consultas filtram sempre `dt` na janela `[data_inicio, data_fim]`.

### `silver.yellow_viagens`: corridas aprovadas
- **Grão:** uma corrida deduplicada que passou em todas as regras aprovadas.
- **Clusterização:** `data_embarque`, `pu_location_id`.

| Grupo | Colunas |
|---|---|
| Chave e partição | `dt` DATE, `vendor_id` INT64, `embarque` TIMESTAMP, `desembarque` TIMESTAMP, `pu_location_id` INT64, `do_location_id` INT64 |
| Corrida | `passenger_count` INT64 (`SAFE_CAST`; nulo em Flex Fare), `trip_distance` FLOAT64, `ratecode_id` INT64 (99 e nulo mantidos), `store_and_fwd_flag` STRING, `payment_type` INT64, `request_source` STRING |
| Valores | `fare_amount`, `extra`, `mta_tax`, `tip_amount`, `tolls_amount`, `improvement_surcharge`, `total_amount`, `congestion_surcharge`, `airport_fee`, `cbd_congestion_fee` (FLOAT64; nulo onde a era não tem a cobrança) |
| Derivadas | `data_embarque` DATE, `duracao_segundos` INT64 *(enxugado pós-auditoria: `hora_embarque`/`dia_semana` movidas para `gold.perfil_horario`; `eh_flex_fare`/`cobrou_cbd` removidas por redundância; `eh_aeroporto` mantida só em `silver.dim_zonas`)* |

### `silver.yellow_viagens_quarentena`: corridas rejeitadas
- **Colunas:** as mesmas de `yellow_viagens`, mais `motivos_quarentena` ARRAY<STRING> (os nomes da seção 2). *(Sem `qtd_motivos`, usar `ARRAY_LENGTH(motivos_quarentena)`.)*
- **Partição:** `dt`. **Clusterização:** `vendor_id`.
- Nada é descartado em silêncio: a quarentena é auditável e alimenta o relatório de governança.

### `silver.dim_zonas`: zonas
- **Grão:** um `LocationID`. São 265 linhas vindas de `bronze.taxi_zone_lookup`, com fallback "Desconhecida" para qualquer ID sem correspondência.
- **Colunas:**
  - `location_id`, `borough`, `zona`, `service_zone`;
  - `eh_aeroporto` (`service_zone IN ('Airports', 'EWR')` — fonte única da verdade);
  - `eh_desconhecida` (264 e 265).

### `silver.auditoria_deduplicacao`: o que a Q5 removeu
- **Grão:** `dt` × `vendor_id`.
- **Colunas:**
  - `linhas_bronze`, `linhas_unicas`, `duplicatas_removidas`;
  - `min_pickup_datetime`, `max_pickup_datetime`;
  - `executado_em` TIMESTAMP.
- Esta tabela responde à Q5 e à pergunta "quanto a deduplicação removeu".

## 4. Contrato da `gold` (5 tabelas pequenas, só leitura da `silver`)

| Tabela | Grão | Fonte | Principais métricas | Perguntas |
|---|---|---|---|---|
| `gold.kpi_diario` | `data_embarque` (+ `dt`) | `yellow_viagens` | corridas, receita (`total_amount`), ticket médio, distância e duração médias, gorjeta agregada %, corridas e receita Flex Fare, corridas e receita CBD, corridas aeroporto/urbano | Q2, Q7 (dia de pico), KPIs executivos |
| `gold.qualidade_mensal` | `dt` × `vendor_id` | `auditoria_deduplicacao` + `yellow_viagens` + `yellow_viagens_quarentena` | linhas da bronze, duplicatas, aprovadas, em quarentena, % quarentena, uma coluna por regra (12) | Q1, Q4, Q5, governança |
| `gold.pagamentos_mensal` | `dt` × `payment_type` (com rótulo) | `yellow_viagens` | corridas, receita, ticket médio, gorjeta agregada % | Q3 |
| `gold.perfil_horario` | `dt` × `dia_semana` × `hora_embarque` | `yellow_viagens` | corridas, ticket médio, duração e velocidade médias | Q7 (hora de pico), padrões temporais |
| `gold.zonas_mensal` | `dt` × `location_id` × papel (embarque/desembarque) | `yellow_viagens` + `dim_zonas` *(sem `UNION` com quarentena; apenas corridas aprovadas)* | corridas aprovadas, receita, ticket médio, gorjeta %, `eh_aeroporto` | Q6 *(sobre válidas)*, Q8, Q9 |

- **Refinamentos da implementação (passo 8, 2026-12-02):**
  - `kpi_diario` e `pagamentos_mensal` também leem a quarentena (ambas são `silver`): as métricas sem sufixo são só das aprovadas, e as colunas `*_todas` (aprovadas + quarentena) respondem Q2, Q3 e Q5.
  - `perfil_horario` tem o grão `dt` × `data_embarque` × `hora_embarque`, com `dia_semana` como atributo. A data permite à Q7 achar a hora de pico dentro do dia de pico; o mapa de calor agrega por `dia_semana`.
  - `zonas_mensal` ganha `classe_trajeto` ('Aeroporto' se o embarque ou o desembarque é aeroporto) no grão, para o filtro local da Página 3.
  - `qualidade_mensal` traz `qtd_invalidas_q4` (as 6 regras do enunciado), uma coluna `qtd_falha_<regra>` por regra e `min_embarque`/`max_embarque` (Q1).
  - Nenhuma tabela guarda média ou %: tudo é razão de somas no Looker Studio (as fórmulas estão na descrição das colunas).
  - **Assertions:** uma `gold_<tabela>_regras` por tabela (chave única, não nulos e condições por linha, só na janela `dt`; na V2 substituíram as built-in, que varriam a tabela inteira), mais `gold_reconciliacao`, que confere, por `dt`, se as 5 tabelas contam as mesmas corridas.
- **Q1–Q6 pedem "todas as corridas".** Na `gold`, isso vira aprovadas + quarentena, depois da deduplicação: a deduplicação física foi decisão sua. Por isso a `gold` reconcilia com o DuckDB aplicado à **base deduplicada**. Em 2022-01, isso dá 2.452.562 corridas e 78.559 rejeitadas pela Q4, contra 2.463.931 e 89.926 no gabarito bruto. A segunda referência (`tests/gabarito/esperado_2022_01_dedup.json`) roda o mesmo `desafio.sql`: Q1–Q5 sobre a base deduplicada, e Q6–Q9 sobre a deduplicada **e aprovada pelas 11 regras**, porque a `gold` lê só as aprovadas. A conferência é `scripts/conferir_gold.py`.
- **Assertions:**
  - **`gold`:** `gold_<tabela>_regras` filtradas pela janela `dt` (as mesmas regras das antigas built-in), com `dependOnDependencyAssertions: true`.
  - **`silver`:** assertions customizadas, sempre filtrando `dt`. Elas cobrem:
    - o invariante da seção 2;
    - unicidade da chave da Q5 em `yellow_viagens`;
    - `motivos_quarentena` não vazio na quarentena.

## 5. Looker Studio (dois relatórios, só sobre a `gold`)

### Relatório 1: Negócio (3 páginas)
Filtros globais: período (`dt`/data), borough e classe do trajeto.

1. **Executiva**
   - Cartões de KPI: corridas, receita, ticket médio e gorjeta %, com variação sobre o mês anterior.
   - Série diária de corridas e receita (`kpi_diario`).
   - Receita por meio de pagamento (`pagamentos_mensal`), com o Flex Fare destacado.
   - Receita CBD desde 2025.
2. **Padrões temporais e mobilidade**
   - Mapa de calor dia da semana × hora (`perfil_horario`).
   - Duração e velocidade médias por hora.
   - Dia e hora de pico (Q7).
   - Evolução mensal da participação do Flex Fare.
3. **Geografia e aeroportos**
   - Top zonas de destino (Q6) e participação por borough de embarque (Q8).
   - Zona de maior ticket por borough (Q9).
   - Comparativo Aeroporto × Urbano (ticket, distância, duração e gorjeta), todos de `zonas_mensal`.
   - O mapa de polígonos fica para depois (shapefile, ver `docs/roadmap.md`).

### Relatório 2: Governança e qualidade (1 página)
- Funil por mês, de `qualidade_mensal`: bronze → deduplicação → quarentena → aprovadas.
- % de quarentena por fornecedor (`VendorID`): é onde Helix e Myle aparecem.
- Ranking das regras que mais rejeitam, com evolução mensal de cada uma.
- Tabela do invariante (bronze = aprovadas + quarentena + duplicatas), com um alerta se não fechar.

## 6. Decisões fechadas pelo usuário (2026-12-01 — aprovado para Dataform)

- **D1. As 11 regras de quarentena aprovadas:** regras **1 a 7 e 9 a 12** marcadas com `[x]` na seção 2.
- **D2. Desempate da deduplicação:** **aprovada opção (a)** — Q5 pura (maior `total_amount`), fiel ao enunciado e ao gabarito.
- **D3. `fare_amount <= 0` com `total_amount > 0`:** **aprovada opção (b)** — não entra na quarentena; entra como contador `qtd_fare_invalido` na `gold.qualidade_mensal`.
- **D4. VendorIDs 4 e 5:** **aprovado** — manter as corridas, rotuladas como `"Outro"`, sem quarentena automática.
- **D5. Escala de percentual:** **aprovado** — escala `0–100` em toda a `gold`.
- **Ajustes obrigatórios de modelagem na `gold` e Looker Studio:**
  1. Todas as tabelas `gold` expõem **numeradores e denominadores aditivos** (`soma_total_amount`, `soma_trip_distance`, `soma_duracao_min`, `soma_tip_cartao`, `soma_fare_cartao`, `qtd_corridas_cartao`, `qtd_corridas`, `soma_passageiros`, `qtd_com_passageiros`) para o Looker Studio calcular razões corretamente em qualquer filtro de período sem erro de média de médias.
  2. No Relatório 1, **Período (`dt`/data)** é o filtro global das 3 páginas; `borough` e `classe_trajeto` ficam como filtros locais da Página 3 (`gold.zonas_mensal`).

## Anexo: reprodução da EDA
- **Dados:** `uv run python -m ingestion --inicio AAAA-MM --fim AAAA-MM --destino local` para cada sentinela, gravando em `dados/` (fora do Git).
- **Leitura:** sempre `read_parquet(..., hive_partitioning = false)`. Sem isso, o DuckDB cria uma coluna `dt` a partir do caminho.
- **Deduplicação:** em máquina com pouca RAM, use `arg_max(rowid, total_amount)` por chave, equivalente ao `QUALIFY ROW_NUMBER()`. A equivalência foi conferida contra o gabarito de 2022-01.
- **Pequenas diferenças:** a soma de `total_amount` depois da deduplicação varia na 4ª casa decimal (47.411.294,7304 contra 47.411.294,7297), por causa da ordem da soma em ponto flutuante.
