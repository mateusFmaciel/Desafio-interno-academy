# Estado

- **Atualizado em:** 2026-12-06 (domingo, madrugada). Branch `deploy/lab-da-academy` (ambiente `lab-da-academy`, prefixo `mateus_*`; **não mergear na `main`**, que aponta para `nyc-taxi-lab-dev`).
- **Apresentação: segunda-feira, 2026-12-07.**
- **Fase atual:** `docs/claude/roadmap.md`, Etapa 5 (Apresentação). A V3 (legado 2009–2010 + mapa) fica **para depois da apresentação**: entra como próximo passo, não como código novo na véspera.

## Produção (`lab-da-academy`, `us-central1`): V2 validada
- **Dados carregados:** 2015-06 e 2026-05 a 2026-09, todos pelo Workflow manual, sem mudar código. 2015-06: bronze 12.324.936 (= rodapé), 12.004.570 aprovadas, invariante 0, `auditoria_schema_drift` vazia.
- **Workflow** `mateus-pipeline-yellow`, revisão `000003-29b` (`LOG_NONE`): igual a `scheduling/pipeline.yaml` **exceto** pelo sub-workflow `log_noop` no lugar das 5 chamadas `sys.log` (falta `logging.logWriter` na SA) e por acentos que aparecem como `?`. Cópia lida em 2026-12-04 só no scratchpad (temporária): **ler de novo da produção**. Watermark em `2026-09`; trava manual `< 201101`.
- **Scheduler** `mateus-pipeline-yellow-cron`: **pausado** (`0 6 * * 1`, `America/Sao_Paulo`).
- **Sem nenhuma tag git ainda.**

## Feito nesta sessão (não commitado: rodar `/commitar` antes de abrir os chats novos)
- Exploração do shapefile e do legado: `docs/claude/exploracao-taxi-zones.md`, `scripts/explorar_taxi_zones.py` (point-in-polygon 97–98%, correlação 0,9991).
- Simulação do contrato por era: `scripts/simular_contrato.py`.
- Varredura dos rodapés de 189 meses (2011-01 a 2026-09), todos compatíveis, 27 eras: `docs/claude/validacao-contrato-metadados.md`, `scripts/mapear_schemas_tlc.py` (cache em `dados/processed/schemas_tlc.json`).
- Ajustes em `docs/claude/dataset.md` e `memoria/aprendizados.md`.

## Próximo passo: dois chats paralelos (prompts completos estão no fim da conversa anterior)
**Chat A: produção, tag e documentação** (escreve em `scheduling/`, `transformations/`, `docs/`; commita)
1. Sincronizar com produção, **só leitura e com autorização a cada comando**: Workflow (trazer a versão `log_noop`), Dataform (`main` do repositório `nyc-taxi-dataform-mateus` x `transformations/`), Job (imagem/digest, variáveis, args), Scheduler, IAM x `docs/claude/iam.md`. Mostrar a tabela "componente | igual | diferente | ação" antes de alterar arquivos.
2. Commit + tag `v2-baseline-ok` (também no repositório Dataform). Atualizar `docs/claude/plano-v3-legado-rollback.md` (o teste de 2015-06 já passou).
3. `docs/guia-operacao.md`, consolidando `docs/legado/comandos-powershell.md`, `docs/legado/comandos-ubuntu-wsl.md` e `docs/apresentação/handoff-apresentacao.md`. No topo: ativar o scheduler e rodar o pipeline manual para um período.
4. Documentação por ferramenta: Workflows e Dataform em profundidade; ingestão em uma página.
5. Estudo: 3 perguntas por documento, corrigindo as respostas do usuário.
- **Critério de pronto:** tag `v2-baseline-ok` criada e com o mesmo conteúdo da produção; `guia-operacao.md` com os 2 comandos no topo; `revisar-entrega` aprovado.

**Chat B: apresentação e banca** (escreve **só** em `apresentacao/`; não commita; sem GCP)
1. HTML interativo com um táxi que percorre as etapas do pipeline, nas cores ipnet by vivo (`docs/apresentação/handoff-apresentacao.md`, seção 3). Números só dos documentos.
2. `apresentacao/perguntas-banca.md`: 30 perguntas ("por que", "onde está", "como funciona"), com foco em Workflows e Dataform. Depois, simulação de banca.
- **Critério de pronto:** o HTML abre offline, com as setas e a tela cheia funcionando; 30 perguntas respondidas e com arquivo e linha de referência.

## Decisões tomadas
- A V3 fica para depois da apresentação: mexer no Dataform e no Workflow na véspera arrisca a demonstração ao vivo.
- A tag vem **logo depois da sincronização**, para marcar exatamente o que está em produção.
- Desenho da V3 (em `docs/claude/exploracao-taxi-zones.md` e `docs/claude/plano-v3-legado-rollback.md`): zona calculada na **bronze**, decidida pelo **schema** (lat/long sem `PULocationID`); apelidos e de-para no contrato, só incrementais; silver e gold sem mudança.

## Decisões em aberto
- De-para de vendor: confirmar `CMT` = 1 e `VTS` = 2; `DDS` como `NULL` (a gold mostra "Outro")?
- Equivalência `surcharge` (2009–2010) → `extra`.
- Para que serve a SA `mateus-pipeline@`, com escrita no `mateus_silver` e fora da documentação.

## Skills sugeridas
- Chat A: `commitar`, `revisar-entrega`, agente `iam-reviewer` (antes de publicar o Workflow) e `Explore` para varrer o código.
- Chat B: `ui-design-review:review` (visual do HTML) e `dataviz` (se houver gráficos).

## Armadilhas
- Publicar `scheduling/pipeline.yaml` do repositório quebra o Workflow (`sys.log` sem permissão): partir da versão de produção.
- Cota de 10 GiB/dia, que zera às 05:00 de Brasília (meia-noite do Pacífico). Um mês antigo (~12–14 M corridas) lê de 4 a 6 GiB.
- O restante em `memoria/aprendizados.md` (403 da TLC, DuckDB 2.0, escape `\"` no `--data` do PowerShell, `dt` como período no Looker, filtro `papel` na `zonas_mensal`).
