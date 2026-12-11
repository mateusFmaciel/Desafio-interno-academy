# Estado

- **Atualizado em:** 2026-12-10, branch `main`. A pasta `docs/apresentação/equipe/` é **ignorada no git** (`.gitignore:71`): não commitar. Os assets usados pelo deck (logos, imagens e fontes) já estão commitados em `docs/apresentação/assets/`.
- **Fase atual:** Etapa 5 de `docs/claude/roadmap.md`, apresentação em equipe.
- **Foco da próxima sessão:** parte do Diego em Consumo (única vaga "a preencher"), revisão final do deck e exportação.

## Fontes da próxima sessão (ler só estas)
- `docs/apresentação/equipe/design.md`: fontes, paleta, escala (4 tamanhos), templates, ilustração (§7).
- `docs/apresentação/equipe/apresentacao.txt`: falas dos colegas (a Ingestão e os Próximos passos já foram usados).
- `docs/apresentação/equipe/briefing.md`. **Não usar** `apoio/*-detalhado.md` nem o `ingestao.md` (o Mateus saiu da Ingestão).

## Deck: `docs/apresentação/equipe/apresentacao-equipe.html` (21 slides)
| Seção | Slides | Quem | Situação |
|---|---|---|---|
| Introdução | capa + contexto | Yago | pronto (falta a foto do colega no card "Regras de cliente") |
| IAM / Orquestração | divisor + 2 cada | Mateus | pronto, com metáfora |
| Ingestão | divisor + 2 | divisor Rebeca·Yago; `ing-1` Rebeca; `ing-2` Yago | **feito nesta sessão** |
| Tratamento | divisor + `trat-1` | Yago (só ele, por decisão do usuário) | pronto: fluxo Bronze → Silver → Silver mensal → Gold |
| Consumo | `con-1` + vaga | Yago · Diego | Yago pronto; Diego a preencher |
| Dashboard | 1 (`dash`) | Diego | só um botão "Abrir o painel" (nova aba): o Diego apresenta no próprio Looker Studio |
| Qualidade | divisor + 2 | Mateus | pronto, sem metáfora |
| Versionamento | divisor + 2 | Diego · Mateus | parte do Diego vazia |
| Próximos passos | 1 (`proximos`) | "Equipe" | **feito nesta sessão**: 3 cards (planejamento, CI/CD com `cicd - logo.png`, geo 2009–2010 com `coordinates.png`) |

## Feito nesta sessão
- Removida a barra verde inferior de slides (`#prog`); a trilha do táxi agora encosta na base (altura 114 px). Navegação só por teclado.
- Ingestão montada sem metáfora: fluxo de ícones em HTML (`.linha-ing`) e comparação NDJSON × string + watermark por metadados.
- Slide final de Próximos passos e link do painel no slide de Dashboard.
- Nova regra CSS `.tres .card .chip svg` (56 px): sem ela, um SVG dentro de chip de card é esticado para 384×220.

## Próximo passo
1. Preencher a parte do Diego em Consumo quando houver o texto dele.
2. Capturar as telas no Chrome sem janela e **parar** para o usuário aprovar.
- **Critério de pronto (`/goal`):** imagens e fontes carregadas; telas conferidas; nenhum número sem fonte; cada slide com `data-sec` e entrada em `NOTAS`.

## Decisões tomadas
- **Máximo 3 slides por tema, divisor incluído.** Logos sempre em chip branco; **nunca desenhar marca** (ícones genéricos, como o calendário, podem ser desenhados).
- **O Mateus não participa da Ingestão.** Textos do Mateus só dos `.md` dele; os dos colegas, como "sugestão".
- O Versionamento mantém o logo do GitHub Actions (é o CI real); o card de CI/CD dos Próximos passos virou "CI/CD no Cloud Build" e usa `assets/cloud build - logo.jpg`.
- Consumo: `con-1` (Yago, 3 cards: cota diária, payload em string, estimar antes de rodar) + `vaga-consumo` (Diego, a preencher).

## Decisões em aberto
- **Ingestão:** "4 eras" da Rebeca contra as 3 eras do `CLAUDE.md` (conferir com ela); indicar ou não que o NDJSON do Yago difere do `LOAD DATA` de produção.
- **Próximos passos:** quem fala (hoje o chip diz "Equipe").
- Metáfora da Qualidade (triagem dos correios / balança + cancela) e do Versionamento (diário de bordo / linha de montagem).
- Exportar o deck: HTML autocontido + PDF (adiado).

## Skills sugeridas
`ui-design-review:review` depois de montar cada seção, `revisar-entrega` no fim. O `codesign` está fora do ar.

## Armadilhas
- Assets em `equipe/` usam `../assets/` via `data-a` (nomes com espaço e acento).
- Chrome sem janela: `--virtual-time-budget=4000`, URL `?p=fim#N` (N começa em 1). Grave as capturas numa subpasta nova e apague no fim.
- O chip "quem" e as notas (tecla N) vêm do mesmo `data-quem`.
- Títulos T: no máximo ~44 caracteres. Verde-claro (`#82D400`) nunca como texto em fundo claro.
- Produção: o Scheduler está pausado e nenhum `gcloud` sem autorização.
- **O usuário prefere respostas curtas, em tabela.**

## Decisões de Arquitetura — Nova Ingestão NDJSON + `payload JSON` (2026-12-10)
- **CD (`lab-da-academy`):** `sa-cloudbuild-mateus` já possui `logging.logWriter`, `run.developer` (projeto) e `artifactregistry.writer` (repo `mateus-docker`); falta apenas confirmar/pedir `roles/iam.serviceAccountUser` na `sa-ingestao-mateus` (para `gcloud run jobs update`). Conexão 2ª geração requer `connectionAdmin` + `secretmanager.admin` temporários na conta do dev.
- **Ingestão Cloud Run Job (`sa-ingestao-mateus`):** passa a usar **DuckDB** para ler o Parquet (já salvo bruto no GCS), **normalizar chaves JSON para minúsculas** (`lowercase` resolve `Airport_fee` × `airport_fee` e `VendorID` × `vendorid`) e carregar **NDJSON comprimido** direto na `bronze` do BigQuery (`WRITE_TRUNCATE` na partição `dt`), exigindo `bigquery.jobUser` (projeto) + `bigquery.dataEditor` (`mateus_bronze`).
- **Medallion:** `bronze` vira envelope imune a schema drift (`dt DATE`, `data_ingestao TIMESTAMP`, `payload JSON`) + `taxi_zones` (`GEOGRAPHY` via shapefile). O contrato e os casts (`LAX_INT64`, `LAX_FLOAT64`, `SAFE_CAST(JSON_VALUE(...))`) sobem para a entrada da `silver`, mantendo `auditoria_schema_drift`, quarentena, deduplicação Q5, `gold` e `assertions`.
- **Workflows (`scheduling/pipeline.yaml`):** fluxo de período/watermark inalterado; Dataform deixa de rodar `LOAD DATA` na `bronze`.
