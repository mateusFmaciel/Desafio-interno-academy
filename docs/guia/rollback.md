# Guia Rápido de Rollback (`lab-da-academy`)

Referência de emergência para voltar o pipeline ao estado estável **`v1`** (sem precisar reconstruir imagem Docker).

---

## 1. Referência Estável (`v1`)

| Item | Valor validado |
|---|---|
| **Projeto / Região** | `lab-da-academy` · `us-central1` |
| **Tag Git** | `v1` |
| **Cloud Run Job** | `mateus-ingestao-yellow` |
| **Service Account do Job** | `sa-ingestao-mateus@lab-da-academy.iam.gserviceaccount.com` |
| **Imagem Docker (`:v1`)** | `us-central1-docker.pkg.dev/lab-da-academy/mateus-docker/ingestao-yellow:v1` |
| **Digest (`:v1`)** | `sha256:c984f592c76f4111e1e579240137ea1af9ea65762e38fe419fdf85adecb2e617` |

---

## 2. Rollback da Imagem no Cloud Run Job (10 segundos)

Volta o container do Job para a imagem `:v1` sem rebuild:

```powershell
gcloud run jobs update mateus-ingestao-yellow `
  --project=lab-da-academy `
  --region=us-central1 `
  --image=us-central1-docker.pkg.dev/lab-da-academy/mateus-docker/ingestao-yellow:v1
```

Conferir qual imagem ficou ativa no Job:

```powershell
gcloud run jobs describe mateus-ingestao-yellow `
  --project=lab-da-academy `
  --region=us-central1 `
  --format="value(spec.template.spec.template.spec.containers[0].image)"
```

---

## 3. Rollback do Código / Dataform / Workflows (Git `v1`)

Se o erro veio de código, SQLX ou YAML publicado depois da `v1`:

```powershell
# 1. Conferir a tag estável localmente (sem alterar a main)
git checkout v1

# Ou criar uma branch de recuperação a partir da v1
git switch -c rollback/v1 v1
```

Depois de voltar o código para `v1`:
- Se alterou o **Dataform**, faça o push/compilação do workspace no Dataform a partir da `v1`.
- Se alterou o **Cloud Workflows**, reimplante o `scheduling/` a partir da `v1`.
- **Nota sobre o CD:** se houver um Trigger do Cloud Build ligado na branch principal, lembre-se de reverter o commit na branch (`git revert <commit>`) ou pausar o Trigger antes de testar, para um push futuro não subir a imagem quebrada de novo.

---

## 4. Proteção da `:v1` no Artifact Registry (`cleanup.json`)

Para que a limpeza automática de 2 imagens do CD não apague a `:v1`, mantenha a regra `proteger-tags-v` no `cleanup.json`:

```json
[
  {
    "name": "proteger-tags-v",
    "action": { "type": "Keep" },
    "condition": { "tagState": "TAGGED", "tagPrefixes": ["v"] }
  },
  {
    "name": "manter-2-recentes",
    "action": { "type": "Keep" },
    "mostRecentVersions": { "keepCount": 2 }
  },
  {
    "name": "limpar-antigas",
    "action": { "type": "Delete" },
    "condition": { "olderThan": "1d" }
  }
]
```
