# Arquitetura

Pipeline batch serverless na GCP para as corridas **Yellow Taxi da TLC (NYC)**. Este documento consolida as decisões fechadas com o Antigravity (arquiteto e revisor) em 2026-11-30. As permissões estão em `docs/iam.md`, e os comandos de provisionamento em `docs/iam-gcloud.md` e `docs/claude/`.

Ambiente de desenvolvimento: projeto **`nyc-taxi-lab-dev`**, região **`us-central1`**. A infraestrutura base e o IAM **já estão provisionados e testados**: não rode setup de novo.

## 1. Fluxo

O diagrama visual, com ícones, está em `docs/arquitetura.excalidraw` (abra em excalidraw.com ou com a extensão Excalidraw do VS Code). O Mermaid abaixo é a versão em texto, que aparece direto no GitHub.

```mermaid
flowchart LR
    SCH["Cloud Scheduler<br/>cron OAuth · sa-scheduler"] --> WF["Cloud Workflows<br/>sa-workflows"]
    WF -->|"1. executa e aguarda"| CRJ["Cloud Run Job ingestao-yellow<br/>Python, cópia fiel · sa-ingestao"]
    TLC["TLC / CloudFront<br/>parquet mensal + zonas"] -->|"HTTP streaming,<br/>retry e backoff"| CRJ
    CRJ --> GCS[("GCS nyc-taxi-lab-dev-raw<br/>raw/yellow/dt=AAAA-MM-01/")]
    WF -->|"2. compila, invoca e aguarda"| DF["Dataform<br/>sa-dataform"]
    GCS -->|"LOAD DATA<br/>(contrato de tipos no SQL)"| BRZ[("bronze<br/>nativa, por dt")]
    DF -.-> BRZ
    BRZ --> SLV[("silver<br/>incremental por dt")]
    SLV --> GLD[("gold<br/>agregados Q1–Q9")]
    GLD --> LS["Looker Studio"]
    CRJ & WF & DF -.stdout / logs.-> LOG["Cloud Logging"]
```

1. O **Scheduler** dispara o **Workflow** com um token OAuth da `sa-scheduler` (a API `workflowexecutions.googleapis.com` recusa OIDC com 401).
2. O Workflow executa o **Cloud Run Job** e **aguarda** o término. Se o job falhar (exit code diferente de 0), o pipeline para antes do Dataform.
3. O job confere os meses na TLC, baixa os que faltam e grava no GCS **sem alterar o arquivo**. Ele não acessa o BigQuery.
4. O Workflow **compila e invoca o Dataform** e aguarda o término. O Dataform materializa `bronze` → `silver` → `gold` e roda as assertions.
5. O **Looker Studio** lê só a `gold`.

## 2. Níveis evolutivos

| Nível | Escopo | Entrega |
|---|---|---|
| **1 — MVP** (foco da apresentação) | **2021-01 até o último mês publicado**, com backfill inicial e catchup automático | O pipeline inteiro da seção 1, com deploy manual via `/deploy` (`gcloud run jobs deploy --source`) |
| **2 — Deploy automatizado** | Igual ao nível 1 | `cloudbuild.yaml` com trigger no merge da `main`. O GitHub Actions fica só com o CI, sem credenciais da GCP. WIF é um extra opcional |
| **3 — Expansão histórica** | 2020 → 2011 e, por último, o legado 2009–2010 | Tradução das eras de schema para o schema canônico. 2009–2010 não têm LocationID: **decidido point-in-polygon** na entrada da silver (`ST_CONTAINS` contra `dim_zonas.geometria`) |

A validação do nível 1 usa **2022-01**: Q1–Q9 no BigQuery precisam bater com o gabarito do DuckDB (`docs/contexto/desafio-sql.md`).

## 3. Recursos e nomes

| Recurso | Nome | Status |
|---|---|---|
| Projeto | `nyc-taxi-lab-dev` | criado |
| Bucket de dados | `nyc-taxi-lab-dev-raw` (padrão `<PROJECT_ID>-raw`) | criado |
| Bucket de build `--source` | `run-sources-nyc-taxi-lab-dev-us-central1` | criado |
| Artifact Registry | `cloud-run-source-deploy` (cleanup policy: as 2 últimas imagens) | criado, a policy entra no primeiro deploy |
| Datasets BigQuery | `bronze`, `silver`, `gold`, `dataform_assertions` | criados |
| Service accounts | `sa-ingestao`, `sa-dataform`, `sa-workflows`, `sa-scheduler`, `sa-cloudbuild` + `sa-dev-simulacao` (dev) | criadas e testadas |
| Cloud Run Job | `ingestao-yellow` | criado (passo 5) |
| Repositório Dataform | `nyc-taxi-dataform` | criado e validado com `sa-dataform` |
| Workflow | `pipeline-yellow` | proposto, passo 11 |
| Scheduler | `pipeline-yellow-cron` | proposto, passo 12 |

Nenhum desses valores fica fixo no código: eles vêm do `.env` (modelo em `.env.example`).

## 4. Layout do bucket (fonte da verdade)

```text
gs://nyc-taxi-lab-dev-raw/
├── raw/yellow/dt=AAAA-MM-01/yellow_tripdata_AAAA-MM.parquet         # 2011+, arquivo da TLC sem alteração
├── raw/yellow_legacy/dt=AAAA-MM-01/yellow_tripdata_AAAA-MM.parquet  # 2009–2010 (nível 3)
├── raw/misc/taxi_zone_lookup.csv                                    # zonas, ingeridas pelo job
└── raw/misc/taxi_zones.jsonl                                        # polígonos (WKT, WGS84), enviados à mão
```

- **`dt=AAAA-MM-01`** é uma data completa. Com ela, a coluna hive `dt` do `LOAD DATA` vira **DATE**; `AAAA-MM` viraria STRING. `dt` é o **mês de referência do arquivo**, não a data da corrida: um arquivo pode trazer corridas com datas fora do mês (outliers), e particionar por `dt` não perde essas linhas.
- **2009–2010 ficam em outro prefixo** porque o schema delas é incompatível. Se ficassem no mesmo prefixo, entrariam no curinga do load de 2011+.
- **Idempotência:** o caminho é determinístico, e o job pula o mês que já está no bucket. Rodar o mesmo período de novo não baixa nem duplica nada.

## 5. Ingestão (Cloud Run Job)

> **Decisão de 2026-12-01:** o job **só ingere**. O parquet vai para o bucket **byte a byte como a TLC publica**, sem contrato de schema. Padronizar os tipos entre meses é trabalho do BigQuery (seção 6). Antes, o job reescrevia o arquivo com um contrato PyArrow. Esse código saiu.

- **Dependências de produção:** `httpx`, `google-cloud-storage`, `google-cloud-bigquery` e `duckdb`. **Sem pyarrow e sem polars** (o pyarrow pode voltar se surgir uma necessidade real).
- **V2, carga na bronze JSON (`ingestion/bronze.py`):** com `--destino gcs`, cada mês novo (2011+) vira NDJSON gzip no DuckDB, com `dt`, `data_ingestao` e `payload` (chaves em minúsculas, porque o JSON do BigQuery é case-sensitive), e é carregado em `bronze.yellow_viagens$AAAAMM01` com `WRITE_TRUNCATE`. A carga acontece **antes** do upload do parquet, porque o parquet no bucket marca o mês como concluído: se a carga falhar, o mês é refeito na próxima execução. Configuração: `GCP_PROJECT`, `BQ_DATASET_BRONZE` (`bronze`), `BQ_TABLE_BRONZE` (`yellow_viagens`) e `DUCKDB_MEMORY_LIMIT` (`1GB`). `--sem-bronze` desliga a carga.
- **Janela:**
  - com `--inicio AAAA-MM --fim AAAA-MM` (ou `INGESTAO_INICIO`/`INGESTAO_FIM`), processa exatamente esse período. É assim que o backfill roda.
  - sem argumentos, que é a execução agendada, processa os **últimos 5 meses** (catchup do atraso de publicação da TLC).
- **Ordem de uma execução:**
  1. **Mês já no destino:** log `INFO` "já existe" e o mês é pulado, sem consultar o site. Se só parte do período estiver no bucket, só o que falta é baixado.
  2. **Pré-checagem na TLC:** cada mês pendente é conferido com `HEAD` (sem baixar), com retry e backoff, porque o CloudFront responde 403 tanto para rate limit quanto para arquivo inexistente.
     - **Período informado à mão:** se algum mês não existir no site (403/404 persistente), ou não der para conferir (5xx/rede), o job registra `ERROR` com a lista e sai com **exit 1 antes de baixar qualquer coisa** (nem as zonas).
     - **Janela móvel:** o mês ausente vira `INFO` "ainda não publicado" (exit 0). O que não deu para conferir vira falha (exit 1), mas não impede os outros meses.
  3. **Download** de zonas e meses, um a um, em streaming para um arquivo temporário, e upload. Uma falha num mês não interrompe os outros, mas o exit code final é 1.
- **Memória:** download em blocos de 1 MiB. O disco do Cloud Run é RAM, e só o arquivo bruto fica nele (≈ 1× o tamanho do mês).
- **Zonas:** o mesmo job grava `raw/misc/taxi_zone_lookup.csv`, de forma idempotente.
- **Saída:** logs JSON no stdout, que o Cloud Logging coleta sozinho. O resumo final traz `gravados`, `ja_existiam`, `nao_publicados` e `falhas`.

## 6. BigQuery e Dataform (medallion)

| Camada | Tipo | Conteúdo |
|---|---|---|
| `bronze` | Tabela **nativa** `yellow_viagens` particionada por `dt` (DATE, vinda do caminho hive), carregada por `LOAD DATA` + tabela externa CSV das zonas | Cópia do bruto com o contrato de tipos aplicado no SQL. Toda leitura **filtra `dt`** |
| `silver` | Tabela nativa incremental, particionada por `dt` (mensal) e clusterizada por `data_embarque, pulocationid` | `SAFE_CAST` para os tipos finais, deduplicação da Q5 (`QUALIFY ROW_NUMBER() … = 1`, com desempate pelo maior `total_amount`) e uma flag por condição de corrida válida (`falha_distancia`, `falha_valor`, `falha_ordem`, `falha_duracao`, `falha_origem`, `falha_destino`) + `corrida_valida` |
| `gold` | Tabelas agregadas pequenas | Resumo diário, meios de pagamento, ranking de zonas e boroughs, horário de pico (Q1–Q9) |
| `dataform_assertions` | Views | `uniqueKey`, `nonNull`, `rowConditions` |

- **Contrato de tipos no BigQuery (não no job).** A tabela externa sobre todos os meses quebra com o erro `cpp_type`, porque os tipos mudam entre arquivos (INT64 × DOUBLE). Por isso a `bronze` é nativa e carregada por `LOAD DATA`:
  - **Baseline 2022** (`sql/bronze_yellow_2022.sql`): os 12 arquivos têm o mesmo schema, então um único `LOAD DATA` com curinga `dt=2022-*` basta.
  - **2021+ (próximo passo):** uma *Stored Procedure* acionada por `operation` do Dataform processa **um mês por vez** dentro do intervalo `[data_inicio, data_fim]`: faz `LOAD DATA OVERWRITE` do Parquet único daquele mês numa tabela de staging efêmera (sem conflito entre anos), consulta `bronze.INFORMATION_SCHEMA.COLUMNS` da staging para descobrir as colunas presentes e executa `DELETE` da partição `dt` + `INSERT … SELECT SAFE_CAST(...)` para o schema canônico (preenchendo com `NULL` colunas inexistentes na época). Os tipos-alvo são os da tabela abaixo, confirmada nos rodapés reais de 2021-01 a 2026-06. Nomes de coluna no BigQuery não diferenciam maiúsculas, então `Airport_fee` e `airport_fee` já viram a mesma coluna. Um segundo Cloud Run Job para o contrato só volta à mesa se esse SQL se mostrar insuficiente.

  | Colunas | Tipo canônico | Variação na origem |
  |---|---|---|
  | `vendorid`, `pulocationid`, `dolocationid` | INT64 | INT64 até 2023-01, INT32 a partir de 2023-02 |
  | `tpep_pickup_datetime`, `tpep_dropoff_datetime` | TIMESTAMP (µs) | µs em todos os anos verificados |
  | `passenger_count`, `ratecodeid` | FLOAT64 (o `SAFE_CAST` para INT64 acontece na silver) | DOUBLE até 2023-01, INT64 a partir de 2023-02 |
  | `store_and_fwd_flag`, `request_source` | STRING | `large_string` a partir de 2023-02; `request_source` só existe a partir de 2026-06 |
  | `payment_type` | INT64 | estável |
  | valores e taxas (`fare_amount` … `airport_fee`, `cbd_congestion_fee`) | FLOAT64 | `Airport_fee` maiúsculo a partir de 2023-02; `cbd_congestion_fee` só a partir de 2025-01 |

- **Contrato híbrido e schema drift (V2 NDJSON, `includes/contrato.js`):** a `bronze` guarda cada corrida como `payload JSON` (todas as chaves do arquivo, em minúsculas), e o contrato lista as 21 chaves canônicas, cada uma **crítica** (11: `vendorid`, os dois `tpep_*_datetime`, `passenger_count`, `trip_distance`, `pulocationid`, `dolocationid`, `payment_type`, `fare_amount`, `tip_amount`, `total_amount`, que sustentam a chave da Q5, as regras e a `gold`) ou **opcional** (10, que variam por era ou a `gold` não usa). A operação `bronze.auditoria_schema_drift` lê `JSON_KEYS(payload)` de cada mês da janela e registra o drift (`dt`, `status`, `colunas_faltantes`, `colunas_extras`, `detectado_em`), **sem travar a execução**:
  - falta uma crítica: `ERRO_COLUNA_CRITICA`. A `bronze` já está salva e a `silver` roda (com `NULL` nesse campo), mas a assertion `bronze_sem_coluna_critica_ausente` falha e **bloqueia a `gold`**, que a lista em `dependencies`;
  - vem uma chave fora do contrato: `AVISO_COLUNA_EXTRA`. O valor dela já fica no `payload`, então dá para incorporá-la depois sem reingerir;
  - falta uma opcional: normal entre eras, vira `NULL` sem registro.
  - Custo: o `JSON_KEYS` lê o `payload` inteiro das partições da janela (~0,6 GiB/mês pelas contas de `memoria/v2.md`); `TABLESAMPLE` é uma otimização a medir no dev.
- **Legado 2009–2010 (nível 3):** a auditoria cobra cada mês pelo contrato da sua era (`COLUNAS_ERA_2009`, `COLUNAS_ERA_2010` ou `COLUNAS_BRONZE`, escolhido por `eraDoMes(dt)`). A silver junta as chaves das 3 eras com `COALESCE` depois da extração, mapeia o fornecedor (`CMT`→1, `VTS`→2, `DDS`→3) e o pagamento em texto (`CR%`→1, `CA%`/`CSH`→2, `NO%`→3, `DIS%`→4, outro→5) e tira a zona das coordenadas: pontos distintos dentro da caixa de NYC, `ST_CONTAINS` contra `dim_zonas.geometria`, uma zona por ponto (`MIN`). Num spike local (DuckDB, 1% de 2009-01 e 2010-12), ~97% das corridas ganharam zona; o resto vai para a quarentena por origem ou destino. Os 24 meses legados conferidos pelo rodapé dos parquets na TLC: 2009 tem um schema único e 2010 outro; 2010-02 e 2010-03 trazem a coluna extra `__index_level_0__` (índice do pandas), que gera só `AVISO_COLUNA_EXTRA`.
- **Bronze V2 no Dataform:** `bronze/yellow_viagens.sqlx` é `declaration` (quem cria e carrega é o job). Numa bronze criada na V1, rode uma vez `sql/migracao_bronze_ndjson.sql`, que guarda a V1 como `yellow_viagens_v1` e cria a tabela nova com partição diária em `dt`.
- **Uma leitura da `bronze` por execução (V2):** a operação `silver._stg_classificado` lê a janela da `bronze` (só as 12 chaves do `payload` que a silver usa, extraídas com `LAX_INT64`, `LAX_FLOAT64` e `SAFE_CAST(JSON_VALUE(...) AS TIMESTAMP)`), deduplica pela Q5 e calcula `motivos_quarentena` uma vez; `yellow_viagens`, `yellow_viagens_quarentena` e `auditoria_deduplicacao` leem só dela. É recriada a cada execução e expira em 1 h. A `silver` ficou com 15 colunas (as 12 tipadas, `dt`, `data_embarque` e `duracao_segundos`); as outras 9 ficam só na `bronze`. O desempate da deduplicação usa as colunas escalares (`total_amount` primeiro, D2-a), sem o hash da linha. Numa `silver` criada antes da V2, rode uma vez `sql/migracao_silver_v2.sql`.
- **A janela é controlada pelo par `data_inicio` e `data_fim`** (`vars` no `workflow_settings.yaml`, sobrescritas em runtime pelo Cloud Workflows via `codeCompilationConfig.vars`). Assim o mesmo grafo atende tanto a janela móvel agendada quanto backfills por lote.
- **Incremental idempotente:** a cada run, a silver **reescreve apenas as partições `dt` entre `data_inicio` e `data_fim`** (`pre_operations` com `${when(incremental(), "DELETE … WHERE dt BETWEEN …")}` seguido do insert incremental, usando as mesmas variáveis do `SELECT`). O `when(incremental(), …)` evita erro no primeiro run e no `--full-refresh`.
- **Cluster:** o BigQuery só clusteriza por coluna, não por expressão. Por isso a silver materializa `data_embarque = DATE(tpep_pickup_datetime)`.
- **Assertions bloqueantes e econômicas:** tabelas da `gold` usam `dependOnDependencyAssertions: true` (bloqueia atualização se assertions da `silver` falharem); todas as camadas usam assertions customizadas (`type: "assertion"`) sempre filtrando `dt` no intervalo ativo para não varrer a tabela inteira contra a cota de 50 GiB/dia.

## 7. Orquestração (Híbrida: Rotina + Backfill)

- **Workflow** (`scheduling/pipeline.yaml`, deploy por `scheduling/workflow.sh`), dono único do período. Sem nomes fixos: o projeto e a região são os do próprio Workflow, e `JOB_INGESTAO`, `DATAFORM_REPO`, `DATAFORM_SA`, `GCS_BUCKET` e `WATERMARK_INICIAL` vêm das variáveis de ambiente do deploy.
  1. **Resolução do período:**
     - **Entrada estrita:** precisa ser um objeto. O agendado aceita só o mapa **vazio**, então um typo como `{"data_inicio": ...}` não cai nele nem mexe no watermark. O manual aceita só `inicio` e `fim` (texto `AAAA-MM`) e `branch` (texto) opcional. Chave desconhecida, como `brach`, é erro.
     - **Modo agendado (payload `{}`, Cloud Scheduler), com watermark:**
       - Lê `ultimo_mes` do `watermark.json` no workspace `estado-scheduler` do repositório Dataform.
         - Se o workspace não existe, ele é criado. Um 409 de uma execução concorrente conta como sucesso.
         - A existência do arquivo vem do `queryDirectoryContents`, que responde 200, e não do código de erro do `readFile`. Sem o arquivo, usa o `WATERMARK_INICIAL`.
         - O valor lido e a origem (`arquivo` ou `inicial`) vão para o log. Um watermark que não é texto `AAAA-MM`, ou que está abaixo de `2009-01` (a TLC só tem dados desde então), falha o Workflow. O agendado nunca chega sozinho ao legado: o caminho de 2009–2010 é o backfill manual.
         - **O estado é volátil:** um "discard changes" no workspace, ou apagar o workspace, volta o ponteiro ao `WATERMARK_INICIAL`.
       - Confere na TLC, com `HEAD`, os meses de `ultimo_mes + 1` até o mês anterior ao atual (UTC), **no máximo 6** por execução.
       - Um 403/429/5xx ou um erro de rede repetem com backoff curto. Depois das tentativas, 403/404 quer dizer "ainda não publicado" e encerra a varredura (a TLC publica em ordem), e um 5xx falha o Workflow.
       - **Sem mês novo: curto-circuito.** Registra o log `sem_meses_novos` e termina em `SUCCEEDED`, sem o job e sem o Dataform: 0 s de container e 0 B no BigQuery.
       - Com meses novos, o lote contíguo `[novo_inicio, novo_fim]` segue para o job e o Dataform.
     - **Modo backfill manual (`{"inicio": "AAAA-MM", "fim": "AAAA-MM", "branch": "main"}`):**
       - Não lê nem grava o watermark, então backfills esparsos (ex.: `2015-01..03`) não interferem no agendamento.
       - Bloqueia início antes de `2009-01`, o primeiro mês publicado pela TLC. O legado 2009–2010 entra na `bronze` NDJSON como qualquer mês.
       - **No máximo 12 meses por execução**, para proteger a cota do BigQuery de um intervalo acidental. Um backfill maior é dividido em várias execuções.
       - `branch` é opcional (padrão `main`) e vira o `gitCommitish` da compilação. Uma branch diferente da `main` gera um log `WARNING`, porque executa código não mergeado sob a `sa-dataform`. A mitigação principal é a proteção de branch no repositório.
     - Nos dois modos, o job recebe `INGESTAO_INICIO`/`INGESTAO_FIM` via `containerOverrides` (`exigir_publicados=True`), e o Dataform recebe o mesmo intervalo com `ignorar_ausentes: "false"` (estrito).
  2. Executar o job `ingestao-yellow` aguardando o fim (`exit 0`).
     - Esperar o job com `jobs.run` + `connector_params.skip_polling` e polling em `jobs.executions.get`, porque o `run.viewer` da `sa-workflows` está só no Job. O polling padrão do conector pediria `run.operations.get` no projeto. Se o job falhar, o Workflow falha ali e o Dataform não roda.
  3. Criar um *compilation result* do Dataform a partir da `branch` (`gitCommitish`), com `defaultDatabase` = projeto do Workflow, passando `data_inicio`, `data_fim`, `gcs_bucket` e `ignorar_ausentes` em `codeCompilationConfig.vars`. Depois, invocar com `includedTags: [bronze, silver, gold]` sob a `sa-dataform`.
  4. Fazer polling da *workflow invocation* (`GET` em loop) até `state == "SUCCEEDED"`, falhando em `FAILED` ou `CANCELLED`. O `state` é lido com `map.get`, porque o proto3 omite o enum de valor 0. Na falha, a mensagem lista o `failureReason` de cada ação `FAILED`.
  5. **Two-phase commit (só no agendado):** grava `{"ultimo_mes": novo_fim}` no `watermark.json` **somente depois** do Dataform em `SUCCEEDED`. Uma falha no job ou no Dataform deixa o watermark onde estava, e a próxima execução tenta o mesmo lote de novo.

  Cada chamada externa tem `try/retry`. A `sa-workflows` usa `roles/run.jobsExecutorWithOverrides` + `roles/run.viewer` no Job, `roles/dataform.editor` no repositório (cobre também o workspace `estado-scheduler`) e `roles/iam.serviceAccountUser` sobre a `sa-ingestao` e a `sa-dataform`. A conferência na TLC (um `GET` só do 1º byte, `Range: bytes=0-0`, porque o `HEAD` ao CloudFront falha no Workflows com "internal I/O error") é pública, então não precisa de IAM. A lógica é testada offline num emulador mínimo do Workflows (`tests/emulador_workflows.py`).
- **Scheduler:** `pipeline-yellow-cron` (`scheduling/scheduler.sh`), toda segunda às 6h no fuso `America/Sao_Paulo`, com OAuth (`--oauth-service-account-email`) da `sa-scheduler` e corpo `{"argument": "{}"}` (modo agendado).
- **Flag `ignorar_ausentes` na `bronze`:** continua disponível. Com `"true"`, a procedure pula um mês sem arquivo no GCS, desde que no fim da janela e com pelo menos um mês carregado. O Workflow passa sempre `"false"`, porque o agendado só chega ao Dataform com meses já conferidos na TLC.

## 8. CI/CD

- **CI** (`.github/workflows/ci.yml`): em cada PR e push na `main`, roda `uv sync --locked`, `ruff check`, `ruff format --check` e `pytest`. Ele não usa credenciais da GCP, porque os testes nunca tocam a nuvem.
- **CD no nível 1:** a skill `/deploy` roda `gcloud run jobs deploy --source` com a build SA `sa-cloudbuild`.
- **CD no nível 2:** `cloudbuild.yaml` com trigger no merge da `main`.

## 9. Custo estimado (nível 1, preços de lista em US$)

| Item | Estimativa | US$/mês |
|---|---|---|
| GCS: 2021-01+ (cerca de 69 meses × 55 MB ≈ 4 GB) | dentro dos 5 GB do Always Free | cerca de 0 |
| GCS: histórico completo, se o nível 3 for feito (cerca de 32 GB) | (32 − 5) × 0,020 | cerca de 0,55 |
| BigQuery: armazenamento da bronze nativa e da silver (cerca de 230 M linhas × 150 B ≈ 32 GiB cada) + gold. O baseline 2022 sozinho (≈ 39 M linhas, ≈ 6 GiB) cabe nos 10 GiB grátis | (64 − 10 grátis) × 0,02 | cerca de 1,10 |
| BigQuery: consultas (incremental + dashboard na gold) | dentro de 1 TiB grátis | 0 |
| Cloud Run, Workflows, Scheduler, Logging, Dataform, Looker Studio | dentro do gratuito | 0 |
| Artifact Registry (2 imagens `python:3.12-slim`) | abaixo de 0,5 GiB | 0 |
| **Total** | | **cerca de US$ 1,10** |

**Atenção à cota de 50 GiB/dia:** o backfill completo da silver lê cerca de 30 GiB da bronze, e a gold ainda lê a silver em seguida. As duas coisas no mesmo dia podem esbarrar na cota. Rode o backfill da silver em lotes (por ano, por exemplo) e a gold depois, sempre com o dry-run informado antes. Em tabela externa, o dry-run pode mostrar 0 B, então o filtro em `dt` é obrigatório.

## 10. Pendências
- Confirmar na prática o bloco `pre_operations` + Stored Procedure no Dataform (passos 8 e 9).
- A frequência do cron (passo 12).
- O acesso do colega (cliente): ainda não está no `docs/iam.md` (etapa 2 do roadmap).
- Os custos são estimativas: conferir com dry-run e com a fatura depois do backfill.
- **Mapa das zonas (shapefile), V2 etapa 1:** `scripts/converter_shapefile.py` (pyshp + pyproj, só no grupo dev) converte o shapefile (EPSG:2263) em `taxi_zones.jsonl`, 1 zona por linha com o polígono em WKT WGS84. O arquivo é enviado à mão para `raw/misc/` (o job não o grava). A `bronze.taxi_zones` é uma tabela externa NDJSON sobre ele, e a `silver.dim_zonas` ganha `geometria` (`GEOGRAPHY`, `ST_UNION_AGG` por `location_id`, mantendo as 265 linhas), para o mapa no Looker Studio. **Pré-requisito:** sem o arquivo no bucket, a `dim_zonas` (e a gold que depende dela) falha.

A ordem de implementação está na etapa 4 do `docs/roadmap.md`.
