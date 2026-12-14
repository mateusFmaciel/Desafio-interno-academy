# Cloud Workflows: o orquestrador do pipeline

Módulo de estudo do Workflow `mateus-pipeline-yellow`. Código: [`scheduling/pipeline.yaml`](../../scheduling/pipeline.yaml). Deploy: [`scheduling/workflow.sh`](../../scheduling/workflow.sh). Decisão de arquitetura: `docs/claude/arquitetura.md`, seção 7. Visão geral: [`overview.md`](overview.md).

> **Ideia central:** o Workflow é o **dono do período**. Ele decide quais meses processar, manda o job e o Dataform trabalharem nesse intervalo e só então registra o progresso. Ele nunca lê nem escreve dado: só dá ordens e espera respostas.

---

## 1. O que ele resolve

### 1.1 Por que um orquestrador híbrido (agendado + manual)

O mesmo pipeline atende dois usos diferentes:

| | **Agendado** (`{}`) | **Manual** (`{"inicio", "fim", "branch"}`) |
|---|---|---|
| Quem dispara | Cloud Scheduler, toda segunda às 6h | Uma pessoa, pelo `gcloud workflows run` |
| Para quê | Pegar os meses que a TLC publicou desde a última vez (*catch-up*) | Backfill de um intervalo, reprocessamento ou teste |
| Quem escolhe o período | O próprio Workflow, pelo `watermark.json` + `GET` de 1 byte na TLC | Quem chamou |
| Mexe no watermark? | Sim, só no fim e só com sucesso | **Nunca** |
| Limite por execução | 6 meses | 12 meses |

Um código só para os dois evita duas versões da mesma lógica (job, compilação, invocação, polling) que poderiam divergir. A separação está toda na resolução do período (passo 2.1); do passo 2.3 em diante, o caminho é idêntico.

### 1.2 Por que Cloud Workflows e não Cloud Composer (Airflow)

| | Cloud Workflows | Cloud Composer |
|---|---|---|
| Infra | Serverless, nada ligado entre execuções | Ambiente com GKE + banco + webserver ligados 24/7 |
| Custo ocioso | **US$ 0**. Cobra por passo executado; esperar (`sys.sleep`) não gasta computação | Centenas de dólares por mês, mesmo sem rodar nenhuma DAG |
| Nosso volume | Uma execução por semana, poucos minutos | Seria um cluster inteiro para isso |
| Quando o Composer ganha | — | Centenas de DAGs, dependências entre times, sensores, ecossistema de operadores Airflow |

Para um pipeline com **3 chamadas** (job, compilar Dataform, invocar Dataform) rodando uma vez por semana, o Composer seria pagar um cluster 24/7 para usar alguns minutos. O Workflows chama as APIs da GCP direto (conectores e `http.post` com OAuth), com `try/retry` nativo, e não exige servidor.

---

## 2. Fluxo passo a passo no código

```mermaid
flowchart TD
    A["Entrada recebida"] --> V{"Qual o tipo de pedido?"}

    V -- "Vazio {} (Scheduler)" --> AG["Modo Agendado: lê watermark.json\n(ou WATERMARK_INICIAL)"]
    V -- "Com início e fim (Manual)" --> MN["Modo Manual: valida datas\n(≥ 2011-01 e ≤ 12 meses)"]
    V -- "Formato inválido / chave errada" --> X1["Erro: entrada recusada\n(não mexe no watermark)"]

    AG --> HD["Confere na TLC (GET de 1 byte) mês a mês\n(até 6 meses; para no 1º ausente)"]
    HD --> Q{"Há mês novo\npublicado?"}
    Q -- "Não" --> FIM0["Encerra sem custo\n(0 s de Job · 0 B no BigQuery)"]
    Q -- "Sim" --> JOB

    MN --> JOB["1. Cloud Run Job\n(baixa Parquets novos para o GCS)"]
    JOB --> JQ{"Job concluiu\ncom sucesso?"}
    JQ -- "Não" --> XJ["Falha aqui: Dataform não roda\n(Circuit Breaker)"]
    JQ -- "Sim" --> CP["2. Dataform: compila e roda\n(Bronze → Silver → Gold + Assertions)"]

    CP --> PD{"Dataform\nconcluiu?"}
    PD -- "Falhou" --> XD["Falha com o erro exato\n(watermark não avança)"]
    PD -- "Sucesso" --> WM{"Veio do modo\nAgendado?"}

    WM -- "Sim" --> GW["Atualiza watermark.json\npara o último mês carregado"]
    WM -- "Não (Manual)" --> OK["Fim: processado\n(watermark preservado)"]
    GW --> OK
```

### 2.1 Validação estrita da entrada (`pipeline.yaml`, linhas 40–146)

A regra é: **nada ambíguo cai no modo agendado**, porque é o único que mexe no watermark.

1. **Sem argumento vira `{}`** (`entrada_padrao`, l. 40–44): `gcloud workflows run` sem `--data` manda `null`.
2. **Precisa ser um mapa** (`entrada_e_mapa`, l. 45–48): `get_type(entrada) != "map"` levanta erro. Uma lista ou um texto não passam.
3. **Agendado só com mapa estritamente vazio** (l. 54): `len(entrada) == 0`. Se alguém mandar `{"data_inicio": "2026-01"}` (nome errado), não é tratado como agendado: cai no `condition: true` final (l. 145–146) e falha. Sem essa regra, um typo poderia rodar o catch-up e avançar o watermark sem querer.
4. **Manual: só `inicio`, `fim` e `branch`** (l. 66–146):
   - **Chaves conhecidas** (l. 69–80): conta 2 (ou 3 com `branch`) e compara com `len(entrada)`. `"brach"` vira erro, em vez de ser ignorado e compilar a `main` por engano.
   - **Tipos antes da regex** (l. 83–92): `inicio` e `fim` precisam ser texto. A ordem importa: o `switch` avalia as condições em sequência, então a regex nunca recebe um número.
   - **Formato `AAAA-MM`** (l. 95) com mês de `01` a `12`.
   - **Início depois do fim** (l. 98): o Workflows não compara texto com `>`, então `"2026-09"` vira o número `202609`.
   - **Bloqueio `< 2011-01`** (l. 101–102): 2009–2010 têm outro schema (sem `LocationID`) e ficam em `raw/yellow_legacy/`; a bronze ainda não aceita. É a trava da V3.
   - **Teto de 12 meses** (l. 104–117): calcula o índice de cada mês (`ano * 12 + mês - 1`, sub-workflow `indice_do_mes`, l. 552–556) e recusa intervalos maiores, com a mensagem "divida o backfill". Protege a cota de 10 GiB/dia de um `inicio: 2011-01, fim: 2026-09` acidental.
   - **`branch` opcional** (l. 118–139): padrão `main`; só aceita `[A-Za-z0-9._/-]`. Fora da `main`, registra um `WARNING`, porque executa código não mergeado sob a `sa-dataform`.

### 2.2 Catch-up pelo watermark (modo agendado)

**Onde fica o estado.** `watermark.json` com `{"ultimo_mes": "AAAA-MM"}`, num workspace chamado `estado-scheduler` **dentro do próprio repositório Dataform**. A `sa-workflows` já tem `roles/dataform.editor` no repositório (para compilar e invocar), e esse papel também permite ler e escrever arquivos de workspace. Resultado: **nenhum IAM novo** para guardar o estado.

**Leitura** (`ler_watermark`, l. 396–521):

1. `GET` no workspace. Se der 404, cria (`POST /workspaces?workspaceId=estado-scheduler`). Um 409 (outra execução criou ao mesmo tempo) conta como sucesso (l. 441–448).
2. Lista o diretório (`:queryDirectoryContents`) e procura `watermark.json` (l. 449–478). A existência é decidida pela listagem, que responde 200, e não pelo código de erro do `readFile` para arquivo ausente, que não é um contrato garantido da API.
3. Se existe, lê (`:readFile`), decodifica base64 e JSON (l. 479–498). Se não existe, vale `WATERMARK_INICIAL`, variável do deploy (`2026-09` em produção, `scheduling/workflow.sh` l. 25).
4. Valida: precisa ser texto `AAAA-MM` e não pode estar antes de `2010-12` (l. 499–511), senão o próximo mês buscado seria do legado.

**Quais meses procurar** (`meses_novos`, l. 277–345):

- Do `ultimo_mes + 1` até o **mês anterior ao atual** em UTC (l. 292–296). O mês corrente nunca está publicado.
- **No máximo 6 meses por lote** (l. 302–306): se o pipeline ficou parado um ano, ele recupera em execuções sucessivas, sem estourar a cota num dia só.
- Para no **primeiro mês ainda não publicado** (l. 325–328). A TLC publica em ordem, então o lote é sempre contíguo: `[inicio, fim]` sem buracos.

**`GET` de 1 byte na TLC com retry** (`mes_publicado` + `repetir_conferencia`):

- Um `GET` com `Range: bytes=0-0` (e `User-Agent: Mozilla/5.0`) no parquet do CloudFront: responde `206` em ~0,5 s e confere sem baixar. **Não é `HEAD`:** no Cloud Workflows, o `HEAD` ao CloudFront da TLC falha com `SystemError: an internal I/O error has occurred` (reproduzido na GCP). `200`/`206` = publicado, porque o `http.request` só levanta erro em `>= 400`.
- **Repete** (até 3 vezes, backoff de 2 s a 8 s) em erro de rede (sem `code`), **403**, **429** e **5xx**. O 403 entra porque o CloudFront da TLC responde 403 também para rate limit, não só para arquivo inexistente.
- Depois das tentativas: **403/404 = ainda não publicado** (`false`, encerra a varredura); qualquer outro erro **falha o Workflow**, em vez de concluir "não há mês novo" por engano.

**Curto-circuito FinOps** (`curto_circuito`, l. 148–163): se `quantidade == 0`, o Workflow termina em `SUCCEEDED` com `status: "sem_meses_novos"`, **antes** do job e do Dataform. Custo da semana sem mês novo: alguns passos do Workflows e alguns `GET` de 1 byte. **0 s de container e 0 B no BigQuery.**

**Two-phase commit** (`avancar_watermark`, l. 253–261, e `gravar_watermark`, l. 524–549):

- Fase 1: processa tudo (job + Dataform).
- Fase 2: **só grava o watermark se o Dataform terminou em `SUCCEEDED`**. O `aguardar_dataform` levanta erro em `FAILED` ou `CANCELLED`, então uma falha nunca chega à linha 253.
- Consequência: se o job ou qualquer camada falhar, o ponteiro fica onde estava, e a próxima segunda tenta **o mesmo lote**. Como job e Dataform são idempotentes (o job pula o que já está no bucket; o Dataform reescreve só as partições da janela), repetir é seguro.
- Só o agendado grava (`condition: ${modo == "agendado"}`).

### 2.3 Execução assíncrona do Cloud Run Job + *circuit breaker*

**Montagem** (`montar_execucao`, l. 164–178): o período vai para o container como `INGESTAO_INICIO` e `INGESTAO_FIM` via `containerOverrides`. Por isso a `sa-workflows` usa `roles/run.jobsExecutorWithOverrides` (e não só `run.invoker`).

**Disparo sem polling do conector** (`executar_job`, l. 192–201):

```yaml
call: googleapis.run.v2.projects.locations.jobs.run
args:
  connector_params:
    skip_polling: true
```

- Sem `skip_polling`, o conector esperaria pela *long-running operation* chamando `operations.get`, que exige `run.operations.get` **no projeto**.
- A `sa-workflows` tem `run.viewer` **só no Job**. Com `skip_polling: true`, o conector devolve na hora o nome da execução (`operacao_job.metadata.name`), e o Workflow consulta `jobs.executions.get`, que a permissão no nível do Job já cobre.
- Ou seja: trocamos o polling automático por um polling nosso para **não precisar de um papel no projeto inteiro**. É menor privilégio aplicado.

**Polling** (`aguardar_execucao_job`, l. 576–609): a cada 30 s, até 240 vezes (2 h). Terminou quando aparece `completionTime`; sucesso quando `default(map.get(estado, "succeededCount"), 0) >= estado.taskCount` (quando 0 tasks terminam com sucesso, o proto3 omite `succeededCount`).

**Circuit breaker antes do Dataform** (l. 189 e 608–609): não há `except` em volta do job. Se a execução falhar, o sub-workflow levanta erro, o Workflow falha **ali** e o Dataform **não roda**. Exemplo do Cenário C da apresentação: `{"inicio": "2026-12", "fim": "2026-12"}` (mês ainda não publicado). O job confere com `HEAD`, não acha, sai com exit 1 antes de baixar qualquer coisa, e o Workflow para. **0 B no BigQuery**, nenhuma tabela tocada.

### 2.4 Compilação dinâmica e polling do Dataform

**Compilação** (`compilar_dataform`, l. 208–227): `POST .../compilationResults` com

| Campo | Valor | Por quê |
|---|---|---|
| `gitCommitish` | `branch` (padrão `main`) | Permite testar uma branch do repositório Dataform sem publicar na `main` |
| `defaultDatabase` | o projeto do próprio Workflow | O mesmo código serve dev e `lab-da-academy`, qualquer que seja o `defaultProject` no `workflow_settings.yaml` |
| `vars.data_inicio`, `vars.data_fim` | `AAAA-MM-01` | A janela que a bronze carrega e que silver e gold reescrevem |
| `vars.gcs_bucket` | variável `GCS_BUCKET` | De onde a bronze faz o `LOAD DATA` |
| `vars.ignorar_ausentes` | sempre `"false"` | Modo estrito: os dois modos só chegam aqui com meses conferidos |

`conferir_compilacao` (l. 228–231): se a resposta tem `compilationErrors`, falha com a lista de erros, antes de invocar.

**Invocação** (`invocar_dataform`, l. 232–245): `POST .../workflowInvocations` com `serviceAccount: DATAFORM_SA` e `includedTags: ["bronze", "silver", "gold"]`. As 21 ações da V2 rodam sob a `sa-dataform`, não sob a `sa-workflows`.

**Polling com backoff** (`aguardar_dataform`, l. 612–681): espera 15 s, dobra até 120 s, limite de ~2 h (7.200 s).

**Por que `map.get(resposta.body, "state")` e `map.get(acao, "state")`** (l. 630–633 e 677): a API usa proto3, que **omite do JSON um enum com valor 0** (`STATE_UNSPECIFIED` na invocação e `PENDING` nas ações a jusante quando uma anterior falha). Sem `map.get`, `resposta.body.state` ou `acao.state` levantariam `KeyError` e engoliriam a mensagem real do erro. `map.get` devolve `null`, mantendo o polling ou o diagnóstico íntegros.

**Diagnóstico na falha** (l. 652–681): em `FAILED`/`CANCELLED`, consulta as ações (`:query`) e monta a mensagem de erro com `nome_da_acao: failureReason` de cada ação que falhou. Quem olha a execução vê direto qual assertion ou tabela quebrou.

### 2.5 Adaptação em `lab-da-academy` (`LOG_NONE`)

O Workflow tem 5 pontos de log: `período resolvido`, `watermark lido` (com a origem), `sem_meses_novos`, `watermark avançado` e o `WARNING` de branch fora da `main`.

No `lab-da-academy`, a `sa-workflows-mateus` **não tem `roles/logging.logWriter`**. Um `sys.log` daria 403 e derrubaria a execução. A adaptação:

- As 5 chamadas usam `call: log_noop` (l. 683–693), um sub-workflow com os **mesmos parâmetros** do `sys.log` (`severity`, `json`) que só devolve `true`. A mensagem é descartada e o pipeline segue.
- O deploy usa `--call-log-level=log-none` (`workflow.sh`, l. 53).
- O que **continua visível** sem o papel: o histórico de execuções no console, o estado final, o `return` (`status`, `modo`, período, execução do job, invocação do Dataform) e a mensagem de erro de uma falha. O que se perde é a trilha intermediária no Cloud Logging.
- Reverter é mecânico: trocar `log_noop` por `sys.log`, apagar o bloco e voltar a `--call-log-level=log-errors-only`.

---

## 3. Trade-offs

| Escolha | Ganho | Custo / risco | Mitigação |
|---|---|---|---|
| Watermark num workspace do Dataform | Zero IAM novo, zero recurso novo | Estado volátil: "discard changes" ou apagar o workspace volta ao `WATERMARK_INICIAL` | O inicial é conservador, e reprocessar é idempotente (no pior caso, retrabalho, não dado errado) |
| Lote de até 6 meses (agendado) | Cota diária protegida | Atraso longo leva várias semanas para recuperar | Backfill manual de até 12 meses |
| Polling próprio do job | Sem `run.operations.get` no projeto | Mais código e passos | Sub-workflow único e testado no emulador |
| Sem `except` no job | Falha cedo, Dataform não roda sobre dado incompleto | Um erro transitório do job derruba a semana | O watermark não avança, então a próxima execução repete |
| Entrada estrita | Typo não vira catch-up | Menos "tolerante" | Mensagens de erro dizem o formato certo |
| `LOG_NONE` | Funciona sem esperar o Admin | Sem trilha intermediária no Logging | Histórico de execuções + `return` detalhado |
