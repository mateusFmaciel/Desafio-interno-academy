# Testes: o que cada um protege

Os testes são **essenciais e explicáveis**: cada um existe para impedir um erro concreto.
Toda linha desta tabela corresponde a um teste. Quem criar ou alterar um teste atualiza a tabela.

| Teste | Arquivo | Protege contra |
|---|---|---|
| `test_intervalo_inclui_inicio_e_fim_atravessando_o_ano` | `tests/test_periodo.py` | Perder o mês final ou errar a virada de ano no backfill |
| `test_inicio_depois_do_fim_falha` | `tests/test_periodo.py` | Backfill com período invertido rodar vazio e sair com sucesso |
| `test_janela_movel_sao_os_5_meses_anteriores_ao_atual` | `tests/test_periodo.py` | Catchup agendado pular meses atrasados ou pedir o mês corrente |
| `test_sem_periodo_usa_a_janela_movel` | `tests/test_periodo.py` | Execução agendada (sem argumentos) não processar nada |
| `test_so_inicio_sem_fim_falha` | `tests/test_periodo.py` | Período pela metade virar, sem aviso, a janela móvel |
| `test_periodo_vem_da_variavel_de_ambiente` | `tests/test_periodo.py` | Cloud Run Job ignorar o período passado por variável de ambiente |
| `test_url_e_caminho_particionado_de_um_mes_2011_mais` | `tests/test_periodo.py` | Baixar o arquivo errado ou gravar fora da partição `dt=AAAA-MM-01` |
| `test_2009_e_2010_vao_para_o_prefixo_legado` | `tests/test_periodo.py` | Schema legado (sem LocationID) quebrar a tabela externa de 2011+ |
| `test_403_temporario_tenta_de_novo_com_backoff_exponencial` | `tests/test_download.py` | Rate limit do CloudFront (403 passageiro) derrubar a ingestão |
| `test_403_persistente_vira_nao_publicado` | `tests/test_download.py` | Confundir "mês ainda não publicado" com uma falha genérica |
| `test_404_falha_na_hora_sem_retry` | `tests/test_download.py` | Mascarar um erro real (URL errada) como 403 ou insistir à toa |
| `test_formatos_de_2022_e_2025_saem_com_schema_identico_e_mesmos_valores` | `tests/test_contrato.py` | Erro `cpp_type` do BigQuery (INT64 × DOUBLE) e o contrato mudar valores |
| `test_coluna_fora_do_contrato_falha` | `tests/test_contrato.py` | Coluna nova da TLC sumir em silêncio do bruto |
| `test_mes_2011_mais_vai_para_a_particao_ja_no_contrato` | `tests/test_job.py` | Gravar no bucket um parquet fora do contrato ou da partição `dt` |
| `test_segunda_execucao_do_mesmo_mes_nao_baixa_de_novo` | `tests/test_job.py` | Rodar o mesmo mês duas vezes rebaixar ou duplicar dados |
| `test_403_em_mes_recente_e_ainda_nao_publicado_e_sai_com_0` | `tests/test_job.py` | Catchup falhar só porque a TLC ainda não publicou o mês (e o log INFO sumir) |
| `test_403_em_mes_antigo_falha_com_exit_1` | `tests/test_job.py` | Mês histórico sumido passar despercebido e o Dataform rodar incompleto (confere as 5 tentativas e o log ERROR) |
| `test_falha_num_mes_nao_impede_os_outros_mas_sai_com_1` | `tests/test_job.py` | Um mês quebrado esconder os demais ou o job sair com 0 e soltar o Dataform |
| `test_legado_2009_2010_e_copiado_sem_contrato` | `tests/test_job.py` | O contrato 2011+ rejeitar ou alterar o arquivo legado (nível 3) |
| `test_zonas_sao_gravadas_uma_vez` | `tests/test_job.py` | Rebaixar as zonas a cada execução ou gravá-las fora de `raw/misc/` |

## Regras
- Todo teste tem uma docstring de uma linha no formato "Protege contra …".
- Teste comportamento que importa para o pipeline. Não teste a biblioteca (pyarrow, google-cloud).
- Preparação com mais de cerca de 15 linhas, ou mock em cadeia, indica um teste complexo demais. Nesse caso, simplifique o código testado.
- Nada de GCP ou internet real. A integração de verdade é verificada pelo smoke test do `/deploy`.
- Fakes: a TLC é um `httpx.MockTransport` (`TlcFake`, em `tests/conftest.py`) e o destino é o `DestinoLocal` em `tmp_path`. O `DestinoGcs` não tem teste unitário (seria mock em cadeia): ele é coberto pelo smoke test do `/deploy`.
- O CI (etapa 3) roda exatamente o que roda localmente: `uv run ruff check .`, `uv run ruff format --check .` e `uv run pytest`.
