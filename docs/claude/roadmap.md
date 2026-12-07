# Roadmap

Cada etapa tem um **critério de pronto com prova visível**, que pode ser usado direto no `/goal`. Marque os `[x]` ao concluir.
O que entra em cada etapa (hooks, skills, modo de trabalho) está em `docs/workflow-claude.md`. A arquitetura está em `docs/arquitetura.md`.

## Etapa 0: Ambiente Claude
- [x] CLAUDE.md, rules, subagentes, skills e hooks
- [x] Commit inicial (branch `chore/setup-claude`)
- [x] Push para o `origin` e merge (PR #1)

## Etapa 1: Arquitetura cloud (sessão normal)
- [x] `docs/arquitetura.md`: componentes, fluxo de dados, nomes dos recursos, região e estimativa de custo
- [x] Diagrama atualizado (`docs/arquitetura.excalidraw` + Mermaid em `docs/arquitetura.md`)
- [x] 2009–2010 sem LocationID: prefixo separado no GCS (`raw/yellow_legacy/`), tratamento no nível 3
- **Pronto:** você revisou e aprovou o documento

## Etapa 2: IAM mínimo (sessão normal, com o Antigravity)
- [x] `docs/iam.md`: tabela de papel → service account ou pessoa → por quê
- [x] Comandos reproduzíveis: `docs/iam-gcloud.md` e `docs/claude/iam-comandos-producao.md`
- [x] Provisionado e testado em `nyc-taxi-lab-dev` (4 testes mock em `docs/claude/iam-ambiente-simulado-dev.md`)
- [ ] Acesso do colega (leitura ou revisão, sem poder de alterar o projeto)
- [ ] Hook novo: `guard-iam.sh` (bloqueia `roles/owner`, `roles/editor` e a criação de chave JSON de service account)
- **Pronto:** `gcloud projects get-iam-policy $GCP_PROJECT` mostra só os papéis da tabela

## Etapa 3: CI/CD (sessão normal)
- [x] `.github/workflows/ci.yml`: `uv sync --locked`, `ruff check`, `ruff format --check` e `pytest` em cada PR e em cada push na `main`
- [ ] Nível 2: `cloudbuild.yaml` com trigger no merge da `main` (passo 14 da etapa 4)
- [ ] (opcional) GitHub Actions com Workload Identity Federation, sem chave JSON
- **Pronto:** o check do PR está verde no GitHub (`gh pr checks`)

## Etapa 4: Pipeline nível 1 (janela 2021-01+)

A ordem segue o caminho do dado e vai do mais barato ao mais caro. Tudo que roda local vem antes do que toca a GCP. **Primeiro o baseline de 2022 (passos 4 a 6): job de ingestão → GCS → load no BigQuery, com as contagens conferidas.** O Workflow e o Scheduler vêm por último: eles só ligam peças que já foram provadas.

> **Mudança de plano em 2026-12-01:** o Cloud Run Job deixou de aplicar o contrato PyArrow e só ingere (cópia fiel). O contrato de tipos passou para o BigQuery (`docs/arquitetura.md`, seção 6). Os passos foram renumerados.

Os passos 0, 1, 13 (dashboard, que é trabalho visual) e 14 são feitos em sessão normal. Do passo 2 ao 12, use `claude --agent orquestrador` com **um `/goal` por passo**, com a coluna "Pronto" como critério. Os passos que tocam a GCP pedem autorização antes de cada `gcloud`/`bq`.

| # | Passo | Arquivos | GCP? | Pronto (prova) |
|---|---|---|---|---|
| [x] 0 | Alinhar a documentação à arquitetura (`CLAUDE.md`, `docs/`, rules, `.env.example`). A infraestrutura já está provisionada | `docs/arquitetura.md`, `.env.example` | não | os docs não citam mais `raw/staging/trusted/marts` nem `year=/month=`, e o `.env.example` tem as variáveis de `docs/arquitetura.md` |
| [x] 1 | CI no GitHub | `.github/workflows/ci.yml` | não | check verde no PR |
| [x] 2 | Ingestão **local** com TDD: período e janela móvel de 5 meses, URL, download em streaming com retry, 403, caminho `dt=AAAA-MM-01` e zonas. Remove a tolerância a "nenhum teste" do CI | `ingestion/`, `tests/` | não | `uv run python -m ingestion --inicio 2022-01 --fim 2022-01 --destino local` gera o arquivo |
| [x] 3 | **Ingestão sem contrato**: cópia fiel do parquet, pré-checagem com `HEAD` (período informado à mão falha antes de baixar se um mês não existe no site; janela móvel tolera "não publicado"), remove `pyarrow` e `contrato.py`. `Dockerfile` + `.gcloudignore` | `ingestion/`, `tests/`, `Dockerfile` | não | 20 testes passando. Smoke: 2026-11/12 → exit 1 sem gravar; 2022-01 gravado com o tamanho do `Content-Length`; a imagem roda local |
| [x] 4 | **Baseline 2022 (1/3):** 2022 para o GCS (feito com 2022-01 → 2022-12) (`--destino gcs`), rodado local com ADC impersonando a `sa-ingestao` | nenhum código novo | sim | `gcloud storage ls -l gs://$GCS_BUCKET/raw/yellow/` com 6 meses e `raw/misc/taxi_zone_lookup.csv` |
| [x] 5 | **Baseline 2022 (2/3):** Cloud Run Job via `/deploy` (+ binding da `sa-workflows` no job e cleanup policy do Artifact Registry), executado com 2022-01 → 2022-12. Até o passo 14, o build usa o contorno da skill `/deploy` (lições aprendidas) | `Dockerfile` | sim | execução com sucesso em `gcloud run jobs executions list`, logs JSON com 6 meses "já existe" e 6 "gravado" |
| [x] 6 | **Baseline 2022 (3/3):** `LOAD DATA` de 2022 na `bronze.yellow_viagens` | `sql/bronze_yellow_2022.sql` | sim | dry-run informado; 12 partições `dt`; 2022-01 = **2.463.931** linhas e os demais meses = `num_rows` do rodapé |
| [x] 7 | Gabarito local: Q1–Q9 no DuckDB sobre 2022-01 (`uv add --dev duckdb`) | `tests/gabarito/` | não | `tests/gabarito/esperado_2022_01.json` gerado (determinístico, Q1 = 2.463.931 linhas e 19 colunas) + testes sintéticos das bordas (nulos, Q5, Q6, Q9) |
| [x] 8 | Dataform só com 2022-01 (repositório Git interno `nyc-taxi-dataform` já criado e validado com `sa-dataform`). **`bronze → silver` feito em 2026-12-02** (quarentena, `dim_zonas`, auditoria e 3 assertions; 2022-01 bate com o gabarito). **`gold` feita em 2026-12-02:** 5 tabelas incrementais por `dt` (`kpi_diario`, `qualidade_mensal`, `pagamentos_mensal`, `perfil_horario`, `zonas_mensal`), `protected`, `dependOnDependencyAssertions: true`, só colunas aditivas, com 10 assertions built-in + `gold_reconciliacao`. Hook novo: `dataform compile` ao editar `.sqlx` | `transformations/`, `tests/gabarito/`, `scripts/conferir_gold.py`, `sql/conferencia_gold_2022_01.sql` | sim | compilação e assertions passam, e **Q1–Q9 batem com o gabarito** (validado em 2026-12-02: `gold` executada sob a `sa-dataform` em 2022-01, 2023-02 e 2025-01 com 5 tabelas + 11 assertions `SUCCEEDED`; Q1–Q9 de 2022-01 = `esperado_2022_01_dedup.json`, a 2ª referência sobre a base deduplicada) |
| [x] 9 | **Contrato de tipos no SQL para 2021+:** *Stored Procedure* mensal acionada por `operation` do Dataform (`LOAD DATA OVERWRITE` em staging efêmera + `INFORMATION_SCHEMA.COLUMNS` + `DELETE` por `dt` + `INSERT … SELECT SAFE_CAST(...)` para o schema canônico, seção 6 de `docs/arquitetura.md`) | `transformations/` | sim | 2022-12, 2023-02 e 2025-01 entram na `bronze` com o mesmo schema e o `COUNT(*)` igual ao rodapé (validado em 2026-12-02: 2022-01, 2023-02 e 2025-01 com `bronze` = rodapé, invariante 0 e `cbd_congestion_fee` preenchido em 2025-01) |
| [ ] 10 | **Backfill 2021-01 → último mês publicado**: via Workflow (ou manual) em lotes por ano para respeitar a cota de 50 GiB/dia | nenhum código novo no job | sim | por `dt`: linhas da bronze = `num_rows` do footer de cada arquivo, e silver = bronze − duplicatas removidas (Q5), com dry-run informado antes |
| [x] 11 | Workflow híbrido (`[data_inicio, data_fim]`): `{}` agendado chama o job sem overrides + Dataform na janela móvel (`ignorar_ausentes: "true"`: a `bronze` pula o mês não publicado, sem IAM novo); `{"inicio", "fim"}` manual usa `containerOverrides` no job + `vars` no Dataform (estrito), aguardando polling até `SUCCEEDED`, com `try/retry` | `scheduling/pipeline.yaml`, `scheduling/workflow.sh`, `transformations/` | sim | `gcloud workflows run` manual (vazio e parametrizado) com sucesso (validado em 2026-12-02: manual 2026-07 `SUCCEEDED` em 220 s, com 25 ações do Dataform `SUCCEEDED`; 2026-12 falha no `HEAD` do job e o Workflow aborta antes do Dataform) |
| [x] 12 | Scheduler: cron **OAuth** (a API do Workflows recusa OIDC) com a `sa-scheduler`, segunda 6h `America/Sao_Paulo`, ativo | `scheduling/scheduler.sh` | sim | `gcloud scheduler jobs run` dispara o Workflow, e ele termina com sucesso (validado em 2026-12-02: janela 2026-07..11, job gravou 08 e 09 e pulou 10 e 11 como não publicados; Dataform `SUCCEEDED` em 347 s, com 25 ações) |
| [ ] 13 | Dashboard no Looker Studio sobre a `gold` | — | sim | relatório publicado |
| [ ] 14 | Nível 2: `cloudbuild.yaml` + trigger | `cloudbuild.yaml` | sim | um merge na `main` atualiza o job |

## Planejado: mapa das zonas (shapefile da TLC)
Só planejamento (decisão do usuário, 2026-12-01): **nada é criado antes de chegar a vez**. Entra depois do dashboard básico (passo 13), como evolução dele.
- **O que é:** `taxi_zones.zip` da TLC, com o polígono de cada uma das 263 zonas. Como o lookup, é um dado **estático** (carga única; recarrega só se a TLC mudar as zonas).
- **Por que fica fora do job e do SQL:** o BigQuery não lê shapefile, e o arquivo vem em EPSG:2263 (pés, plano de NY). Converter para GeoJSON em WGS84 (EPSG:4326) exige GDAL/`geopandas`, e esse é o caso "tratamento complexo demais para o BigQuery" previsto pelo usuário. Como o dado é estático, basta um **script único**, não um Cloud Run Job recorrente.
- **Passos previstos:**
  - [ ] Script de conversão: baixar o zip → reprojetar para EPSG:4326 → GeoJSON em `raw/misc/` (a ferramenta será decidida na hora).
  - [ ] `bq load` para `bronze.taxi_zones (LocationID, geom GEOGRAPHY)`, com `ST_SIMPLIFY` se os polígonos pesarem no mapa.
  - [ ] Gold com a métrica por zona + polígono, e um mapa de áreas preenchidas (Google Maps) no Looker Studio.
- **Reuso no nível 3:** os mesmos polígonos permitem o point-in-polygon (`ST_CONTAINS`) para dar `LocationID` às corridas de 2009–2010.

## Etapa 5: Apresentação
- [ ] Arquitetura, decisões, custos e perguntas sobre Python, Cloud Run, BigQuery e Logging

## Depois do MVP: nível 3
- [ ] Ampliar a janela de 2020 até 2011 (`data_inicio` no Dataform + backfill)
- [ ] Legado 2009–2010 (`raw/yellow_legacy/`): tradução do schema e decisão sobre LocationID (GIS com os polígonos do shapefile, ou validade pelas condições 1 a 4)
