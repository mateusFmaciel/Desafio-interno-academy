---
name: tdd
description: Test-driven development (red-green-refactor). Use ao implementar lógica nova com entrada e saída claras, ao corrigir um bug (o teste que falha vem primeiro) ou quando o usuário disser "tdd", "teste primeiro" ou "red green". Não use para trabalho exploratório (spike), layout de dashboard ou tuning de performance.
---

# Test-Driven Development

Adaptada de `docs/contexto/SKILL.md`. O valor do TDD está na **pressão sobre o design**: código difícil de testar é código difícil de usar.

## Ciclo
1. **Red:** escreva o menor teste que falha **pelo motivo certo**. Rode e veja falhar. Um teste que você nunca viu falhar pode não testar nada.
2. **Green:** escreva o mínimo de código que faz passar. Valor fixo no código é aceitável aqui, porque o próximo teste força a generalização.
3. **Refactor:** com o teste verde, melhore a estrutura sem mudar o comportamento. Não pule esta etapa.
4. **Escolha o próximo teste de propósito:** ele precisa forçar uma generalização ou cobrir um caso novo. Um teste que já passa não ensina nada.
5. **Ciclos curtos:** se ficou vermelho por mais de 20 minutos, o passo foi grande demais. Desfaça e dê um passo menor.

## Neste projeto: teste essencial primeiro
- O usuário precisa conseguir explicar cada teste. Escreva **só os testes que protegem contra um erro real**, não todos os casos de borda possíveis.
- Cada teste tem uma docstring de uma linha ("Protege contra …") e uma linha na tabela de `docs/testes.md`.
- Se a preparação do teste passar de cerca de 15 linhas, o design está complicado: simplifique o código, não o teste.
- `uv run pytest tests/test_x.py::test_y` para o ciclo rápido. A suíte inteira roda no final.
- **Dependências externas são injetadas.** Se o teste exige mockar meio mundo, o design está errado. Passe o client como parâmetro:

```python
# RED: mês não publicado (HTTP 403 da TLC) vira "sem dados", não exceção
def test_mes_nao_publicado_retorna_none():
    http = FakeHttp(status=403)
    assert baixar_mes("2026-10", http=http) is None

# RED: o arquivo baixado vai para o caminho particionado (idempotência)
def test_destino_particionado():
    storage = FakeStorage()
    enviar_para_gcs(b"parquet", "2009-09", storage=storage, bucket="b")
    assert storage.objetos == {
        "raw/yellow/year=2009/month=09/yellow_tripdata_2009-09.parquet": b"parquet"
    }
```

- **Triangule:** o segundo caso, por exemplo dois meses diferentes, é o que força a sair do valor fixo.
- **Algoritmo que você ainda não entende**, como a normalização das 3 eras de schema: faça um spike num arquivo temporário com dados reais, jogue fora e depois faça com TDD.
- **Bug:** primeiro um teste que reproduz o bug. Ele vira o teste de regressão.

## Lições aprendidas
(atualize depois de cada uso: data, o que funcionou e o que evitar)
