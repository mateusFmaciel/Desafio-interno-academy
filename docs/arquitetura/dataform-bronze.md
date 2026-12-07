# Dataform: camada bronze e schema drift híbrido

Módulo de estudo da bronze (`mateus_bronze`). Código: [`definitions/bronze/yellow_viagens.sqlx`](../../transformations/definitions/bronze/yellow_viagens.sqlx), [`includes/bronze.js`](../../transformations/includes/bronze.js) (a procedure) e [`includes/contrato.js`](../../transformations/includes/contrato.js) (o contrato). Decisão de arquitetura: `docs/claude/arquitetura.md`, seção 6. Visão geral: [`overview.md`](overview.md). Próxima camada: [`dataform-silver-gold.md`](dataform-silver-gold.md).

> **Ideia central:** o GCS guarda o parquet **exatamente** como a TLC publica. A bronze é onde essa bagunça de eras vira **um schema só**, de 21 colunas, um mês por vez. Ela também registra tudo o que mudou no caminho, sem parar o pipeline por mudança que não importa.

---

## 1. O que ela resolve

### 1.1 Por que tabela nativa, e não External Table direto no GCS

O caminho mais simples seria uma tabela externa sobre `raw/yellow/dt=*/`. Ela quebra com o erro **`cpp_type`**, porque o **tipo físico** da mesma coluna muda entre arquivos:

| Coluna | Até 2023-01 | A partir de 2023-02 |
|---|---|---|
| `VendorID`, `PULocationID`, `DOLocationID` | INT64 | INT32 |
| `passenger_count`, `RatecodeID` | DOUBLE | INT64 |
| `airport_fee` | `airport_fee` | `Airport_fee` (maiúsculo) |
| `cbd_congestion_fee` | não existe | existe desde 2025-01 |
| `request_source` | não existe | existe desde 2026-06 |

Uma tabela externa tem **um** schema para todos os arquivos. Por isso a bronze é uma **tabela nativa**, `mateus_bronze.yellow_viagens`, **particionada por `dt`**: cada mês é carregado com o schema **do próprio arquivo** e convertido para o schema canônico.

### 1.2 Por que `taxi_zone_lookup` pode ser externa

[`taxi_zone_lookup.sqlx`](../../transformations/definitions/bronze/taxi_zone_lookup.sqlx) é um `CREATE OR REPLACE EXTERNAL TABLE` sobre `raw/misc/taxi_zone_lookup.csv`. Aqui a tabela externa funciona porque:

- é **um arquivo só**, com **schema fixo** de 4 colunas declarado no SQL (`LocationID`, `Borough`, `Zone`, `service_zone`): não há eras;
- é minúsculo (265 linhas) e só a `silver.dim_zonas` o lê. Ler sempre do GCS custa praticamente nada;
- se a TLC atualizar o CSV, a tabela já enxerga a versão nova, sem recarga.

---

## 2. O contrato: 21 colunas, 3 tratamentos

O contrato está em **um lugar só**, [`includes/contrato.js`](../../transformations/includes/contrato.js) (l. 16–38). A tabela, a procedure e a silver leem dali.

| Tipo | Quantas | Quais | Se faltar no arquivo | Se vier uma a mais |
|---|---|---|---|---|
| **Crítica** | 11 | `VendorID`, `tpep_pickup_datetime`, `tpep_dropoff_datetime`, `passenger_count`, `trip_distance`, `PULocationID`, `DOLocationID`, `payment_type`, `fare_amount`, `tip_amount`, `total_amount` | `ERRO_COLUNA_CRITICA` + `RAISE`: **a carga para** | — |
| **Opcional** | 10 | `RatecodeID`, `store_and_fwd_flag`, `extra`, `mta_tax`, `tolls_amount`, `improvement_surcharge`, `congestion_surcharge`, `airport_fee`, `cbd_congestion_fee`, `request_source` | vira `NULL`, **sem registro** (é normal entre eras) | — |
| **Extra** (fora do contrato) | 0 a N | qualquer coluna nova da TLC | — | `AVISO_COLUNA_EXTRA`: **a carga segue** com as 21 |

**Por que essas 11 são críticas:** sustentam a chave da deduplicação (Q5), as regras de quarentena ou alguma métrica da gold. Sem elas, a silver e a gold calculariam errado **em silêncio**.

---

## 3. Anatomia da procedure `carregar_yellow_viagens`

A action `yellow_viagens` (tag `bronze`) é do tipo `operations` e roda 5 blocos em sequência ([`yellow_viagens.sqlx`](../../transformations/definitions/bronze/yellow_viagens.sqlx)):

1. `CREATE TABLE IF NOT EXISTS` com as 21 colunas + `dt`, `PARTITION BY dt` (l. 22–26).
2. `ALTER TABLE ... ADD COLUMN IF NOT EXISTS` das colunas que surgiram depois do baseline de 2022 (`COLUNAS_NOVAS`, l. 31–32): a tabela antiga ganha as colunas novas sem recarga.
3. `CREATE TABLE IF NOT EXISTS auditoria_schema_drift` (`dt`, `status`, `colunas_faltantes`, `colunas_extras`, `detectado_em`), particionada por `dt` (l. 39–47).
4. `CREATE OR REPLACE PROCEDURE carregar_yellow_viagens`, gerada por `procedimentoCarga()` (l. 51–56).
5. `CALL` da procedure com `data_inicio`, `data_fim`, `gcs_bucket` e `ignorar_ausentes` vindos das `vars` que o Workflow passa (l. 60–65).

### 3.1 O laço mensal

```mermaid
flowchart TD
    A["mes = data_inicio"] --> B{"mes <= data_fim?"}
    B -- não --> Z{"meses_carregados = 0?"}
    Z -- sim --> ZE["RAISE: nenhum mês no GCS"]
    Z -- não --> FIM["fim"]
    B -- sim --> L["LOAD DATA OVERWRITE<br/>_stg_yellow_AAAAMM (TTL 1 h)"]
    L -- "arquivo ausente + ignorar_ausentes" --> P["marca ausente, pula o mês"]
    L -- "outro erro" --> RE["RAISE (erro original)"]
    L -- ok --> IS["1 leitura do INFORMATION_SCHEMA.COLUMNS<br/>(staging + alvo) para um array"]
    IS --> C{"falta crítica?"}
    C -- sim --> CE["auditoria: ERRO_COLUNA_CRITICA<br/>RAISE (antes da transação)"]
    C -- não --> X{"coluna extra?"}
    X -- sim --> XA["auditoria: AVISO_COLUNA_EXTRA"]
    X -- não --> T
    XA --> T["BEGIN TRANSACTION<br/>DELETE dt = mes<br/>INSERT SAFE_CAST ...<br/>COMMIT"]
    T --> D["DROP staging"]
    D --> N["mes + 1"]
    P --> N
    N --> B
```

### 3.2 Passo a passo no código ([`includes/bronze.js`](../../transformations/includes/bronze.js))

1. **Staging por mês** (l. 41–54). Cada mês vira uma tabela `_stg_yellow_AAAAMM` no próprio dataset da bronze, via `LOAD DATA OVERWRITE ... FROM FILES (format = 'PARQUET')`. O BigQuery usa o schema **do arquivo** daquele mês, então não há conflito de tipo. Detalhes:
   - **TTL de 1 h** (`expiration_timestamp`): se algo falhar no meio, a staging some sozinha e não fica lixo cobrando armazenamento.
   - **Um nome por mês:** uma execução agendada e um backfill rodando ao mesmo tempo não leem a staging um do outro.
2. **Uma leitura de metadados** (l. 72–78). Lê `INFORMATION_SCHEMA.COLUMNS` **uma vez**, filtrando a staging e a tabela alvo, e guarda o resultado num array em memória. Todo o cruzamento com o contrato depois é feito sobre esse array, sem novas consultas. Guarda extra (l. 79–83): se a staging não aparecer no `INFORMATION_SCHEMA`, para com um erro próprio, em vez de registrar um falso "faltam todas as críticas".
3. **Cruzamento com o contrato** (l. 84–109). Num único `SELECT AS STRUCT`, calcula 4 coisas:
   - `criticas_faltantes`: críticas do contrato ausentes no arquivo;
   - `colunas_extras`: colunas do arquivo fora do contrato;
   - `colunas_alvo`: a lista de colunas de destino;
   - `selecao`: para cada coluna canônica, `SAFE_CAST(\`nome_no_arquivo\` AS tipo)` se existir, ou `CAST(NULL AS tipo)` se for uma opcional ausente.

   A comparação usa `LOWER()`, então `Airport_fee` e `airport_fee` são a mesma coluna.
4. **Crítica faltando** (l. 111–124). Grava `ERRO_COLUNA_CRITICA` na auditoria e faz `RAISE`, **antes** do `BEGIN TRANSACTION`:
   - o registro da auditoria **persiste**, porque está fora da transação;
   - **nada** entra na bronze, e o Dataform marca a action como `FAILED`;
   - a silver e a gold não rodam, porque dependem da bronze;
   - o Workflow falha e **não avança o watermark** (two-phase commit, ver [`workflows.md`](workflows.md)).
5. **Coluna extra** (l. 125–137). Grava `AVISO_COLUNA_EXTRA` e **segue**. A bronze recebe só as 21 conhecidas, e o valor da coluna nova continua no parquet do GCS. Dá para incorporá-la depois sem reingerir nada, e o dashboard não para.
6. **Auditoria sem duplicata.** Os dois `INSERT` na auditoria têm `NOT EXISTS ... IS NOT DISTINCT FROM`. Reprocessar o mesmo mês com o mesmo drift não cria outra linha: fica a primeira detecção (`detectado_em`).
7. **Troca atômica da partição** (l. 139–147):
   ```sql
   BEGIN TRANSACTION;
   DELETE FROM yellow_viagens WHERE dt = mes;
   INSERT INTO yellow_viagens (...) SELECT SAFE_CAST(...), DATE 'mes' FROM _stg_yellow_AAAAMM;
   COMMIT TRANSACTION;
   DROP TABLE IF EXISTS _stg_yellow_AAAAMM;
   ```
   É isso que torna a bronze **idempotente**: rodar o mesmo mês 2 vezes dá o mesmo resultado, sem duplicar. Se o `INSERT` falhar, o `DELETE` é desfeito junto (rollback), e a partição antiga continua lá.

### 3.3 A flag `ignorar_ausentes`

Ela existe para uma janela móvel que pode incluir um mês que a TLC ainda não publicou (não está no GCS). Com a flag, a procedure pula esse mês **com três proteções**:

| Proteção | Onde | Por quê |
|---|---|---|
| Só "arquivo inexistente" é tolerado | l. 55–63: regex na mensagem (`not found: uris`, `matched no files`, `no such object`) | Erro de permissão, bucket errado ou schema sobe intacto (`RAISE` sem mensagem repassa o original) |
| Só no **fim** da janela | l. 66–69 | A TLC publica em ordem: mês ausente seguido de um presente é um **buraco no meio**, e isso é erro |
| Pelo menos 1 mês carregado | l. 152–154 | Um bucket vazio ou errado não pode passar como "nada publicado" |

O valor chega como texto e é validado na **compilação** por `ignorarAusentes()` ([`includes/silver.js`](../../transformations/includes/silver.js), l. 86–92): só `"true"` ou `"false"`, nunca vira SQL.

**Hoje o Workflow sempre passa `"false"`**, porque os dois modos só chegam ao Dataform com meses já conferidos na TLC. A flag fica disponível para uma execução manual do Dataform com janela móvel.

---

## 4. Trade-offs

### 4.1 Onde padronizar o schema (comparativo da apresentação, `memoria/aprendizados.md`)

| Opção | Ganho | Problema |
|---|---|---|
| **Stored procedure mensal tipada na bronze** (escolhida) | GCS continua imutável; cópia fiel; sem risco de memória; contrato versionado no Dataform; custo de cerca de US$ 1/mês | Lógica em SQL dinâmico (`EXECUTE IMMEDIATE`), menos legível |
| PyArrow no Cloud Run (reescrever o parquet) | Arquivos já padronizados no GCS | Risco de OOM (o disco do Cloud Run é RAM), dependência pesada no job, e o GCS deixa de ser a cópia fiel: mudar o contrato exige reingerir |
| `TO_JSON` / coluna JSON nativa | Absorve qualquer schema | No dado tabular da TLC, infla os timestamps (cerca de 30%) e traz risco de caixa (`$.Airport_fee` × `$.airport_fee`) |
| Parquet → CSV/JSONL/`STRING` | Simples | Mais caro e mais lento |

Evolução corporativa, em escala de TB: BigLake + Apache Iceberg.

### 4.2 Outras escolhas

| Escolha | Ganho | Custo / risco |
|---|---|---|
| Staging real com TTL, no dataset da bronze | O `INFORMATION_SCHEMA.COLUMNS` do dataset enxerga staging e alvo numa só leitura; some sozinha se algo falhar | Um objeto a mais por mês durante a carga |
| Guardar as 21 colunas na bronze | Armazenamento colunar: coluna que ninguém lê **não custa leitura**; uma opcional passa a ser usada sem reingerir | Um pouco mais de armazenamento |
| Crítica faltando para tudo | Nunca grava dado incompleto em silêncio | Uma mudança da TLC numa crítica para o pipeline até alguém agir |
| Extra só avisa | O dashboard não para por uma coluna que ninguém usa ainda | Alguém precisa olhar a auditoria |
| `SAFE_CAST` em vez de `CAST` | Um valor impossível vira `NULL`, sem derrubar o mês inteiro | Um erro de tipo vira `NULL`; quem pega isso são as regras de quarentena da silver |
