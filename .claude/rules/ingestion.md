---
paths:
  - "ingestion/**"
  - "tests/**"
---

# Ingestão (Cloud Run Job em Python)

Detalhes do dataset em `docs/claude/dataset.md`, e a arquitetura em `docs/claude/arquitetura.md` (seção 5; a tabela de tipos do contrato está na seção 6). Resumo das regras:

- **O parquet vai para o bucket byte a byte como a TLC publica.** Nada de contrato de schema ou cast no job: padronizar tipos entre meses é trabalho do SQL (decisão de 2026-12-01).
- **V2 (`ingestion/bronze.py`, decisão de 2026-12-10):** com `--destino gcs`, o job também converte o parquet em NDJSON gzip com DuckDB (`dt`, `data_ingestao`, `payload` com **chaves em minúsculas** e timestamps `AAAA-MM-DDTHH:MM:SS`) e carrega a partição `bronze.yellow_viagens$AAAAMM01` (`WRITE_TRUNCATE`, `payload JSON`). **A carga vem antes do upload do parquet:** o parquet no bucket é a marca de mês concluído. `--sem-bronze` desliga a carga. O legado 2009–2010 também entra (nível 3): o `payload` aceita qualquer schema.
- **Dependências de produção:** `httpx`, `google-cloud-storage`, `google-cloud-bigquery` e `duckdb` (V2). **Sem pyarrow e sem polars** (o pyarrow só volta com uma necessidade real e combinada com o usuário).

- **URL:** `https://d37ci6vzurychx.cloudfront.net/trip-data/yellow_tripdata_AAAA-MM.parquet`
- **Mês ausente vs. rate limit (ambos retornam HTTP 403):** todo 403 entra no retry com backoff exponencial, sequencial. Só um 403/404 que persiste depois das tentativas quer dizer "o arquivo não existe no site". 5xx ou erro de rede persistente é "não deu para conferir", nunca "não existe".
- **Pré-checagem com `HEAD`, antes de baixar:**
  - **Período informado à mão** (`--inicio/--fim`): mês ausente no site, ou que não deu para conferir → `ERROR` com a lista e exit `1` **antes de qualquer download** (nem as zonas).
  - **Janela móvel** (sem argumentos): mês ausente → `INFO` "ainda não publicado" e exit `0`. O que não deu para conferir é falha (exit `1`), mas não trava os outros meses.
- **Memória e streaming:** download em blocos para um arquivo temporário (`.parcial` + rename). O disco do Cloud Run é RAM: só o bruto e, na V2, o NDJSON gzip ficam nele (o NDJSON é apagado logo depois da carga). Somados ao `DUCKDB_MEMORY_LIMIT`, eles definem a memória do job.
- **Legado 2009–2010 (sem `LocationID`):** o parquet vai para um prefixo separado no bucket (`raw/yellow_legacy/`) e o mês entra na mesma bronze `payload JSON`. A silver normaliza as eras e tira a zona das coordenadas.
- **Caminhos no bucket (`$GCS_BUCKET`), sempre determinísticos:**
  - 2011+: `raw/yellow/dt=AAAA-MM-01/yellow_tripdata_AAAA-MM.parquet`
  - 2009–2010: `raw/yellow_legacy/dt=AAAA-MM-01/yellow_tripdata_AAAA-MM.parquet`
  - Zonas: `raw/misc/taxi_zone_lookup.csv`, baixadas de `https://d37ci6vzurychx.cloudfront.net/misc/taxi_zone_lookup.csv` pelo mesmo job, de forma idempotente
  - `dt` é o **mês de referência do arquivo**, com dia `01`, para a partição hive virar DATE no BigQuery.
- **Entrada e Catchup:**
  - Com `--inicio AAAA-MM --fim AAAA-MM` (argumento CLI ou env var): processa exatamente a janela informada.
  - Sem argumentos (execução agendada pelo Workflows): calcula janela móvel dos **últimos 5 meses** para fazer *catchup* automático de meses atrasados da TLC.
- **Idempotência:** mês que já está no destino só gera `INFO` e é pulado, sem consultar o site. Período parcialmente no bucket: só o que falta é baixado. Rodar o mesmo mês duas vezes nunca duplica dados.
- **Saída:** logs estruturados em JSON no `stdout` (coletados automaticamente pelo Cloud Logging) e exit code `!= 0` em caso de falha real, para o Cloud Workflows interromper o pipeline antes do Dataform.
- **Teste local contra o GCS:** ADC com impersonation da `sa-ingestao` (`docs/claude/iam-ambiente-simulado-dev.md`). Nunca use chave JSON.

## Testes: essenciais e explicáveis (o usuário precisa entender cada um)
- Siga `docs/claude/testes.md`. Cada teste tem uma docstring de uma linha ("Protege contra …") e uma linha na tabela desse arquivo.
- Priorize funções puras e o comportamento do job: o arquivo gravado é idêntico ao da origem, montar URL/caminho GCS (`raw/yellow/dt=2022-01-01/...`), validar período, a pré-checagem (`HEAD`) nos dois modos e a idempotência. O `TlcFake` anota `(método, url)`: use `tlc.downloads()` para afirmar que nada foi baixado.
- Nunca use rede ou GCP real. Injete clientes simples/fakes de poucas linhas, sem mocks em cadeia.
- Asserts comparam o valor completo. Nunca apague, pule ou afrouxe um teste sem explicar o porquê antes.
