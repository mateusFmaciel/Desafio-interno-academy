---
paths:
  - "ingestion/**"
  - "tests/**"
---

# Ingestão (Cloud Run Job em Python + PyArrow)

Detalhes do dataset em `docs/dataset.md`, e a arquitetura (com a tabela de tipos do contrato) em `docs/arquitetura.md`. Resumo das regras:

- **Dependências de produção:** `pyarrow`, um cliente HTTP e `google-cloud-storage`. **Sem polars.** O `duckdb` só no grupo `--dev` (gabarito).

- **URL:** `https://d37ci6vzurychx.cloudfront.net/trip-data/yellow_tripdata_AAAA-MM.parquet`
- **Mês ainda não publicado vs. Rate Limit (ambos retornam HTTP 403):**
  - Use retry com backoff exponencial e pouca concorrência (sequencial ou no máximo 2 downloads em paralelo) para absorver o rate limit do CloudFront.
  - Se após o backoff um mês recente continuar respondendo **403**, trate como **"ainda não publicado pela TLC"**, registre `INFO` no log e siga sem falhar (exit code `0`). Qualquer outro erro HTTP ou `403` persistente em mês histórico antigo deve falhar com exit code `!= 0`.
- **Memória e Streaming:** arquivos antigos (2009–2010) chegam a ~470 MB. Faça download em streaming (chunks) e processe Parquet em *batches* (`pyarrow.parquet.ParquetFile.iter_batches`), sem carregar tudo em RAM de uma vez.
- **Padronização Física com `PyArrow` (sem regra de negócio):**
  - **Era 2011+ (foco do Nível 1: `2021-01` até hoje):** passe o Parquet por uma fôrma física única em `PyArrow` antes de gravar no GCS: nomes de colunas em minúsculo (`Airport_fee` → `airport_fee`), tipos físicos consistentes entre meses (evitando o crash `cpp_type` `INT64` vs `DOUBLE` no leitor C++ do BigQuery) e preenchimento com `NULL` para colunas novas ausentes em anos anteriores (`cbd_congestion_fee`, `request_source`). **Não filtre linhas nem altere valores** — regras de negócio ficam no Dataform.
  - **Eras 2009 e 2010 (legado sem `LocationID`):** salve em prefixo separado no bucket para não quebrar a Tabela Externa `2011+` enquanto a tradução do Nível 3 não for implementada.
- **Caminhos no bucket (`$GCS_BUCKET`), sempre determinísticos:**
  - 2011+: `raw/yellow/dt=AAAA-MM-01/yellow_tripdata_AAAA-MM.parquet`
  - 2009–2010: `raw/yellow_legacy/dt=AAAA-MM-01/yellow_tripdata_AAAA-MM.parquet`
  - Zonas: `raw/misc/taxi_zone_lookup.csv`, baixadas de `https://d37ci6vzurychx.cloudfront.net/misc/taxi_zone_lookup.csv` pelo mesmo job, de forma idempotente
  - `dt` é o **mês de referência do arquivo**, com dia `01`, para a partição hive virar DATE no BigQuery.
- **Entrada e Catchup:**
  - Com `--inicio AAAA-MM --fim AAAA-MM` (argumento CLI ou env var): processa exatamente a janela informada.
  - Sem argumentos (execução agendada pelo Workflows): calcula janela móvel dos **últimos 5 meses** para fazer *catchup* automático de meses atrasados da TLC.
- **Idempotência:** verifique existência/metadados no GCS antes de baixar ou sobrescreva de forma determinística o mesmo caminho particionado; rodar o mesmo mês duas vezes nunca duplica dados.
- **Saída:** logs estruturados em JSON no `stdout` (coletados automaticamente pelo Cloud Logging) e exit code `!= 0` em caso de falha real, para o Cloud Workflows interromper o pipeline antes do Dataform.
- **Teste local contra o GCS:** ADC com impersonation da `sa-ingestao` (`docs/claude/iam-ambiente-simulado-dev.md`). Nunca use chave JSON.

## Testes: essenciais e explicáveis (o usuário precisa entender cada um)
- Siga `docs/testes.md`. Cada teste tem uma docstring de uma linha ("Protege contra …") e uma linha na tabela desse arquivo.
- Priorize funções puras e o adaptador `PyArrow` (ex.: dois mini-parquets em `tmp_path` com `DOUBLE` + `airport_fee` vs `INT64` + `Airport_fee` saindo com schema idêntico), além de montar URL/caminho GCS (`raw/yellow/dt=2022-01-01/...`), validar período e tratar `403` recente como "sem dados".
- Nunca use rede ou GCP real. Injete clientes simples/fakes de poucas linhas, sem mocks em cadeia.
- Asserts comparam o valor completo. Nunca apague, pule ou afrouxe um teste sem explicar o porquê antes.
