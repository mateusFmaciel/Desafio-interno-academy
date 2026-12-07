# Sabatina & Perguntas da Banca — Arquitetura (`lab-da-academy`)

Perguntas prováveis da banca e respostas curtas consolidadas por módulo, extraídas da documentação técnica em [`docs/arquitetura/`](arquitetura/overview.md).

---

## 1. Arquitetura Geral (`overview.md`)

**Por que serverless, e não um cluster (Composer, Dataproc)?**
O pipeline roda uma vez por semana, por poucos minutos. Um cluster ficaria ligado 24/7 para isso. No serverless, o custo é por execução: sem mês novo, a conta da semana é praticamente zero.

**Por que o job não transforma o parquet?**
Separar responsabilidades. O job só garante que o arquivo chegou igual ao da TLC. O contrato de tipos fica no SQL da bronze, onde é versionado, testado e auditado. Se o contrato mudar, basta recarregar do GCS, sem baixar nada de novo.

**Por que a bronze é tabela nativa e não externa?**
A tabela externa sobre todos os meses quebra quando o tipo de uma coluna muda entre arquivos (INT64 × DOUBLE). A procedure carrega um mês por vez numa staging e converte para o schema canônico com `SAFE_CAST`.

**O que acontece se a TLC adicionar uma coluna nova?**
A carga continua com as 21 colunas conhecidas, e a `auditoria_schema_drift` registra `AVISO_COLUNA_EXTRA`. O valor novo fica no parquet do GCS. Se faltar uma das 11 colunas críticas, é `ERRO_COLUNA_CRITICA`: nada entra na bronze e o watermark não avança.

**Como vocês garantem que não perdem nem duplicam corridas?**
Por um invariante por `dt`: linhas da bronze = aprovadas + quarentena + duplicatas removidas. É uma assertion bloqueante; se não fechar, a gold não atualiza. Rodar o mesmo mês de novo reescreve só aquela partição (idempotente).

**Onde está a segurança?**
Zero chave JSON, uma SA por serviço com o menor papel possível, e nenhum papel básico (`owner`, `editor`, `viewer`). A SA que baixa da internet não enxerga o BigQuery; a que transforma não pode apagar o bruto.

**Quanto custa?**
Abaixo de US$ 2/mês na estimativa do nível 1 (armazenamento do BigQuery é o maior item). O que protege a cota é ler sempre por partição, ler a bronze uma vez por execução e não rodar nada quando não há mês novo.

**Por que Looker Studio lê só a gold?**
A gold é pequena e só tem colunas aditivas (somas e contagens). Médias e percentuais são calculados no Looker como razão de somas, o que evita a "média de médias" e mantém cada consulta do dashboard barata.

**O que falta?**
O `logging.logWriter` da `sa-workflows-mateus`, o trigger automático do Cloud Build no merge (nível 2) e a V3 com o legado 2009–2010, que não tem `LocationID` e exige point-in-polygon com o shapefile das zonas.

---

## 2. Cloud Scheduler (`scheduler.md`)

**Por que semanal, e não diário?**
A TLC publica um mês por vez, com cerca de 2 meses de atraso: há no máximo um arquivo novo por mês. O diário rodaria cerca de 30 vezes para achar esse um arquivo. Rodaria barato, porque sem mês novo o Workflow encerra com 0 B e 0 s de container, mas seriam 30 vezes mais `HEAD` no CloudFront da TLC (que bloqueia por rate limit) e mais execuções no histórico. O semanal pega o mês novo em até 7 dias, o que é irrelevante diante de um atraso de 2 meses na origem.

**Por que o Scheduler não calcula as datas?**
Porque ele só manda um corpo estático: não há template de data. Mesmo que houvesse, "processar o mês passado" perderia meses: se uma semana falhar, ou a TLC atrasar, ninguém volta para buscar. Com `{}`, o Workflow parte do último mês **processado com sucesso** (watermark) e busca tudo o que falta.

**Por que OAuth e não OIDC?**
OIDC é para serviços que validam um ID token (Cloud Run, Functions). As APIs `*.googleapis.com`, como a de execuções do Workflows, esperam um access token OAuth e respondem 401 a um ID token.

**O que a `sa-scheduler-mateus` consegue fazer se vazar?**
Disparar execuções do Workflow, e só. Mesmo isso não vira um ataque útil: com entrada `{}`, o Workflow só processa o que o watermark manda, e uma entrada inválida falha antes de qualquer chamada.

**E se o Scheduler disparar duas vezes?**
O Workflow trata: as duas execuções calculam o mesmo lote, e a ingestão e o Dataform são idempotentes. O custo é a cota de uma execução a mais, sem dado duplicado.

**Como saber se a execução de segunda deu certo?**
No histórico de execuções do Workflow `mateus-pipeline-yellow`: o `return` traz `status` (`processado` ou `sem_meses_novos`), o período e as execuções do job e do Dataform. O Scheduler só diz se conseguiu criar a execução.

**Como mudar o dia ou pausar?**
`gcloud scheduler jobs update http ... --schedule=...`, ou rodar o `scheduler.sh` de novo com `SCHEDULER_CRON`. Para pausar e retomar, `jobs pause` e `jobs resume` (comandos em `docs/apresentação/handoff-apresentacao.md`, seção 2.3).

---

## 3. Ingestão GCS (`ingestao-gcs.md`)

**Por que streaming, e não baixar para a memória?**
O disco do Cloud Run é RAM, e o job tem 512 MiB. Ler a resposta inteira num `bytes` e depois gravar dobraria o pico. Em blocos de 1 MiB, o Python segura só um bloco por vez; o arquivo temporário é o único "1× o mês" na memória.

**Por que o job não converte nem valida o parquet?**
Porque o GCS é a fonte da verdade: a cópia fiel permite recarregar a bronze com um contrato novo sem baixar nada de novo. A validação de schema acontece uma vez só, na bronze, onde é auditada (`auditoria_schema_drift`).

**Por que `roles/storage.objectUser`, e não `objectCreator`?**
O job precisa de `storage.objects.get` para saber se o mês já está no bucket (idempotência). O `objectCreator` só tem `create`, e o `exists()` daria 403. O `objectUser` tem leitura, criação e remoção, **sem** `setIamPolicy` (o `objectAdmin` teria). Uma alternativa ainda mais restrita seria `objectViewer` + `objectCreator` (sem `delete`), porque o código nunca sobrescreve: ele pula o que existe. Vale como ajuste futuro de menor privilégio.

**O que acontece numa falha parcial de um lote de 3 meses?**
Se um mês não está publicado (modo estrito), nada é baixado e o job sai com 1. Se a falha é no download de um mês, os outros seguem; os que terminaram ficam no bucket **completos** (o objeto só aparece no fim do upload) e o job sai com 1. O Workflow para antes do Dataform e não avança o watermark. Na próxima execução, os meses gravados caem em `ja_existiam`, e só o que falhou é baixado de novo.

**Como vocês diferenciam "não publicado" de "rate limit", se os dois dão 403?**
Por persistência: o 403 entra no retry com backoff. Só um 403 que sobrevive às 5 tentativas é tratado como "não existe". 5xx ou rede persistentes viram "não deu para conferir", que é falha, e não ausência.

**Pode sobrar um arquivo pela metade no bucket?**
Não. Localmente, o download vai para um `.parcial` e só é renomeado no fim; no GCS, o objeto só passa a existir quando o upload termina.

**Por que `USER nobody`?**
Menor privilégio também dentro do container: o processo não precisa de root, só de escrever no `/tmp`.

**Por que os testes não tocam a GCP?**
O client HTTP, o destino e até a função de espera (`esperar`) são injetáveis. Os testes usam `httpx.MockTransport`, a pasta local e uma espera falsa, então rodam em milissegundos e sem credencial, inclusive no CI.

---

## 4. Cloud Workflows (`workflows.md`)

**Por que guardar o watermark num `watermark.json` do Dataform, e não usar `MAX(dt)` da bronze?**
Porque `MAX(dt)` mente quando a execução falha no meio. A bronze pode ter gravado o mês e a silver ter falhado numa assertion: `MAX(dt)` diria "processado", e a próxima execução pularia o mês com silver e gold incompletas. O watermark só avança depois do `SUCCEEDED` de tudo (two-phase commit). Além disso, `MAX(dt)` exigiria dar à `sa-workflows` acesso ao BigQuery, que ela hoje não tem.

**E uma tabela de controle no BigQuery?**
Funcionaria, mas pede IAM novo (`bigquery.jobUser` e escrita num dataset para a `sa-workflows`) e cada `UPDATE` é um job de DML cobrado com mínimo de 10 MiB. O workspace do Dataform reaproveita o `dataform.editor` que a SA já tem. O preço é a volatilidade, aceitável porque reprocessar é idempotente.

**Por que não um arquivo no GCS?**
A `sa-workflows` não tem acesso ao bucket, de propósito: ela orquestra, não toca em dado. Um objeto de estado no GCS exigiria um papel de storage para ela.

**Vocês carregaram 2015-06 com o watermark em 2026-09. Isso não bagunça o agendamento?**
Não. O modo manual não lê nem grava o watermark. Um backfill esparso (`2015-06`, ou `2015-01..03`) fica isolado: a próxima execução agendada continua de `2026-10`. Se o estado fosse `MAX(dt)`, ou se o manual gravasse o watermark, um backfill antigo poderia "voltar" o ponteiro e reprocessar anos.

**O que acontece se a TLC atrasar e o mês não existir ainda?**
O `HEAD` responde 403/404 depois dos retries, a varredura para ali, e se nenhum mês novo existir o Workflow encerra com `sem_meses_novos` e 0 B. Na semana seguinte, tenta de novo.

**E se o job falhar no meio de um lote de 3 meses?**
O Workflow falha antes do Dataform e o watermark não avança. Na próxima execução, o job pula os meses que já estão no bucket e baixa só o que falta; o Dataform processa o lote inteiro.

**Duas execuções ao mesmo tempo quebram algo?**
O workspace trata o 409 da criação concorrente. As duas processariam o mesmo lote, o que custa cota, mas não duplica dado: o job é idempotente e o Dataform reescreve as mesmas partições. Uma trava explícita não foi implementada porque o Scheduler dispara uma vez por semana.

**Por que `skip_polling`?**
Para não pedir `run.operations.get` no projeto inteiro. Com ele, o Workflow consulta a própria execução do job, e o `run.viewer` no nível do Job já basta.

**Por que `map.get` para ler o `state` do Dataform?**
A API é proto3, que omite enum de valor 0. No começo da invocação, a chave `state` pode não existir, e `resposta.body.state` derrubaria o Workflow.

**Por que o teto de 12 meses no manual e de 6 no agendado?**
Cota de 10 GiB/dia no BigQuery do lab: um mês antigo lê de 4 a 6 GiB no pipeline completo. O teto impede que um intervalo digitado errado consuma a cota de vários dias.

**Por que bloquear antes de 2011-01?**
2009–2010 não têm `PULocationID`/`DOLocationID`, só latitude e longitude. A bronze atual exige essas colunas críticas; com o legado, a carga daria `ERRO_COLUNA_CRITICA`. O bloqueio falha cedo, antes de gastar container e BigQuery. A V3 tira essa trava.

**O que mudaria num ambiente com `roles/logging.logWriter`?**
Voltam os 5 `sys.log` e o `--call-log-level=log-errors-only`. Ganha-se no Cloud Logging: o período resolvido de cada execução, de onde veio o watermark (`arquivo` ou `inicial`), o aviso de branch fora da `main` e o registro de cada avanço do watermark. Com isso dá para criar uma métrica baseada em log e um alerta (por exemplo, para `WARNING` ou falha), e auditar a semana sem abrir execução por execução. A lógica do pipeline não muda em nada.

**Por que não Cloud Composer?**
Um ambiente Composer fica ligado 24/7 e custa centenas de dólares por mês mesmo parado. Nosso pipeline são 3 chamadas por semana; no Workflows, o custo ocioso é zero e a espera não é cobrada como computação.

**Como vocês testam um Workflow sem tocar na GCP?**
Com um emulador mínimo do Workflows em Python (`tests/emulador_workflows.py`), que roda o YAML com as chamadas externas simuladas. Os testes (`tests/test_orquestracao.py`) cobrem entrada inválida, curto-circuito, two-phase commit, `state` ausente (proto3), retry do 403, teto de 6 e 12 meses, virada do ano e falhas do job e do Dataform.

---

## 5. Dataform Bronze (`dataform-bronze.md`)

**Por que não uma tabela externa sobre todo o histórico?**
Porque o tipo da mesma coluna muda entre eras (INT64 × INT32, DOUBLE × INT64), e a tabela externa quebra com `cpp_type`. Carregar um mês por vez com o schema do próprio arquivo resolve.

**E por que a das zonas pode ser externa?**
É um CSV só, de schema fixo e com 265 linhas. Não há eras, e ler do GCS custa praticamente nada.

**Por que não aceitar `NULL` numa coluna crítica?**
Porque o erro seria silencioso. Sem `PULocationID`, a chave da Q5 junta corridas diferentes, as regras de origem mandam tudo para a quarentena e a gold de zonas fica vazia. É melhor parar com uma mensagem clara (`ERRO_COLUNA_CRITICA`) do que publicar um número errado.

**E se a TLC criar uma coluna nova?**
Vira `AVISO_COLUNA_EXTRA` na `auditoria_schema_drift`, e a carga segue com as 21 conhecidas. O valor fica no parquet do GCS; para usá-la, basta incluí-la no contrato e reprocessar os meses, sem baixar nada.

**E se a TLC renomear uma coluna?**
Para a procedure, é uma coluna que sumiu mais uma extra que apareceu. Se a renomeada for crítica, `ERRO_COLUNA_CRITICA` e para. Se for opcional, vira `NULL` e o nome novo aparece como extra. Nos dois casos, a auditoria mostra o que aconteceu.

**Por que guardar 21 colunas na bronze se a silver só usa 12?**
O BigQuery é colunar: a silver lê só as 12 que pede, e as outras 9 não entram na conta da leitura. Guardá-las custa só armazenamento, e uma coluna que vire útil depois já está tipada, sem reingerir. A poda acontece na silver, onde cada coluna a menos economiza leitura em todas as execuções seguintes.

**Por que `SAFE_CAST`?**
Para que um valor impossível numa linha não derrube o mês inteiro. Ele vira `NULL`, e as regras da silver mandam a corrida para a quarentena com o motivo.

**Como a bronze garante que reprocessar não duplica?**
`DELETE` da partição `dt` e `INSERT` dentro da mesma transação. Ou troca a partição inteira, ou não mexe em nada.

**O que acontece se a carga falhar no meio de um lote de 3 meses?**
Os meses já carregados ficam íntegros, porque cada mês tem sua própria transação. O mês que falhou fica como estava, a staging dele expira em 1 h e o Workflow não avança o watermark. A próxima execução refaz o lote, e a troca de partição garante que nada duplica.

**Onde eu vejo o schema drift?**
Na `mateus_bronze.auditoria_schema_drift`, por `dt`. No teste histórico de 2015-06 ela ficou vazia: a bronze bateu com o rodapé do parquet (12.324.936 linhas).

**Quanto custa carregar um mês?**
O `LOAD DATA` para a staging é um job de carga. O que mais pesa é o `INSERT ... SELECT` que lê a staging, uma vez, e o `INFORMATION_SCHEMA` é só metadado. A leitura grande do pipeline fica na silver, que lê a bronze uma vez por execução (ver [`dataform-silver-gold.md`](arquitetura/dataform-silver-gold.md)).

**E 2009–2010?**
Não passam por esta bronze: não têm `PULocationID`/`DOLocationID` (críticas), só latitude e longitude. O Workflow bloqueia antes de 2011-01, e a V3 prevê calcular a zona por point-in-polygon na própria bronze.

---

## 6. Dataform Silver e Gold (`dataform-silver-gold.md`)

**Por que a `_stg_classificado`, e não uma CTE em cada tabela?**
A CTE seria executada uma vez por tabela: 3 leituras da bronze e 3 deduplicações. Uma query grava uma tabela só, então materializar a deduplicação uma vez e ler dela 3 vezes é o que corta a leitura.

**O que acontece se duas execuções rodarem ao mesmo tempo?**
A segunda recria a staging com outra janela. A trava da primeira confere a `description`, vê uma janela diferente e falha **antes** de apagar qualquer coisa. Nenhuma tabela fica pela metade.

**Que bug do `description` foi esse?**
O Dataform 3.1.10 aplica a `description` do `config` com um `ALTER TABLE SET OPTIONS` depois da operação. Isso apagava a descrição com a janela, que a trava usa. A `description` saiu do `config` (commit `c6b0006`).

**Por que a migração `DROP COLUMN` da V2?**
Numa tabela incremental que já existe, o Dataform 3.1.10 monta o `INSERT` com as colunas da **tabela de destino** (`onSchemaChange` padrão = IGNORE), e não com as da query. Sem a migração, a primeira execução da V2 falharia com `Unrecognized name: ratecode_id`. O `sql/migracao_silver_v2.sql` roda uma vez, é idempotente (`DROP COLUMN IF EXISTS`) e só mexe em metadados (0 B). As 9 colunas continuam na bronze e no GCS. Ele não usa `ALTER TABLE IF EXISTS`, porque o BigQuery não aceita isso junto com `DROP COLUMN`.

**Por que não descartar as corridas inválidas?**
Porque aí o invariante não fecharia e ninguém saberia quanto foi perdido nem por quê. Na quarentena, cada corrida tem os motivos, e a página de qualidade mostra o % por fornecedor e por regra.

**Por que a regra `fare_invalido` não rejeita?**
Em 2025-01 ela pegaria 2,72% das corridas, quase todas Flex Fare do Curb com tarifa negativa e total positivo. É um padrão de cobrança, não uma corrida falsa. Ela vira o contador `qtd_fare_invalido`, decisão D3-b.

**Como vocês evitam a média de médias?**
A gold só tem somas e contagens, e o Looker divide somas: `SUM(soma_total_amount) / SUM(qtd_corridas)`. Assim qualquer filtro dá o número certo.

**Por que a gorjeta % só usa cartão?**
O dicionário da TLC diz que a gorjeta em dinheiro não é registrada: só a do cartão entra no dado. Dividir pela tarifa de todas as corridas subestimaria a gorjeta.

**O que garante que a gold não mostra dado ruim?**
`dependOnDependencyAssertions`: se uma das 3 assertions da silver falhar, as 5 tabelas da gold não atualizam, e o Workflow falha com o motivo. O dashboard fica com o último dado bom.

**Por que trocar as assertions built-in por customizadas?**
As built-in varriam a tabela inteira a cada execução, então o custo crescia com o histórico. As customizadas fazem a mesma checagem só na janela `dt`: o custo é fixo.

**Como 2015-06 convive com 2026-05..09?**
Tudo é por partição `dt`: cada execução apaga e reescreve só as partições da janela, e as assertions olham só a janela. O mês histórico entrou por um backfill manual isolado (bronze = rodapé, 12.324.936 linhas; invariante 0) sem tocar nos meses recentes. No Looker, uma série temporal mostra o salto entre 2015-06 e 2026-05; o período padrão do relatório é 2026-08 a 2026-09.

**A gold tem a quarentena?**
`kpi_diario` e `pagamentos_mensal` têm as colunas `_todas`, porque Q2 e Q3 pedem todas as corridas deduplicadas. `zonas_mensal` e `perfil_horario` são só de aprovadas. A `qualidade_mensal` conta as duas, com uma coluna por regra.

**Quanto custa uma execução?**
A leitura grande é a da bronze, uma vez, com 12 colunas da janela. Para `2026-09`, a execução ponta a ponta fica em cerca de 1,2 GiB na V2 (`docs/apresentação/handoff-apresentacao.md`). O resto lê a staging (só os blocos necessários, graças ao cluster), a silver da janela e a gold, que é pequena.

---

## 7. IAM (`iam.md`)

**Por que 5 SAs, e não uma só para o pipeline?**
Uma SA única teria a soma de todos os acessos: baixar da internet, apagar no bucket, escrever no BigQuery, publicar imagem e atualizar o job. Se o job de ingestão, que fala com a internet, fosse comprometido, levaria o BigQuery junto. Separadas, cada uma só alcança a sua etapa, e o log de auditoria mostra exatamente qual serviço fez o quê.

**Por que zero chave `.json`?**
Uma chave é uma senha que não expira sozinha: pode vazar num commit, num laptop ou num log, e funciona de qualquer lugar. Sem chave, a credencial é emitida pela GCP para o serviço, tem vida curta e fica presa à identidade anexada. No ambiente local, o ADC com *impersonation* dá o mesmo resultado, controlado pelo `serviceAccountTokenCreator`.

**O que é `actAs`?**
É a permissão `iam.serviceAccounts.actAs`, dada pelo `roles/iam.serviceAccountUser` **sobre uma SA**. Ela permite fazer um serviço rodar como aquela SA. Sem ela, qualquer pessoa que pudesse criar um job escolheria uma SA mais poderosa para ele e ganharia os acessos dela. Por isso a `sa-workflows-mateus` tem `actAs` só sobre a ingestão e o Dataform, e a `sa-cloudbuild-mateus` só sobre a ingestão.

**Por que `objectUser` na ingestão, e não `objectCreator`?**
Porque a idempotência depende de perguntar "o mês já está no bucket?", e isso é `objects.get`, que o `objectCreator` não tem. O `objectUser` não tem `setIamPolicy`. Dá para apertar mais com `objectViewer` + `objectCreator`, já que o código nunca apaga.

**Por que a tela de IAM do projeto mostra tão pouco?**
Porque quase tudo está preso ao recurso (bucket, dataset, repositório, Job, SA). No projeto ficam só os papéis sem escopo menor: `logging.logWriter`, `bigquery.jobUser` e `workflows.invoker`.

**O que é o Dataform Service Agent e por que ele precisa de `tokenCreator`?**
É a identidade gerenciada do serviço Dataform. No modo *strict act-as*, ele não usa permissões próprias: gera um token da `sa-dataform-mateus` e roda as queries como ela. Para gerar esse token, precisa de `serviceAccountTokenCreator` sobre ela.

**Por que não `run.builder` no Cloud Build?**
Porque, no projeto, ele dá leitura em todos os buckets, inclusive o de dados. O build não precisa disso.

**O que falta?**
O `roles/logging.logWriter` da `sa-workflows-mateus`. Enquanto isso, o Workflow roda com `LOG_NONE` e `log_noop`. Com o papel, basta voltar o `sys.log` e o `log-errors-only`, sem nenhuma outra mudança.
