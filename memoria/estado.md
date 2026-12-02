# Estado

- **Atualizado em:** 2026-12-02 (tarde). A `gold` foi commitada na `feat/dataform-gold` (5 commits, sem push nem PR). A orquestração está na branch **`feat/orchestration-workflows-scheduler`**, criada a partir dela, validada na GCP e **ainda sem commit** (o usuário revisa antes). Ordem de merge: primeiro a `gold`, depois a orquestração.
- **Fase atual:** etapa 4. Os passos 0 a 9, 11 e 12 estão concluídos (`docs/roadmap.md`). Falta o **passo 10 (backfill)** e depois o 13 (dashboard). **Prazo do usuário: quinta-feira, 13h.**

## Feito até aqui (referências)
- **Ingestão:** o Cloud Run Job `ingestao-yellow` é uma cópia fiel do parquet da TLC, com pré-checagem `HEAD`. Código em `ingestion/` e `Dockerfile`.
- **Gabarito DuckDB de 2022-01:** em `tests/gabarito/`. Há duas referências:
  - `esperado_2022_01.json`: a tabela **bruta**, como o enunciado manda. Confere a `bronze` e a Q5.
  - `esperado_2022_01_dedup.json`: o que a `gold` enxerga. Roda o mesmo `desafio.sql`, com Q1–Q5 sobre a base deduplicada e Q6–Q9 sobre a deduplicada **e aprovada pelas 11 regras**, reescritas em DuckDB. É gerado com `gerar_esperado --base deduplicada`.
- **Especificação:** `docs/dashboard-spec.md`. A seção 4 é o contrato da `gold`, agora com os refinamentos da implementação; a seção 6 traz as decisões D1–D5.
- **Dataform** em `transformations/`:
  - `bronze`: procedure mensal multi-era.
  - `silver`: `yellow_viagens`, `yellow_viagens_quarentena`, `dim_zonas` e `auditoria_deduplicacao`, mais 3 assertions.
  - `gold`, em `definitions/gold/` e `includes/gold.js`: `kpi_diario`, `qualidade_mensal`, `pagamentos_mensal`, `perfil_horario` e `zonas_mensal`.
    - Todas são incrementais por `dt`, `protected` e `dependOnDependencyAssertions`, com só colunas aditivas.
    - Têm assertions built-in (`uniqueKey` + `rowConditions`/`nonNull`) e a `gold_reconciliacao`, que confere por `dt` se as 5 tabelas contam as mesmas corridas.
  - CLI pelo Docker: `bash transformations/dataform.sh compile`. Um hook roda esse compile a cada edição de `.sqlx`.
- **Validado na GCP**, em 2022-01, 2023-02 e 2025-01:
  - **`bronze` e `silver`:** a `bronze` bate com o rodapé dos parquets e o invariante dá 0. Em 2022-01: aprovadas 2.373.555 + quarentena 79.007 = 2.452.562, com soma Q5 de 47.411.294,73.
  - **`gold`:** em cada mês, as 5 tabelas e as 11 assertions terminaram em `SUCCEEDED` sob a `sa-dataform` (`--tags gold`). O dry-run deu 2,77 GiB nos 3 meses, cerca de 0,9 GiB por mês.
  - **Conferência:** `scripts/conferir_gold.py` deu **Q1–Q9 de 2022-01 = `esperado_2022_01_dedup.json`**, lendo 0,18 MiB.
  - **Dados hoje:** o bucket tem 2022-01..12 e 2023-02. A `bronze` tem 2022 inteiro, 2023-02 e 2025-01. A `silver` e a `gold` têm só 2022-01, 2023-02 e 2025-01.
- **`scripts/dataform_api.py`:**
  - `sincronizar` publica `transformations/` na `main` interna do `nyc-taxi-dataform`.
  - `executar --inicio AAAA-MM-01 --fim AAAA-MM-01 --tags ...` roda o grafo sob a `sa-dataform`.
  - Nesta sessão, as variáveis `DATAFORM_*` e `GCP_PROJECT` não estavam no ambiente: os parâmetros foram passados por argumento. O autor do commit interno, em dev, é mateusFmaciel com o e-mail pessoal; no deploy será outro.
- **Orquestração (passos 11 e 12), validada na GCP em 2026-12-02:**
  - **Workflow `pipeline-yellow`** (`scheduling/pipeline.yaml`, revisão `000002`), sob a `sa-workflows`, sem IAM novo.
    - `{}`: janela móvel de 5 meses e `ignorar_ausentes: "true"`.
    - `{"inicio","fim"}`: `containerOverrides` no job e modo estrito.
    - Deploy: `GCLOUD=<gcloud.cmd curto> GCP_PROJECT=... bash scheduling/workflow.sh`.
  - **Scheduler `pipeline-yellow-cron`** (`scheduling/scheduler.sh`): **ativo**, toda segunda às 6h em São Paulo, com OAuth da `sa-scheduler`, `Content-Type` JSON e corpo `{"argument": "{}"}`.
  - **Flag `ignorar_ausentes`:** a procedure da `bronze` pula o mês sem arquivo no GCS. Ela só aceita a mensagem `not found: uris|matched no files|no such object`, só no fim da janela, e exige pelo menos 1 mês carregado. A `silver_invariante_contagem` e a `gold_reconciliacao` cobram só os meses carregados.
  - **Testes:**
    - Manual 2026-07: `SUCCEEDED` em 220 s, com 25 ações do Dataform.
    - 2026-12: o job sai com 1 no `HEAD` e o Workflow aborta antes do Dataform.
    - Scheduler: janela 07..11. O job gravou 08 e 09 e pulou 10 e 11. O Dataform deu `SUCCEEDED` em 347 s.
  - **Dados hoje:** `bronze`, `silver` e `gold` têm 2022-01, 2023-02, 2025-01 e **2026-07..09**. A `bronze` tem 2022 inteiro.
- **`scripts/conferir_gold.py`:** usa a API REST do BigQuery, com `--dry-run` e teto de 100 MiB por consulta. As consultas ficam em `sql/conferencia_gold_2022_01.sql`.

## Próximo passo (foco da sessão)
1. **Revisão do usuário e commit** da `feat/orchestration-workflows-scheduler` (skill `commitar`). Depois, PR da `gold` e PR da orquestração, nessa ordem.
2. **Passo 10, backfill de 2022-01 a 2026-09:**
   - Rodar o Workflow manual (`{"inicio","fim"}`) por ano, que é estrito.
   - Fazer o dry-run de cada lote antes. Referência: cerca de 2,4 GiB por mês (bronze + silver + gold). Isso dá uns 29 GiB por ano, ou seja, **no máximo 1 ano por dia** por causa da cota de 50 GiB/dia.
   - Atualizar o passo 10 de `docs/roadmap.md`, o `data_inicio` de `docs/arquitetura.md` e o `CLAUDE.md`, que ainda dizem 2021-01.
3. **Passo 13:** o dashboard no Looker Studio sobre a `gold`.

## Decisões tomadas (detalhe na seção 6 de `docs/dashboard-spec.md`)
- **Medallion estrito:** a `gold` lê só a `silver`.
- **Deduplicação física da Q5 pura (D2-a):** fica a linha de maior `total_amount`.
- **Quarentena:** as regras 1–7 e 9–12 rejeitam. A regra 8 (`fare_invalido`, D3-b) só vira o contador `qtd_fare_invalido` na `qualidade_mensal`.
- **`zonas_mensal`** usa só as corridas aprovadas, sem `UNION` com a quarentena.
- **Fontes únicas:** `eh_aeroporto` existe só em `silver.dim_zonas`. `hora_embarque` e `dia_semana` são calculadas na `gold`.
- **Execução:** sempre `--tags`. O `smoke_2022_01` está no workspace `dev` e não pode rodar.

- **VendorID 4, 5 e outros fora do dicionário:** recebem o rótulo "Outro" (D4, fechado). `payment_type` nulo vira "Não informado".
- **Último mês do backfill:** 2026-09 (fechado).
- **Q6–Q9 na `gold` são sobre as aprovadas pelas 11 regras**, não sobre as "válidas" das 6 regras da Q4. Em 2022-01 a diferença é de 448 corridas. A 2ª referência segue a mesma base.

## Decisões em aberto
- Nenhuma.

## Pendências conhecidas (não bloqueiam a `gold`)
- **Mês não publicado derruba a procedure da `bronze`.** Resolver no Workflow (passo 11), limitando `data_fim` aos meses que existem no GCS.
- **O `sincronizar` não remove da `main` do Dataform** um arquivo apagado ou renomeado localmente.
- **`SAFE_CAST` silencioso na `bronze`.** Além disso, a deduplicação é calculada duas vezes (na `silver` e na quarentena).
- **O `sincronizar` publicou como "alterados" arquivos da `silver` que não mudaram** (ex.: `dim_zonas.sqlx`, `contrato.js`). A suspeita é fim de linha (CRLF do Windows contra LF). Não quebra nada, mas suja o histórico interno. Avaliar normalizar para LF.
- **`jq`:** instalado pelo usuário, mas só entra no PATH num terminal novo. Confirmar com `jq --version` e testar o `guard-bq.sh`.

## Skills e agentes sugeridos
- `commitar` para os commits da orquestração;
- `revisar-entrega` antes de dar o backfill por pronto.

## Armadilhas (as permanentes estão em `memoria/aprendizados.md`)
- **Todo `gcloud` ou `bq` exige autorização.** No Git Bash, chame os `.cmd` do Cloud SDK.
- **ADC:** o usuário faz o login impersonando a `sa-dev-simulacao`.
- **Docker:** pare o Airflow antes do `dataform compile`.
- **`--args` do `gcloud run jobs execute`:** use `--inicio=AAAA-MM,--fim=AAAA-MM`.
- **Ambiente Python:** se o `.venv` do projeto der erro de acesso, use `UV_PROJECT_ENVIRONMENT` apontando para uma pasta temporária.
- **Commits:** sem menção a IA, com o autor noreply do GitHub (`.claude/rules/git.md`).
