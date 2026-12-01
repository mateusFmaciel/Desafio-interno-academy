# Arquitetura

Pipeline batch serverless na GCP para as corridas **Yellow Taxi da TLC (NYC)**. Este documento consolida as decisões fechadas com o Antigravity (arquiteto e revisor) em 2026-11-30. As permissões estão em `docs/iam.md`, e os comandos de provisionamento em `docs/iam-gcloud.md` e `docs/claude/`.

Ambiente de desenvolvimento: projeto **`nyc-taxi-lab-dev`**, região **`us-central1`**. A infraestrutura base e o IAM **já estão provisionados e testados**: não rode setup de novo.

## 1. Fluxo

O diagrama visual, com ícones, está em `docs/arquitetura.excalidraw` (abra em excalidraw.com ou com a extensão Excalidraw do VS Code). O Mermaid abaixo é a versão em texto, que aparece direto no GitHub.

```mermaid
flowchart LR
    SCH["Cloud Scheduler<br/>cron OIDC · sa-scheduler"] --> WF["Cloud Workflows<br/>sa-workflows"]
    WF -->|"1. executa e aguarda"| CRJ["Cloud Run Job ingestao-yellow<br/>Python + PyArrow · sa-ingestao"]
    TLC["TLC / CloudFront<br/>parquet mensal + zonas"] -->|"HTTP streaming,<br/>retry e backoff"| CRJ
    CRJ --> GCS[("GCS nyc-taxi-lab-dev-raw<br/>raw/yellow/dt=AAAA-MM-01/")]
    WF -->|"2. compila, invoca e aguarda"| DF["Dataform<br/>sa-dataform"]
    GCS -->|tabela externa| BRZ[("bronze")]
    DF -.-> BRZ
    BRZ --> SLV[("silver<br/>incremental por dt")]
    SLV --> GLD[("gold<br/>agregados Q1–Q9")]
    GLD --> LS["Looker Studio"]
    CRJ & WF & DF -.stdout / logs.-> LOG["Cloud Logging"]
```

1. O **Scheduler** dispara o **Workflow** por OIDC.
2. O Workflow executa o **Cloud Run Job** e **aguarda** o término. Se o job falhar (exit code diferente de 0), o pipeline para antes do Dataform.
3. O job baixa os meses da janela, aplica o **contrato físico PyArrow** e grava no GCS. Ele não acessa o BigQuery.
4. O Workflow **compila e invoca o Dataform** e aguarda o término. O Dataform materializa `bronze` → `silver` → `gold` e roda as assertions.
5. O **Looker Studio** lê só a `gold`.

## 2. Níveis evolutivos

| Nível | Escopo | Entrega |
|---|---|---|
| **1 — MVP** (foco da apresentação) | **2021-01 até o último mês publicado**, com backfill inicial e catchup automático | O pipeline inteiro da seção 1, com deploy manual via `/deploy` (`gcloud run jobs deploy --source`) |
| **2 — Deploy automatizado** | Igual ao nível 1 | `cloudbuild.yaml` com trigger no merge da `main`. O GitHub Actions fica só com o CI, sem credenciais da GCP. WIF é um extra opcional |
| **3 — Expansão histórica** | 2020 → 2011 e, por último, o legado 2009–2010 | Tradução das eras de schema para o schema canônico. 2009–2010 não têm LocationID: a decisão entre point-in-polygon (GIS) e validade só pelas condições 1 a 4 fica para esse nível |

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
| Cloud Run Job | `ingestao-yellow` | passo 5 |
| Repositório Dataform | `nyc-taxi-dataform` | proposto, passo 6 |
| Workflow | `pipeline-yellow` | proposto, passo 8 |
| Scheduler | `pipeline-yellow-cron` | proposto, passo 9 |

Nenhum desses valores fica fixo no código: eles vêm do `.env` (modelo em `.env.example`).

## 4. Layout do bucket (fonte da verdade)

```text
gs://nyc-taxi-lab-dev-raw/
├── raw/yellow/dt=AAAA-MM-01/yellow_tripdata_AAAA-MM.parquet         # 2011+, contrato PyArrow
├── raw/yellow_legacy/dt=AAAA-MM-01/yellow_tripdata_AAAA-MM.parquet  # 2009–2010 (nível 3)
└── raw/misc/taxi_zone_lookup.csv                                    # zonas, ingeridas pelo job
```

- **`dt=AAAA-MM-01`** é uma data completa. Com ela, a partição hive da tabela externa vira **DATE**; `AAAA-MM` viraria STRING. `dt` é o **mês de referência do arquivo**, não a data da corrida: um arquivo pode trazer corridas com datas fora do mês (outliers), e particionar por `dt` não perde essas linhas.
- **2009–2010 ficam em outro prefixo** porque o schema delas é incompatível. Se ficassem no mesmo prefixo, quebrariam a tabela externa de 2011+.
- **Idempotência:** o caminho é determinístico. Rodar o mesmo mês de novo sobrescreve o mesmo objeto, sem duplicar nada.

## 5. Ingestão (Cloud Run Job)

- **Dependências de produção:** `pyarrow`, um cliente HTTP e `google-cloud-storage`. **Sem polars.** O `duckdb` entra só no grupo `--dev`, para o gabarito local.
- **Janela:**
  - com `--inicio AAAA-MM --fim AAAA-MM` (ou variáveis de ambiente), processa exatamente esse período. É assim que o backfill roda.
  - sem argumentos, que é a execução agendada, processa os **últimos 5 meses** (catchup do atraso de publicação da TLC).
- **HTTP 403:** é tratado com retry e backoff. Se um mês **recente** continuar com 403 depois das tentativas, vira "ainda não publicado": log `INFO` e exit code 0. Um 403 persistente em mês antigo, ou qualquer outro erro, é falha (exit code diferente de 0).
- **Memória:** download em streaming e leitura do parquet em batches (`iter_batches`).
- **Contrato físico PyArrow (2011+):** só padroniza a forma, **sem regra de negócio, sem filtrar linhas e sem mudar valores**.
  - Nomes em minúsculo (`Airport_fee` → `airport_fee`).
  - Um tipo físico por coluna, sempre o mais largo, para não perder valor (`INT32` → `INT64`, `INT64`/`DOUBLE` → `DOUBLE`).
  - Colunas ausentes em meses antigos entram como `NULL` (`cbd_congestion_fee`, `request_source`).
  - Por que isso é necessário: tipos diferentes entre os arquivos quebram o leitor de parquet da tabela externa do BigQuery (erro `cpp_type`).

  Tipos confirmados nos rodapés reais de 2021-01 a 2026-06, com as fronteiras exatas de cada mudança (spike do passo 2, em 2026-12-01). Amostras de 2011 a 2020 também são compatíveis; o detalhe está em `docs/dataset.md`. O código está em `ingestion/contrato.py`:

  | Colunas | Tipo físico | Variação na origem |
  |---|---|---|
  | `vendorid`, `pulocationid`, `dolocationid` | INT64 | INT64 até 2023-01, INT32 a partir de 2023-02 |
  | `tpep_pickup_datetime`, `tpep_dropoff_datetime` | TIMESTAMP (µs) | µs em todos os anos verificados |
  | `passenger_count`, `ratecodeid` | DOUBLE (o `SAFE_CAST` para INT64 acontece na silver) | DOUBLE até 2023-01, INT64 a partir de 2023-02 |
  | `store_and_fwd_flag`, `request_source` | STRING | `large_string` a partir de 2023-02; `request_source` só existe a partir de 2026-06 |
  | `payment_type` | INT64 | estável |
  | valores e taxas (`fare_amount` … `airport_fee`, `cbd_congestion_fee`) | DOUBLE | `Airport_fee` maiúsculo a partir de 2023-02; `cbd_congestion_fee` só a partir de 2025-01 |

  Uma coluna que não está no contrato faz a ingestão **falhar** (em vez de ser descartada): assim, uma mudança da TLC aparece no log, e o contrato é atualizado de propósito.

- **Zonas:** o mesmo job grava `raw/misc/taxi_zone_lookup.csv`, de forma idempotente.
- **Saída:** logs JSON no stdout, que o Cloud Logging coleta sozinho.

## 6. BigQuery e Dataform (medallion)

| Camada | Tipo | Conteúdo |
|---|---|---|
| `bronze` | Tabela externa parquet com partição hive `dt` (DATE) + tabela externa CSV das zonas | Zero cópia do bruto. Toda leitura **filtra `dt`** |
| `silver` | Tabela nativa incremental, particionada por `dt` (mensal) e clusterizada por `data_embarque, pulocationid` | `SAFE_CAST` para os tipos finais, deduplicação da Q5 (`QUALIFY ROW_NUMBER() … = 1`, com desempate pelo maior `total_amount`) e uma flag por condição de corrida válida (`falha_distancia`, `falha_valor`, `falha_ordem`, `falha_duracao`, `falha_origem`, `falha_destino`) + `corrida_valida` |
| `gold` | Tabelas agregadas pequenas | Resumo diário, meios de pagamento, ranking de zonas e boroughs, horário de pico (Q1–Q9) |
| `dataform_assertions` | Views | `uniqueKey`, `nonNull`, `rowConditions` |

- **A janela é uma variável do Dataform** (`data_inicio` no `workflow_settings.yaml`, valor inicial `2021-01-01`). Ampliar a janela no nível 3 é trocar esse valor e rodar um backfill.
- **Incremental idempotente:** a cada run, a silver **reescreve as partições `dt` da janela** (o mesmo efeito de um `insert_overwrite`). O Dataform não tem essa estratégia pronta: a implementação mais provável é um `pre_operations` com `DELETE … WHERE dt IN (janela)` seguido do insert incremental. O `DELETE` precisa ficar dentro de `${when(incremental(), …)}`, porque no primeiro run e no `--full-refresh` a tabela ainda não existe. Ele também precisa usar a mesma variável de janela do `SELECT`. O passo 6 confirma.
- **Cluster:** o BigQuery só clusteriza por coluna, não por expressão. Por isso a silver materializa `data_embarque = DATE(tpep_pickup_datetime)`.

## 7. Orquestração

- **Workflow** (`scheduling/pipeline.yaml`):
  1. Executar o job pelo conector do Cloud Run, aguardando o fim.
  2. Criar um *compilation result* do Dataform, a partir da `main`.
  3. Criar uma *workflow invocation* e consultar o status até terminar.

  Cada passo tem `try/retry`. O workflow **não passa overrides** ao job (o job usa a janela móvel). Assim, a `sa-workflows` só precisa de `run.invoker` + `run.viewer`.
- **Scheduler:** cron com fuso `America/Sao_Paulo`, autenticado por OIDC com a `sa-scheduler`. A frequência (semanal ou quinzenal) é decidida no passo 9. Com a janela de 5 meses, qualquer uma das duas pega a publicação da TLC.

## 8. CI/CD

- **CI** (`.github/workflows/ci.yml`): em cada PR e push na `main`, roda `uv sync --locked`, `ruff check`, `ruff format --check` e `pytest`. Ele não usa credenciais da GCP, porque os testes nunca tocam a nuvem.
- **CD no nível 1:** a skill `/deploy` roda `gcloud run jobs deploy --source` com a build SA `sa-cloudbuild`.
- **CD no nível 2:** `cloudbuild.yaml` com trigger no merge da `main`.

## 9. Custo estimado (nível 1, preços de lista em US$)

| Item | Estimativa | US$/mês |
|---|---|---|
| GCS: 2021-01+ (cerca de 69 meses × 55 MB ≈ 4 GB) | dentro dos 5 GB do Always Free | cerca de 0 |
| GCS: histórico completo, se o nível 3 for feito (cerca de 32 GB) | (32 − 5) × 0,020 | cerca de 0,55 |
| BigQuery: armazenamento da silver (cerca de 230 M linhas × 150 B ≈ 32 GiB) + gold | (32 − 10 grátis) × 0,02 | cerca de 0,45 |
| BigQuery: consultas (incremental + dashboard na gold) | dentro de 1 TiB grátis | 0 |
| Cloud Run, Workflows, Scheduler, Logging, Dataform, Looker Studio | dentro do gratuito | 0 |
| Artifact Registry (2 imagens `python:3.12-slim`) | abaixo de 0,5 GiB | 0 |
| **Total** | | **cerca de US$ 0,50** |

**Atenção à cota de 50 GiB/dia:** o backfill completo da silver lê cerca de 30 GiB da bronze, e a gold ainda lê a silver em seguida. As duas coisas no mesmo dia podem esbarrar na cota. Rode o backfill da silver em lotes (por ano, por exemplo) e a gold depois, sempre com o dry-run informado antes. Em tabela externa, o dry-run pode mostrar 0 B, então o filtro em `dt` é obrigatório.

## 10. Pendências
- A estratégia incremental no Dataform (passo 6).
- A frequência do cron (passo 9).
- O acesso do Dataform ao Git: compilar a partir da `main` exige um repositório Dataform ligado ao GitHub, com token no Secret Manager (API ainda não habilitada) e `roles/secretmanager.secretAccessor` para o Dataform Service Agent. Isso ainda não está no `docs/iam.md`. A alternativa é compilar a partir de um workspace. Decidir no passo 6.
- O acesso do colega (cliente): ainda não está no `docs/iam.md` (etapa 2 do roadmap).
- Os custos são estimativas: conferir com dry-run e com a fatura depois do backfill.

A ordem de implementação está na etapa 4 do `docs/roadmap.md`.
