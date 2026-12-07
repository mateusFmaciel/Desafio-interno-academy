# Cloud Scheduler: gatilho cron e autenticação

Módulo de estudo do `mateus-pipeline-yellow-cron`. Código: [`scheduling/scheduler.sh`](../../scheduling/scheduler.sh). Quem ele dispara: [`workflows.md`](workflows.md). Visão geral: [`overview.md`](overview.md).

> **Ideia central:** o Scheduler é só um despertador. Ele não sabe de meses, datas nem watermark. Toda segunda ele manda `{}` ao Workflow, e o Workflow decide se há algo a fazer.

---

## 1. Papel e contrato

| Item | Valor |
|---|---|
| Job | `mateus-pipeline-yellow-cron` (`us-central1`) |
| Agenda | `0 6 * * 1`: segunda-feira, 06:00, fuso `America/Sao_Paulo` |
| Alvo | `POST https://workflowexecutions.googleapis.com/v1/projects/<projeto>/locations/us-central1/workflows/mateus-pipeline-yellow/executions` |
| Corpo | `{"argument": "{}"}` |
| Identidade | `sa-scheduler-mateus`, token **OAuth**, escopo `cloud-platform` |
| Estado atual | **pausado** (ativar só quando for usar) |

O corpo segue a API de execuções do Workflows: `argument` é a entrada do Workflow **serializada como texto JSON**. Por isso é `"{}"` (string), e não `{}`. O Workflow só aceita o mapa **vazio** como modo agendado (ver [`workflows.md`](workflows.md#21-validação-estrita-da-entrada-pipelineyaml-linhas-40146)).

**Sucesso para o Scheduler = execução criada.** A API responde assim que a execução começa, e não quando o pipeline termina. Se o Workflow falhar 20 minutos depois, o Scheduler continua registrando sucesso; a falha aparece no histórico de execuções do Workflow.

---

## 2. Autenticação: OAuth, e não OIDC

O Cloud Scheduler oferece dois tipos de token para um alvo HTTP:

| | `--oidc-service-account-email` | `--oauth-service-account-email` |
|---|---|---|
| Token | ID token (JWT com `audience`) | Access token OAuth 2.0 com escopo |
| Feito para | Serviços que **validam a identidade** do chamador: Cloud Run, Cloud Functions, endpoints próprios | **APIs do Google** em `*.googleapis.com` |
| Contra `workflowexecutions.googleapis.com` | **401** | funciona |

A API de execuções do Workflows é uma API do Google: ela autoriza por access token e confere no IAM se a identidade tem `workflows.executions.create`. Um ID token não é aceito como credencial ali, e a resposta é 401. Por isso o script usa `--oauth-service-account-email` com `--oauth-token-scope=https://www.googleapis.com/auth/cloud-platform` (l. 57–58). Quem define o que a SA pode fazer é o IAM, não o escopo.

**Permissão:** a `sa-scheduler-mateus` só tem `roles/workflows.invoker`, que permite criar execuções e mais nada. O binding é no projeto, porque o CLI do Workflows não oferece binding por recurso.

> O `docs/legado/requisicao-iam-corporativo.md` ainda descreve o gatilho como "OIDC" (seções 1 e 2.4). O que vale é o código: OAuth.

---

## 3. Armadilhas práticas do script

| Linha | O que faz | Por quê |
|---|---|---|
| 34–36, 56 | Corpo gravado num arquivo temporário e passado com `--message-body-from-file` | No Windows, o `gcloud.cmd` passa pelo `cmd.exe`, que estraga aspas e vírgulas de um `--message-body='{"argument": "{}"}'` na linha de comando |
| 40–47 | `--headers=Content-Type=application/json` (no `create`) ou `--update-headers=...` (no `update`) | Com corpo por arquivo, o Scheduler manda `application/octet-stream` por padrão, e a API do Workflows recusa |
| 41–47 | `describe` antes: se o job existe, `update`; senão, `create` | O script pode ser rodado de novo para mudar a agenda ou a SA, sem apagar o job. As flags de cabeçalho têm nomes diferentes nos dois comandos |
| 38 | `cygpath -w` no caminho do arquivo | No Git Bash, `/tmp/...` não existe para um programa Windows |
| 60–62 | `PAUSADO=1` pausa o job logo depois de criar ou atualizar | Recriar o job não pode religar o cron sem querer: em produção ele fica pausado |

Todos os nomes têm padrão de produção (l. 22–27) e podem ser sobrescritos por variável de ambiente (`WORKFLOW_NAME`, `SCHEDULER_JOB`, `SCHEDULER_SA`, `SCHEDULER_CRON`).

---

## 4. Trade-offs

| Escolha | Ganho | Custo |
|---|---|---|
| Semanal (segunda, 06:00) | Um mês novo da TLC entra em até 7 dias; poucas execuções | Até uma semana de atraso a mais sobre a publicação |
| 06:00 de Brasília | A cota de 10 GiB/dia do BigQuery zera às 05:00 de Brasília: a execução pega a cota cheia, e uma falha aparece no começo da semana útil | — |
| Corpo fixo `{}` | Uma só fonte de verdade para o período (o Workflow, pelo watermark) | O Scheduler não serve para backfill: isso é execução manual do Workflow |
| Sem retry configurado no Scheduler | Nada a mais | Se a criação da execução falhar (raro), aquela semana não roda; a próxima recupera o lote inteiro pelo watermark |
