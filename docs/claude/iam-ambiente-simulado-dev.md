# Ambiente Simulado de Desenvolvimento (`sa-dev-simulacao` & Testes Mock)

Documento de contexto para o **Claude Code** e para testes locais. Explica como o projeto pessoal (`nyc-taxi-lab-dev`) foi configurado para **desligar os superpoderes de `Owner`** no terminal, simulando exatamente um usuário desenvolvedor restrito na empresa e validando permissões sem usar chaves `.json`.

---

## 1. Como a Simulação Funciona

Foram configurados dois perfis (`configurations`) no `gcloud`:

| Perfil `gcloud` | Identidade Efetiva | Quando usar |
|---|---|---|
| **`eu-restrito`** *(ativo por padrão)* | Impersona `sa-dev-simulacao@nyc-taxi-lab-dev.iam.gserviceaccount.com` | **100% do desenvolvimento, queries e `/deploy`.** Qualquer permissão faltante falha com `403` na hora, igual ocorreria na conta real da empresa. |
| **`admin-pessoal`** | Conta pessoal (`Owner` do projeto) | **Apenas** quando for necessário aprovar/ajustar um binding de IAM (simulando o time de TI/Infra da empresa). |

Para **código Python rodando localmente** (`uv run python -m ingestion ...`), o Application Default Credentials (ADC) usa impersonation direto na conta do container (`sa-ingestao`), testando em tempo local exatamente as permissões que o Cloud Run Job terá na nuvem:

```bash
gcloud auth application-default login \
  --impersonate-service-account="sa-ingestao@nyc-taxi-lab-dev.iam.gserviceaccount.com"
```

> **Renovação automática:** tanto `auth/impersonate_service_account` no `gcloud`/`bq` quanto o ADC `--impersonate-service-account` no Python geram tokens temporários de 1h que **são renovados automaticamente** a cada chamada, sem precisar relogar a cada hora e sem nenhum arquivo de chave privada de Service Account no disco.

---

## 2. Comandos Usados para Criar e Permissionar a `sa-dev-simulacao`

Executados uma única vez no perfil `admin-pessoal`:

```bash
P="nyc-taxi-lab-dev"
DEV="sa-dev-simulacao@${P}.iam.gserviceaccount.com"
USER_EMAIL="<SEU_EMAIL_GOOGLE>"

# 1. Criação da 6ª Service Account (aguardar 60s após criar as 5 SAs do pipeline p/ evitar rate limit 429)
gcloud iam service-accounts create sa-dev-simulacao --display-name="Simulacao Usuario Desenvolvedor"

# 2. Papéis em nível de Projeto (sem roles/*.admin com setIamPolicy e sem Editor/Owner)
for role in \
  roles/serviceusage.serviceUsageConsumer \
  roles/run.developer \
  roles/run.sourceDeveloper \
  roles/workflows.editor \
  roles/cloudscheduler.admin \
  roles/dataform.editor \
  roles/bigquery.jobUser \
  roles/logging.viewer; do
  gcloud projects add-iam-policy-binding "$P" \
    --member="serviceAccount:${DEV}" \
    --role="$role"
done

# 3. Acesso aos 2 buckets (objectUser = sem setIamPolicy) e leitura no Artifact Registry
for bkt in "${P}-raw" "run-sources-${P}-us-central1"; do
  gcloud storage buckets add-iam-policy-binding "gs://${bkt}" \
    --member="serviceAccount:${DEV}" \
    --role="roles/storage.objectUser"
done

gcloud artifacts repositories add-iam-policy-binding cloud-run-source-deploy \
  --location=us-central1 \
  --member="serviceAccount:${DEV}" \
  --role="roles/artifactregistry.reader"

# 4. Acesso de edição nos 4 datasets do BigQuery
for ds in bronze silver gold dataform_assertions; do
  bq query --project_id="$P" --use_legacy_sql=false \
    "GRANT \`roles/bigquery.dataEditor\` ON SCHEMA \`${P}.${ds}\` TO \"serviceAccount:${DEV}\";"
done

# 5. Permissão de anexar (actAs) as 5 SAs do pipeline durante os comandos de deploy
for sa in sa-ingestao sa-dataform sa-workflows sa-scheduler sa-cloudbuild; do
  gcloud iam service-accounts add-iam-policy-binding "${sa}@${P}.iam.gserviceaccount.com" \
    --member="serviceAccount:${DEV}" \
    --role="roles/iam.serviceAccountUser"
done

# 6. Autoriza o usuário humano a gerar tokens temporários (impersonar) sa-dev-simulacao e sa-ingestao
for sa in sa-dev-simulacao sa-ingestao; do
  gcloud iam service-accounts add-iam-policy-binding "${sa}@${P}.iam.gserviceaccount.com" \
    --member="user:${USER_EMAIL}" \
    --role="roles/iam.serviceAccountTokenCreator"
done
```

---

## 3. Criação do Perfil `eu-restrito` e Comandos de Alternância

```bash
gcloud config configurations create eu-restrito
gcloud config set project nyc-taxi-lab-dev
gcloud config set account "$USER_EMAIL"
gcloud config set run/region us-central1
gcloud config set auth/impersonate_service_account "sa-dev-simulacao@nyc-taxi-lab-dev.iam.gserviceaccount.com"
```

Comandos rápidos para alternar quando necessário:
- **Modo Desenvolvedor Restrito (padrão de trabalho):** `gcloud config configurations activate eu-restrito`
- **Modo Admin TI (apenas para alterar IAM):** `gcloud config configurations activate admin-pessoal`

> **Atenção no comando de deploy `--source` com conta customizada de build:**
> Ao rodar `gcloud run jobs deploy` sob `eu-restrito`, a flag `--build-service-account` exige o caminho completo do recurso:
> `--build-service-account="projects/nyc-taxi-lab-dev/serviceAccounts/sa-cloudbuild@nyc-taxi-lab-dev.iam.gserviceaccount.com"`

---

## 4. Testes Mock Executados e Validados (2026-11-30)

Todos os 4 testes abaixo foram executados e confirmados no projeto `nyc-taxi-lab-dev`:

```bash
P="nyc-taxi-lab-dev"
DEV="sa-dev-simulacao@${P}.iam.gserviceaccount.com"
ING="sa-ingestao@${P}.iam.gserviceaccount.com"

# TESTE 1 (Positivo — sa-dev-simulacao): listar bucket de dados -> PASSOU
gcloud storage ls "gs://${P}-raw"

# TESTE 2 (Negativo — sa-dev-simulacao): criar nova SA -> BLOQUEADO (IAM_PERMISSION_DENIED)
gcloud iam service-accounts create conta-proibida

# TESTE 3 (Positivo — sa-ingestao): gravar e remover objeto mock no bucket -> PASSOU
gcloud config set auth/impersonate_service_account "$ING"
echo "ok" | gcloud storage cp - "gs://${P}-raw/_mock.txt"
gcloud storage rm "gs://${P}-raw/_mock.txt"

# TESTE 4 (Negativo — sa-ingestao): consultar BigQuery -> BLOQUEADO (Access Denied: falta bigquery.jobs.create)
bq --project_id="$P" query --dry_run --use_legacy_sql=false "SELECT 1"

# Restaura terminal para sa-dev-simulacao
gcloud config set auth/impersonate_service_account "$DEV"
```
