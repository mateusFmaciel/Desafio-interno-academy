# Aprendizados

Formato: `AAAA-MM-DD · funcionou | evitar · lição`. Lição que se repetir 2 vezes vira regra em `.claude/rules/`.

- 2026-11-30 · evitar · Ler os parquets da TLC com muitos range-requests seguidos (DuckDB httpfs) gera 403 do CloudFront. Faça retry com backoff e pouco paralelismo.
- 2026-11-30 · evitar · Hook que procura um texto no comando (ex.: `bq query`) precisa ancorar na posição de comando (início de linha ou depois de ; & |). Sem isso, ele bloqueia mensagens de commit que citam o texto.
- 2026-11-30 · evitar · Tabela externa Parquet única sobre arquivos crus da TLC quebra no leitor C++ do BigQuery (`INT64` vs `DOUBLE` e `Airport_fee` vs `airport_fee`). (Atualizado em 2026-12-01: o usuário preferiu o job só ingerir; a `bronze` virou nativa por `LOAD DATA`, com o contrato de tipos no SQL.)
- 2026-11-30 · evitar · Usar apenas `roles/run.invoker` no Cloud Workflows para Cloud Run Jobs: falta `run.executions.get` para aguardar conclusão (use `run.invoker` + `run.viewer` no Job, ou `run.developer` se houver overrides, além de `iam.serviceAccountUser` na SA do Job).
- 2026-11-30 · evitar · Aplicar IAM ao Dataform Service Agent logo após ativar a API sem rodar `gcloud beta services identity create --service=dataform.googleapis.com` (a conta pode ainda não estar provisionada).
- 2026-11-30 · funcionou · Autenticar dev local com `gcloud auth application-default login --impersonate-service-account=sa-ingestao@...` elimina chaves JSON e já testa permissões mínimas reais antes do deploy.
- 2026-11-30 · evitar · Dar `roles/run.builder` em nível de Projeto para a `sa-cloudbuild` vaza leitura (`storage.objects.get`) em todos os buckets do projeto; use apenas `logging.logWriter` (projeto) + `storage.objectViewer` (bucket `run-sources-*`) + `artifactregistry.writer` (repo Docker).
- 2026-12-01 · evitar · Dar merge num PR por "nenhum check falhou". Um PR aberto antes do `ci.yml` existir na `main` fica sem check nenhum. Exija `pass` explícito, ou rode o CI de novo (`gh workflow run` / novo push) antes do merge.
- 2026-12-01 · funcionou · Ao rodar Python local com ADC `--impersonate-service-account`, exportar `GOOGLE_CLOUD_PROJECT=nyc-taxi-lab-dev` (o `storage.Client()` não lê o projeto do `gcloud config`).
- 2026-12-01 · evitar · Usar `gcloud run jobs deploy --source . --build-service-account` (flag não reconhecida no CLI local) ou `gcloud builds submit --tag` sem config (tenta gravar logs no bucket padrão `*.cloudbuild-logs.googleusercontent.com` e dá 403). Use `cloudbuild-tmp.yaml` com `options: { logging: CLOUD_LOGGING_ONLY }` e `--gcs-source-staging-dir` + `gcloud run jobs deploy --image` até o `cloudbuild.yaml` definitivo (Passo 14).
- 2026-12-01 · evitar · `docker run ... --raiz-local /tmp/x` no Git Bash do Windows: o MSYS converte `/tmp/x` em `C:/...` e, dentro do container, vira caminho relativo em `/app` (PermissionError com `USER nobody`). Use `MSYS_NO_PATHCONV=1`. O mesmo vale para caminhos em `gcloud ... --args`.
- 2026-12-01 · funcionou · Pré-checar o período com `HEAD` na TLC antes de baixar: um mês inexistente falha o job sem deixar metade dos dados no bucket.
