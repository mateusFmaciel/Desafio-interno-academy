# Ingestão: Cloud Run Job e data lake no GCS

Módulo de estudo do job `mateus-ingestao-yellow` e do bucket `lab-da-academy-mateus-raw`. Código: [`ingestion/`](../../ingestion/) e [`Dockerfile`](../../Dockerfile). Quem chama o job: [`workflows.md`](workflows.md). Quem lê o bucket: [`dataform-bronze.md`](dataform-bronze.md). Visão geral: [`overview.md`](overview.md).

> **Ideia central:** o job **só ingere**. Ele confere na TLC, baixa e grava o parquet no GCS **byte a byte como foi publicado**, sem ler o conteúdo. Padronizar o schema entre eras é trabalho da bronze, no BigQuery. Por isso as dependências de produção são só `httpx` e `google-cloud-storage`, sem pyarrow.

---

## 1. Fluxo de uma execução

```mermaid
flowchart TD
    A["Entrada: período informado ou padrão 5 meses"] --> B{"Para cada mês:<br/>já existe no GCS?"}
    B -- "Sim" --> J["Pula o download<br/>(registra em ja_existiam)"]
    B -- "Não (pendente)" --> H["HEAD na TLC<br/>(retry em 403/429/5xx)"]
    H --> S{"Modo estrito e<br/>mês ausente?"}
    S -- "Sim" --> X["Aborta com exit 1<br/>(nada é baixado)"]
    S -- "Não" --> D["Baixa em streaming (1 MiB)<br/>.parcial → rename → upload GCS"]
    J & D --> R["Log JSON final<br/>(gravados, ja_existiam, nao_publicados, falhas)"]
    R --> Q{"Houve alguma<br/>falha?"}
    Q -- "Sim" --> X1["exit 1"]
    Q -- "Não" --> X0["exit 0"]
```

### 1.1 Entrada e período ([`cli.py`](../../ingestion/cli.py), [`periodo.py`](../../ingestion/periodo.py))

- Cada argumento tem um equivalente em variável de ambiente (`cli.py` l. 22–37): `--inicio`/`INGESTAO_INICIO`, `--fim`/`INGESTAO_FIM`, `--bucket`/`GCS_BUCKET`, `--destino`/`INGESTAO_DESTINO` (`gcs` ou `local`, para desenvolvimento).
- **O Workflow** passa o período por `containerOverrides.env` (`INGESTAO_INICIO`/`INGESTAO_FIM`). **À mão**, o mesmo vale com `gcloud run jobs execute --args=--inicio=...,--fim=...`.
- **Período informado = modo estrito** (`exigir_publicados = args.inicio is not None`, l. 66). Em produção é sempre assim, porque o Workflow sempre manda o período.
- **Sem período = janela móvel** (`janela_movel`, `periodo.py` l. 35–42): os 5 meses anteriores ao mês atual, tolerando mês ainda não publicado. É um resíduo do desenho anterior ao watermark; hoje só serve para uma execução manual sem argumentos.
- Período inválido, só um dos dois limites ou bucket ausente: **exit 2**, antes de qualquer rede (l. 51–59).
- Antes de 2011, `caminho_destino` grava em `raw/yellow_legacy/` (`caminhos.py` l. 19–27). Hoje o Workflow bloqueia antes de 2011-01, então só uma execução direta do job chega lá.

### 1.2 Idempotência no destino ([`job.py`](../../ingestion/job.py) l. 80–86, [`destino.py`](../../ingestion/destino.py))

- Para cada mês, `destino.existe(caminho)` (um `blob.exists()`, que exige `storage.objects.get`). Se o objeto existe, o mês vai para `ja_existiam` e **nem é consultado na TLC**.
- Rodar o mesmo período duas vezes não baixa nem grava nada de novo.
- As zonas (`raw/misc/taxi_zone_lookup.csv`) seguem a mesma regra: só são baixadas se ainda não existirem (`ingerir_zonas`, l. 37–48).
- `Destino` é um `Protocol` com duas implementações, GCS e pasta local. Os testes usam a local em `tmp_path`, sem tocar a nuvem; o `DestinoGcs` recebe o `storage.Client` por injeção, mas não tem teste próprio.

### 1.3 Pré-checagem com `HEAD` ([`download.py`](../../ingestion/download.py))

O CloudFront da TLC responde **403** tanto para "arquivo não publicado" quanto para **rate limit**. Então um 403 isolado não prova nada.

- `existe_na_origem` faz `HEAD` (sem baixar) com até **5 tentativas** e backoff exponencial (2 s, 4 s, 8 s, 16 s) em **403, 429, 5xx** e **erro de transporte** (`RETENTAVEIS`, l. 16; laço em `_requisitar`, l. 61–93).
- Depois das tentativas: **403/404 = não publicado**; outro status = `ErroDownload` ("não deu para conferir" não é o mesmo que "não existe", l. 49–58).
- **Modo estrito** (`job.py` l. 98–107): se **qualquer** mês pendente estiver ausente ou não puder ser conferido, o job registra `ERROR` e sai com **exit 1 antes de baixar qualquer arquivo**, nem as zonas. É o *circuit breaker* que o Workflow usa: o Dataform não roda (Cenário C da apresentação: pedir `2026-12`).
- **Janela móvel:** o ausente vira `INFO` "ainda não publicado" e o que não deu para conferir vira falha, sem travar os outros meses.

### 1.4 Download em streaming e cópia fiel

- `baixar` usa `http.stream("GET", ...)` e grava em **blocos de 1 MiB** (`TAMANHO_BLOCO`, l. 18; `_gravar`, l. 96–102). O arquivo nunca fica inteiro na memória do Python.
- Grava num `*.parcial` e só faz `rename` no fim: um download cortado nunca parece completo. Uma queda de rede no meio do stream é um `TransportError` e entra no mesmo retry.
- **O disco do Cloud Run é RAM.** Cada tarefa usa a sua `TemporaryDirectory` (`job.py` l. 131), apagada assim que a tarefa termina. Pico de memória ≈ 1× o tamanho de um mês, dentro dos 512 MiB do job.
- `DestinoGcs.enviar` usa `upload_from_filename`: o objeto só aparece no bucket quando o upload termina. Não existe objeto pela metade no GCS.
- Meses e zonas são processados **um a um**: uma falha registra `ERROR` e o job segue para o próximo, mas o exit code final é 1.

### 1.5 Logs e container

- **Logs:** uma linha JSON por evento no stdout ([`log.py`](../../ingestion/log.py)), com `severity` e `message`, que o Cloud Logging reconhece sozinho; os outros campos viram `jsonPayload` filtrável. O resumo final (`job.py` l. 138–145) traz **`gravados`, `ja_existiam`, `nao_publicados` e `falhas`**.
- **Imagem** ([`Dockerfile`](../../Dockerfile)):
  - `python:3.12-slim` (imagem pequena, dentro da cota grátis do Artifact Registry com a cleanup policy das 2 últimas);
  - `uv` com versão fixa e `uv sync --locked --no-dev`: instala exatamente o `uv.lock`, sem as dependências de desenvolvimento (o `duckdb` fica de fora);
  - dependências copiadas antes do código, para reaproveitar a camada em cache;
  - `USER nobody`: sem root, porque o job só escreve no `/tmp`.
- **Job:** `--memory=512Mi --cpu=1 --task-timeout=30m --max-retries=0`, sob a `sa-ingestao-mateus`. O `max-retries=0` é proposital: o retry passageiro já está **dentro** do código (backoff por requisição), e quem decide repetir o lote é o Workflow, pelo watermark. Repetir a tarefa inteira só dobraria o tempo de um erro real. (A skill `/deploy` ainda usa `--max-retries 1`: diferença registrada em `docs/guia/guia-dev-*.md`.)

---

## 2. Layout do bucket

```text
gs://lab-da-academy-mateus-raw/
├── raw/yellow/dt=AAAA-MM-01/yellow_tripdata_AAAA-MM.parquet         # 2011+, arquivo da TLC sem alteração
├── raw/yellow_legacy/dt=AAAA-MM-01/yellow_tripdata_AAAA-MM.parquet  # 2009–2010 (reservado para a V3)
└── raw/misc/taxi_zone_lookup.csv                                    # 265 zonas, lidas pela bronze (tabela externa)
```

- **`dt=AAAA-MM-01`** é uma data completa, para a coluna hive virar `DATE` no BigQuery (`AAAA-MM` viraria `STRING`). É o mês do **arquivo**, não a data da corrida.
- **O caminho é determinístico** (`caminhos.py`): o mesmo mês sempre cai no mesmo objeto. É isso que torna o `existe()` uma checagem de idempotência suficiente.
- **`raw/yellow_legacy/`** fica separado porque 2009–2010 têm outro schema (sem `LocationID`). No mesmo prefixo, entrariam no curinga da bronze de 2011+.
- **Segurança do bucket** (`docs/legado/requisicao-iam-corporativo.md`, seção 4.3): Uniform Bucket-Level Access (só IAM, sem ACL por objeto) e Public Access Prevention (nenhum objeto pode virar público por engano).

---

## 3. Trade-offs

| Escolha | Ganho | Custo / risco |
|---|---|---|
| Streaming em blocos de 1 MiB | Memória baixa e previsível, sem OOM | Precisa do arquivo temporário (em RAM) antes do upload |
| Arquivo temporário + `upload_from_filename` (e não upload direto do stream) | Upload simples e objeto atômico no GCS (só aparece completo) | Pico de memória ≈ 1× o mês |
| Cópia fiel, sem reescrever o parquet | Job simples e leve; mudar o contrato não exige reingerir | O schema fica para a bronze resolver |
| Existência por caminho (sem checksum) | Uma chamada barata por mês | Se a TLC **republicar** um mês corrigido, o job não percebe: é preciso apagar o objeto e rodar de novo |
| Estrito aborta tudo se um mês faltar | Nunca carrega um lote "meio publicado" | Um mês com problema segura os outros do mesmo lote |
| `max-retries=0` | Erro real falha rápido; o lote é repetido pelo Workflow | Um erro transitório que sobreviva ao backoff só é refeito na próxima execução |
