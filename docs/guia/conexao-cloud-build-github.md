# Guia: Conexão GitHub + Trigger no Cloud Build (`lab-da-academy`)

Guia prático para conectar o repositório **`Desafio-interno-academy`** ao **Cloud Build (2ª geração)** quando o **Admin** controla a GCP e **você** é o dono do repositório no GitHub.

---

## 1. Pré-requisitos e Permissões

### Fluxo recomendado (sem dar `secretmanager.admin` para o dev)
- **Admin (na GCP):** possui permissão para habilitar APIs (`cloudbuild.googleapis.com`, `secretmanager.googleapis.com`), criar conexões (`roles/cloudbuild.connectionAdmin`), gerenciar o secret do token (`roles/secretmanager.admin`) e criar triggers (`roles/cloudbuild.builds.editor`).
- **Você (no GitHub):** dono/admin do repositório `Desafio-interno-academy` para aprovar a instalação do **Google Cloud Build App** no link gerado pela GCP.

*(Caso o Admin prefira liberar temporariamente para você fazer tudo sozinho na sua conta, os papéis que faltam além do `roles/cloudbuild.builds.editor` que você já tem são `roles/cloudbuild.connectionAdmin` e `roles/secretmanager.admin` no projeto `lab-da-academy`.)*

### Garantir que as APIs estão ativas (Admin)
```bash
gcloud services enable cloudbuild.googleapis.com secretmanager.googleapis.com --project=lab-da-academy
```

---

## 2. Passo a Passo via CLI (`us-central1`)

### Etapa 1 · Admin cria a conexão GitHub na GCP
```bash
gcloud builds connections create github conexao-github-mateus \
  --project=lab-da-academy \
  --region=us-central1
```

### Etapa 2 · Admin pega o link de autorização e envia para você
O Admin roda:
```bash
gcloud builds connections describe conexao-github-mateus \
  --project=lab-da-academy \
  --region=us-central1 \
  --format="value(installationState.stage,installationState.actionUri)"
```

1. Enquanto estiver `PENDING_USER_OAUTH`, o comando devolve uma URL (`https://...`).
2. O Admin envia essa URL para você.
3. **Você** abre o link logado no **seu GitHub** e autoriza o aplicativo **Google Cloud Build** apenas para o repositório `Desafio-interno-academy`.
4. O Admin roda o `describe` novamente e confirma que o estágio mudou para **`COMPLETE`**.

*(Se o `installationState` pedir instalação do app depois do OAuth, o comando retorna o novo `actionUri` de instalação — basta abrir e selecionar o repositório.)*

### Etapa 3 · Admin vincula o repositório à conexão
Substitua `<USUARIO_GITHUB>` pelo seu usuário no GitHub:
```bash
gcloud builds repositories create desafio-interno-academy \
  --project=lab-da-academy \
  --region=us-central1 \
  --connection=conexao-github-mateus \
  --remote-uri="https://github.com/<USUARIO_GITHUB>/Desafio-interno-academy.git"
```

### Etapa 4 · Criar o Trigger de CD (`cd-mateus-ingestao`)
Com o repositório vinculado, o Admin (ou você, usando `roles/cloudbuild.builds.editor`) cria o Trigger apontando para `cloudbuild.yaml` e rodando sob a **`sa-cloudbuild-mateus`**:

```bash
gcloud builds triggers create github \
  --name="cd-mateus-ingestao" \
  --project=lab-da-academy \
  --region=us-central1 \
  --repository="projects/lab-da-academy/locations/us-central1/connections/conexao-github-mateus/repositories/desafio-interno-academy" \
  --branch-pattern="^main$" \
  --build-config="cloudbuild.yaml" \
  --included-files="ingestion/**,Dockerfile,pyproject.toml,uv.lock" \
  --substitutions="_TAG=\$SHORT_SHA" \
  --service-account="projects/lab-da-academy/serviceAccounts/sa-cloudbuild-mateus@lab-da-academy.iam.gserviceaccount.com"
```

*(Ajuste `--branch-pattern` caso queira disparar de outra branch, como `^deploy/lab-da-academy$`.)*

---

## 3. Alternativa pelo Console do GCP (em call rápida)

1. O Admin abre **Cloud Build → Repositórios → aba 2ª geração → Criar conexão do host → GitHub**.
2. Nome: `conexao-github-mateus`, Região: `us-central1`.
3. Ao clicar em **Conectar**, o Console abre a tela de OAuth do GitHub — em compartilhamento de tela (ou enviando o link), você faz login no GitHub e seleciona o repositório `Desafio-interno-academy`.
4. Depois de conectada, clicar em **Vincular repositório** na `conexao-github-mateus` e selecionar `Desafio-interno-academy`.
5. Em **Cloud Build → Gatilhos → Criar gatilho**:
   - **Região:** `us-central1`
   - **Evento:** Enviar por push para uma ramificação (`^main$`)
   - **Repositório:** `desafio-interno-academy` (2ª geração)
   - **Configuração:** Arquivo de configuração do Cloud Build → `cloudbuild.yaml`
   - **Filtro de arquivos incluídos:** `ingestion/**`, `Dockerfile`, `pyproject.toml`, `uv.lock`
   - **Variável de substituição:** `_TAG` = `$SHORT_SHA`
   - **Conta de serviço:** `sa-cloudbuild-mateus@lab-da-academy.iam.gserviceaccount.com`
