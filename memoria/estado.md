# Estado

- **Atualizado em:** 2026-12-02. `main` com os PRs #5 (ingestão), gabarito, #6 (EDA) e o PR de `feat/dataform-bronze-silver` mergeados. Branch atual: **`feat/dataform-gold`**, com a `gold` validada na GCP e **ainda sem commit** (o usuário revisa antes).
- **Fase atual:** etapa 4. O **passo 8 está concluído** (`docs/roadmap.md`), e os passos 0 a 9 estão feitos. Próximo: o passo 10 (backfill). **Prazo do usuário: quinta-feira, 13h.**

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
- **`scripts/conferir_gold.py`:** usa a API REST do BigQuery, com `--dry-run` e teto de 100 MiB por consulta. As consultas ficam em `sql/conferencia_gold_2022_01.sql`.

## Próximo passo (foco da sessão)
1. **Revisão do usuário e commit** da `feat/dataform-gold` (skill `commitar`), seguidos do PR.
2. **Backfill do MVP, ajustado para 2022–2026** (decisão do usuário: a janela de 2021 sai do nível 1). O último mês publicado é **2026-09**.
   - Ingerir no GCS os meses que faltam.
   - Executar o grafo (`--tags bronze silver gold`) em lotes, por ano.
   - Fazer o dry-run de cada lote antes, por causa da cota de 50 GiB/dia. Referência: a `gold` custa cerca de 0,9 GiB por mês.
   - Atualizar o passo 10 de `docs/roadmap.md`, o `data_inicio` de `docs/arquitetura.md` e o `CLAUDE.md`, que ainda dizem 2021-01.

**Pronto sugerido para o `/goal` do backfill:**
- o invariante dá 0 e a `gold_reconciliacao` passa em todos os meses de 2022-01 a 2026-09;
- `bronze` = rodapé de cada arquivo.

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
- `commitar` para os commits da `gold`;
- `revisar-entrega` antes de dar o backfill por pronto.

## Armadilhas (as permanentes estão em `memoria/aprendizados.md`)
- **Todo `gcloud` ou `bq` exige autorização.** No Git Bash, chame os `.cmd` do Cloud SDK.
- **ADC:** o usuário faz o login impersonando a `sa-dev-simulacao`.
- **Docker:** pare o Airflow antes do `dataform compile`.
- **`--args` do `gcloud run jobs execute`:** use `--inicio=AAAA-MM,--fim=AAAA-MM`.
- **Ambiente Python:** se o `.venv` do projeto der erro de acesso, use `UV_PROJECT_ENVIRONMENT` apontando para uma pasta temporária.
- **Commits:** sem menção a IA, com o autor noreply do GitHub (`.claude/rules/git.md`).
