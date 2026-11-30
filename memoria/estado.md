# Estado

- **Atualizado em:** 2026-11-30, branch `chore/setup-claude`, ainda sem push (o `origin` está vazio)
- **Fase atual:** etapa 0 concluída (setup do Claude, commitado). **A próxima é a etapa 1: arquitetura cloud** (`docs/roadmap.md`)

## Próximo passo
Escrever `docs/arquitetura.md` junto com o usuário, em **sessão normal** (são decisões, não código; o orquestrador não ajuda aqui).
Base: o diagrama do usuário (Cloud Run Job → GCS → BigQuery/Dataform → Data Studio, com Workflows + Scheduler, Logging/Monitoring e CI/CD com GitHub Actions + Cloud Build).
Critério de pronto: o usuário revisa e aprova o documento.

## Decisões em aberto (perguntar ao usuário)
1. Como tratar 2009–2010 sem LocationID: geo no BigQuery, separar a era ou deixar fora do mart (`docs/dataset.md`)
2. Carga GCS → BigQuery: tabela externa, `LOAD DATA` no Workflow ou Dataform lendo uma tabela externa
3. Ingestão: carga histórica (213 meses, cerca de 32 GB) em lote único ou mês a mês pelo Scheduler, com qual cron
4. O ID do projeto GCP, a região (`us-central1`?) e os nomes do bucket e dos datasets
5. CD: só GitHub Actions + `gcloud run jobs deploy --source` (que já usa o Cloud Build) ou também um trigger do Cloud Build. Isso depende da arquitetura e do IAM (etapa 2)
6. Que acesso o colega (cliente) recebe: viewer no projeto, só BigQuery ou só o Data Studio

## Decisões tomadas
- Repositório: só `origin` (`mateusFmaciel/Desafio-interno-academy`). O remote do colega foi removido
- Testes essenciais e explicáveis (`docs/testes.md`)
- Executor em Sonnet. Orquestrador sob demanda, a partir da etapa 4
- Acesso à GCP pela CLI, sem MCP

## Skills sugeridas
Sessão normal. Use `revisar-entrega` ao fechar o documento e `/security-review` na etapa 2.
