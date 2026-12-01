# Estado

- **Atualizado em:** 2026-12-01, branch `feat/ingestao-local` (**PR ainda não aberto**).
- **Fase atual:** etapa 4. **Passos 3, 4 (2022 no GCS), 5 (Cloud Run Job implantado), 6 (`LOAD DATA` 2022 no BigQuery) e casca do Dataform (repositório + `sa-dataform` + `smoke_2022_01` na `main` interna) concluídos** pelo usuário. Próximo: fechar PR da ingestão → **passo 7 (gabarito DuckDB local de 2022-01)** → **passo 8 e 9 (Dataform `silver`/`gold` + Stored Procedure mensal na `bronze`)** (`docs/roadmap.md`).

## Mudança de plano (decisão do usuário, 2026-12-01)
- **O Cloud Run Job só ingere.** O parquet vai para o bucket byte a byte como a TLC publica (o layout `raw/yellow/dt=AAAA-MM-01/` não mudou). `ingestion/contrato.py` e o `pyarrow` saíram (o pyarrow pode voltar no futuro, se o usuário pedir).
- **O contrato de tipos foi para o BigQuery.** A `bronze` virou tabela **nativa** carregada por `LOAD DATA`. Em 2022 os 12 meses têm o mesmo schema, então um único load basta (`sql/bronze_yellow_2022.sql`). Para 2021+ (passo 9): staging por mês + `INSERT … SELECT CAST`. Um segundo Cloud Run Job para o contrato só volta se esse SQL não der conta.
- **Mês ausente no site:**
  - Com período informado à mão: `HEAD` em todos os meses pendentes; se algum faltar (ou não der para conferir), `ERROR` com a lista e exit 1 **antes de baixar qualquer coisa**.
  - Na janela móvel: "ainda não publicado" vira `INFO` (exit 0), e "não deu para conferir" vira falha, mas não trava os outros meses.
- **Mês já no destino:** `INFO` e pula, sem consultar o site. Período parcial: só o que falta é baixado.

## Feito nesta sessão
- `download.py`: retry compartilhado (`_requisitar`) + `existe_na_origem` (HEAD). `job.py`: pendentes → HEAD → download, com o resumo `gravados/ja_existiam/nao_publicados/falhas`. `cli.py`: `exigir_publicados = --inicio informado`. O `eh_recente` saiu.
- **20 testes offline** (`docs/testes.md` atualizado). O `TlcFake` anota `(método, url)`, e `tlc.downloads()` mostra só os GETs.
- **Smokes reais (sem GCP):** 2026-11/12 → exit 1, nada gravado; 2022-01 gravado com 38.139.949 bytes (= `Content-Length`), e a 2ª execução pulou. A **imagem Docker** foi construída e rodada local: os mesmos dois resultados.
- `Dockerfile` (`python:3.12-slim` + uv 0.13.3, `uv sync --locked --no-dev`, `USER nobody`) e `.gcloudignore` em lista de permissão (só Dockerfile, pyproject, uv.lock, .python-version e `ingestion/`).
- `sql/bronze_yellow_2022.sql` (`LOAD DATA OVERWRITE bronze.yellow_viagens PARTITION BY dt ... WITH PARTITION COLUMNS (dt DATE)`, com o bucket como placeholder `{{GCS_BUCKET}}`). A **sintaxe não foi conferida na doc** (WebFetch bloqueado nesta sessão): o `--dry_run` do passo 6 valida. Fallback: `bq load --source_format=PARQUET --hive_partitioning_mode=CUSTOM`.
- Docs alinhados: `arquitetura.md` (seções 1, 4, 5, 6 e custo), `CLAUDE.md`, as rules `ingestion.md` e `bigquery-dataform.md`, `iam.md` (só o texto), `dataset.md` e `roadmap.md`.
- Revisão (agente genérico com as instruções do `code-reviewer`; o subagente do projeto não estava registrado na extensão do VS Code): sem crítico. Corrigidos: falha de HEAD na janela móvel não trava mais os outros meses, log separando `nao_publicados` e `nao_conferidos`, teste do ramo 5xx e as zonas na janela móvel.

## Próximo passo (baseline 2022; cada comando GCP pede autorização)
1. Commitar esta mudança (skill `commitar`) e abrir o PR de `feat/ingestao-local`. O CI precisa de `pass` explícito.
2. **Passo 4:** ADC impersonando a `sa-ingestao` → `uv run python -m ingestion --inicio 2022-01 --fim 2022-06 --destino gcs` (precisa de `GCS_BUCKET`).
3. **Passo 5:** `/deploy` (digitado pelo usuário) e execução com `--args=--inicio,2022-01,--fim,2022-12`: 6 meses "já existe" e 6 "gravado".
4. **Passo 6:** dry-run e depois o `LOAD DATA`. Conferir `COUNT(*)` por `dt` (2022-01 = 2.463.931) e o schema (19 colunas + `dt`).

## Pendências da ingestão
- **Refazer meses já gravados:** "pular se existe" não regrava quando a TLC republica um mês. Proposta: `--forcar` / `INGESTAO_FORCAR` ou comparar o ETag/`Content-Length` da origem.
- **Pré-checagem lenta para mês ausente:** cerca de 30 s por mês (5 tentativas com backoff). Dá para reduzir as tentativas do HEAD, se incomodar.
- **Janela móvel:** qualquer mês da janela de 5 ausente vira `INFO` (igual ao comportamento antigo do `eh_recente`). O revisor sugeriu tolerar só os 2–3 mais recentes. Decisão do usuário, ainda não tomada.
- **Upload no GCS:** definir `timeout`/`retry` explícitos em `DestinoGcs.enviar`. O `DestinoGcs` só é coberto pelo smoke.
- `INGESTAO_INICIO=""` (string vazia) no ambiente vira "período informado" e falha com exit 2. Isso só importa se o Workflow passar a variável vazia.
- Testes opcionais: retry em `httpx.TransportError` (rede caindo no meio do stream).

## Pendências fora da ingestão (retomar no passo indicado)
- **Mapa das zonas (shapefile):** entrou no planejamento (`docs/roadmap.md`, "Planejado: mapa das zonas"). O usuário pediu para **não criar nada** sobre isso por enquanto. Lookup e shapefile são estáticos (carga única).
- **`.env.example` (passo 0, bloqueia o passo 4):** ainda tem `BQ_DATASET` e faltam `JOB_SA`, `BUILD_SA`, `DATAFORM_REPO`, `WORKFLOW_NAME` e as variáveis da ingestão (`INGESTAO_INICIO`, `INGESTAO_FIM`, `INGESTAO_DESTINO`, `INGESTAO_RAIZ_LOCAL`, `GCS_BUCKET`). A leitura é bloqueada para o Claude (regra deny `Read(./.env.*)`), então o usuário aplica à mão.
- **Dataform, Contrato de Tipos e Orquestração Híbrida (decisão consolidada em 2026-12-01):**
  - **Git interno nativo da GCP** (sem GitHub remoto e sem Secret Manager): repositório já criado, testado sob `sa-dataform` (*Strict Act-As* validado com `smoke_2022_01`) e promovido para a branch interna `main` (`"gitCommitish": "main"`). Código-fonte também fica versionado localmente em `transformations/`.
  - **Stored Procedure mensal na `bronze` (Passo 9):** acionada por `operation` do Dataform para o intervalo `[data_inicio, data_fim]` — faz `LOAD DATA OVERWRITE` de 1 mês por vez em staging efêmera, lê `bronze.INFORMATION_SCHEMA.COLUMNS` e faz `DELETE` por `dt` + `INSERT … SELECT SAFE_CAST(...)` para o schema canônico.
  - **Cloud Workflows híbrido (`scheduling/pipeline.yaml`, Passo 11):** centraliza a janela `[data_inicio, data_fim]`. Se disparado vazio `{}` (Scheduler), chama o Job **sem overrides** (preservando `exigir_publicados=False` da janela móvel em `cli.py`) e passa a janela de 5 meses ao Dataform; se disparado manual `{"inicio", "fim"}` (backfill), injeta `INGESTAO_INICIO`/`INGESTAO_FIM` via `containerOverrides` no Job e repassa a mesma janela em `codeCompilationConfig.vars` ao Dataform, aguardando polling até `SUCCEEDED`. IAM da `sa-workflows` atualizado nos docs para `roles/run.jobsExecutorWithOverrides` + `roles/run.viewer` + `actAs` em `sa-ingestao` e `sa-dataform`.
  - **Assertions seguras em custo e bloqueantes:** `dependOnDependencyAssertions: true` nas tabelas da `gold`; assertions built-in apenas na `gold`, e `type: "assertion"` sempre filtrando `dt` na `bronze`/`silver` (proteção dos 50 GiB/dia).
  - **Looker Studio:** credencial do próprio desenvolvedor (sem `sa-bi-reader`). Especificação atualizada em `docs/requisicao-iam-corporativo.md`.
- **Etapa 2, antes da apresentação:** acesso do colega (cliente), só leitura ou revisão, e o hook `guard-iam.sh`.
- **Frequência do cron (passo 12):** semanal ou quinzenal.
- **Build/Deploy do Cloud Run Job (passo 5 → passo 14):** `gcloud run jobs deploy --source . --build-service-account` (GA e beta) não é reconhecida no `gcloud` do ambiente atual, e `gcloud builds submit --tag` falha com 403 no bucket padrão de logs (`*.cloudbuild-logs.googleusercontent.com`) porque `sa-cloudbuild` só tem `roles/logging.logWriter`. **Portanto, sempre será necessário usar um `cloudbuild-tmp.yaml` temporário (`options: { logging: CLOUD_LOGGING_ONLY }`) + `--gcs-source-staging-dir` + `gcloud run jobs deploy --image ...` até criarmos o `cloudbuild.yaml` definitivo (passo 14).**
- **Teste de ingestão no bucket (2026-12-01):** `2022-01` → `2022-12` já gravado em `gs://nyc-taxi-lab-dev-raw` rodando local com ADC impersonando `sa-ingestao` e `GOOGLE_CLOUD_PROJECT=nyc-taxi-lab-dev`.
- O commit do subagente `iam-reviewer` cita "Claude Code como implementador" no corpo. O usuário pode querer um amend.

## Máquina nova (o usuário trocou de computador em 2026-12-01)
- **Git:** só a conta `mateusFmaciel`, com o e-mail noreply (`git config --global user.email 356227373+mateusFmaciel@users.noreply.github.com`). Sem o `gh`, o push precisa de chave SSH ou HTTPS com token (PAT).
- **Python:** `uv sync` (3.12 + `uv.lock`). Prova: `uv run pytest` com 20 testes. **Docker** instalado (29.8).
- **gcloud (a partir do passo 4):** `docs/claude/iam-ambiente-simulado-dev.md`, com o perfil `eu-restrito` e o ADC impersonando a `sa-ingestao`.

## Armadilhas
- **Qualquer `gcloud`, `bq` ou `gsutil`, inclusive leitura, exige autorização explícita** (conta pessoal com cartão).
- Commits e PRs sem `Co-Authored-By` nem menção ao Claude (`.claude/rules/git.md`).
- Testes nunca usam rede: clientes fakes injetados e `DestinoLocal` em `tmp_path`.
- No Git Bash, `docker run`/`gcloud --args` com caminho `/tmp/...` precisam de `MSYS_NO_PATHCONV=1`.
