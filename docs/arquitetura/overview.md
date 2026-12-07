# Arquitetura: visão geral

Pipeline batch das corridas **Yellow Taxi da TLC (NYC)** na GCP, da fonte pública até o dashboard. Esta pasta divide a arquitetura em módulos para estudo e apresentação. A decisão completa está em `docs/claude/arquitetura.md`, e o diagrama interativo em [`overview-diagrama.html`](overview-diagrama.html).

Ambiente de entrega: projeto **`lab-da-academy`**, região **`us-central1`**, recursos com prefixo `mateus` (branch `deploy/lab-da-academy`).

---

## 1. Resumo executivo

**O problema.** A TLC publica um parquet por mês desde 2009, com cerca de 2 meses de atraso. O schema muda ao longo dos anos (3 eras, e os tipos variam até dentro de 2011+). O pedido é ingerir esses arquivos sem perder nada, padronizar os tipos, limpar e deduplicar as corridas, e entregar indicadores confiáveis num dashboard, tudo de forma automática e barata.

**A resposta, em 5 decisões:**

| Decisão | O que significa na prática |
|---|---|
| **100% serverless** em `us-central1` | Cloud Scheduler, Cloud Workflows, Cloud Run Job, Cloud Storage, Dataform, BigQuery e Looker Studio. Nenhuma VM nem cluster ligado: sem execução, o custo de computação é zero. |
| **Zero chave `.json`** | Cada serviço roda com uma identidade anexada (5 service accounts + o Dataform Service Agent). No ambiente local, o ADC usa *impersonation*. Não existe credencial em arquivo para vazar. |
| **Cópia fiel no GCS** | O job só baixa e grava o parquet **byte a byte**, sem ler o conteúdo. O GCS é a fonte da verdade: uma coluna nova continua disponível ali sem reingerir. |
| **Medallion estrito** | `bronze` (contrato de 21 colunas e auditoria de schema drift) → `silver` (deduplicação da Q5, 11 regras e quarentena) → `gold` (5 tabelas só com somas e contagens). Cada camada lê só a anterior, e o Looker lê só a `gold`. |
| **FinOps desde o desenho** | Tudo particionado por `dt` e lido por janela; a `silver` lê a `bronze` uma única vez por execução; a execução agendada sem mês novo termina em **0 s de container e 0 B no BigQuery**; teto de 6 meses (agendado) e 12 meses (manual) por execução, por causa da cota de 10 GiB/dia do lab. |

**Estado (2026-12-06):** V2 validada em produção, com 2015-06 e 2026-05 a 2026-09 carregados pelo Workflow manual. No mês histórico 2015-06, a bronze bateu com o rodapé do parquet (12.324.936 linhas) e o invariante de contagem deu 0.

---

## 2. Diagrama ponta a ponta

```mermaid
flowchart LR
    subgraph ORQ["Orquestração"]
        SCH["Cloud Scheduler<br/>mateus-pipeline-yellow-cron<br/>seg 6h · sa-scheduler-mateus"]
        WF["Cloud Workflows<br/>mateus-pipeline-yellow<br/>sa-workflows-mateus · LOG_NONE"]
        WM[("watermark.json<br/>workspace estado-scheduler")]
    end

    TLC["TLC / CloudFront<br/>parquet mensal + zonas"]

    subgraph ING["Ingestão"]
        JOB["Cloud Run Job<br/>mateus-ingestao-yellow<br/>sa-ingestao-mateus"]
        GCS[("GCS lab-da-academy-mateus-raw<br/>raw/yellow/dt=AAAA-MM-01/")]
    end

    subgraph DF["Dataform V2 + BigQuery · sa-dataform-mateus"]
        BRZ[("mateus_bronze<br/>yellow_viagens + auditoria_schema_drift")]
        SLV[("mateus_silver<br/>_stg_classificado → viagens, quarentena")]
        GLD[("mateus_gold<br/>5 tabelas aditivas")]
        AST{{"9 assertions"}}
    end

    LS["Looker Studio<br/>4 páginas"]

    subgraph CICD["Build"]
        GH["GitHub Actions<br/>ruff + pytest (CI)"]
        CB["Cloud Build<br/>sa-cloudbuild-mateus"]
        AR[("Artifact Registry<br/>mateus-docker")]
    end

    SCH -->|"OAuth, {}"| WF
    WF <-->|"lê / grava só após SUCCEEDED"| WM
    WF -.->|"HEAD: há mês novo?"| TLC
    WF -->|"1. executa e aguarda"| JOB
    TLC -->|"HTTP streaming"| JOB
    JOB -->|"cópia fiel"| GCS
    WF -->|"2. compila, invoca e aguarda"| BRZ
    GCS -->|"LOAD DATA (SP mensal)"| BRZ
    BRZ --> SLV --> GLD --> LS
    AST -. bloqueia .-> SLV
    AST -. bloqueia .-> GLD
    GH -. código aprovado .-> CB
    CB --> AR -->|"imagem :v1"| JOB
```

**Como ler:** as setas cheias saindo do Workflow são **comandos** (quem manda rodar); as que passam por GCS → bronze → silver → gold são **dados**. O Workflow nunca toca no dado: ele só decide o período e chama os serviços na ordem certa.

### 2.1 Fluxo de dados e validações no Dataform (Medallion V2)

```mermaid
flowchart LR
    GCS[("GCS Raw\nParquets + CSV")]

    subgraph BRZ["1. BRONZE (Padronização & Contrato)"]
        B1["yellow_viagens\n(SP mensal + _stg_yellow)\n• 11 críticas: falta = RAISE\n• 10 opcionais: falta = NULL\n• Extra: grava aviso e segue\n• DELETE dt + INSERT SAFE_CAST"]
        B2["auditoria_schema_drift\n(ERRO_COLUNA_CRITICA /\nAVISO_COLUNA_EXTRA)"]
        B3["taxi_zone_lookup\n(Tabela Externa CSV)"]
    end

    subgraph SLV["2. SILVER (Limpeza & Separação)"]
        S0["_stg_classificado (TTL 1h)\n• 1 leitura de 12 colunas\n• Dedup Q5 (maior total)\n• Avalia 11 regras"]
        S1["yellow_viagens\n(Aprovadas · 15 cols)"]
        S2["yellow_viagens_quarentena\n(Rejeitadas + motivos)"]
        S3["auditoria_deduplicacao\n(Qtd removida Q5)"]
        S4["dim_zonas\n(265 zonas + eh_aeroporto)"]
    end

    subgraph GATE["Portão Silver (3 Assertions)"]
        A1["• invariante_contagem\n(bronze = aprov + quar + dup)\n• chave_q5_unica\n• quarentena_com_motivo"]
    end

    subgraph GLD["3. GOLD (5 Tabelas Aditivas)"]
        G1["• kpi_diario\n• pagamentos_mensal\n• perfil_horario\n• zonas_mensal\n• qualidade_mensal"]
    end

    subgraph AG["Validação Gold (6 Assertions)"]
        A2["• 5 regras por tabela (janela dt)\n• gold_reconciliacao\n(as 5 batem entre si)"]
    end

    BI["Looker Studio\n(Razão de somas < 1 MiB)"]

    GCS --> B1 & B3
    B1 --> B2
    B1 --> S0
    B3 --> S4
    S0 --> S1 & S2 & S3
    S1 & S2 & S3 --> A1
    A1 -- "se falhar, trava a Gold" --> G1
    S4 --> G1
    G1 --> A2
    G1 --> BI
```

---

## 3. Índice dos módulos

| Módulo | Assunto |
|---|---|
| [`workflows.md`](workflows.md) | Cloud Workflows: validação da entrada, catch-up pelo watermark, two-phase commit, polling do job e do Dataform, `LOG_NONE` |
| [`scheduler.md`](scheduler.md) | Cloud Scheduler: cron, fuso, OAuth em vez de OIDC, pausar e retomar |
| [`ingestao-gcs.md`](ingestao-gcs.md) | Cloud Run Job e GCS: cópia fiel, `HEAD` com retry, idempotência, layout `dt=AAAA-MM-01` |
| [`dataform-bronze.md`](dataform-bronze.md) | Bronze: stored procedure mensal, contrato híbrido (11 críticas + 10 opcionais), `auditoria_schema_drift` |
| [`dataform-silver-gold.md`](dataform-silver-gold.md) | Silver e gold: `_stg_classificado`, dedup da Q5, quarentena, tabelas aditivas e as 9 assertions |
| [`iam.md`](iam.md) | Permissões: as 5 SAs + Dataform Service Agent, escopo de projeto × recurso, zero chave JSON e a conta do desenvolvedor |

> Concluídos: os 6 módulos acima e o diagrama interativo [`overview-diagrama.html`](overview-diagrama.html).

---

## 4. Quem faz o quê (identidades)

| Identidade | Roda | Pode | Não pode |
|---|---|---|---|
| `sa-scheduler-mateus` | Cloud Scheduler | disparar o Workflow (`workflows.invoker`) | mais nada |
| `sa-workflows-mateus` | Cloud Workflows | executar o Job com override, ler as execuções dele, compilar e invocar o Dataform (`dataform.editor` no repositório), `actAs` sobre ingestão e Dataform | ler o bucket ou o BigQuery |
| `sa-ingestao-mateus` | Cloud Run Job | ler e gravar no bucket de dados | acessar o BigQuery |
| `sa-dataform-mateus` | Dataform | ler o bucket, rodar jobs no BigQuery e escrever nos datasets `mateus_*` | alterar o bucket |
| `sa-cloudbuild-mateus` | Cloud Build | ler o bucket de fontes do build, publicar no Artifact Registry e atualizar o Job | ler o bucket de dados (por isso não usa `run.builder`) |
| Dataform Service Agent | motor do Dataform | personificar a `sa-dataform-mateus` (strict act-as) | qualquer acesso direto a dados |

Pendência única com o Admin: `roles/logging.logWriter` para a `sa-workflows-mateus` (por isso o `LOG_NONE`; ver [`workflows.md`](workflows.md#25-adaptação-em-lab-da-academy-log_none)).
