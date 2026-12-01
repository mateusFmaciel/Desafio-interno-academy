# Briefing: arquitetura, dataset e principais achados

> **Histórico.** Este foi o briefing enviado ao Antigravity antes das decisões. Ele foi **substituído por `docs/arquitetura.md`**: as camadas viraram `bronze/silver/gold`, os caminhos viraram `dt=AAAA-MM-01`, e a ingestão passou a aplicar o contrato PyArrow.

Documento de contexto para discutir a arquitetura com outro agente (Antigravity) ou com outra pessoa revisora.
Estado em 2026-11-30, etapa 1 do `docs/roadmap.md`. Nada foi provisionado na GCP ainda.

## 1. O que você está revisando
Um desafio interno de treinamento: um pipeline de engenharia de dados na GCP com as corridas **Yellow Taxi da TLC (NYC)**, de 2009 até hoje. Ele termina numa apresentação para o "cliente", o colega que propôs o desafio.

Requisitos do enunciado (`docs/contexto/Projeto desafio academy parte 2.md`):
- Ingestão em Python, com filtro por período (o enunciado cita **setembro de 2009** e "janela de tempo")
- Agendamento por expressão cron (Cloud Scheduler + Workflows)
- Carga no BigQuery, reaproveitando as queries do desafio SQL anterior (`docs/contexto/desafio-sql.md`)
- Dados tratados no Data Studio (Looker Studio)
- Projeto numa **conta pessoal, com cartão**: custo é critério de primeira ordem
- Na apresentação, perguntas sobre Python, Cloud Run, BigQuery e Cloud Logging

**O que eu peço:** questione as decisões em aberto (seção 6), aponte riscos que eu não vi e confirme ou corrija os pontos marcados como "a validar". A arquitetura base (seção 2) está definida: refine, não proponha outra.

## 2. Arquitetura base (fixada)

```mermaid
flowchart LR
    TLC["TLC / CloudFront<br/>parquet mensal"] -->|HTTP streaming| CRJ["Cloud Run Job<br/>ingestão Python"]
    CRJ --> GCS[("GCS<br/>bruto, histórico completo")]
    GCS --> BQ[("BigQuery<br/>raw → staging → trusted → marts")]
    DF["Dataform<br/>SQLX"] -.transforma.-> BQ
    BQ --> DS["Looker Studio"]
    SCH["Cloud Scheduler<br/>cron"] --> WF["Cloud Workflows"]
    WF --> CRJ
    WF --> DF
    CRJ & WF & DF -.logs.-> LOG["Cloud Logging / Monitoring"]
```

- **Ingestão:** um Cloud Run Job em Python baixa `yellow_tripdata_AAAA-MM.parquet` em streaming e grava no GCS **sem alterar o arquivo**. O período vem por argumento (`--inicio/--fim`) ou por variável de ambiente. O job é **idempotente**: rodar o mesmo mês duas vezes não duplica nada.
- **Orquestração:** o Scheduler dispara o Workflow, que roda o job e depois invoca o Dataform.
- **Transformação:** Dataform no BigQuery, em camadas `raw` → `staging` → `trusted` → `marts`, com assertions.
- **CI/CD (extra):** GitHub Actions para CI (ruff + pytest) e deploy do job por `gcloud run jobs deploy --source` (usa o Cloud Build por baixo), autenticando via Workload Identity Federation, sem chave JSON.
- **Credenciais:** ADC, nunca no código. Configuração por variável de ambiente.

## 3. Dataset: principais achados
Detalhes em `docs/dataset.md`. A exploração usou só metadados remotos (o rodapé do parquet e requisições HEAD).

### Volume
- **213 meses** (2009-01 a 2026-09), cerca de **32,4 GB** de parquet comprimido, cerca de **1,6 bilhão de linhas**.
- O volume por mês cai muito com o tempo: cerca de 14 M linhas (470 MB) em 2009 e cerca de 3 a 4 M linhas (40 a 65 MB) de 2020 em diante.
- A TLC publica com uns **2 meses de atraso**.

### A fonte HTTP
- Um **mês ainda não publicado responde 403**, não 404.
- O CloudFront **também responde 403 depois de várias leituras seguidas** (rate limit). Os dois casos se confundem, então é preciso retry com backoff e pouco paralelismo.

### As 3 eras de schema
| Era | Situação |
|---|---|
| 2009 | Nomes próprios (`Trip_Pickup_DateTime`, `Start_Lon`...). Datas e pagamento como texto. **Sem LocationID** |
| 2010 | Outros nomes (`pickup_datetime`, `pickup_longitude`...). **Sem LocationID** |
| 2011+ | Schema TPEP do dicionário (`tpep_pickup_datetime`, `PULocationID`...) |

### Dentro de 2011+, os tipos e os nomes ainda variam
| Coluna | Variação |
|---|---|
| `VendorID`, `PULocationID`, `DOLocationID` | INT64 (até 2023) → INT32 (2025+) |
| `passenger_count`, `RatecodeID` | INT64 (2011, 2015, 2025) e DOUBLE (2019, 2023) |
| `congestion_surcharge` | INT32 nulo (2015) → DOUBLE |
| `airport_fee` | INT32 ou DOUBLE, e o nome vira **`Airport_fee`** em 2025+ |
| `cbd_congestion_fee` / `request_source` | novas em 2025 / 2026 |

**Consequência:** carregar todos os meses num BigQuery com um schema fixo único vai falhar em algum mês. O staging precisa de `SAFE_CAST` e de `COALESCE(airport_fee, Airport_fee)`. Observação: no BigQuery, os nomes de coluna não diferenciam maiúsculas de minúsculas, então `airport_fee` e `Airport_fee` podem colidir.

### A regra de negócio que mais pesa
A "corrida válida" do desafio SQL tem 6 condições. Duas delas exigem `PULocationID` e `DOLocationID` entre 1 e 263. **Em 2009–2010 nenhuma corrida passaria**, porque não há LocationID.

## 4. Decisões já tomadas
1. **O GCS guarda o histórico completo e é a fonte da verdade.** Prefixos separados por era: `raw/yellow/year=AAAA/month=MM/` (2011+) e `raw/yellow_2009_2010/year=AAAA/month=MM/` (legado).
2. **O BigQuery é uma projeção reconstruível, com uma janela configurável** (uma variável `data_inicio` no Dataform). A janela pode ser reduzida por custo (por exemplo, os últimos 2 anos), mas **deve incluir 2022-01**: a validação do pipeline compara Q1–Q3 desse mês com o DuckDB do desafio SQL. A sugestão atual é começar em 2022-01.
3. **2009–2010 ficam só no GCS por enquanto.** Entram no BigQuery depois, se der tempo, de um destes dois jeitos: com LocationID nulo e validade pelas condições 1 a 4, ou com point-in-polygon (BigQuery GIS) sobre o shapefile `taxi_zones` (que exige reprojetar de EPSG:2263 para WGS84).
4. **Desenvolvimento com uma amostra curta** até o pipeline Dataform estar completo. Depois, a carga cheia uma vez. Um full refresh só acontece em casos pontuais: mudança de regra numa tabela incremental, coluna nova, ampliação da janela ou um mês republicado pela TLC.
5. **Staging como view** (sem custo de armazenamento). O **trusted é incremental e particionado** por data de embarque. Os **marts são agregados**, e o Looker Studio lê só deles.
6. Região sugerida: **`us-central1`** para tudo (bucket, datasets, Cloud Run). É mais barato, conta para o Always Free do GCS, e o BigQuery exige o bucket e o dataset na mesma localização.

## 5. Estimativa de custo (preços de lista em US$, ainda não validados na fatura)
Supõe uns 150 bytes lógicos por linha no BigQuery, que cobra pelo tamanho descomprimido.

| Janela no BigQuery | Tamanho no BigQuery | **Total por mês** (GCS + BigQuery) |
|---|---|---|
| Últimos 2 anos | cerca de 13 GiB | cerca de US$ 0,60 |
| **Desde 2022-01 (sugerida)** | cerca de 28 GiB | **cerca de US$ 0,90** |
| Desde 2020 | cerca de 40 GiB | cerca de US$ 1,15 |
| 2011+ | cerca de 175 GiB | cerca de US$ 3,85 |

- **GCS:** 32,4 GB × US$ 0,020, menos 5 GB grátis = cerca de US$ 0,55 por mês, em qualquer cenário.
- **Consultas no BigQuery:** a carga inicial e o incremental mensal ficam dentro do **1 TiB grátis por mês**.
- **Cloud Run Job:** a carga histórica inteira leva cerca de 1 h de 1 vCPU, menos de US$ 0,10 mesmo sem cota grátis.
- **Workflows, Scheduler (até 3 jobs), Logging (até 50 GiB), Dataform e Looker Studio:** todos dentro do gratuito.
- **Proteções planejadas:** um alerta de orçamento (só avisa), uma cota diária de consulta no BigQuery (essa bloqueia de fato), `require_partition_filter` no trusted e nada de `SELECT *`.

## 6. Decisões em aberto (onde a sua opinião mais ajuda)

### D2. Como os parquets do GCS chegam ao BigQuery
| Opção | Prós | Contras |
|---|---|---|
| **A. Dataform lendo tabelas externas** (uma por era, partição hive `year=/month=`) e materializando o trusted (**recomendada**) | Toda a lógica fica em SQL versionado. O bruto não é duplicado. Com a partição hive, o incremental lê só o mês novo | **A validar:** a tabela externa aceita meses com tipos físicos diferentes na mesma coluna (por exemplo, `passenger_count` INT64 num mês e DOUBLE em outro)? A leitura externa é cobrada como consulta |
| B. `LOAD DATA` no Workflow para uma tabela raw nativa, depois Dataform | O load job é gratuito | Sofre com a variação de schema (autodetect por mês ou schema relaxado). Parte da lógica sai do Dataform |
| C. Só views sobre a tabela externa | Zero armazenamento | O dashboard relê o GCS a cada consulta: lento e com custo repetido |

O plano B para o risco da opção A: usar a opção B ou declarar todas as colunas variáveis como STRING ou FLOAT64 na tabela externa.

### D3. Carga histórica e cron
- **Recomendado:** o mesmo Cloud Run Job para a carga histórica (uma execução manual com a janela inteira, pouco paralelismo, retry com backoff) e para os meses novos.
- Cron semanal (`0 6 * * 1`, America/Sao_Paulo), olhando os **últimos 3 meses**. Um 403 de mês ainda não publicado é ignorado.
- **Ponto em aberto:** pular o mês quando o objeto já existe deixa passar uma republicação da TLC. Vale comparar o ETag ou o Content-Length?

### D4. Projeto, região e nomes
Região `us-central1` (seção 4). Nomes sugeridos: bucket `<project-id>-raw`, datasets `raw`, `staging`, `trusted`, `marts`, job `ingestao-yellow`, workflow `pipeline-mensal`. Tudo via `.env`, nunca no código.

### D5. CD
GitHub Actions + `gcloud run jobs deploy --source` (o Cloud Build é usado implicitamente) **ou** também um trigger do Cloud Build. Para o Dataform: conectar o repositório ao GitHub (o token vai no Secret Manager) e compilar a partir da `main` a cada execução do Workflow?

### D6. Acesso do cliente (colega)
| Opção | Observação |
|---|---|
| Só o Looker Studio (compartilhar o relatório) | Zero IAM. As consultas do dashboard são cobradas do projeto dono |
| `bigquery.dataViewer` no dataset `marts` + `bigquery.jobUser` | O colega pode consultar, e o custo cai no projeto: exige uma cota por usuário |
| `roles/viewer` no projeto | Papel básico, amplo demais. Evitar |

## 7. Perguntas diretas para você
1. A opção A da D2 funciona com tipos físicos diferentes entre os arquivos do mesmo prefixo? Se não funcionar, qual é o contorno mais limpo?
2. A cobrança de uma consulta em tabela externa parquet usa o tamanho lógico (descomprimido) das colunas lidas ou o tamanho do arquivo?
3. Na partição hive do GCS, `year=/month=` é suficiente, ou vale `dt=AAAA-MM`?
4. O incremental do trusted: `MERGE` pela chave de deduplicação do desafio (VendorID, pickup, dropoff, PU, DO) ou `insert_overwrite` da partição do mês? A segunda opção é idempotente por construção.
5. O que falta na estimativa de custo (seção 5)?
6. A cota grátis do Cloud Run vale para **jobs**? A página de preços não deixa claro.

## 8. Restrições para quem for propor mudanças
- **Não execute `gcloud`, `bq` nem `gsutil`**, nem para leitura, sem autorização explícita do dono (custo e conta pessoal).
- Testes nunca tocam a GCP ou a internet. Os clients são injetáveis. O desenvolvimento segue TDD.
- O ambiente Python usa `uv`, `ruff` e `pytest`.
- Commits seguem Conventional Commits, em português, e nada vai direto na `main`.

## Referências no repositório
- `docs/dataset.md`: o schema completo e as armadilhas
- `docs/roadmap.md`: as etapas e os critérios de pronto
- `docs/contexto/desafio-sql.md`: a regra de corrida válida e as queries Q1–Q9
- `docs/contexto/data_dictionary_trip_records_yellow.md`: o dicionário da TLC
