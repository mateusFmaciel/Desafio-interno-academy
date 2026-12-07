# Tratamento de schema no pipeline Yellow Taxi: contexto para avaliar uma proposta de mudança

Documento técnico para um agente revisor. Ele descreve **como o schema é tratado hoje** (camada a camada, com referência a arquivo e linha), as **fragilidades conhecidas**, as **restrições** que qualquer proposta precisa respeitar e **como validar**. A proposta a avaliar está na seção 9.

Tudo aqui foi conferido no código da branch `deploy/lab-da-academy` em 2026-12-03. Onde algo é inferência e não fato medido, está marcado como tal.

---

## 1. Contexto em uma página

- **Fonte:** arquivos Parquet mensais da TLC (NYC Yellow Taxi), um por mês, de 2009 até hoje (último publicado: 2026-09). URL: `https://d37ci6vzurychx.cloudfront.net/trip-data/yellow_tripdata_AAAA-MM.parquet`.
- **Fluxo:** Cloud Scheduler → Cloud Workflows → Cloud Run Job (Python, só ingere) → GCS (`raw/yellow/dt=AAAA-MM-01/`) → Dataform (BigQuery): `bronze` → `silver` → `gold` → Looker Studio.
- **Escopo atual:** 2011-01 em diante. O legado 2009–2010 (sem `LocationID`, outro schema) fica em `raw/yellow_legacy/` e **não** entra na `bronze`. O Workflow recusa backfill antes de 2011-01.
- **Ambientes:**
  - dev (`nyc-taxi-lab-dev`), datasets `bronze`, `silver`, `gold`, `dataform_assertions`, cota de consulta de 50 GiB/dia;
  - corporativo (`lab-da-academy`), datasets `mateus_bronze`, `mateus_silver`, `mateus_gold`, `mateus_assertions`, **cota de 10 GiB/dia**. Os nomes `mateus_*` estão fixos nos `.sqlx` da branch `deploy/lab-da-academy`.
- **Custo medido por mês processado:** `bronze` ~0 GiB de consulta (o `LOAD DATA` não cobra leitura), `silver` ~1,5 GiB, `gold` ~0,9 GiB, **total ~2,4 GiB**.
- **Prazo:** apresentação em 2026-12-03, 13h. Proposta que não seja trivial e segura é, em princípio, para depois da apresentação.

---

## 2. Onde o schema é tratado, camada a camada

| Camada | Responsabilidade de schema | Onde |
|---|---|---|
| **Cloud Run Job** | **Nenhuma.** Cópia fiel do parquet da TLC, byte a byte. Não lê o arquivo (sem pyarrow/polars). Decisão do dono do projeto em 2026-12-01. | `ingestion/` |
| **`bronze`** | **Contrato de 21 colunas e tipos físicos.** Uma stored procedure carrega um mês por vez numa staging com o schema do arquivo e converte para o contrato com `SAFE_CAST`. | `transformations/includes/bronze.js`, `includes/contrato.js`, `definitions/bronze/yellow_viagens.sqlx` |
| **`silver`** | **Tipos semânticos e nomes finais.** Novo `SAFE_CAST` de todas as colunas (a maioria vira no-op), com renomeação (`VendorID` → `vendor_id` etc.) e `passenger_count`/`RatecodeID` de FLOAT64 para INT64. Depois, deduplicação (Q5) e quarentena (11 regras). | `transformations/includes/silver.js`, `definitions/silver/*.sqlx` |
| **`gold`** | Nenhuma: só agrega colunas já tipadas da `silver`. | `definitions/gold/*.sqlx`, `includes/gold.js` |

### 2.1 O contrato (fonte única)

`transformations/includes/contrato.js:5` define `COLUNAS_BRONZE`, com as 21 colunas e seus tipos. O mesmo array gera:
- o `CREATE TABLE IF NOT EXISTS` da `bronze` (`definitions/bronze/yellow_viagens.sqlx:22`);
- o `ALTER TABLE … ADD COLUMN IF NOT EXISTS` das colunas que surgiram depois do baseline de 2022 (`COLUNAS_NOVAS`, `contrato.js:30`, aplicado em `yellow_viagens.sqlx:32`);
- o literal `UNNEST([STRUCT(ordem, nome) …])` que a procedure usa para validar e mapear (`contratoComoArray`, `contrato.js:39`).

| Colunas | Tipo na `bronze` | Variação real na origem |
|---|---|---|
| `VendorID`, `PULocationID`, `DOLocationID` | INT64 | INT64 até 2023-01, INT32 a partir de 2023-02 |
| `tpep_pickup_datetime`, `tpep_dropoff_datetime` | TIMESTAMP (µs) | µs em todos os anos verificados |
| `passenger_count`, `RatecodeID` | FLOAT64 (vira INT64 só na `silver`) | DOUBLE até 2023-01, INT64 a partir de 2023-02 |
| `store_and_fwd_flag`, `request_source` | STRING | `large_string` a partir de 2023-02; `request_source` só a partir de 2026-06 |
| `payment_type` | INT64 | estável |
| `fare_amount` … `airport_fee`, `cbd_congestion_fee` (valores) | FLOAT64 | `Airport_fee` maiúsculo a partir de 2023-02; `cbd_congestion_fee` só a partir de 2025-01 |

**Evidência de cobertura** (`docs/dashboard-spec.md`, seção 1, achado 1): numa EDA local em DuckDB com 7 meses-sentinela (2011-01, 2015-06, 2019-06, 2022-01, 2023-02, 2025-01 e 2026-09), nenhum mês trouxe coluna fora do contrato, e o `TRY_CAST` não perdeu nenhum valor. **Ressalva:** são 7 sentinelas, não os ~190 meses de 2011 a 2026.

### 2.2 A procedure da `bronze` (por mês)

Fonte: `transformations/includes/bronze.js` (gera `carregar_yellow_viagens`). Descrição detalhada com o código completo em `docs/schema-drift-stored-procedure.md`. Para cada mês de `[data_inicio, data_fim]`:

1. **Staging com o schema do arquivo** (`bronze.js:40`): `LOAD DATA OVERWRITE _stg_yellow_AAAAMM … FROM FILES (format = 'PARQUET', uris = [...])`, com expiração de 1 h. Um arquivo só tem schema homogêneo, então esse passo não sofre o conflito de tipos entre meses.
2. **Fail-fast de coluna nova** (`bronze.js:65-72`): coluna da staging fora do contrato faz `RAISE` com o mês e o nome.
3. **Mapeamento dinâmico** (`bronze.js:~76-90`): `INFORMATION_SCHEMA.COLUMNS` do alvo × staging, comparando nomes com `LOWER()` (resolve `Airport_fee`). Coluna presente vira `SAFE_CAST(col AS tipo_alvo)`; ausente vira `CAST(NULL AS tipo_alvo)` (`bronze.js:82`).
4. **Troca atômica da partição** (`bronze.js:93`): `BEGIN TRANSACTION; DELETE … WHERE dt = mes; INSERT …; COMMIT`. Em seguida, `DROP` da staging (fora da transação).
5. **Mês ausente no GCS** (`bronze.js:47`): só com `ignorar_ausentes = TRUE`, o erro de arquivo inexistente é tolerado, desde que seja no **fim** da janela e que pelo menos um mês carregue (`bronze.js:105`). Hoje o Workflow sempre passa `FALSE`.

Cada execução do Dataform recria a procedure (`CREATE OR REPLACE PROCEDURE`), roda o `CREATE TABLE IF NOT EXISTS`, o `ALTER … ADD COLUMN IF NOT EXISTS` e o `CALL` (`yellow_viagens.sqlx:44`).

### 2.3 A tipagem da `silver`

`transformations/includes/silver.js:86` (`corridasClassificadas`) monta o CTE `tipadas` (`silver.js:91`) com `SAFE_CAST` de todas as 21 colunas e nomes finais, a deduplicação `deduplicadas` (`silver.js:120`, `QUALIFY ROW_NUMBER()`) e o array `motivos_quarentena`.

A função é chamada **duas vezes**, uma para `silver.yellow_viagens` (aprovadas) e outra para `silver.yellow_viagens_quarentena` (`definitions/silver/yellow_viagens.sqlx:26` e `yellow_viagens_quarentena.sqlx:29`). Por isso a `bronze` do mês é lida e deduplicada duas vezes. A `silver.auditoria_deduplicacao` lê a `bronze` uma terceira vez.

---

## 3. Comportamento por cenário de drift (hoje)

| Cenário | O que acontece | Falha visível? |
|---|---|---|
| Tipo físico muda (INT32 × INT64, DOUBLE × INT64, `large_string`) | A staging recebe o tipo do arquivo; o `SAFE_CAST` converte para o contrato | Sem falha: é o caso previsto |
| Nome muda só de maiúsculas (`Airport_fee`) | O `LOWER()` casa com a coluna canônica | Sem falha: é o caso previsto |
| Coluna do contrato ausente na era | `CAST(NULL AS tipo)` | Sem falha (`NULL` legítimo da era) |
| **Coluna nova fora do contrato** | `RAISE`: a carga do mês para, o Workflow falha e o watermark não avança | **Sim**, e alta: bloqueia o pipeline até alterarem o código |
| **Coluna renomeada** pela TLC (nome diferente, não só caixa) | O nome novo cai em "fora do contrato" (`RAISE`) **e** a coluna antiga vira `NULL` | Sim, via `RAISE` |
| **Valor que não converte** no `SAFE_CAST` da `bronze` (ex.: tipo novo incompatível) | Vira `NULL` **em silêncio** | **Não.** A corrida pode cair na quarentena por outra regra (ex.: timestamp nulo falha `ordem`/`duracao`), atribuída ao motivo errado |
| `passenger_count`/`RatecodeID` fracionário (ex.: 1,5) | O `SAFE_CAST(FLOAT64 AS INT64)` da `silver` **arredonda** (metade para longe do zero). Só vira `NULL` em overflow ou NaN | **Não** (comportamento do BigQuery; nenhuma métrica conta isso) |
| Arquivo do mês corrompido ou ilegível | O `LOAD DATA` falha; com `ignorar_ausentes = FALSE`, sobe o erro | Sim |
| Mês 2009–2010 (legado) | Bloqueado antes (Workflow `< 2011-01`; o job grava em outro prefixo) | Sim (recusa explícita) |

---

## 4. Fragilidades conhecidas

Ordenadas por impacto na confiabilidade do dado.

1. **`SAFE_CAST` silencioso na `bronze` e na `silver`.** Uma perda de valor na conversão não é contada nem registrada. Não há métrica "valores perdidos por coluna e mês", e o efeito aparece, no máximo, como quarentena atribuída a outra regra. Para valores e taxas (FLOAT64), um `NULL` silencioso reduz somas da `gold` sem alarme. *Registrado como pendência em `memoria/estado.md`.*
2. **Fail-fast bloqueante para coluna nova.** É correto para integridade, mas uma coluna nova inofensiva publicada pela TLC (como foi `cbd_congestion_fee` e `request_source`) para o pipeline inteiro até alguém alterar `contrato.js` (+ `COLUNAS_NOVAS`) e republicar. Não existe modo "aceitar e registrar".
3. **Sem registro do schema de origem por mês.** O schema de cada staging é descartado no `DROP`. Não há tabela de auditoria do tipo "mês × coluna × tipo de origem", então a variação só é conhecida por documentação manual (seção 2.1).
4. **Tipagem feita duas vezes.** A `bronze` aplica o contrato físico e a `silver` faz `SAFE_CAST` de novo em todas as colunas. Quase todas são no-op, e a responsabilidade fica dividida: `passenger_count`/`RatecodeID` mudam de tipo na `silver`, o resto na `bronze`.
5. **Leituras repetidas da `bronze`.** Deduplicação e classificação calculadas duas vezes (aprovadas e quarentena) e a auditoria numa terceira leitura. O custo é ~1,5 GiB por mês na `silver`. Não é problema de schema em si, mas qualquer proposta que mexa na `silver` pode resolver junto.
6. **Validação de cobertura por amostragem.** O contrato foi validado em 7 meses-sentinela. Os meses de 2011 a 2020 ainda não passaram pela `bronze` no GCP (o backfill é o passo 10 do roadmap).
7. **Mensagem de erro como contrato.** A tolerância a mês ausente depende da regex `not found: uris|matched no files|no such object` sobre `@@error.message`. Se o BigQuery mudar a redação, o comportamento muda. Hoje o efeito é mitigado porque o Workflow usa `FALSE`.
8. **Prefixo de dataset fixo por ambiente.** Os `mateus_*` estão escritos nos `.sqlx` da branch corporativa, o que impede a mesma `main` servir os dois ambientes.

---

## 5. Restrições (a proposta precisa respeitá-las ou justificar a quebra)

- **O job só ingere.** Nada de contrato, cast, renomeação ou reescrita do parquet no Cloud Run Job, nem `pyarrow`/`polars` em produção. Mudar isso é decisão do dono do projeto (registrada em 2026-12-01).
- **IAM mínimo, sem papel novo se possível.** A `sa-dataform` tem `bigquery.jobUser` (projeto), `bigquery.dataEditor` nos 4 datasets e `storage.objectViewer` no bucket raw. Uma proposta que exija conexão BigLake, Dataproc ou outro serviço precisa listar o IAM novo e quem o aplica (o admin corporativo).
- **Cota de consulta:** 10 GiB/dia no corporativo. Qualquer custo extra por mês multiplica no backfill de ~190 meses.
- **Medallion estrito:** a `gold` só lê a `silver`. A `bronze` é tabela **nativa** particionada por `dt` (mês do arquivo). Tabela externa sobre todos os meses já foi descartada: quebra com erro `cpp_type` pela variação de tipos.
- **Idempotência por partição `dt`:** rodar o mesmo mês de novo não duplica nada.
- **Dataform core 3.1.10**, compilado localmente via Docker (`transformations/dataform.sh compile`), nos dois modos da var `ignorar_ausentes`.
- **Testes sem GCP:** `uv run pytest` não toca a nuvem. Validação na GCP só com autorização explícita do dono, e com dry-run antes.

---

## 6. Alternativas já avaliadas (para não serem repropostas sem fato novo)

Registro em `memoria/aprendizados.md` (2026-12-01):

| Alternativa | Veredito na época | Motivo |
|---|---|---|
| Converter Parquet → CSV/JSONL ou tudo para `STRING` | Descartada | Mais cara e mais lenta, e perde tipos |
| `TO_JSON` nativo (shredding no Capacitor) | Descartada para este dado tabular | Infla timestamps (~30%) e é sensível a maiúsculas (`$.Airport_fee`) |
| PyArrow no Cloud Run (contrato no job) | Descartada no MVP | Viola "o job só ingere" e tem risco de OOM; corta ~50% de storage com BigLake no Nível 3 |
| **Stored procedure mensal tipada na `bronze`** | **Escolhida** | ~US$ 1/mês, `raw` imutável, zero OOM |
| BigLake + Apache Iceberg | Evolução corporativa futura | Faz sentido em escala TB+, mas exige conexão e IAM novos |

---

## 7. Como validar uma proposta

1. **Compilação:** `bash transformations/dataform.sh compile` sem erros, também com `--vars=ignorar_ausentes=true`. Verificar o grafo compilado (`--json`): sem ciclo e com as dependências de assertions intactas. Uma assertion da `gold` que referencie a `silver` já gerou ciclo uma vez.
2. **Testes offline:** `uv run pytest`, `uv run ruff check .` e `uv run ruff format --check .`.
3. **Equivalência numérica em 2022-01** (gabarito DuckDB em `tests/gabarito/`):
   - `bronze` = **2.463.931** linhas (rodapé do parquet);
   - `silver` aprovadas + quarentena = **2.452.562**, com soma de `total_amount` de 47.411.294,73;
   - Q1–Q9 da `gold` iguais a `tests/gabarito/esperado_2022_01_dedup.json` (`scripts/conferir_gold.py`, que usa dry-run e teto de bytes).
4. **Invariante por mês** (assertion `silver_invariante_contagem`): linhas da `bronze` = aprovadas + quarentena + duplicatas removidas.
5. **Meses de eras diferentes:** 2022-01 (baseline), 2023-02 (INT32 e `Airport_fee`), 2025-01 (`cbd_congestion_fee`) e 2026-07..09 (`request_source`). Todos já validados na GCP com a solução atual, então servem de regressão.
6. **Custo:** dry-run das consultas novas por mês, comparado com os ~2,4 GiB atuais.

---

## 8. Critérios de avaliação e formato da resposta esperada

Avalie a proposta da seção 9 e responda nesta ordem:

1. **Veredito:** adotar, adotar com ajustes ou não adotar, em uma frase.
2. **Quais fragilidades da seção 4 ela resolve**, citando os números, e quais **cria**.
3. **Restrições da seção 5 que ela quebra**, se alguma, e se a quebra se justifica.
4. **Impacto em custo** (GiB por mês e no backfill de ~190 meses) e em **IAM** (papéis novos e para quem).
5. **Arquivos que mudam**, com o que muda em cada um.
6. **Plano de validação**, usando a seção 7 e acrescentando o que faltar.
7. **Risco de migração:** os meses já carregados (2022, 2023-02, 2025-01, 2026-07..09) precisam ser recarregados? Com que custo?
8. **Se cabe antes da apresentação** (2026-12-03, 13h) ou só depois.

Separe o que é **fato verificável** (no código, na documentação do BigQuery/Dataform) do que é **inferência**.

---

## 9. Proposta a avaliar

> *(cole aqui a proposta)*

---

## 10. Arquivos de referência

| Arquivo | Conteúdo |
|---|---|
| `transformations/includes/contrato.js` | contrato de 21 colunas (fonte única) |
| `transformations/includes/bronze.js` | gerador da procedure `carregar_yellow_viagens` |
| `transformations/definitions/bronze/yellow_viagens.sqlx` | `CREATE TABLE`, `ALTER ADD COLUMN`, `CALL` |
| `transformations/includes/silver.js` | tipagem semântica, deduplicação Q5, 11 regras de quarentena |
| `transformations/definitions/silver/*.sqlx` | aprovadas, quarentena, auditoria, `dim_zonas` |
| `transformations/definitions/assertions/*.sqlx` | invariante, chave Q5, quarentena com motivo, reconciliação da `gold` |
| `docs/schema-drift-stored-procedure.md` | a procedure explicada, com o SQL completo |
| `docs/arquitetura.md` (seção 6) | camadas e tabela de tipos |
| `docs/dashboard-spec.md` (seções 1–3) | EDA das eras, contrato da `silver` |
| `docs/dataset.md` | eras do dataset e armadilhas |
| `memoria/aprendizados.md` | alternativas avaliadas, lições |
