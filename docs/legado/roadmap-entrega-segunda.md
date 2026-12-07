# Roadmap de Entrega — 04/12 a 07/12 (Segunda-feira)

**Restrição principal:** Cota de **10 GiB/dia** no BigQuery (`lab-da-academy`). Os testes de meses reais estão distribuídos pelos dias para não travar a cota.

---

## Sexta-feira — 2026-12-04 (P0 + início de P1)
**Foco:** Fechar o entregável principal (Dashboard) e congelar o baseline V2.

- [ ] **Looker Studio:** Concluir Páginas 2, 3 e 4 sobre `mateus_gold` (já validada).
- [ ] **Snapshot V2:** Criar tag Git `v2-baseline-ok` (e enviar ao repositório Dataform) + salvar localmente o YAML da revisão `000003-29b` do Cloud Workflows (`docs/plano-v3-legado-rollback.md`).
- [ ] **Pedido de IAM (Web App):** Enviar ao Admin a solicitação de permissões mínimas para eventual frontend em código (Cloud Run Service + `sa-webapp-mateus` com `roles/bigquery.jobUser` no projeto e `roles/bigquery.dataViewer` apenas em `mateus_gold`).
- [ ] **Teste de era `2015–2019` (Cota ~4 GiB):** Rodar `2015-06` no Workflow manual para validar se o `LOAD DATA` aceita `INT32` com `NullType` sem erro.
- [ ] **Validar Scheduler (0 B):** Testar `resume` → `run` (curto-circuito `{}`) → `pause` seguindo `docs/handoff-apresentacao.md`.

---

## Sábado — 2026-12-05 (P1 + P2 parte 1)
**Foco:** Fechar validação de `2011+`, subir o mapa de zonas e preparar a V3.

- [ ] **Teste de era `2011` (Cota ~5 GiB):** Rodar `2011-01` no Workflow manual para comprovar resistência do contrato no início da era numérica.
- [ ] **Mapa por Zonas (`GEOGRAPHY`, ~10 MB):** Carregar a tabela de polígonos das 263 zonas no BigQuery (simplificada com `ST_SIMPLIFY` e validada), declarar no Dataform e criar a página de mapa no Looker Studio (já funciona com `2026-08`/`2026-09` e `2011`/`2015`).
- [ ] **Desenvolvimento V3 (sem rodar carga pesada):** Na branch `feat/v3-legado-zonas`, implementar o de-para (`VendorID`, `payment_type`, `store_and_fwd_flag`, `surcharge → extra`) e o `ST_CONTAINS` na `bronze`. Validar compilação e `--dry_run` em amostra mínima.

---

## Domingo — 2026-12-06 (P2 parte 2 + P3 se houver tempo)
**Foco:** Validar legado `2009–2010` com segurança e definir Go/No-Go da V3.

- [ ] **Teste de regressão V3 (Cota ~1,2 GiB):** Rodar `2026-09` na branch `feat/v3-legado-zonas` conferindo `--dry_run` igual ao da V2.
- [ ] **Teste legado `2009–2010` (Cota ~5–6 GiB):** Rodar `2009-01` na branch `feat/v3-legado-zonas` e conferir os números na `silver`/`gold` + mapa de zonas.
- [ ] **Decisão Go / No-Go (até fim do dia):**
  - **Go:** Se tudo passar, manter pronto para a demo (sem mexer no Scheduler).
  - **No-Go (Rollback):** Se qualquer teste falhar ou estourar tempo, executar o rollback de `docs/plano-v3-legado-rollback.md` (restaurar procedure via `v2-baseline-ok` e YAML `000003-29b`).
- [ ] *(Opcional — P3)* Se o IAM da Web App já estiver aprovado e V3 estabilizada, subir protótipo HTML/CSS/JS no Cloud Run Service lendo `mateus_gold`.

---

## Segunda-feira — 2026-12-07 (Apresentação)
**Foco:** Estabilidade total e reserva de cota para a demo ao vivo.

- [ ] **Não fazer deploys ou testes pesados pela manhã** para preservar os **10 GiB** de cota para a apresentação.
- [ ] **Apresentação ao vivo:** Seguir o roteiro de `docs/handoff-apresentacao.md` (Looker Studio + curto-circuito `{}` 0 B + execução manual controlada).
