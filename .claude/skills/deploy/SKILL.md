---
name: deploy
description: Faz o deploy do job de ingestão (Cloud Run Job) na GCP e verifica de ponta a ponta. Só roda quando o usuário digita /deploy.
argument-hint: "[mes-de-teste AAAA-MM, padrão 2022-01]"
disable-model-invocation: true
---

# Deploy do job de ingestão

Variáveis em `.env` (veja `.env.example`): `GCP_PROJECT`, `GCP_REGION`, `GCS_BUCKET`, `JOB_NAME`, `JOB_SA`, `BUILD_SA`. O mês de teste é o argumento recebido, ou `2022-01` se não houver.
Rode no perfil `gcloud` `eu-restrito` (`docs/claude/iam-ambiente-simulado-dev.md`). A infraestrutura base já existe: não crie recursos além do job.

## 1. Pré-checagem (pare se algo falhar)
- `git status`: avise se houver mudanças não commitadas.
- `uv run pytest`, `uv run ruff check .` e `uv run ruff format --check .`
- `gcloud config get-value project` precisa ser igual a `$GCP_PROJECT`.
- Se esta for a primeira vez ou houver mudança em IAM ou segredos, sugira rodar `/security-review` antes.

## 2. Mostrar o plano e pedir confirmação
Liste os comandos exatos que vão rodar e os recursos afetados, e **espere o "ok" do usuário**.

## 3. Deploy
```bash
gcloud run jobs deploy "$JOB_NAME" --source . --region "$GCP_REGION" \
  --service-account "$JOB_SA" \
  --build-service-account "$BUILD_SA" \
  --set-env-vars GCS_BUCKET="$GCS_BUCKET" \
  --tasks 1 --max-retries 1
```
Se houver `cloudbuild.yaml`, use o `gcloud builds submit` no lugar do comando acima.
**Até existir o `cloudbuild.yaml` (passo 14), o comando acima não funciona neste ambiente:** use o contorno descrito em "Lições aprendidas".

## 4. Smoke test
```bash
gcloud run jobs execute "$JOB_NAME" --region "$GCP_REGION" "--args=--inicio=<mes>,--fim=<mes>" --wait
gcloud logging read "resource.type=cloud_run_job AND resource.labels.job_name=$JOB_NAME" --limit 30 --freshness 15m
gcloud storage ls -l "gs://$GCS_BUCKET/raw/yellow/dt=<AAAA>-<MM>-01/"
```

## 5. Relatório
Inclua: a revisão (imagem) implantada, o status da execução, o objeto e o tamanho no GCS, e os erros encontrados no log. Atualize o `docs/roadmap.md`.
No **primeiro** deploy, lembre o usuário (perfil `admin-pessoal`) de aplicar o binding da `sa-workflows` no job e a cleanup policy de 2 imagens no Artifact Registry (`docs/claude/iam-comandos-producao.md`, seção 4.5).

## Lições aprendidas
(atualize depois de cada deploy)
- 2026-12-02 · `--args` do `gcloud run jobs execute` recusa item repetido (`"2023-02" cannot be specified multiple times`) quando início = fim: use `--inicio=<mes>,--fim=<mes>`, entre aspas (o `gcloud.cmd` passa pelo `cmd.exe`, que quebra na vírgula).
- 2026-12-01 · primeiro deploy (feito pelo usuário):
  - `gcloud run jobs deploy --source . --build-service-account` não é reconhecida pelo `gcloud` do ambiente (nem na GA, nem no beta).
  - `gcloud builds submit --tag` falha com 403 no bucket padrão de logs (`*.cloudbuild-logs.googleusercontent.com`), porque a `sa-cloudbuild` só tem `roles/logging.logWriter`.
  - **Contorno:** um `cloudbuild-tmp.yaml` temporário com `options: { logging: CLOUD_LOGGING_ONLY }` + `gcloud builds submit --gcs-source-staging-dir ...`. Depois, `gcloud run jobs deploy --image ...`. Apague o yaml temporário depois e não o commite: o definitivo é o `cloudbuild.yaml` do passo 14.
