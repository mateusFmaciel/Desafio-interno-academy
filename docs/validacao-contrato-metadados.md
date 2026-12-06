# Validação do contrato da bronze pelos metadados dos parquets (2011–2026)

Feita em 2026-12-06, só com o rodapé dos arquivos da TLC, sem baixar as corridas e sem custo na GCP.
Scripts: `scripts/mapear_schemas_tlc.py` (varredura) e `scripts/simular_contrato.py` (lê o contrato).
Resultado bruto: `dados/processed/schemas_tlc.json` (fora do git; rodar de novo usa o cache).

## Resultado

**Os 189 meses de 2011-01 a 2026-09 são compatíveis com o contrato: 189 carregam, 0 com risco, 0 parados.**

- Nenhum mês tem coluna crítica ausente nem coluna crítica 100% vazia.
- Nenhum tipo fica fora do que o `SAFE_CAST` converte sem perder valor.
- Há **27 eras de schema** (meses seguidos com schema idêntico). Muitas duram um mês só, porque os tipos das colunas opcionais mudam de um mês para o outro.
- Os rodapés somam **1.520.642.824 corridas** (o maior mês é 2012-03, com 16,1 M; o menor é 2020-04, com 238 mil, na pandemia).
- Foram baixados cerca de 2 MB de rodapés para descrever um acervo de mais de 20 GB.

## Como o contrato foi montado e o que esta validação prova

O contrato de 21 colunas (`transformations/includes/contrato.js`) foi desenhado a partir dos rodapés, com apoio de uma LLM:
- as 11 críticas são as colunas que a `gold` precisa e que existem em toda a era 2011+;
- as 10 opcionais são as que variam por era.

A ideia era o **contrato máximo**: carregar o máximo de meses de 2011 a 2026 e ainda resistir a mudanças futuras (coluna nova vira aviso, coluna opcional ausente vira `NULL`).

Esta varredura é a prova de que o desenho estava certo **em todos os meses**, e não só nas amostras usadas para desenhá-lo.

## O método

### Por que só o rodapé basta
Um parquet guarda no fim do arquivo um rodapé com o schema e as estatísticas:

```
[PAR1] [dados das corridas] [rodapé] [tamanho do rodapé: 4 bytes] [PAR1]
```

Com o cabeçalho HTTP `Range`, o leitor pede ao servidor só os últimos bytes do arquivo, descobre o tamanho do rodapé e baixa só ele. Em 2015-06, o rodapé tem 10.295 bytes de um arquivo de 171.760.764: 0,006%.

### O papel de cada ferramenta
| Ferramenta | Papel |
|---|---|
| Parquet | guarda no rodapé o nome, o tipo e o número de nulos de cada coluna, e o total de linhas |
| HTTP Range (CloudFront da TLC) | entrega só a faixa de bytes pedida (`206 Partial Content`) |
| DuckDB (`httpfs`) | faz os pedidos e devolve o rodapé como tabela (`parquet_schema` e `parquet_metadata`) |
| Python | percorre os meses, guarda o cache, repete com espera quando a TLC bloqueia e aplica as regras |
| `contrato.js` | o contrato do Dataform, lido direto pelo script, sem cópia |

### As 4 checagens por mês (comparando nomes sem diferenciar caixa, como a procedure)
| # | Checagem | Se falhar |
|---|---|---|
| 1 | as 11 críticas estão no arquivo | PARA (`ERRO_COLUNA_CRITICA` na procedure) |
| 2 | há coluna fora do contrato | aviso (`AVISO_COLUNA_EXTRA`) |
| 3 | o tipo converte sem perder valor | RISCO |
| 4 | alguma crítica vem 100% vazia (nulos = linhas) | RISCO |

Tabela de compatibilidade usada na checagem 3:

| Tipo do contrato | Tipos de origem aceitos |
|---|---|
| `INT64` | INT32, INT64 |
| `FLOAT64` | INT32, INT64, DOUBLE, FLOAT |
| `STRING` | texto |
| `TIMESTAMP` | INT64 marcado como Timestamp, em micro ou milissegundos |
| qualquer | coluna `NullType` (vazia): vira `NULL` |

## Como funciona por dentro (`scripts/mapear_schemas_tlc.py`)

### 1. Ler só o rodapé (`ler_rodape`)
Para cada mês, o script chama duas funções do DuckDB sobre a URL da TLC:

```python
con.execute("INSTALL httpfs; LOAD httpfs")      # o DuckDB passa a ler arquivos por HTTP

# nomes e tipos: uma linha por coluna
con.execute(f"SELECT name, type, CAST(logical_type AS VARCHAR) "
            f"FROM parquet_schema('{url}') WHERE name <> 'schema'")

# estatísticas: uma linha por coluna POR row group
con.execute(f"SELECT path_in_schema, sum(stats_null_count), sum(row_group_num_rows) "
            f"FROM parquet_metadata('{url}') GROUP BY path_in_schema")
```

Por baixo, a extensão `httpfs` faz um `HEAD` para saber o tamanho do arquivo e um `GET` com `Range` para o fim dele. Depois decodifica o rodapé (binário, no formato Thrift) e o devolve como tabela. Nenhum byte das corridas é baixado.

- **`type`** é o **tipo físico**: como os bytes estão gravados (INT32, INT64, DOUBLE, BYTE_ARRAY).
- **`logical_type`** é o **tipo lógico**: o significado desses bytes. Um INT64 marcado como `Timestamp(MICROS)` é uma data; um INT32 marcado como `NullType` é uma coluna sem valor nenhum.
- **`stats_null_count`** e **`row_group_num_rows`** vêm por row group (os blocos internos do arquivo), por isso o script soma por coluna. Os arquivos de 2009–2010 têm 1 row group; os mais novos podem ter vários.

A leitura repete com espera crescente (1, 2, 4, 8 e 16 s), porque o CloudFront responde 403 quando há leituras demais seguidas.

### 2. Guardar o histórico (`schemas_tlc.json`)
Cada mês vira uma entrada, e o arquivo é regravado depois de cada mês:

```json
"2015-06": {"linhas": 12324936, "colunas": [
  {"nome": "VendorID",    "fisico": "INT64", "logico": null,         "nulos": 0},
  {"nome": "airport_fee", "fisico": "INT32", "logico": "NullType()", "nulos": null}
]}
```

O JSON funciona como **checkpoint**: quando a TLC bloqueou em 2019-04, os 99 meses já estavam salvos. Na rodada seguinte, o script pulou os meses do cache e continuou de onde parou.

Em colunas `NullType`, o rodapé nem traz estatística (`"nulos": null`), porque não há valores. É o limite da checagem 4, citado mais abaixo.

### 3. Transformar o histórico em eras (`assinatura`)
Para cada mês, o script monta uma "assinatura": um texto com todas as colunas e tipos, ordenadas pelo nome em minúsculas:

```
airport_fee:INT32/NullType() | congestion_surcharge:INT32/NullType() | DOLocationID:INT64 | ...
```

Ordenar torna a comparação justa: dois meses com as mesmas colunas em ordem diferente têm o mesmo schema. Percorrendo os meses em ordem, uma assinatura igual à do mês anterior estende a era atual, e uma diferente abre uma era nova. "O que mudou" sai da comparação coluna a coluna com a era anterior.

### 4. Conferir o contrato (`avaliar`)
O script lê as 21 colunas direto do `contrato.js` (expressão regular sobre o bloco `COLUNAS_BRONZE`, em `scripts/simular_contrato.py`) e aplica as 4 checagens da seção anterior.

### O mesmo histórico serve para desenhar o contrato
Agregando o JSON por coluna (presença e tipos vistos, ignorando as colunas `NullType`), sai o insumo do desenho do contrato. O resultado bate com o contrato definido:

| Coluna | Presente em | Tipos vistos | Grafias |
|---|---|---|---|
| 19 colunas da era TPEP (`VendorID` … `airport_fee`) | **189/189** | — | — |
| `VendorID`, `PULocationID`, `DOLocationID` | 189/189 | INT32, INT64 | uma |
| `passenger_count`, `RatecodeID` | 189/189 | INT64, DOUBLE | uma |
| `airport_fee` | 189/189 | DOUBLE | `airport_fee`, `Airport_fee` |
| `cbd_congestion_fee` | 21/189 | DOUBLE | uma |
| `request_source` | 4/189 | texto | uma |

| O que o histórico mostra | Regra de desenho | No contrato |
|---|---|---|
| 19 colunas em todos os meses | podem ser críticas | as 11 críticas estão entre elas |
| colunas que só existem em parte dos meses | só podem ser opcionais | `cbd_congestion_fee` e `request_source` são opcionais |
| INT32 e INT64 na mesma coluna | usar o tipo mais largo | IDs em `INT64` |
| INT64 e DOUBLE na mesma coluna | o mais largo que cabe os dois | `passenger_count` e `RatecodeID` em `FLOAT64` |
| a mesma coluna com caixas diferentes | comparar nomes sem diferenciar caixa | é o que a procedure faz |

**O que o histórico não decide:** quais das 19 colunas sempre presentes são críticas. Isso é decisão de negócio: as 11 que a `gold` e as regras de qualidade usam. `extra` e `mta_tax`, por exemplo, existem em todos os meses, mas são opcionais porque a `gold` não depende delas.

**Um achado da varredura completa:** a `airport_fee` está presente nos 189 meses, inclusive em 2011, quando a taxa não existia; ela só vem vazia. Tudo indica que a TLC republicou o acervo antigo já no schema novo, e por isso a era 2011+ é tão uniforme nos nomes.

## As eras (fronteiras exatas)

| Período | O que muda |
|---|---|
| 2011-01 → 2014-07 | `congestion_surcharge` e `airport_fee` alternam entre DOUBLE e `NullType` quase mês a mês (as taxas ainda não existiam; a coluna vem vazia de um jeito ou de outro) |
| 2014-08 | `improvement_surcharge` vem `NullType` (a taxa começou em 2015) |
| 2014-09 → 2017-12 | era estável de 40 meses |
| 2018-01 → 2018-12 | `congestion_surcharge` volta a alternar; **2018-07**: `passenger_count` e `RatecodeID` passam de INT64 para DOUBLE |
| 2019-01 → 2020-07 | `congestion_surcharge` DOUBLE, preenchida (a taxa começou em 2019) |
| 2020-08 → 2023-01 | `airport_fee` alterna DOUBLE e `NullType` em 2020-10, depois estabiliza |
| **2023-02** → 2024-12 | IDs viram INT32; `passenger_count` e `RatecodeID` voltam a INT64; `airport_fee` vira **`Airport_fee`** |
| **2025-01** → 2026-05 | coluna nova `cbd_congestion_fee` |
| **2026-06** → 2026-09 | coluna nova `request_source` |

Nenhuma dessas mudanças afeta uma coluna crítica de forma que o contrato não absorva. As mudanças de 2014 a 2020 ficam quase todas nas colunas opcionais.

## Provas: estrutura (rodapé) x carga real (BigQuery)

| Meses | Prova |
|---|---|
| 2015-06, 2026-05 a 2026-09 | **carga real no BigQuery** (`lab-da-academy`): estrutura e valores. 2015-06: `bronze` = 12.324.936 (= rodapé), 12.004.570 aprovadas, invariante 0, sem drift registrado |
| demais 183 meses | **rodapé**: a estrutura é compatível com o contrato |

## O que esta validação não cobre
- **Valores.** O rodapé não mostra se um `payment_type` vale 99 ou se uma data está errada. Isso é papel das regras de quarentena e do invariante, na carga real.
- **A tabela de compatibilidade é um raciocínio sobre o `SAFE_CAST`**, confirmado na prática para os tipos que aparecem: INT32, INT64, DOUBLE e `NullType` (2015-06 e 2026).
- **A contagem de nulos é opcional no formato.** Se um rodapé não a trouxer, a checagem 4 não acusa nada naquele mês. Nos 189 meses, todos trouxeram.
- **2009–2010 estão fora:** têm outro schema e não carregam (ver `docs/exploracao-taxi-zones.md`).

## Como repetir
```powershell
uv run python scripts/mapear_schemas_tlc.py              # até o mês atual (usa o cache)
uv run python scripts/mapear_schemas_tlc.py --ate 2026-12
```
O CloudFront da TLC bloqueia (HTTP 403) depois de muitas leituras seguidas. O script espera 3 s entre os meses. Se for bloqueado, ele para e grava o que já leu; espere uns 30 minutos e rode de novo, e ele continua de onde parou.
