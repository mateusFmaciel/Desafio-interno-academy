# Testes: o que cada um protege

Os testes são **essenciais e explicáveis**: cada um existe para impedir um erro concreto.
Toda linha desta tabela corresponde a um teste. Quem criar ou alterar um teste atualiza a tabela.

| Teste | Arquivo | Protege contra |
|---|---|---|
| (nenhum ainda) | | |

## Regras
- Todo teste tem uma docstring de uma linha no formato "Protege contra …".
- Teste comportamento que importa para o pipeline. Não teste a biblioteca (pyarrow, google-cloud).
- Preparação com mais de cerca de 15 linhas, ou mock em cadeia, indica um teste complexo demais. Nesse caso, simplifique o código testado.
- Nada de GCP ou internet real. A integração de verdade é verificada pelo smoke test do `/deploy`.
- O CI (etapa 3) roda exatamente o que roda localmente: `uv run ruff check .`, `uv run ruff format --check .` e `uv run pytest`.
