# Handoff Completo & Guia de Operação ao Vivo — Apresentação (`lab-da-academy`)

Documento autossuficiente para retomar o contexto do projeto em qualquer novo chat e operar o pipeline ao vivo durante a apresentação.

---

## 1. Contexto Atual do Projeto (Estado Real Validado)

- **Branch de trabalho:** `deploy/lab-da-academy` (não mergear na `main`, pois os schemas `mateus_*` são específicos do projeto compartilhado `lab-da-academy`; a `main` aponta para `nyc-taxi-lab-dev`).
- **Ambiente de entrega:** GCP projeto `lab-da-academy`, região `us-central1`, conta `mateus.maciel@ipnet.cloud` (cota diária de **10 GiB/dia** no BigQuery).
- **Zero chaves `.json`:** apenas identidades anexadas, OAuth 2.0 e `DATAFORM_TOKEN` temporário em memória.

### Arquitetura em Produção (`lab-da-academy`)
1. **Cloud Scheduler (`mateus-pipeline-yellow-cron`):** atualmente **PAUSADO**, configurado para segunda-feira às 6h (`America/Sao_Paulo`), OAuth sob `sa-scheduler-mateus`.
2. **Cloud Workflows (`mateus-pipeline-yellow`, revisão `000003-29b`):**
   - Implantado em modo `LOG_NONE` (`log_noop` no lugar de `sys.log`), pois faltou `roles/logging.logWriter` na `sa-workflows-mateus` (única permissão pendente com o Admin; `dataform.editor` e `actAs` em `sa-ingestao-mateus` e `sa-dataform-mateus` já validados ao vivo).
   - **Modo agendado `{}`:** lê `watermark.json` no workspace `estado-scheduler` do Dataform (fallback `WATERMARK_INICIAL = "2026-09"`), faz `HEAD` na TLC a partir de `ultimo_mes + 1` (até 6 meses), encerra em **0 B** se não houver mês novo (`sem_meses_novos`), e só avança `watermark.json` após o Dataform concluir `SUCCEEDED` (*two-phase commit*).
   - **Modo manual `{"inicio":"AAAA-MM","fim":"AAAA-MM"}`:** isolado do `watermark` (aceita buracos temporais como `2015-01..03`), trava `< 2011-01` e limita a 12 meses por execução.
3. **Cloud Run Job (`mateus-ingestao-yellow`, imagem `:v1` em `mateus-docker`):** Python 3.12 sem PyArrow, roda sob `sa-ingestao-mateus`, grava Parquets fiéis em `gs://lab-da-academy-mateus-raw/`.
4. **Dataform V2 + BigQuery (`nyc-taxi-dataform-mateus`, 21 ações — `SUCCEEDED` em `2026-08` e `2026-09`):**
   - **`mateus_bronze`:** `yellow_viagens` (21 colunas, particionada por `dt`) + `auditoria_schema_drift` + SP mensal (exige 11 colunas críticas com `RAISE` + `ERRO_COLUNA_CRITICA`; tolera 10 opcionais por era e registra colunas novas extras em `AVISO_COLUNA_EXTRA` sem travar).
   - **`mateus_silver`:** `_stg_classificado` (TTL 1 h, lê `bronze` **1 única vez** com 12 colunas, dedup Q5 sem `TO_JSON_STRING`, 11 regras de qualidade) + trava `ASSERT` antes do `DELETE` $\rightarrow$ `yellow_viagens` (15 cols), `yellow_viagens_quarentena`, `auditoria_deduplicacao`, `dim_zonas` + 3 assertions bloqueantes.
   - **`mateus_gold`:** 5 tabelas incrementais aditivas (`kpi_diario`, `pagamentos_mensal`, `perfil_horario`, `zonas_mensal`, `qualidade_mensal`) + 6 assertions filtradas por janela `dt`.
   - **Dados carregados hoje:** `2015-06` (teste histórico) e `2026-05` a `2026-09` (no recorte `2026-06`–`2026-09`: **13.435.647 corridas aprovadas** / **US$ 408,09M**; em `2026-08`–`2026-09`: **6.572.048 corridas aprovadas** / **US$ 203,14M**).
- **Pendências menores pós-entrega:** remover as 10 views órfãs `mateus_gold_*_assertions_*` da V1 em `mateus_assertions` (custo 0 B) e pausar `pipeline-yellow-cron` na conta pessoal `nyc-taxi-lab-dev`.

---

## 2. Comandos para Testar AO VIVO na Apresentação

> **Pré-requisito de terminal:**
> - **PowerShell:** `gcloud config set project lab-da-academy`
> - **Ubuntu / WSL:** `gcloud auth login mateus.maciel@ipnet.cloud` e `gcloud config set project lab-da-academy`

### 2.1 Testar APENAS a Extração manualmente (Cloud Run Job → GCS, 0 B no BigQuery)
- **PowerShell:**
  ```powershell
  gcloud run jobs execute mateus-ingestao-yellow `
    --project=lab-da-academy `
    --region=us-central1 `
    --args="--inicio=2026-09,--fim=2026-09" `
    --wait
  ```
- **Ubuntu / WSL:**
  ```bash
  gcloud run jobs execute mateus-ingestao-yellow \
    --project=lab-da-academy \
    --region=us-central1 \
    --args="--inicio=2026-09,--fim=2026-09" \
    --wait
  ```

### 2.2 Testar o Pipeline Completo manualmente via Workflows (`mateus-pipeline-yellow`)

1. **Cenário A — Curto-circuito FinOps (`{}` $\rightarrow$ 0s de Job e 0 B no BQ):**
   - **PowerShell / Ubuntu:**
     ```bash
     gcloud workflows run mateus-pipeline-yellow --project=lab-da-academy --location=us-central1 --data='{}'
     ```
2. **Cenário B — Execução Ponta a Ponta (`2026-09`, ~1,2 GiB na V2):**
   - **PowerShell:**
     ```powershell
     gcloud workflows run mateus-pipeline-yellow --project=lab-da-academy --location=us-central1 --data='{\"inicio\":\"2026-09\",\"fim\":\"2026-09\"}'
     ```
   - **Ubuntu / WSL:**
     ```bash
     gcloud workflows run mateus-pipeline-yellow --project=lab-da-academy --location=us-central1 --data='{"inicio":"2026-09","fim":"2026-09"}'
     ```
3. **Cenário C — *Circuit Breaker* em mês futuro (`2026-12` $\rightarrow$ 0 B no BQ):**
   - **PowerShell:**
     ```powershell
     gcloud workflows run mateus-pipeline-yellow --project=lab-da-academy --location=us-central1 --data='{\"inicio\":\"2026-12\",\"fim\":\"2026-12\"}'
     ```
   - **Ubuntu / WSL:**
     ```bash
     gcloud workflows run mateus-pipeline-yellow --project=lab-da-academy --location=us-central1 --data='{"inicio":"2026-12","fim":"2026-12"}'
     ```

### 2.3 Configurar / Mudar Dia da Semana e Acionar o Cloud Scheduler (`mateus-pipeline-yellow-cron`)

Formato cron (`minuto hora * * dia_da_semana`): `0`=Domingo, `1`=Segunda, `2`=Terça, `3`=Quarta, `4`=Quinta, `5`=Sexta, `6`=Sábado.

```bash
# Exemplo: mudar para toda quinta-feira às 14:30 (horário de Brasília)
gcloud scheduler jobs update http mateus-pipeline-yellow-cron \
  --project=lab-da-academy \
  --location=us-central1 \
  --schedule="30 14 * * 4" \
  --time-zone="America/Sao_Paulo"

# Despausar (ativar o agendamento)
gcloud scheduler jobs resume mateus-pipeline-yellow-cron --project=lab-da-academy --location=us-central1

# Disparar o cron manualmente na hora (envia {} para o Workflow -> 0 B se nada novo)
gcloud scheduler jobs run mateus-pipeline-yellow-cron --project=lab-da-academy --location=us-central1

# Conferir status e última execução
gcloud scheduler jobs describe mateus-pipeline-yellow-cron --project=lab-da-academy --location=us-central1

# Pausar novamente após o teste (protege a cota do lab)
gcloud scheduler jobs pause mateus-pipeline-yellow-cron --project=lab-da-academy --location=us-central1
```

### 2.4 Conferir Resultado no GCS e BigQuery (0 B)
```bash
# GCS
gcloud storage ls -r gs://lab-da-academy-mateus-raw/
```
```powershell
# BigQuery — Partições e linhas (0 B lidos)
bq query --project_id=lab-da-academy --use_legacy_sql=false 'SELECT table_schema, table_name, partition_id, total_rows FROM `lab-da-academy.mateus_bronze.INFORMATION_SCHEMA.PARTITIONS` UNION ALL SELECT table_schema, table_name, partition_id, total_rows FROM `lab-da-academy.mateus_silver.INFORMATION_SCHEMA.PARTITIONS` UNION ALL SELECT table_schema, table_name, partition_id, total_rows FROM `lab-da-academy.mateus_gold.INFORMATION_SCHEMA.PARTITIONS` ORDER BY 1, 2, 3'
```

---

## 3. Contexto do Looker Studio (para Continuar a Montagem)

- **Fonte:** BigQuery `lab-da-academy.mateus_gold` (5 tabelas: `kpi_diario`, `pagamentos_mensal`, `perfil_horario`, `zonas_mensal`, `qualidade_mensal`).
- **Configuração obrigatória em todas as 5 fontes:** marcar `[x] Usar dt como dimensão do período` e definir no relatório o **Período padrão personalizado `01/08/2026 – 30/09/2026`** (para nunca abrir vazio em "Últimos 28 dias").
- **Guia HTML interativo de referência visual:** `docs/guia-dashboard-looker.html`.
- **Paleta ipnet by vivo:** Cabeçalho `#111315`, Fundo `#F4F5F7`, Cards `#FFFFFF`, Roxo `#660099`, Verde `#82D400`, Lilás `#B280D9`, Cinza `#9CA3AF`.
- **Fórmulas (100% razão de somas — nunca média de médias):**
  - `Ticket Médio` (Moeda USD): `SUM(soma_total_amount) / SUM(qtd_corridas)`
  - `Gorjeta % (Cartão)` (Porcentagem): `SUM(soma_tip_cartao) / SUM(soma_fare_cartao)`
  - `Distância Média` (Número): `SUM(soma_trip_distance) / SUM(qtd_corridas)`
  - `Duração Média` (Número): `SUM(soma_duracao_min) / SUM(qtd_corridas)`
  - `Velocidade Média (mph)` (Número): `SUM(soma_trip_distance) / (SUM(soma_duracao_min) / 60)`
  - `Adoção Flex Fare` (Porcentagem): `SUM(qtd_flex_fare) / SUM(qtd_corridas)`
  - `% Incidência CBD` (Porcentagem): `SUM(qtd_cbd) / SUM(qtd_corridas)`
  - `Média de Passageiros` (Número): `SUM(soma_passageiros) / SUM(qtd_com_passageiros)`
  - `Check Invariante` (`qualidade_mensal`): `SUM(linhas_bronze) - (SUM(qtd_aprovadas) + SUM(qtd_quarentena) + SUM(duplicatas_removidas))` (deve ser `0`).

### Progresso das 4 Páginas
1. **Página 1 — Pulso Executivo (`kpi_diario` + `pagamentos_mensal`):** já avançada — Scorecards (`Corridas`, `Faturamento`, `Ticket Médio`, `Pedágio CBD`, `Flex Fare`) + Série Temporal (`data_embarque`, filtro `qtd_corridas > 1000`, Barras `qtd_corridas` Eixo Esq. + Linha `Ticket Médio` Eixo Dir.) + Pizza (`rotulo_pagamento`, `Número de fatias = 4`, comparação `Nenhuma`, tipo `Número`) + Tabela compacta de desempenho por pagamento ao lado.
2. **Página 2 — Ritmo & Mobilidade (`perfil_horario`):** filtro local `nome_dia_semana` + Mapa de calor (`hora_embarque` × `nome_dia_semana` ordenado por `dia_semana`) + Gráfico hora a hora (Duração min vs Velocidade mph) + Top 10 Dia × Hora de pico.
3. **Página 3 — Geografia & Aeroportos (`zonas_mensal`):** filtros `borough` e `classe_trajeto`; **sempre filtrar `papel = 'embarque'` ou `'desembarque'`** em cada gráfico; 2 Mapas de Bolhas lado a lado usando campo Geográfico `local_mapa` (`IF(borough='EWR', 'Newark Liberty International Airport, NJ, USA', CONCAT(borough, ', New York, NY, USA'))`) + Top 10 Zonas + Treemap + Tabela `Aeroporto` vs `Urbano`. *(Polígonos exatos das 263 zonas entram na Fase 3 com `taxi_zones.zip` / `GEOGRAPHY`.)*
4. **Página 4 — Governança & Qualidade (`qualidade_mensal`):** filtro `rotulo_fornecedor` + 4 Scorecards do funil Medallion + Check Invariante = `0` + `% Quarentena` por fornecedor (destaque `Helix` ~100%) + ranking das regras `qtd_falha_*`.
