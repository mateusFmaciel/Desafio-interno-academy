---
name: revisar-entrega
description: Use antes de dar qualquer tarefa como concluída, para conferir com provas se ela cumpre o objetivo e os critérios de pronto.
---

# Revisar entrega

## Passos
1. Releia o objetivo (o pedido do usuário, o `/goal` ou o item do `docs/roadmap.md`) e liste os critérios de pronto.
2. Sempre inclua estes critérios:
   - `uv run pytest` passa
   - `uv run ruff check .` passa
   - `uv run ruff format --check .` passa
   - a documentação afetada (`README.md`, `docs/`) bate com o código
3. Para cada critério, mostre a **prova**: a saída do comando que acabou de rodar, ou o trecho do arquivo com `arquivo:linha`.
4. Critério sem prova **não está pronto**. Volte ao executor, ou à implementação, dizendo exatamente o que falta.
5. Se tocou na GCP: o recurso existe (`gcloud ... describe`) e o resultado aparece (`gcloud storage ls`, `bq query` com `LIMIT` e filtro de partição).
6. Termine com uma tabela de critérios, cada um com ✅ ou ❌ e a prova.

## Lições aprendidas
(o orquestrador acrescenta aqui depois de cada uso)
