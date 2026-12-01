# Estado

- **Atualizado em:** 2026-12-01, branch `feat/ingestao-local` (push feito, **PR ainda não aberto**)
- **Fase atual:** etapa 4, **passo 2 (ingestão local com TDD) feito**. Próximo: abrir o PR e seguir para o passo 3 (gabarito DuckDB de 2022-01) (`docs/roadmap.md`).

## Feito nesta sessão
- **Spike dos rodapés** de 2021-01 a 2026-06 (HTTP Range, sem baixar arquivos): timestamps em µs em todos; `request_source` é string (2026+); a partir de **2023** os IDs viram INT32, `passenger_count`/`RatecodeID` viram INT64, `store_and_fwd_flag` vira `large_string` e `airport_fee` vira `Airport_fee`. Tabela de tipos fechada em `docs/arquitetura.md` (seção 5) e `docs/dataset.md` corrigido.
- **`ingestion/`** (`python -m ingestion`): `periodo` (intervalo e janela móvel de 5 meses), `caminhos`, `download` (streaming, retry com backoff em 403/429/5xx/erro de rede), `contrato` (schema único, lotes com `iter_batches`, falha em coluna desconhecida), `destino` (`DestinoLocal` e `DestinoGcs`), `job` (zonas + meses, idempotente, exit code) e `cli` (argumentos ou variáveis `INGESTAO_INICIO`, `INGESTAO_FIM`, `INGESTAO_DESTINO`, `INGESTAO_RAIZ_LOCAL`, `GCS_BUCKET`).
- **20 testes offline** (`httpx.MockTransport` + `DestinoLocal` em `tmp_path`), listados em `docs/testes.md`. O CI não aceita mais zero testes.
- **Smoke real** (destino local em `/tmp/nyc-smoke`, apagado depois): 2022-01, 2023-06 e 2025-01 saíram com schema idêntico e o mesmo número de linhas da origem; zonas com 265 linhas; a 2ª execução pulou o download.
- Revisão do `code-reviewer`: sem crítico. Corrigidos o fechamento do `ParquetFile`, o `hoje` único, a coluna no erro de cast e os testes de falha.

## Decisões tomadas
- Nível 1 com janela 2021-01+, validada em 2022-01. Produção: `pyarrow`, `httpx` e `google-cloud-storage` (sem polars). O `duckdb` só no grupo `--dev`, no passo 3.
- **403:** mês dentro da janela de 5 meses (ou mais novo) = "ainda não publicado" (log INFO, exit 0). Mês mais antigo ou qualquer outro erro = exit 1. Um mês com falha não impede os outros.
- **Idempotência:** pular se o objeto já existe no destino (meses e zonas).
- **Legado 2009–2010:** cópia fiel, sem contrato, em `raw/yellow_legacy/`.
- **Download:** em blocos para um arquivo temporário (`.parcial` + rename), depois contrato em lotes e upload.
- O contrato só padroniza a forma. Uma coluna fora do contrato faz o mês falhar, para não sumir em silêncio.

## Pendências da ingestão (do code-reviewer, decidir depois)
- **Refazer meses já gravados:** "pular se existe" não regrava quando o contrato muda ou a TLC republica. Proposta: `--forcar` / `INGESTAO_FORCAR` ou comparar o ETag da origem.
- **Memória do job (passo 5):** o disco do Cloud Run é RAM, e bruto + saída coexistem (cerca de 2× o arquivo). 1 GiB para 2021+; 2 GiB se rodar o legado.
- **Upload no GCS:** definir `timeout`/`retry` explícitos em `DestinoGcs.enviar` (passo 5). O `DestinoGcs` só é coberto pelo smoke do `/deploy`.
- Testes extras opcionais: retry em `httpx.ReadError`, 429/5xx persistentes, contrato com várias iterações de lote.

## Próximo passo
1. Abrir o PR de `feat/ingestao-local` e esperar o CI com `pass` explícito antes do merge.
2. Passo 3: gabarito DuckDB de 2022-01 (`tests/gabarito/`), com `duckdb` no grupo `--dev`.

## Armadilhas
- **Qualquer `gcloud`, `bq` ou `gsutil`, inclusive leitura, exige autorização explícita.**
- Testes nunca usam rede: mini-parquets em `tmp_path` e clientes fakes injetados.
- O `.env.example` precisa das variáveis novas da ingestão (lista acima). A leitura dele é bloqueada para o Claude, então o usuário aplica à mão. Os outros pendentes fora da ingestão estão na memória do Claude, em `pendencias-fora-ingestao`.
