---
paths:
  - "ingestion/**"
  - "tests/**"
---

# Ingestão (Cloud Run Job em Python)

Detalhes do dataset em `docs/dataset.md`. Resumo do que mais quebra:

- **URL:** `https://d37ci6vzurychx.cloudfront.net/trip-data/yellow_tripdata_AAAA-MM.parquet`
- **Mês ainda não publicado:** responde **HTTP 403** (não 404). Trate como "sem dados" e registre no log. Qualquer outro erro é falha.
- **O CloudFront limita requisições:** use retry com backoff exponencial e baixe poucos arquivos em paralelo (no máximo 2 ou 3).
- **Arquivos grandes:** 2009 e 2010 têm cerca de 470 MB por mês. Baixe em streaming (por chunks), sem carregar o arquivo inteiro na memória.
- **Não existe um schema único.** São 3 eras (2009, 2010 e 2011+) e os tipos mudam dentro de 2011+ (INT ↔ DOUBLE, `airport_fee` ↔ `Airport_fee`, colunas novas). A camada bruta guarda o arquivo **como veio**. A normalização acontece depois, no BigQuery/Dataform.
- **Destino:** `gs://<bucket>/raw/yellow/year=AAAA/month=MM/yellow_tripdata_AAAA-MM.parquet`. Sobrescrever o mesmo caminho é o que torna a carga idempotente.
- **Entrada:** um mês ou uma janela (`--inicio AAAA-MM --fim AAAA-MM`), por argumento ou variável de ambiente.
- **Saída:** logs em JSON no stdout (o Cloud Logging lê automaticamente) e exit code diferente de 0 em caso de falha, para o Workflow perceber o erro.

## Testes: essenciais e explicáveis (o usuário precisa entender cada um)
- Siga `docs/testes.md`. Cada teste tem uma docstring de uma linha ("Protege contra …") e uma linha na tabela desse arquivo.
- Priorize as funções puras: montar a URL, montar o caminho no GCS, validar o período e tratar o 403 como "sem dados". Mantenha poucos testes, cada um com um propósito claro.
- Nunca use rede ou GCP de verdade. Use fakes simples, de poucas linhas, nada de mock em cadeia. Para dados, um parquet de poucas linhas em `tmp_path`.
- Asserts comparam o valor completo.
- Nunca apague, pule ou afrouxe um teste para ele passar. Se o teste estiver errado, explique o porquê antes de mudar.
