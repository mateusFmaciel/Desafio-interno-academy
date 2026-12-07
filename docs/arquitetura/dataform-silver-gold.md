# Dataform: silver FinOps, gold aditiva e as 9 assertions

Módulo de estudo das camadas `mateus_silver` e `mateus_gold` e das assertions da V2. Código: [`includes/silver.js`](../../transformations/includes/silver.js), [`includes/gold.js`](../../transformations/includes/gold.js), [`definitions/silver/`](../../transformations/definitions/silver/), [`definitions/gold/`](../../transformations/definitions/gold/) e [`definitions/assertions/`](../../transformations/definitions/assertions/). Regras e decisões de negócio: `docs/legado/dashboard-spec.md` (seções 2, 4 e 6). Camada anterior: [`dataform-bronze.md`](dataform-bronze.md). Visão geral: [`overview.md`](overview.md).

> **Ideia central:** a silver lê a bronze **uma vez só** e separa cada corrida em aprovada ou quarentena, sem jogar nada fora. A gold guarda **só somas e contagens**, para o dashboard nunca calcular média de médias. Entre as camadas, **9 assertions** funcionam como portões: se uma falha, a camada seguinte não atualiza.

```mermaid
flowchart LR
    BRZ[("bronze.yellow_viagens<br/>21 colunas")] -->|"1 leitura, 12 colunas"| STG["silver._stg_classificado<br/>dedup Q5 + 11 regras · TTL 1 h"]
    CSV[("bronze.taxi_zone_lookup<br/>CSV externo")] --> DZ["silver.dim_zonas"]
    STG -->|"aprovada"| AP["silver.yellow_viagens"]
    STG -->|"NOT aprovada"| QT["silver.yellow_viagens_quarentena"]
    STG --> AD["silver.auditoria_deduplicacao"]
    AP & QT & AD --> AS1{{"3 assertions silver"}}
    AS1 -->|"portão"| GOLD["5 tabelas gold"]
    DZ --> GOLD
    GOLD --> AS2{{"6 assertions gold"}}
    GOLD --> LS["Looker Studio"]
```

---

## 1. Camada silver

### 1.1 Por que existe a `_stg_classificado`

**Problema da V1.** Uma query do BigQuery grava **uma** tabela. A silver tem 3 saídas que dependem da mesma deduplicação: aprovadas, quarentena e auditoria da deduplicação. Na V1, cada uma lia a janela da bronze e deduplicava de novo: **21 colunas (+ `dt`) × 3 leituras**.

**Solução da V2** ([`_stg_classificado.sqlx`](../../transformations/definitions/silver/_stg_classificado.sqlx) + `corridasClassificadas`, [`includes/silver.js`](../../transformations/includes/silver.js) l. 104–148):

- uma operação lê a bronze **uma vez**, só com as **12 colunas** que a silver usa (as 11 críticas + `cbd_congestion_fee`, `TIPAGEM_SILVER`, l. 35–48), aplica `SAFE_CAST` para os tipos finais, deduplica, calcula `motivos_quarentena` e grava tudo numa tabela;
- as 3 tabelas leem **só dessa staging**. Resultado: **12 colunas (+ `dt`) × 1 leitura**;
- `expiration_timestamp` de **+1 h**: some sozinha e não acumula armazenamento;
- `PARTITION BY dt` e **`CLUSTER BY aprovada`**: a tabela de aprovadas lê só os blocos com `aprovada = TRUE`, e a quarentena só os outros.

As outras 9 colunas (opcionais) ficam só na bronze. A silver tem **15 colunas**: `dt`, as 12 tipadas, `data_embarque` e `duracao_segundos` (`COLUNAS_SILVER`, l. 51–56).

### 1.2 A trava `ASSERT` antes do `DELETE`

As 3 tabelas da silver são `incremental` com `pre_operations` que apagam a janela antes de inserir (ex.: [`yellow_viagens.sqlx`](../../transformations/definitions/silver/yellow_viagens.sqlx), l. 20–24). O risco: se a staging **expirou**, ou se é **de outra execução** (um backfill e uma agendada ao mesmo tempo, com janelas diferentes), o `DELETE` apaga a janela e o `INSERT` não grava nada, ou grava os meses errados.

A trava (`travaStaging`, [`includes/silver.js`](../../transformations/includes/silver.js) l. 155–168) roda **antes** do `DELETE`:

```sql
ASSERT EXISTS (
  SELECT 1 FROM `projeto.mateus_silver.INFORMATION_SCHEMA.TABLE_OPTIONS`
  WHERE table_name = '_stg_classificado'
    AND option_name = 'description'
    AND STRPOS(option_value, 'Staging da silver (janela 2026-08-01 a 2026-09-01). Expira em 1 h.') > 0
) AS 'A staging ... não existe (expirou) ou é de outra janela ...'
```

- A `description` da staging carrega a **janela** (`descricaoStaging`, l. 151–153). Se a tabela não existe ou é de outra janela, o `ASSERT` falha e **nada é apagado**.
- Lê só **metadados**: 0 B processados.

**O bug do Dataform 3.1.10.** Na primeira versão, o `config` da `_stg_classificado` também tinha uma `description`. O Dataform, quando há `description` no `config`, roda um `ALTER TABLE SET OPTIONS` **depois** da operação e **sobrescreve** a descrição do SQL (a que tem a janela) pela do `config`. A trava falharia sempre. A correção (commit `c6b0006`) foi **tirar a `description` do `config`**, com o motivo registrado no topo do arquivo (l. 4–5).

**`protected: true`** nas 3 tabelas: um "full refresh" recriaria a tabela só com a janela atual e apagaria todo o histórico. Com `protected`, o Dataform recusa.

### 1.3 Deduplicação da Q5

- **Chave de 6 colunas** (`CHAVE_Q5`, l. 59): `dt`, `vendor_id`, `embarque`, `desembarque`, `pu_location_id`, `do_location_id`.
- **Fica a linha de maior `total_amount`** (decisão D2-a, fiel ao enunciado e ao gabarito DuckDB).
- **Desempate escalar por 7 colunas** (`DESEMPATE_Q5`, l. 64–72): `total_amount`, `fare_amount`, `trip_distance`, `tip_amount`, `cbd_congestion_fee`, `passenger_count` e `payment_type`. Se todas empatam, as linhas são idênticas em tudo o que a silver guarda, e tanto faz qual fica. O resultado é **determinístico sem `TO_JSON_STRING`** da linha inteira, que seria caro (serializa cada linha).
- `linhas_na_chave` (`COUNT(*) OVER chave`) diz quantas linhas da bronze cada chave tinha. É dela que a `auditoria_deduplicacao` tira `linhas_bronze`, `linhas_unicas` e `duplicatas_removidas`, por `dt` e fornecedor.

A deduplicação remove de 0,04% (2015-06) a 3,23% (2026-09) das linhas (`dashboard-spec.md`, seção 1).

### 1.4 As 11 regras de quarentena

A spec tem 12 regras; **11 rejeitam** a corrida (`REGRAS`, l. 9–30). Nas regras 1 a 7, um valor nulo **falha** (`NOT COALESCE(condição, FALSE)`).

| # | Regra | Falha quando |
|---|---|---|
| 1 | `distancia` | `trip_distance` não é > 0 |
| 2 | `valor` | `total_amount` não é > 0 |
| 3 | `ordem` | desembarque não é depois do embarque |
| 4 | `duracao` | duração fora de 60 s a 3 h |
| 5 | `origem` | `PULocationID` fora de 1–263 |
| 6 | `destino` | `DOLocationID` fora de 1–263 |
| 7 | `outlier_data_dt` | embarque fora de [`dt` − 1 dia, último dia do mês + 1] |
| 8 | ~~`fare_invalido`~~ | **não rejeita**: vira o contador `qtd_fare_invalido` na gold (D3-b) |
| 9 | `gorjeta_negativa` | `tip_amount < 0` |
| 10 | `distancia_extrema` | `trip_distance > 150` |
| 11 | `velocidade_extrema` | mais de 80 mph |
| 12 | `valor_extremo` | `total_amount > 1000` |

- **`motivos_quarentena` guarda todas as regras quebradas**, não só a primeira. A gold conta cada regra isoladamente.
- **Nada é descartado:** a corrida reprovada vai para `yellow_viagens_quarentena`, com os motivos.
- **Por que a regra 8 não rejeita:** em 2025-01 ela pegaria **2,72%** das corridas, quase todas Flex Fare do Curb com `fare_amount < 0` e `total_amount > 0`. É um padrão do fornecedor, não uma corrida inválida. Rejeitar distorceria receita e volume; por isso ela só é medida na governança.
- **A Helix (VendorID 7)** cai quase inteira em `ordem` + `duracao` (desembarque igual ao embarque; 47.893 linhas em 2026-09). É isso que a página de qualidade mostra.

### 1.5 `dim_zonas`

[`dim_zonas.sqlx`](../../transformations/definitions/silver/dim_zonas.sqlx): gera os IDs de 1 a 265 com `GENERATE_ARRAY` e faz `LEFT JOIN` no CSV. Um ID sem linha no CSV vira `'Desconhecida'`, sem sumir. `eh_aeroporto` (`service_zone` em `Airports` ou `EWR`: JFK 132, LaGuardia 138, EWR 1) é a **fonte única** do recorte "Aeroporto × Urbano" em toda a gold.

---

## 2. Camada gold

### 2.1 As 5 tabelas

| Tabela | Grão | Lê | Para quê |
|---|---|---|---|
| `kpi_diario` | `dt` × `data_embarque` | aprovadas + quarentena + `dim_zonas` | Q2, Q7 (dia de pico) e cartões executivos |
| `pagamentos_mensal` | `dt` × `payment_type` | aprovadas + quarentena | Q3, Flex Fare |
| `perfil_horario` | `dt` × `data_embarque` × `hora_embarque` | aprovadas | Q7 (hora de pico), mapa de calor |
| `zonas_mensal` | `dt` × `papel` × `location_id` × `classe_trajeto` | aprovadas + `dim_zonas` | Q6, Q8, Q9, mapas |
| `qualidade_mensal` | `dt` × `vendor_id` | `auditoria_deduplicacao` + aprovadas + quarentena | Q1, Q4, Q5, funil de qualidade |

Todas são `incremental`, `protected` e particionadas por `dt`, com o mesmo `DELETE` da janela em `pre_operations`.

### 2.2 Medallion estrito e portão de qualidade

- A gold só faz `ref()` de tabelas da **silver** (`includes/gold.js`, l. 1). Nenhuma lê a bronze.
- **`dependOnDependencyAssertions: true`** em todas as 5: elas só rodam se as assertions das suas dependências (as 3 da silver) passaram. Se o invariante não fecha, o dashboard continua com os números da execução anterior, em vez de mostrar dado errado.

### 2.3 Por que 100% aditiva

A gold guarda **só contagens e somas** (`metricasCorridas`, [`includes/gold.js`](../../transformations/includes/gold.js) l. 50–64). Média e percentual são calculados no Looker Studio como **razão de somas**:

| Métrica no Looker | Fórmula |
|---|---|
| Ticket médio | `SUM(soma_total_amount) / SUM(qtd_corridas)` |
| Gorjeta % | `SUM(soma_tip_cartao) / SUM(soma_fare_cartao)` |
| Média de passageiros | `SUM(soma_passageiros) / SUM(qtd_com_passageiros)` |
| Velocidade (mph) | `SUM(soma_trip_distance) / (SUM(soma_duracao_min) / 60)` |

**Por quê:** se a gold guardasse "ticket médio por dia", o Looker, ao filtrar um mês, faria a **média das médias diárias**, que dá peso igual a um domingo fraco e a uma sexta cheia. Com somas, qualquer filtro (dia, mês, fornecedor, zona) reagrega certo.

Cuidados embutidos no código:

- **Gorjeta só no cartão:** a TLC só registra gorjeta de cartão (`payment_type = 1`). Dividir pela tarifa de todas as corridas subestimaria a gorjeta, por isso o numerador e o denominador são `_cartao`.
- **Passageiros e Flex Fare:** o Flex Fare vem com `passenger_count` nulo. O denominador é `qtd_com_passageiros`, e não `qtd_corridas`, senão a média cairia artificialmente.
- **`COALESCE(..., 0)` antes de 2025:** `cbd_congestion_fee` não existe antes de 2025-01. Sem o `COALESCE`, a soma de um dia daria `NULL`, e o Looker perderia o dia ao somar.
- **`zonas_mensal` tem cada corrida duas vezes** (um `papel` de embarque e um de desembarque). Todo gráfico precisa filtrar `papel`.
- `kpi_diario` e `pagamentos_mensal` têm as colunas sem sufixo (só aprovadas) e as `_todas` (aprovadas + quarentena), porque Q2 e Q3 pedem todas as corridas deduplicadas.

---

## 3. As 9 assertions da V2

Toda assertion devolve **as linhas que violam** a regra. Zero linhas = passou. Todas filtram a janela `dt`.

### 3.1 Silver (3)

| Assertion | O que garante |
|---|---|
| [`silver_invariante_contagem`](../../transformations/definitions/assertions/silver_invariante_contagem.sqlx) | Por `dt`: a bronze tem o mês, e **linhas da bronze = aprovadas + quarentena + duplicatas removidas**. No modo estrito, parte do **calendário** da janela, então um mês que nem chegou à bronze também falha. Nenhuma corrida some nem aparece do nada. |
| [`silver_chave_q5_unica`](../../transformations/definitions/assertions/silver_chave_q5_unica.sqlx) | A chave da Q5 aparece uma única vez nas aprovadas: a deduplicação funcionou. |
| [`silver_quarentena_com_motivo`](../../transformations/definitions/assertions/silver_quarentena_com_motivo.sqlx) | Toda corrida em quarentena tem pelo menos um motivo: ninguém vai para a quarentena "sem explicação". |

### 3.2 Gold (6)

| Assertion | O que garante |
|---|---|
| `gold_kpi_diario_regras`, `gold_pagamentos_mensal_regras`, `gold_perfil_horario_regras`, `gold_zonas_mensal_regras`, `gold_qualidade_mensal_regras` | Uma por tabela, geradas por `regrasDaJanela` ([`includes/gold.js`](../../transformations/includes/gold.js) l. 80–102): **chave única**, **colunas não nulas** e **condições por linha**. Exemplos: `qtd_aeroporto + qtd_urbano = qtd_corridas`; `hora_embarque BETWEEN 0 AND 23`; `linhas_bronze = linhas_unicas + duplicatas_removidas`; `location_id BETWEEN 1 AND 263`. |
| [`gold_reconciliacao`](../../transformations/definitions/assertions/gold_reconciliacao.sqlx) | Por mês, as 5 tabelas **contam as mesmas corridas**: aprovadas da `qualidade_mensal` = `kpi_diario` = `pagamentos_mensal` = `perfil_horario` = `zonas_mensal` (em cada `papel`), e as colunas `_todas` = aprovadas + quarentena. Lê só a gold. |

Detalhe de desenho: a `gold_reconciliacao` não pode fazer `ref()` da silver. Com `dependOnDependencyAssertions`, as tabelas da gold passariam a depender dela, que depende delas: **ciclo no grafo**. Por isso ela compara a gold com a própria gold, usando a `qualidade_mensal` (que vem da auditoria) como referência.

### 3.3 Por que assertions customizadas, e não as built-in

Na V1, as tabelas da gold usavam as assertions **built-in** do Dataform (`uniqueKey`, `nonNull`, `rowConditions`): eram **10 views**. Elas **varrem a tabela inteira** a cada execução, então o custo cresce com o histórico: carregar o mês 100 pagaria para verificar os 99 anteriores de novo.

As customizadas fazem a mesma verificação **só na janela `dt`**, então o custo é **fixo por execução**, independente do tamanho do histórico. As 10 views da V1 ficaram órfãs em `mateus_assertions` e estão na lista de limpeza (custo 0 B).

---

## 4. Trade-offs

| Escolha | Ganho | Custo / risco | Mitigação |
|---|---|---|---|
| Staging `_stg_classificado` | 1 leitura de 12 colunas em vez de 3 de 21 | Estado entre actions (a staging pode expirar ou ser de outra janela) | `travaStaging` antes do `DELETE`, TTL de 1 h |
| Quarentena em vez de descarte | Auditável, nada some, o invariante fecha | Mais armazenamento | A quarentena é pequena (alguns % das linhas) |
| Regra 8 só como contador | Não derruba a receita do Curb em 2025 | Tarifas negativas nas aprovadas | `qtd_fare_invalido` visível na governança |
| Gold só aditiva | Qualquer filtro reagrega certo | As fórmulas ficam no Looker | Fórmulas documentadas (`docs/apresentação/handoff-apresentacao.md`, seção 3) |
| Assertions customizadas por janela | Custo fixo | Mais código para manter | `regrasDaJanela` reaproveitada nas 5 tabelas |
| `protected: true` | Full refresh acidental não apaga o histórico | Mudança de schema exige migração manual | `sql/migracao_silver_v2.sql` |
| Silver com 15 colunas | Leitura menor em toda execução | Partições antigas perderam 9 colunas na migração | As 9 seguem na bronze e no GCS |
