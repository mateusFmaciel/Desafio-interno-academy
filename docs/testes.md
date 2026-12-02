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
| `test_404_falha_na_hora_sem_retry` | `tests/test_download.py` | Mascarar um erro real (URL errada) como 403 ou insistir à toa |
| `test_existe_na_origem_confere_com_head_sem_baixar` | `tests/test_download.py` | A pré-checagem do período baixar o arquivo inteiro só para saber se ele existe |
| `test_403_persistente_na_origem_e_mes_ausente_depois_do_retry` | `tests/test_download.py` | Um 403 passageiro (rate limit) ser lido como "mês não existe no site" |
| `test_erro_5xx_persistente_na_origem_nao_vira_mes_ausente` | `tests/test_download.py` | Uma TLC fora do ar ser registrada como "mês não publicado" |
| `test_mes_e_gravado_na_particao_byte_a_byte_como_veio_da_tlc` | `tests/test_job.py` | O job alterar o arquivo da TLC (o contrato é do BigQuery) ou gravar fora da partição `dt` |
| `test_periodo_parcialmente_no_destino_so_baixa_o_que_falta` | `tests/test_job.py` | Reprocessar (ou consultar o site por) um mês que já está no destino; também cobre a idempotência |
| `test_periodo_explicito_com_mes_ausente_no_site_falha_antes_de_baixar` | `tests/test_job.py` | Um período com mês inexistente gravar metade dos dados e parecer completo (nenhum GET, nem das zonas) |
| `test_janela_movel_com_mes_ainda_nao_publicado_sai_com_0` | `tests/test_job.py` | Catchup agendado falhar só porque a TLC ainda não publicou o mês (e o log INFO sumir), ou deixar de gravar as zonas e os meses publicados |
| `test_site_fora_do_ar_na_conferencia_nunca_vira_mes_nao_publicado` | `tests/test_job.py` | Uma TLC fora do ar (5xx) no HEAD passar como "não publicado" e o job sair com 0 (cobre os dois modos) |
| `test_falha_num_mes_nao_impede_os_outros_mas_sai_com_1` | `tests/test_job.py` | Um mês quebrado esconder os demais ou o job sair com 0 e soltar o Dataform |
| `test_zonas_sao_gravadas_uma_vez` | `tests/test_job.py` | Rebaixar as zonas a cada execução ou gravá-las fora de `raw/misc/` |
| `test_desafio_sql_tem_as_nove_questoes_em_ordem` | `tests/test_gabarito.py` | Um marcador `-- Qn` mal escrito sumir com uma questão do gabarito |
| `test_q4_nulo_falha_a_regra_correspondente` | `tests/test_gabarito.py` | Um campo nulo passar como válido (comparação com nulo não é verdadeira) |
| `test_q4_corrida_com_varias_falhas_conta_uma_vez_nas_invalidas` | `tests/test_gabarito.py` | Somar as falhas no total de inválidas, que é de corridas distintas |
| `test_q4_duracao_aceita_1_minuto_e_3_horas_inclusive` | `tests/test_gabarito.py` | Errar as bordas da duração (60 e 10800 segundos são válidos; 59 e 10801 não) |
| `test_q5_duplicata_fica_com_o_maior_total_amount` | `tests/test_gabarito.py` | A deduplicação manter a linha errada ou não deduplicar |
| `test_q6_top_5_destinos_deixa_264_e_265_de_fora` | `tests/test_gabarito.py` | O destino desconhecido (264/265) entrar no ranking ou o corte do top 5 sair errado |
| `test_q9_desempate_por_media_corridas_e_menor_location_id` | `tests/test_gabarito.py` | Errar o desempate triplo da Q9 (média → corridas → menor `LocationID`) ou aceitar zona com menos de 50 corridas |
| `test_q7_pico_conta_so_validas_e_empate_fica_com_a_menor_hora` | `tests/test_gabarito.py` | O pico de dia contar corridas inválidas ou o empate da hora não cair na menor |
| `test_q8_percentual_sobre_as_validas_sem_perder_zona_desconhecida` | `tests/test_gabarito.py` | A Q8 contar inválidas ou sumir com a corrida cuja zona não existe (o total precisa fechar 100%) |
| `test_json_de_referencia_de_2022_01_esta_versionado` | `tests/test_gabarito.py` | O gabarito de 2022-01 sumir do Git, ganhar a coluna `dt` do caminho local ou ficar inconsistente (Q8 = Q1 − Q4 inválidas, percentuais somam 100, Q9 ≥ 50) |

## Regras
- Todo teste tem uma docstring de uma linha no formato "Protege contra …".
- Teste comportamento que importa para o pipeline. Não teste a biblioteca (httpx, google-cloud).
- Preparação com mais de cerca de 15 linhas, ou mock em cadeia, indica um teste complexo demais. Nesse caso, simplifique o código testado.
- Nada de GCP ou internet real. A integração de verdade é verificada pelo smoke test do `/deploy`.
- Gabarito (`tests/test_gabarito.py`): DuckDB em memória com `trips`/`zones` sintéticas, rodando a questão real de `tests/gabarito/desafio.sql`. O parquet real (38 MB) nunca entra no Git nem nos testes: ele só alimenta o `gerar_esperado.py`.
- Fakes: a TLC é um `httpx.MockTransport` (`TlcFake`, em `tests/conftest.py`) e o destino é o `DestinoLocal` em `tmp_path`. O `DestinoGcs` não tem teste unitário (seria mock em cadeia): ele é coberto pelo smoke test do `/deploy`.
- O CI (etapa 3) roda exatamente o que roda localmente: `uv run ruff check .`, `uv run ruff format --check .` e `uv run pytest`.
