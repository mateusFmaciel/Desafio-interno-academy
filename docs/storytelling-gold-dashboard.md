# Schema da Camada Gold & Roteiro de Storytelling no Looker Studio

Documento único reunindo o **contrato exato das 5 tabelas de `lab-da-academy.mateus_gold`** e o **roteiro de apresentação página por página** no Looker Studio.

---

## 1. Visão Geral e Regras de Modelagem da `gold`

- **Fonte no BigQuery:** `lab-da-academy.mateus_gold` (atualmente populada com `2026-08` e `2026-09` = **61 dias contínuos**).
- **Medallion estrito:** todas as 5 tabelas leem exclusivamente a `mateus_silver`, depois de passar pelas 3 assertions bloqueantes da `silver` (`dependOnDependencyAssertions: true`).
- **Compressão FinOps:** **7.212.760 corridas brutas** (`3,34M` em ago + `3,88M` em set) $\rightarrow$ **6.572.048 corridas aprovadas** (`3,05M` + `3,52M`) $\rightarrow$ **~3.500 linhas (~200 KB)** na `gold`. Cada leitura do Looker Studio custa menos de 1 MiB.
- **100% aditiva:** a `gold` guarda apenas somas e contagens. Médias e percentuais são calculados dinamicamente no Looker Studio como **razão de somas**, evitando erro de média de médias em qualquer filtro.
- **Dimensão de período global:** todas as 5 fontes usam **`dt`** marcado como `Usar dt como dimensão do período` (com padrão do relatório fixado em **`01/08/2026 – 30/09/2026`**).

---

## 2. Schema Exato das 5 Tabelas (`mateus_gold`)

### Bloco Comum — `Métricas Base` (presente em `kpi_diario`, `pagamentos_mensal`, `perfil_horario` e `zonas_mensal`)

| Coluna | Tipo | Significado |
|---|---|---|
| `qtd_corridas` | `INT64` | Corridas aprovadas |
| `soma_total_amount` | `FLOAT64` | Soma do valor total cobrado (USD) |
| `soma_trip_distance` | `FLOAT64` | Soma da distância percorrida (milhas) |
| `soma_duracao_min` | `FLOAT64` | Soma da duração em minutos (`duracao_segundos / 60`) |
| `qtd_corridas_cartao` | `INT64` | Corridas aprovadas pagas com cartão (`payment_type = 1`) |
| `soma_tip_cartao` | `FLOAT64` | Soma das gorjetas no cartão (`payment_type = 1`) |
| `soma_fare_cartao` | `FLOAT64` | Soma da tarifa base no cartão (`payment_type = 1`) |
| `soma_passageiros` | `INT64` | Soma de passageiros informados |
| `qtd_com_passageiros` | `INT64` | Corridas aprovadas com `passenger_count IS NOT NULL` *(exclui Flex Fare)* |

---

### 2.1 `kpi_diario`
- **Grão:** `dt` × `data_embarque` *(~71 linhas nos 2 meses; particionada por `dt`)*.
- **Filtro recomendado na série diária:** `qtd_corridas > 1000` (ou `> 0`) para remover 1–2 dias de borda com apenas outliers da quarentena ou poucas corridas da virada de mês.
- **Colunas:**
  - `dt` (`DATE`), `data_embarque` (`DATE`)
  - `Métricas Base` (somente aprovadas)
  - `qtd_flex_fare` (`INT64`), `soma_total_amount_flex_fare` (`FLOAT64`) — recorte `payment_type = 0`
  - `qtd_cbd` (`INT64`), `soma_cbd_congestion_fee` (`FLOAT64`) — pedágio CBD (`> 0`) e valor somado
  - `qtd_aeroporto` (`INT64`), `qtd_urbano` (`INT64`) — corridas aprovadas envolvendo JFK/LGA/EWR vs urbanas
  - `qtd_corridas_todas` (`INT64`), `soma_total_amount_todas` (`FLOAT64`), `soma_trip_distance_todas` (`FLOAT64`) — aprovadas + quarentena (pós-dedup, para Q2 e Q5)

### 2.2 `pagamentos_mensal`
- **Grão:** `dt` × `payment_type` *(~11 linhas nos 2 meses; particionada por `dt`)*.
- **Colunas:**
  - `dt` (`DATE`), `payment_type` (`INT64` — pode ser `NULL`), `rotulo_pagamento` (`STRING`: `'Flex Fare'`, `'Cartão de crédito'`, `'Dinheiro'`, `'Sem cobrança'`, `'Contestação'`, `'Desconhecido'`, `'Corrida anulada'`, `'Fora do dicionário'`, `'Não informado'`)
  - `Métricas Base` (somente aprovadas)
  - `qtd_corridas_todas` (`INT64`), `soma_total_amount_todas` (`FLOAT64`) — aprovadas + quarentena (Q3)

### 2.3 `perfil_horario`
- **Grão:** `dt` × `data_embarque` × `hora_embarque` *(~1.472 linhas nos 2 meses; particionada por `dt`)*.
- **Colunas:**
  - `dt` (`DATE`), `data_embarque` (`DATE`), `hora_embarque` (`INT64`, `0–23`), `dia_semana` (`INT64`, `1=domingo .. 7=sábado`), `nome_dia_semana` (`STRING` em português)
  - `Métricas Base` (somente aprovadas)

### 2.4 `zonas_mensal`
- **Grão:** `dt` × `papel` × `location_id` × `classe_trajeto` *(~2.000 linhas nos 2 meses; particionada por `dt`)*.
- **Regra obrigatória no Looker Studio:** cada corrida aprovada aparece **2 vezes** (`papel = 'embarque'` e `papel = 'desembarque'`). **Sempre filtre `papel = 'embarque'` ou `'desembarque'` em cada gráfico para não duplicar totais.** Não possui coordenadas/polígonos nativos (apenas `borough` e `zona`).
- **Colunas:**
  - `dt` (`DATE`), `papel` (`STRING`: `'embarque'` | `'desembarque'`), `location_id` (`INT64`, `1–263`)
  - `borough` (`STRING`), `zona` (`STRING`), `service_zone` (`STRING`), `eh_aeroporto` (`BOOL`), `classe_trajeto` (`STRING`: `'Aeroporto'` | `'Urbano'`)
  - `Métricas Base` (somente aprovadas)

### 2.5 `qualidade_mensal`
- **Grão:** `dt` × `vendor_id` *(8 linhas nos 2 meses; particionada por `dt`)*.
- **Colunas:**
  - `dt` (`DATE`), `vendor_id` (`INT64` — pode ser `NULL`), `rotulo_fornecedor` (`STRING`: `'Creative Mobile Technologies'`, `'Curb Mobility'`, `'Myle Technologies'`, `'Helix'`, `'Outro'`)
  - **Funil:** `linhas_bronze` (`INT64`), `duplicatas_removidas` (`INT64`), `linhas_unicas` (`INT64`), `qtd_aprovadas` (`INT64`), `qtd_quarentena` (`INT64`), `qtd_invalidas_q4` (`INT64`)
  - **Contadores por regra (11):** `qtd_falha_distancia`, `qtd_falha_valor`, `qtd_falha_ordem`, `qtd_falha_duracao`, `qtd_falha_origem`, `qtd_falha_destino`, `qtd_falha_outlier_data_dt`, `qtd_falha_gorjeta_negativa`, `qtd_falha_distancia_extrema`, `qtd_falha_velocidade_extrema`, `qtd_falha_valor_extremo`
  - **Indicador não-bloqueante (D3-b):** `qtd_fare_invalido` (`INT64`)
  - **Auditoria temporal (Q1):** `min_embarque` (`TIMESTAMP`), `max_embarque` (`TIMESTAMP`)

---

## 3. Fórmulas Exatas no Looker Studio

> **Regra de `%` no Looker Studio:** quando o tipo do campo calculado é **`Porcentagem`**, o Looker já multiplica por 100 — **não** coloque `100 *` na fórmula.

| Métrica | Fórmula | Tipo no Looker |
|---|---|---|
| **Ticket Médio** | `SUM(soma_total_amount) / SUM(qtd_corridas)` | Moeda (`USD`) |
| **Gorjeta % (só Cartão)** | `SUM(soma_tip_cartao) / SUM(soma_fare_cartao)` | Porcentagem |
| **Distância Média (mi)** | `SUM(soma_trip_distance) / SUM(qtd_corridas)` | Número |
| **Duração Média (min)** | `SUM(soma_duracao_min) / SUM(qtd_corridas)` | Número |
| **Velocidade Média (mph)** | `SUM(soma_trip_distance) / (SUM(soma_duracao_min) / 60)` | Número |
| **Adoção Flex Fare** | `SUM(qtd_flex_fare) / SUM(qtd_corridas)` | Porcentagem |
| **% Incidência CBD** | `SUM(qtd_cbd) / SUM(qtd_corridas)` | Porcentagem |
| **Média de Passageiros** | `SUM(soma_passageiros) / SUM(qtd_com_passageiros)` | Número |
| **% Quarentena** | `SUM(qtd_quarentena) / SUM(linhas_unicas)` | Porcentagem |
| **% Duplicatas** | `SUM(duplicatas_removidas) / SUM(linhas_bronze)` | Porcentagem |
| **Check Invariante** | `SUM(linhas_bronze) - (SUM(qtd_aprovadas) + SUM(qtd_quarentena) + SUM(duplicatas_removidas))` | Número (`0`) |

---

## 4. Roteiro de Storytelling Página por Página (Apresentação)

**Fio condutor em 4 Atos:** *Tamanho da operação (Pág. 1) → Ritmo da cidade (Pág. 2) → Onde está o dinheiro vs volume (Pág. 3) → Por que os números são confiáveis e baratos (Pág. 4).*

### Página 1 — Pulso Executivo (`kpi_diario` + `pagamentos_mensal`)
- **Pergunta:** *"Qual é o pulso geral da operação e como os passageiros pagam?"*
- **Visualizações:**
  - **Topo:** Controle de Período global (`dt`, padrão `01/08/2026 – 30/09/2026`).
  - **5 Scorecards:** Corridas Aprovadas (`6,57 mi`), Faturamento Total (`US$ 203,1 mi`), Ticket Médio (`US$ 30,91`), Adoção Flex Fare (`28,1%` no bimestre; `31,3%` em set), Receita Pedágio CBD (`US$ 3,79 mi`).
  - **Série Temporal combinada (`data_embarque`, filtro `qtd_corridas > 1000`):** Barras = `qtd_corridas` (Eixo Esq.) + Linha = `Ticket Médio` (Eixo Dir.).
  - **Mix de Pagamento (`pagamentos_mensal`):** Rosca/Pizza com `Número de fatias = 4` (agrupa dinamicamente os menores em *Outros*) + Tabela compacta ao lado com `Corridas`, `Ticket Médio` e `Gorjeta %`.
  - **2 Scorecards extras:** `Gorjeta Média (só Cartão)` e `Média de Passageiros`.
- **O que falar ao vivo:**
  - *"Processamos 6,57 milhões de corridas válidas em Ago–Set/2026, com retomada clara de volume em setembro (pós-férias de verão / volta às aulas) e ciclos semanais nítidos."*
  - *"Dois fenômenos estruturais aparecem aqui: o **Flex Fare** (corridas de preço fechado via apps parceiros como Uber/Lyft) já responde por ~30% das corridas — e não traz `passenger_count`, por isso nossa modelagem isola o denominador de passageiros e calcula gorjeta % só sobre cartão; e o novo **pedágio CBD** já incide em ~75% das corridas."*

### Página 2 — Ritmo & Mobilidade (`perfil_horario`)
- **Pergunta:** *"Quando Nova York se move e em quais horários o trânsito trava?"*
- **Filtro local:** `nome_dia_semana` (permite isolar dias úteis vs fim de semana).
- **Visualizações:**
  - **Mapa de Calor (Tabela Dinâmica):** `hora_embarque` (`0–23`) × `nome_dia_semana` (ordenado por `dia_semana`) medindo `qtd_corridas`.
  - **Gráfico por Hora (`hora_embarque`):** Duração Média (min) em barras vs Velocidade Média (mph) em linha.
  - **Top 10 Dia × Hora de Pico:** tabela com `data_embarque`, `hora_embarque`, `qtd_corridas`.
- **O que falar ao vivo:**
  - *"A cidade tem dois regimes claros: na madrugada a velocidade passa de 15 mph e as corridas são rápidas; no rush da tarde (especialmente de quarta a sexta), a demanda dispara no mapa de calor, a velocidade cai e a duração média sobe."*

### Página 3 — Geografia & Aeroportos (`zonas_mensal`)
- **Pergunta:** *"Onde está o volume e onde está o ticket mais alto?"*
- **Filtros locais:** `borough` e `classe_trajeto` (`Aeroporto` vs `Urbano`).
- **Visualizações (todas com filtro `papel = 'embarque'` ou `'desembarque'`):**
  - **2 Mapas lado a lado (campo Geográfico `local_mapa` por `borough`):** Origem (`papel = 'embarque'`) vs Destino (`papel = 'desembarque'`).
  - **Top 10 Zonas de Destino (`papel = 'desembarque'`)** em barras horizontais + **Treemap (`borough` → `zona`, `papel = 'embarque'`)**.
  - **Tabela Comparativa `Aeroporto` vs `Urbano` (`classe_trajeto`, `papel = 'embarque'`):** `qtd_corridas`, `Ticket Médio`, `Distância Média`, `Duração Média`, `Gorjeta %`.
- **O que falar ao vivo:**
  - *"Manhattan concentra a grande maioria do volume urbano (ticket ~US\$ 28, trajetos curtos de ~4 mi), mas os **Aeroportos (JFK, LaGuardia, Newark)** — apenas **8,76% das corridas** (`575.895` nos 2 meses) — geram viagens **3× mais longas e ~3× mais caras (~US\$ 79)**."*
  - *"Gancho de evolução (Fase 3): hoje agrupamos os mapas por `borough` porque a `lookup` da TLC é tabular; com o shapefile `taxi_zones.zip` + BigQuery `GEOGRAPHY` (que também destrava 2009–2010), os mapas ganham os 263 polígonos exatos das zonas."*

### Página 4 — Governança, Qualidade & FinOps (`qualidade_mensal`)
- **Pergunta:** *"Como garantimos que os números das Páginas 1 a 3 são 100% confiáveis?"*
- **Filtro local:** `rotulo_fornecedor`.
- **Visualizações:**
  - **4 Scorecards do Funil Medallion:** Brutas na Bronze (`linhas_bronze`: `7,21 mi`) $\rightarrow$ Duplicatas Q5 Removidas (`duplicatas_removidas` + `% Duplicatas`) $\rightarrow$ Isoladas em Quarentena (`qtd_quarentena` + `% Quarentena`) $\rightarrow$ Aprovadas (`qtd_aprovadas`: `6,57 mi`) + **Check Invariante = `0`**.
  - **Qualidade por Fornecedor (`rotulo_fornecedor`):** barras/tabela com `% Quarentena`.
  - **Ranking das Regras que Mais Rejeitam (`qtd_falha_*`):** `distancia`, `duracao`, `ordem`, `destino`, `origem` + indicador `qtd_fare_invalido`.
- **O que falar ao vivo:**
  - *"Não descartamos dados no escuro: todo registro inválido é auditado em quarentena e o **Check Invariante = 0** prova matematicamente que nenhuma linha se perdeu entre Bronze e Gold."*
  - *"Exemplo real de valor de governança: ao quebrar por fornecedor, descobrimos que a **Helix** envia praticamente **100% das corridas com embarque igual ao desembarque** (barradas pela regra `ordem`/`duracao`)."*
  - *"E do ponto de vista de FinOps: toda essa qualidade roda em pipeline serverless no Dataform V2 com leitura única da Bronze na Silver, watermark isolado no Workflows (0 B quando não há mês novo) e menor privilégio sem nenhuma chave JSON."*
