# IAM: permissões e contas de serviço

Módulo de estudo das identidades do pipeline no `lab-da-academy`. Fontes: `docs/legado/requisicao-iam-corporativo-v2.md` (o pedido feito ao Admin, por recurso), `docs/legado/requisicao-iam-corporativo.md` (a versão anterior, com as justificativas longas), `docs/guia/guia-dev-*.md` (o deploy validado) e `memoria/aprendizados.md`. Visão geral: [`overview.md`](overview.md).

> **Ideia central:** cada serviço roda com a **sua** identidade, que só enxerga o recurso de que precisa. Quem baixa da internet não vê o BigQuery; quem transforma não apaga o bruto; quem orquestra não lê dado nenhum.

> **Sobre "real":** o mapa abaixo é o que foi concedido pelo Admin e **validado em uso** (o pipeline rodou ponta a ponta em produção). Nesta sessão, a política de IAM de produção não foi lida (`gcloud` não foi executado); a conferência linha a linha contra a produção é a etapa de sincronização prevista em `memoria/estado.md`.

---

## 1. Princípios

| Princípio | Na prática |
|---|---|
| **Menor privilégio** | Um papel predefinido mínimo, **preso ao recurso** (bucket, dataset, repositório, Job, SA), sempre que a GCP permite |
| **Zero chave `.json`** | Nenhuma chave de SA é criada. Os serviços usam a identidade anexada; o desenvolvedor usa a própria conta ou *impersonation* (ADC com `--impersonate-service-account`) |
| **Zero papéis básicos** | Nenhum `Owner`, `Editor` ou `Viewer`: eles valem para o projeto inteiro e para quase todos os serviços |
| **Zero Compute Engine Default SA** | Ela costuma vir com `Editor` no projeto. Todo recurso tem uma SA própria declarada no deploy (`--service-account`) |
| **Uma SA por etapa** | Se uma vaza ou erra, o estrago fica restrito àquela etapa |

---

## 2. Escopo de projeto × escopo de recurso

Na tela **IAM** do projeto aparecem só os vínculos feitos **no projeto**. Os vínculos feitos **num recurso** ficam na política daquele recurso e só aparecem na aba *Permissões* dele (ou no Policy Analyzer).

| Escopo | Papéis | Por quê |
|---|---|---|
| **Projeto** (aparecem na tela global) | `logging.logWriter`, `bigquery.jobUser`, `workflows.invoker` | Não há escopo menor útil: um job do BigQuery e uma entrada de log pertencem ao projeto, e o Workflows não aceita vínculo por recurso pelo CLI |
| **Bucket** | `storage.objectUser`, `storage.objectViewer` | Cada SA enxerga só o bucket da sua etapa (dados ou build) |
| **Dataset** | `bigquery.dataEditor` | Só os 4 datasets `mateus_*`, e não o BigQuery inteiro do projeto, que é compartilhado |
| **Repositório do Artifact Registry** | `artifactregistry.writer` | Publicar só no `mateus-docker` |
| **Repositório Dataform** | `dataform.editor` | Compilar e invocar só o `nyc-taxi-dataform-mateus` |
| **Cloud Run Job** | `run.jobsExecutorWithOverrides`, `run.viewer`, `run.developer` | Executar, acompanhar ou atualizar só o `mateus-ingestao-yellow` |
| **Service Account** | `iam.serviceAccountUser`, `iam.serviceAccountTokenCreator` | Quem pode agir **como** aquela SA específica (`actAs`) |

Consequência para quem audita: **a tela de IAM do projeto mostra pouca coisa, e isso é o esperado.** Quase toda a permissão está nos recursos.

---

## 3. Mapa das identidades

```mermaid
flowchart LR
    SCH["sa-scheduler-mateus"] -->|"workflows.invoker"| WF["sa-workflows-mateus"]
    WF -->|"actAs + jobsExecutorWithOverrides"| ING["sa-ingestao-mateus"]
    WF -->|"actAs + dataform.editor"| DF["sa-dataform-mateus"]
    AG["Dataform Service Agent"] -->|"tokenCreator + serviceAccountUser"| DF
    CB["sa-cloudbuild-mateus"] -->|"actAs + run.developer"| ING
    ING -->|"objectUser"| RAW[("bucket -raw")]
    DF -->|"objectViewer"| RAW
    DF -->|"dataEditor"| BQ[("mateus_bronze/silver/gold/assertions")]
    CB -->|"artifactregistry.writer"| AR[("mateus-docker")]
    CB -->|"objectViewer"| BLD[("bucket -build")]
```

### 3.1 `sa-scheduler-mateus` (Cloud Scheduler)

| Papel | Escopo | Para quê |
|---|---|---|
| `roles/workflows.invoker` | Projeto | Criar execuções do Workflow, e só isso |

Usa token **OAuth**, porque a API de execuções do Workflows recusa OIDC com 401 ([`scheduler.md`](scheduler.md#2-autenticação-oauth-e-não-oidc)).

### 3.2 `sa-workflows-mateus` (Cloud Workflows)

| Papel | Escopo | Para quê |
|---|---|---|
| `roles/run.jobsExecutorWithOverrides` | Job `mateus-ingestao-yellow` | Executar o job **passando o período** por `containerOverrides` (o `run.invoker` não aceita override) |
| `roles/run.viewer` | Job `mateus-ingestao-yellow` | Acompanhar a execução por `executions.get`, sem `run.operations.get` no projeto (por isso o `skip_polling`, ver [`workflows.md`](workflows.md#23-execução-assíncrona-do-cloud-run-job--circuit-breaker)) |
| `roles/dataform.editor` | Repositório `nyc-taxi-dataform-mateus` | Compilar, invocar e ler/gravar o `watermark.json` no workspace `estado-scheduler` |
| `roles/iam.serviceAccountUser` | SAs `sa-ingestao-mateus` e `sa-dataform-mateus` | `actAs`: rodar o job como a ingestão e invocar o Dataform como a `sa-dataform` |
| ~~`roles/logging.logWriter`~~ | Projeto | **Pendente com o Admin** |

**Contorno da pendência:** sem `logging.logWriter`, um `sys.log` dá 403 e derruba a execução. O Workflow foi publicado com `--call-log-level=log-none` e com o sub-workflow `log_noop` no lugar das 5 chamadas `sys.log` ([`workflows.md`](workflows.md#25-adaptação-em-lab-da-academy-log_none)). O histórico de execuções e o resultado final continuam visíveis.

**Sem nenhum acesso** a bucket ou BigQuery: o Workflow só dá ordens.

### 3.3 `sa-ingestao-mateus` (Cloud Run Job)

| Papel | Escopo | Para quê |
|---|---|---|
| `roles/storage.objectUser` | Bucket `lab-da-academy-mateus-raw` | Conferir se o mês já existe (`objects.get`) e gravar o parquet (`objects.create`) |
| `roles/logging.logWriter` | Projeto | Logs JSON do container no Cloud Logging |

**Por que `objectCreator` não basta:** ele só tem `storage.objects.create`. A idempotência do job depende de `blob.exists()`, que faz um `objects.get`; com `objectCreator`, essa chamada daria 403 e o job não saberia se o mês já está no bucket. O `objectUser` tem leitura, criação e remoção de objetos, **sem** `setIamPolicy` (diferente do `objectAdmin`).

Ajuste futuro possível: como o código nunca sobrescreve nem apaga (ele pula o que existe), `objectViewer` + `objectCreator` no mesmo bucket bastaria e tiraria o `delete`.

**Sem acesso ao BigQuery.**

### 3.4 `sa-dataform-mateus` (Dataform) + Dataform Service Agent

| Identidade | Papel | Escopo | Para quê |
|---|---|---|---|
| `sa-dataform-mateus` | `roles/bigquery.jobUser` | Projeto | Submeter jobs de carga e consulta (não dá acesso a dado sozinho) |
| `sa-dataform-mateus` | `roles/bigquery.dataEditor` | Datasets `mateus_bronze`, `mateus_silver`, `mateus_gold`, `mateus_assertions` | Criar e atualizar tabelas, procedures e views só nesses 4 |
| `sa-dataform-mateus` | `roles/storage.objectViewer` | Bucket `lab-da-academy-mateus-raw` | Ler o parquet no `LOAD DATA` e o CSV das zonas (tabela externa), **sem poder alterar o bruto** |
| `service-<NUM>@gcp-sa-dataform.iam.gserviceaccount.com` (Service Agent) | `roles/iam.serviceAccountTokenCreator` + `roles/iam.serviceAccountUser` | SA `sa-dataform-mateus` | *Strict act-as*: o motor gerenciado do Dataform gera tokens da `sa-dataform` para rodar as queries como ela |

**Strict act-as, em uma frase:** o Dataform não roda SQL com a identidade dele mesmo. Ele precisa poder **se passar pela** `sa-dataform-mateus` (o Service Agent, com `tokenCreator`), e quem dispara a invocação também precisa de `actAs` sobre ela (a `sa-workflows-mateus`). Sem os dois, a invocação falha antes de qualquer query.

O Service Agent é criado pela GCP (`gcloud beta services identity create --service=dataform.googleapis.com`). Na tela de IAM, ele só aparece marcando "incluir concessões de papéis fornecidas pelo Google".

### 3.5 `sa-cloudbuild-mateus` (Cloud Build)

| Papel | Escopo | Para quê |
|---|---|---|
| `roles/storage.objectViewer` | Bucket `lab-da-academy-mateus-build` | Ler o pacote de código (`source/src.tgz`) enviado para o build |
| `roles/artifactregistry.writer` | Repositório `mateus-docker` | Publicar a imagem do job |
| `roles/logging.logWriter` | Projeto | Logs do build com `CLOUD_LOGGING_ONLY` (sem bucket de logs extra) |
| `roles/run.developer` | Job `mateus-ingestao-yellow` | Atualizar a imagem do job depois do build |
| `roles/iam.serviceAccountUser` | SA `sa-ingestao-mateus` | Manter a `sa-ingestao-mateus` anexada ao publicar a nova revisão |

**Por que não `roles/run.builder`:** é o papel "pronto" para builds do Cloud Run, mas, no projeto, ele traz `storage.objects.get` em **todos** os buckets, inclusive o de dados brutos. A combinação acima dá ao build só o que ele usa: ler o bucket de build e escrever no Artifact Registry.

### 3.6 Fora do mapa

A SA `mateus-pipeline@`, com escrita em `mateus_silver`, existe no projeto mas não faz parte deste desenho nem da documentação. O uso dela é uma **decisão em aberto** (`memoria/estado.md`): nenhum componente do pipeline roda sob ela.

---

## 4. Conta do desenvolvedor (`mateus.maciel@ipnet.cloud`)

Permissões concedidas no projeto `lab-da-academy`, **sem `setIamPolicy`**: o desenvolvedor não cria contas nem altera permissões. Além dos papéis da requisição v2, o Admin concedeu `roles/cloudscheduler.admin` (da requisição v1, no lugar de `jobRunner`) e papéis de descoberta/operação de Cloud Run, Artifact Registry, GCS e Dataform:

| Papel | Escopo | Uso |
|---|---|---|
| `roles/serviceusage.serviceUsageConsumer`, `roles/bigquery.jobUser`, `roles/cloudbuild.builds.editor`, `roles/workflows.editor`, `roles/cloudscheduler.admin`, `roles/run.developer`, `roles/artifactregistry.reader`, `roles/logging.viewer`, `roles/browser`, `Listar buckets`, `Listar repositórios Dataform` | Projeto | Usar APIs, rodar queries/dry-runs, disparar builds e deploys no Cloud Run, ler imagens no Artifact Registry, publicar/executar Workflows, gerenciar o cron no Scheduler, listar buckets/repositórios Dataform e ler logs |
| `roles/storage.objectUser` | Buckets de dados e de build | Enviar o pacote de build e inspecionar os parquets |
| `roles/artifactregistry.reader` | Repositório `mateus-docker` | Conferir as imagens |
| `roles/run.developer` | Job `mateus-ingestao-yellow` | Atualizar e executar o job |
| `roles/dataform.editor` | Repositório `nyc-taxi-dataform-mateus` | Publicar o código `.sqlx` |
| `roles/bigquery.dataEditor` | Datasets `mateus_*` | Validar as camadas e conectar o Looker Studio |
| `roles/iam.serviceAccountUser` | SAs do pipeline (menos a do Scheduler, que o Admin anexa) | Anexar cada SA ao seu serviço no deploy |

### 4.1 O 403 do `gcloud builds submit`

**Sintoma:** `gcloud builds submit` (e `gcloud run jobs deploy --source .`) falha com **403** no bucket de build, mesmo com `roles/storage.objectUser` nele.

**Causa:** antes de enviar o código, o `gcloud` confere o bucket de staging, o que exige `storage.buckets.get`. O `objectUser` só tem permissões de **objeto** (`storage.objects.*`), nenhuma de **bucket**.

**Contorno validado** (`docs/guia/guia-dev-linux.md`, seção 5):
1. `gcloud storage cp src.tgz gs://lab-da-academy-mateus-build/source/src.tgz`, que só precisa de `objects.create`;
2. `POST` na API REST do Cloud Build (`/v1/projects/<p>/locations/us-central1/builds`) com `storageSource` apontando para esse objeto, `serviceAccount` = `sa-cloudbuild-mateus` e `logging: CLOUD_LOGGING_ONLY`;
3. `gcloud run jobs deploy --image ...` com a imagem publicada no `mateus-docker`.

O build roda sob a `sa-cloudbuild-mateus`, e não sob a conta do desenvolvedor. Pedir `storage.buckets.get` ao Admin resolveria também, mas daria mais permissão do que o necessário.
