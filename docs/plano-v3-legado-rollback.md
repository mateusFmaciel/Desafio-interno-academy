# Plano V3 (2009–2010 + Mapa de Zonas): Versionamento e Rollback

**Objetivo:** Habilitar a carga do legado `2009–2010` (point-in-polygon na `bronze`) e o mapa por zonas (`GEOGRAPHY` no Looker Studio) até segunda-feira (**2026-12-07**), mantendo **rollback rápido** e protegendo a V2 validada (`2026-08` e `2026-09`) e a cota de **10 GiB/dia**.

---

## 1. Pré-deploy obrigatório (congelar a V2)

Antes de editar código ou subir qualquer recurso:

1. **Git / Dataform:**
   - Criar a tag `v2-baseline-ok` na branch `deploy/lab-da-academy` (e enviar ao repositório Dataform `nyc-taxi-dataform-mateus`).
   - Desenvolver a V3 em uma branch separada (ex.: `feat/v3-legado-zonas`). Testar no Workflow manual passando `"branch": "feat/v3-legado-zonas"`.
2. **Cloud Workflows:**
   - Salvar localmente o YAML exato da revisão em produção (`000003-29b`, que usa `log_noop`), pois ele diverge de `scheduling/pipeline.yaml`.
3. **Cloud Run Job (`mateus-ingestao-yellow`):**
   - Se houver alteração em `ingestion/`, anotar a tag/digest da imagem atual em produção antes do build.

---

## 2. O que muda no deploy e como reverter

| Componente | Alteração na V3 | Risco na V2 (`2026-08`/`2026-09`) | Rollback |
|---|---|---|---|
| **Dataform (`contrato.js`, `bronze.js`)** | Aliases, `CASE` (`VendorID`, `payment_type`, `store_and_fwd_flag`), `ST_CONTAINS` e 4 colunas opcionais (`lat`/`lon`). | **Zero na leitura:** a V2 lista explicitamente as 21 colunas no `INSERT` e a `silver` lê só 12. | Compilar/executar o Dataform na tag `v2-baseline-ok` (`CREATE OR REPLACE PROCEDURE` restaura a V2). |
| **Tabela `mateus_bronze.yellow_viagens`** | `ADD COLUMN IF NOT EXISTS` das 4 colunas (`lat`/`lon`) + partições de teste (`2009-01`, `2015-06`). | Partições `2026-08` e `2026-09` não são tocadas se rodar apenas as janelas de teste. | `DELETE ... WHERE dt = DATE '2009-01-01'` nas tabelas afetadas (`bronze`/`silver`/`gold`). |
| **Tabela de polígonos (`GEOGRAPHY`)** | Nova tabela (263 zonas, idealmente simplificada com `ST_SIMPLIFY`) + declaração no Dataform. | **Zero** (100% aditiva; `dim_zonas` e `zonas_mensal` não mudam). | Não referenciar no painel (ou `DROP TABLE`). |
| **Cloud Workflows (`mateus-pipeline-yellow`)** | Liberar `< 201101` no modo manual (mantendo `log_noop` e o modo agendado intacto). | **Zero no agendamento:** `{}` lê `watermark.json` (`2026-09`). | Reimplantar o YAML salvo da revisão `000003-29b`. |
| **Cloud Run Job (`mateus-ingestao-yellow`)** | Apenas se `ingestion/` ainda não rotear `< 2011-01` para `raw/yellow_legacy/`. | Só roda quando chamado. | `gcloud run jobs update` apontando para a imagem/tag V2. |
| **Looker Studio** | Página nova (ou cópia do relatório) com o mapa coroplético por zona. | **Zero**, mantendo Páginas 1–4 intactas. | Ocultar/excluir a página do mapa. |

---

## 3. Pontos críticos de implementação (BigQuery / BI)

- **Point-in-polygon:** Usar `SAFE.ST_GEOGPOINT(lon, lat)` (**longitude primeiro**) após filtrar coordenadas inválidas, e fazer o `JOIN` espacial sobre pontos distintos arredondados (`ROUND(..., 4)`). Sem zona → `264` (*Unknown*).
- **Polígonos:** Validar todas as 263 geometrias na carga (`make_valid => TRUE` se necessário) e considerar `ST_SIMPLIFY` para não travar o mapa do Looker Studio.
- **Looker Studio:** Na consulta personalizada sobre `mateus_gold.zonas_mensal`, agregar por `location_id` **e `papel`** antes do `JOIN` com a tabela `GEOGRAPHY` (ou filtrar `papel` explícito), evitando duplicar corridas.
- **Ordem de testes (cota 10 GiB/dia):**
  1. `--dry_run` e execução incremental de `2026-09` (regressão, ~1,2 GiB).
  2. `2009-01` na branch `feat/v3-legado-zonas` (~5–6 GiB).
  3. `2015-06` no dia seguinte (~4 GiB) para validar `NullType` no `LOAD DATA`.
