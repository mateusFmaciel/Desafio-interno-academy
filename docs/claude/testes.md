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
| `test_parquet_so_vai_para_o_destino_depois_da_carga_na_bronze` | `tests/test_job.py` | Um load que falhou deixar o mês no GCS e a próxima execução pulá-lo (a bronze ficaria sem o mês para sempre) |
| `test_mes_legado_vai_para_a_bronze_e_para_o_prefixo_legado` | `tests/test_job.py` | O legado 2009–2010 voltar a ficar fora da bronze, ou o parquet dele sair do prefixo `raw/yellow_legacy/` |
| `test_parquet_vira_ndjson_com_chaves_minusculas_e_timestamp_curto` | `tests/test_bronze.py` | O `payload` JSON (case-sensitive) ter `VendorID` e `vendorid` em meses diferentes, ou timestamps longos com nanossegundos |
| `test_pasta_hive_do_caminho_nao_vira_coluna_no_payload` | `tests/test_bronze.py` | O DuckDB ler `dt=AAAA-MM-01` do caminho e criar no `payload` uma coluna que a TLC não publicou |
| `test_nan_e_infinito_viram_null_para_o_json_ser_valido` | `tests/test_bronze.py` | Um `NaN` ou `Infinity` gravado cru pelo DuckDB (JSON inválido) fazer o BigQuery rejeitar o mês inteiro |
| `test_carga_troca_so_a_particao_do_mes_com_payload_json` | `tests/test_bronze.py` | O load apagar a bronze inteira, duplicar o mês ou gravar o `payload` como `STRING` |
| `test_tabela_da_bronze_vem_das_variaveis_de_ambiente` | `tests/test_bronze.py` | O Cloud Run Job carregar em outro projeto, dataset ou tabela que o configurado |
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
| `test_deduplicado_q1_a_q5_contam_cada_chave_da_q5_uma_vez` | `tests/test_gabarito.py` | A 2ª referência (a da `gold`) somar as duplicatas que a `silver` removeu |
| `test_deduplicado_q6_a_q9_ignoram_quem_falha_uma_regra_extra_da_silver` | `tests/test_gabarito.py` | A referência de Q6–Q9 incluir corridas que a `silver` pôs em quarentena pelas 5 regras extras (e a Q2 deixar de contá-las) |
| `test_deduplicado_outlier_de_data_aceita_um_dia_antes_e_um_depois_do_mes` | `tests/test_gabarito.py` | Errar as bordas da regra 7 (`dt` − 1 dia até o último dia do mês + 1 dia) |
| `test_deduplicado_nao_altera_as_tabelas_da_conexao` | `tests/test_gabarito.py` | A 2ª referência trocar `trips` e estragar a 1ª, gerada na mesma conexão |
| `test_deduplicado_nulo_nas_regras_extras_nao_reprova_mas_embarque_nulo_reprova` | `tests/test_gabarito.py` | As regras 9–12 reprovarem por nulo (só as 1–7 reprovam nulo) |
| `test_deduplicado_velocidade_de_exatamente_80_mph_passa` | `tests/test_gabarito.py` | A borda de 80 mph divergir da `silver` por arredondamento de ponto flutuante |
| `test_regras_do_gabarito_sao_as_mesmas_da_silver` | `tests/test_gabarito.py` | Mudar uma regra só no Dataform (ou só no gabarito) e a conferência continuar verde |
| `test_json_deduplicado_de_2022_01_esta_versionado` | `tests/test_gabarito.py` | A 2ª referência sumir do Git ou divergir da `silver` validada (2.452.562 únicas, 78.559 inválidas da Q4, 2.373.555 aprovadas) |
| `test_consultar_converte_os_tipos_que_a_api_manda_como_texto` | `tests/test_conferir_gold.py` | Comparar `'2452562'` (texto da API REST) com `2452562` e acusar uma diferença falsa |
| `test_consultar_recusa_resultado_paginado` | `tests/test_conferir_gold.py` | Comparar só a 1ª página e aprovar um resultado truncado em silêncio |
| `test_consultar_espera_o_job_terminar` | `tests/test_conferir_gold.py` | Ler uma resposta vazia quando a consulta passa do tempo da 1ª chamada |
| `test_dry_run_devolve_so_os_bytes_estimados` | `tests/test_conferir_gold.py` | A estimativa de custo executar a consulta de verdade |
| `test_comparar_tolera_float_ate_1e_9_relativo_e_exige_contagem_exata` | `tests/test_conferir_gold.py` | Reprovar a `gold` pela ordem da soma em ponto flutuante, ou aprovar 1 corrida a mais |
| `test_comparar_q1_ignora_a_lista_de_colunas_do_arquivo` | `tests/test_conferir_gold.py` | Exigir da `gold` a lista de colunas do parquet, que ela não guarda |
| `test_comparar_acusa_linha_faltando_e_coluna_diferente` | `tests/test_conferir_gold.py` | Um top 5 com 4 linhas, ou uma coluna renomeada, passar como igual |
| `test_conferencia_sql_tem_as_nove_questoes_e_so_le_a_gold_de_2022_01` | `tests/test_conferir_gold.py` | Pular uma questão, ou a conferência varrer a `silver`/`bronze` (custo) |
| `test_arquivos_locais_levam_so_o_projeto_dataform` | `tests/test_dataform_api.py` | Enviar ao repositório do Dataform o wrapper Docker, `node_modules` ou outro arquivo fora do projeto |
| `test_workspace_ausente_e_criado` | `tests/test_dataform_api.py` | A sincronização falhar na 1ª vez, quando o workspace ainda não existe |
| `test_sincronizar_escreve_comita_e_faz_push` | `tests/test_dataform_api.py` | Os arquivos ficarem só no workspace, sem chegar à `main` do repositório do Dataform |
| `test_primeiro_envio_com_repositorio_vazio_cria_a_main` | `tests/test_dataform_api.py` | A 1ª sincronização falhar porque a `main` só nasce no primeiro push (repositório sem commits) |
| `test_outro_erro_no_pull_interrompe_a_sincronizacao` | `tests/test_dataform_api.py` | Sobrescrever a `main` sem antes trazer o que já está nela (pull que falhou de verdade) |
| `test_sincronizar_sem_mudanca_nao_cria_commit_vazio` | `tests/test_dataform_api.py` | Um commit vazio (que a API recusa) quando nada mudou desde o último envio |
| `test_token_pronto_em_dataform_token_dispensa_o_adc` | `tests/test_dataform_api.py` | Exigir ADC numa conta onde só o `gcloud auth print-access-token` funciona (e a quebra de linha da saída do gcloud ir para o cabeçalho) |
| `test_sem_dataform_token_usa_o_adc` | `tests/test_dataform_api.py` | O fallback para o ADC (impersonation local e metadata server) sumir |
| `test_erro_de_compilacao_impede_a_execucao` | `tests/test_dataform_api.py` | Invocar o grafo (e gastar BigQuery) com um projeto que não compila |
| `test_execucao_roda_sob_a_service_account_e_espera_terminar` | `tests/test_dataform_api.py` | Rodar o grafo com a identidade errada (não a `sa-dataform`) ou devolver antes do fim |
| `test_execucao_com_falha_aponta_as_acoes_que_falharam` | `tests/test_dataform_api.py` | Uma falha no Dataform passar como sucesso ou sem dizer qual ação quebrou |
| `test_workflow_recebe_um_parametro_de_entrada` | `tests/test_orquestracao.py` | A entrada do Scheduler (`{}`) ou do backfill não chegar ao Workflow |
| `test_agendado_sem_meses_novos_encerra_antes_do_job_e_do_dataform` | `tests/test_orquestracao.py` | Gastar container e BigQuery quando a TLC não publicou nada novo (o curto-circuito sai antes do job e do Dataform) |
| `test_agendado_com_um_mes_novo_processa_e_avanca_o_watermark` | `tests/test_orquestracao.py` | O mês novo não ser processado, ou o watermark não avançar |
| `test_agendado_com_tres_meses_novos_processa_o_lote_numa_execucao` | `tests/test_orquestracao.py` | Processar um mês por semana quando a TLC publica vários de uma vez |
| `test_falha_no_dataform_nao_avanca_o_watermark` | `tests/test_orquestracao.py` | Marcar como processado um mês cujo Dataform terminou em `FAILED` ou `CANCELLED` (two-phase commit) |
| `test_invocacao_sem_state_continua_esperando_ate_terminar` | `tests/test_orquestracao.py` | O proto3 (enum 0 sem a chave `state`) derrubar o polling do Dataform com KeyError |
| `test_falha_no_dataform_mostra_o_motivo_real_mesmo_com_acao_sem_state` | `tests/test_orquestracao.py` | Perder o `failureReason` real quando outra ação vem sem `state` (PENDING omitido) ou sem `target` |
| `test_falha_no_job_nao_chama_o_dataform_nem_avanca_o_watermark` | `tests/test_orquestracao.py` | O Dataform rodar sobre um GCS incompleto depois de o job falhar |
| `test_403_passageiro_na_conferencia_e_repetido_antes_de_concluir` | `tests/test_orquestracao.py` | Um rate limit do CloudFront (403 passageiro) ser lido como "mês não publicado" |
| `test_5xx_persistente_na_conferencia_falha_o_workflow` | `tests/test_orquestracao.py` | Uma TLC fora do ar ser lida como "nada publicado" e o Workflow sair com sucesso falso |
| `test_agendado_processa_no_maximo_6_meses_por_execucao` | `tests/test_orquestracao.py` | Um watermark muito atrasado estourar a cota diária do BigQuery numa execução só |
| `test_conferencia_na_tlc_e_get_de_1_byte_e_206_conta_como_publicado` | `tests/test_orquestracao.py` | Voltar ao `HEAD` na TLC, que o CloudFront derruba no Cloud Workflows ("internal I/O error"), ou tratar o `206` do `GET` com `Range` como erro |
| `test_agendado_sem_candidatos_nem_consulta_a_tlc` | `tests/test_orquestracao.py` | Consultar a TLC (ou rodar o job) quando o watermark já está em dia ou à frente do relógio |
| `test_agendado_atravessa_a_virada_do_ano` | `tests/test_orquestracao.py` | Errar o mês seguinte a dezembro (2026-12 → 2027-01) |
| `test_workspace_existente_sem_arquivo_usa_o_watermark_inicial` | `tests/test_orquestracao.py` | Depender do código de erro do `readFile` para arquivo ausente (a existência vem do `queryDirectoryContents`) |
| `test_watermark_invalido_falha_sem_rodar_nada` | `tests/test_orquestracao.py` | Um watermark adulterado, malformado, que não é texto ou anterior a 2009-01 (a TLC não tem esse mês) virar uma janela absurda |
| `test_sem_watermark_usa_o_inicial_e_cria_o_workspace_de_estado` | `tests/test_orquestracao.py` | A 1ª execução agendada falhar porque o workspace `estado-scheduler` e o `watermark.json` ainda não existem |
| `test_backfill_manual_esparso_nao_le_nem_grava_o_watermark` | `tests/test_orquestracao.py` | Um backfill histórico (ex.: 2015) mexer no ponteiro do agendamento |
| `test_backfill_antes_de_2009_e_bloqueado` | `tests/test_orquestracao.py` | Pedir à TLC um mês anterior a 2009-01, que nunca existiu |
| `test_backfill_do_legado_a_partir_de_2009_01_e_aceito` | `tests/test_orquestracao.py` | O bloqueio barrar o legado 2009–2010, que a bronze NDJSON já aceita |
| `test_backfill_manual_aceita_12_meses_e_recusa_13` | `tests/test_orquestracao.py` | Um intervalo manual acidental gigante estourar a cota do BigQuery (teto de 12 meses por execução) |
| `test_branch_opcional_vira_o_gitcommitish_do_dataform` | `tests/test_orquestracao.py` | Testar uma branch do Dataform e, sem perceber, compilar a `main` (e o `WARNING` de branch fora da `main` sumir) |
| `test_entrada_invalida_falha_antes_de_qualquer_chamada` | `tests/test_orquestracao.py` | Uma entrada malformada (período invertido, formato, sem fim, branch sem período ou suspeita, chave desconhecida como `brach`, tipo errado, não-objeto) disparar o job, o Dataform ou o watermark; e um typo como `{"data_inicio": ...}` cair no modo agendado |
| `test_dataform_compila_a_main_com_as_4_vars_e_roda_sob_a_sa_dataform` | `tests/test_orquestracao.py` | O Dataform rodar com a janela padrão, com a conta errada, em outro projeto (`defaultDatabase`) ou ignorando a `branch` da entrada |
| `test_polling_do_dataform_falha_em_failed_e_cancelled` | `tests/test_orquestracao.py` | O Workflow terminar com sucesso mesmo com o grafo do Dataform falho ou cancelado |
| `test_todo_next_aponta_para_um_passo_alcancavel` | `tests/test_orquestracao.py` | Um `next` para um passo inexistente ou aninhado em outro bloco, que o `gcloud workflows deploy` rejeita |
| `test_toda_chamada_externa_tem_retry` | `tests/test_orquestracao.py` | Um 503 passageiro de uma API derrubar o pipeline inteiro |
| `test_workflow_sem_projeto_bucket_ou_sa_fixos_e_sem_chamar_o_gcs` | `tests/test_orquestracao.py` | Nomes do dev irem para a produção, ou o Workflow precisar de IAM novo no bucket |
| `test_scheduler_autentica_com_oauth_no_fuso_de_sao_paulo_e_manda_entrada_vazia` | `tests/test_orquestracao.py` | O 401 do OIDC na API do Workflows, ou o cron mandar um período fixo |
| `test_scripts_de_deploy_nao_fixam_projeto_nem_usam_chave` | `tests/test_orquestracao.py` | O deploy apontar para o projeto errado, usar chave JSON, esquecer o `WATERMARK_INICIAL` ou aceitá-lo fora do formato AAAA-MM |
| `test_ignorar_ausentes_e_falso_por_padrao` | `tests/test_orquestracao.py` | Um backfill manual (sem a var) pular um mês ausente em vez de falhar |
| `test_contrato_separa_11_criticas_de_10_opcionais` | `tests/test_dataform_v2.py` | Uma coluna da `gold` virar opcional (sumir em silêncio) ou uma coluna de era virar crítica (travar a carga) |
| `test_tabela_de_auditoria_do_schema_drift` | `tests/test_dataform_v2.py` | Mudar o schema de `auditoria_schema_drift` que a governança lê |
| `test_bronze_yellow_viagens_e_so_declaration` | `tests/test_dataform_v2.py` | O Dataform voltar a criar ou carregar a `bronze` que o job grava (duas fontes disputando a mesma tabela) |
| `test_auditoria_compara_as_chaves_do_payload_com_o_contrato_na_janela` | `tests/test_dataform_v2.py` | O schema drift deixar de ser registrado, duplicar o registro ou ler a `bronze` fora da janela |
| `test_drift_registra_e_nao_trava_a_execucao` | `tests/test_dataform_v2.py` | Uma coluna nova ou ausente da TLC voltar a parar o pipeline inteiro |
| `test_assertion_falha_com_coluna_critica_ausente_na_janela` | `tests/test_dataform_v2.py` | Um mês sem coluna crítica chegar à `gold` com `NULL` aprovado (ex.: `payment_type`), ou um aviso de coluna nova bloquear o pipeline |
| `test_gold_espera_a_assertion_da_coluna_critica` | `tests/test_dataform_v2.py` | A `gold` rodar com coluna crítica ausente: ela não lê a auditoria, então o `dependOnDependencyAssertions` sozinho não a bloquearia |
| `test_staging_extrai_cada_campo_do_payload_com_funcao_tolerante` | `tests/test_dataform_v2.py` | Um tipo inesperado no JSON derrubar a `silver`, ou a staging ler o `payload` inteiro |
| `test_migracao_cria_a_bronze_com_o_schema_e_a_particao_do_load_do_job` | `tests/test_dataform_v2.py` | O load do job falhar por schema ou partição diferentes da tabela criada pela migração |
| `test_cada_era_legada_tem_o_contrato_com_as_colunas_reais` | `tests/test_dataform_v2.py` | O legado gerar `ERRO_COLUNA_CRITICA` ou `AVISO_COLUNA_EXTRA` falsos todo mês (o contrato de 2009 e o de 2010 batem com o `DESCRIBE` real) |
| `test_auditoria_escolhe_o_contrato_pela_era_do_mes` | `tests/test_dataform_v2.py` | Um mês de 2009 ser auditado com o contrato de 2011+, ou o contrário (o `CASE` de `eraDoMes` roda no DuckDB com as datas de borda) |
| `test_pagamento_legado_mapeia_os_codigos_reais_de_2009_e_2010` | `tests/test_dataform_v2.py` | Os códigos `CSH`/`CRD` de 2010 (~14 M corridas/mês) virarem "Desconhecido", ou um pagamento nulo de 2011+ deixar de ser "Não informado" (avaliado no DuckDB) |
| `test_fornecedor_legado_vira_o_codigo_da_tlc` | `tests/test_dataform_v2.py` | O `vendor_name`/`vendor_id` do legado (`CMT`, `VTS`, `DDS`) virar `NULL` na silver |
| `test_campos_do_legado_entram_por_coalesce_depois_da_extracao` | `tests/test_dataform_v2.py` | Um campo de 2009/2010 (horários, tarifa, gorjeta, total) ficar `NULL`, ou um JSON `null` travar o `COALESCE` |
| `test_zona_do_legado_sai_das_coordenadas_dentro_de_nyc_com_uma_zona_por_ponto` | `tests/test_dataform_v2.py` | O legado ficar sem zona, uma coordenada fora de NYC dar erro no `ST_GEOGPOINT`, os eixos trocarem, o join perder a otimização espacial ou um polígono sobreposto duplicar a corrida (guarda de texto: a semântica só se prova no BigQuery) |
| `test_silver_tipa_so_as_criticas_e_o_cbd` | `tests/test_dataform_v2.py` | A `silver` voltar a ler as 9 colunas que a `gold` não usa |
| `test_so_a_staging_le_a_bronze` | `tests/test_dataform_v2.py` | A `silver` voltar a ler a `bronze` três vezes por execução |
| `test_tabelas_da_silver_leem_a_staging_na_janela` | `tests/test_dataform_v2.py` | Apagar a janela da `silver` com a staging expirada ou de outra janela (a trava vem antes do `DELETE`), ou inserir a staging sem filtrar a janela |
| `test_staging_expira_em_uma_hora` | `tests/test_dataform_v2.py` | A staging da `silver` ficar para sempre no BigQuery, cobrando armazenamento |
| `test_desempate_da_q5_sem_hash_e_cobrindo_todas_as_colunas_nao_chave` | `tests/test_dataform_v2.py` | A deduplicação escolher linhas diferentes a cada execução |
| `test_migracao_remove_da_silver_as_9_colunas_fora_da_gold` | `tests/test_dataform_v2.py` | O `INSERT` incremental falhar numa `silver` criada com o schema antigo (24 colunas) |
| `test_gold_sem_assertions_built_in` | `tests/test_dataform_v2.py` | Voltar a assertion built-in, que varre a tabela inteira da `gold` |
| `test_cada_tabela_da_gold_tem_assertion_filtrada_pela_janela` | `tests/test_dataform_v2.py` | Uma tabela da `gold` ficar sem as regras de chave, não nulos e condições |
| `test_assertion_da_gold_le_so_a_janela` | `tests/test_dataform_v2.py` | A assertion da `gold` ler partições fora da janela |
| `test_somas_da_gold_nunca_ficam_nulas` | `tests/test_dataform_v2.py` | Soma `NULL` na `gold` antes de 2025 (`cbd_congestion_fee` nulo) |
| `test_metricas_compartilhadas_da_gold_nunca_ficam_nulas` | `tests/test_dataform_v2.py` | Soma `NULL` nas métricas que `kpi_diario`, `pagamentos_mensal`, `perfil_horario` e `zonas_mensal` compartilham (`metricasCorridas`) |
| `test_bronze_taxi_zones_e_tabela_externa_sobre_o_ndjson_das_zonas` | `tests/test_dataform_v2.py` | A `bronze.taxi_zones` ler outro arquivo ou formato, ou perder o WKT e as colunas das zonas |
| `test_dim_zonas_une_os_poligonos_por_zona_sem_mudar_as_265_linhas` | `tests/test_dataform_v2.py` | A geometria duplicar zonas na `dim_zonas` (e, pelo join, corridas na `gold`) ou trocar a base das 265 zonas |
| `test_shapefile_vira_ndjson_com_chaves_minusculas_e_wkt_em_wgs84` | `tests/test_converter_shapefile.py` | O BigQuery receber chaves erradas, `\r\n` do Windows, eixos trocados (lat/lon) ou coordenadas ainda em pés |
| `test_zona_com_ilhas_vira_multipolygon_e_furo_fica_no_mesmo_poligono` | `tests/test_converter_shapefile.py` | Perder as ilhas de uma zona ou preencher um furo como se fosse outra ilha |

## Regras
- Todo teste tem uma docstring de uma linha no formato "Protege contra …".
- Teste comportamento que importa para o pipeline. Não teste a biblioteca (httpx, google-cloud).
- Preparação com mais de cerca de 15 linhas, ou mock em cadeia, indica um teste complexo demais. Nesse caso, simplifique o código testado.
- Nada de GCP ou internet real. A integração de verdade é verificada pelo smoke test do `/deploy`.
- Gabarito (`tests/test_gabarito.py`): DuckDB em memória com `trips`/`zones` sintéticas, rodando a questão real de `tests/gabarito/desafio.sql`. O parquet real (38 MB) nunca entra no Git nem nos testes: ele só alimenta o `gerar_esperado.py`.
- Orquestração (`tests/test_orquestracao.py`): o `pipeline.yaml` roda no `tests/emulador_workflows.py`, um emulador mínimo do Cloud Workflows (assign, switch, for, try/retry/except, subworkflows e expressões), contra o `GcpFake`, que anota cada chamada (GET de 1 byte na TLC, watermark, job, Dataform). Ele prova a lógica; a sintaxe real só é provada no deploy.
- Fakes: a TLC é um `httpx.MockTransport` (`TlcFake`, em `tests/conftest.py`) e o destino é o `DestinoLocal` em `tmp_path`. O `DestinoGcs` não tem teste unitário (seria mock em cadeia): ele é coberto pelo smoke test do `/deploy`.
- O CI (etapa 3) roda exatamente o que roda localmente: `uv run ruff check .`, `uv run ruff format --check .` e `uv run pytest`.
