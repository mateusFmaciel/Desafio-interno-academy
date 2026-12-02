"""Workflow (scheduling/pipeline.yaml), scripts de deploy e a flag ignorar_ausentes, sem GCP.

Dois tipos de teste:
- comportamento: o YAML roda no emulador (tests/emulador_workflows.py) contra um fake da TLC,
  do Dataform e do Cloud Run, que anota cada chamada (o job rodou? o watermark avançou?);
- estrutura: o que o emulador não cobre (retry em toda chamada, nomes fixos, scripts).
A sintaxe real só é provada no deploy na GCP.
"""

import base64
import json
import re
from datetime import UTC, datetime
from pathlib import Path

import pytest
import yaml

from tests.emulador_workflows import Emulador, ErroWorkflow

RAIZ = Path(__file__).resolve().parent.parent
PIPELINE = RAIZ / "scheduling" / "pipeline.yaml"
SCHEDULER = RAIZ / "scheduling" / "scheduler.sh"
DEPLOY_WORKFLOW = RAIZ / "scheduling" / "workflow.sh"
SETTINGS = RAIZ / "transformations" / "workflow_settings.yaml"
TLC = "https://d37ci6vzurychx.cloudfront.net/trip-data/yellow_tripdata_"
ENV = {
    "GOOGLE_CLOUD_PROJECT_ID": "proj",
    "GOOGLE_CLOUD_LOCATION": "us-central1",
    "JOB_INGESTAO": "ingestao-yellow",
    "DATAFORM_REPO": "repo",
    "DATAFORM_SA": "sa-dataform@proj.iam",
    "GCS_BUCKET": "bucket-raw",
    "WATERMARK_INICIAL": "2026-09",
}


def carregar() -> dict:
    return yaml.safe_load(PIPELINE.read_text(encoding="utf-8"))


def passos(no: object) -> dict[str, dict]:
    """{nome: corpo} de todos os passos, inclusive os aninhados em switch, try e steps."""
    achados: dict[str, dict] = {}
    if isinstance(no, list):
        for item in no:
            if isinstance(item, dict) and len(item) == 1:
                nome, corpo = next(iter(item.items()))
                if isinstance(corpo, dict):
                    achados[nome] = corpo
            achados |= passos(item)
    elif isinstance(no, dict):
        for valor in no.values():
            achados |= passos(valor)
    return achados


class GcpFake:
    """TLC, Dataform e Cloud Run de mentira. Anota as chamadas em `chamadas`.

    `tlc`: {mês: [códigos do HEAD]}; o último código se repete. Mês ausente responde 404.
    `dataform`: estado final da invocação, ou lista de respostas do GET (a última se repete;
    None = sem a chave "state", como o proto3 manda o enum 0). `acoes`: o que o :query lista.
    """

    def __init__(self, watermark="2026-09", workspace=True, tlc=None, dataform="SUCCEEDED"):
        self.watermark = watermark
        self.workspace = workspace
        self.tlc = {mes: list(codigos) for mes, codigos in (tlc or {}).items()}
        self.dataform = list(dataform) if isinstance(dataform, list) else [dataform]
        self.acoes: list[dict] = []
        self.job_ok = True
        self.chamadas: list[tuple] = []
        self.logs: list = []
        self.esperas = 0

    # --- registro ----------------------------------------------------------------------
    def tipos(self, tipo: str) -> list[tuple]:
        return [c for c in self.chamadas if c[0] == tipo]

    def env_do_job(self) -> dict:
        (_, _, corpo), *_ = self.tipos("job")
        env = corpo["overrides"]["containerOverrides"][0]["env"]
        return {item["name"]: item["value"] for item in env}

    def compilacao(self) -> dict:
        (_, corpo), *_ = self.tipos("compilar")
        return corpo

    # --- serviços ----------------------------------------------------------------------
    def log(self, conteudo):
        self.logs.append(conteudo)

    def dormir(self, _segundos):
        self.esperas += 1

    def executar_job(self, nome, corpo):
        self.chamadas.append(("job", nome, corpo))
        return {"metadata": {"name": f"{nome}/executions/e1"}}

    def consultar_execucao(self, nome):
        if self.job_ok:
            return {"name": nome, "completionTime": "t", "succeededCount": 1, "taskCount": 1}
        return {"name": nome, "completionTime": "t", "failedCount": 1, "taskCount": 1}

    def http(self, metodo, url, corpo, query):
        if url.startswith(TLC):
            mes = url.removeprefix(TLC).removesuffix(".parquet")
            self.chamadas.append(("head", mes))
            fila = self.tlc.get(mes, [404])
            return (fila.pop(0) if len(fila) > 1 else fila[0]), None
        if url.endswith("/workspaces/estado-scheduler"):
            self.chamadas.append(("workspace", metodo))
            return (200, {}) if self.workspace else (404, None)
        if url.endswith("/workspaces") and metodo == "POST":
            self.chamadas.append(("criar_workspace", query["workspaceId"]))
            self.workspace = True
            return 200, {}
        if url.endswith(":queryDirectoryContents"):
            self.chamadas.append(("listar_workspace",))
            if self.watermark is None:
                return 200, {}  # workspace vazio: a API omite directoryEntries
            return 200, {"directoryEntries": [{"file": "outro.txt"}, {"file": "watermark.json"}]}
        if url.endswith(":readFile"):
            self.chamadas.append(("ler_watermark", query["path"]))
            if self.watermark is None:
                return 404, None
            conteudo = json.dumps({"ultimo_mes": self.watermark}).encode()
            return 200, {"fileContents": base64.b64encode(conteudo).decode()}
        if url.endswith(":writeFile"):
            self.chamadas.append(("gravar_watermark", corpo["path"]))
            self.watermark = json.loads(base64.b64decode(corpo["contents"]))["ultimo_mes"]
            return 200, {}
        if url.endswith("/compilationResults"):
            self.chamadas.append(("compilar", corpo))
            return 200, {"name": "projects/proj/locations/us-central1/repositories/repo/c/1"}
        if url.endswith("/workflowInvocations"):
            self.chamadas.append(("invocar", corpo))
            return 200, {"name": "projects/proj/locations/us-central1/repositories/repo/i/1"}
        if url.endswith(":query"):
            return 200, {"workflowInvocationActions": self.acoes}
        if "/i/1" in url:
            estado = self.dataform.pop(0) if len(self.dataform) > 1 else self.dataform[0]
            return 200, ({} if estado is None else {"state": estado})
        raise AssertionError(f"chamada inesperada: {metodo} {url}")


def rodar(entrada, fake: GcpFake, agora=datetime(2026, 12, 2, 9, tzinfo=UTC), env=None):
    return Emulador(carregar(), fake, env or ENV, agora).rodar(entrada)


# --- comportamento: modo agendado ({}) -------------------------------------------------


def test_agendado_sem_meses_novos_encerra_antes_do_job_e_do_dataform():
    """Protege contra gastar container e BigQuery quando a TLC não publicou nada novo."""
    fake = GcpFake(watermark="2026-09", tlc={"2026-10": [403]})

    resultado = rodar({}, fake)

    assert resultado == {"modo": "agendado", "status": "sem_meses_novos", "ultimo_mes": "2026-09"}
    assert fake.tipos("job") == [] and fake.tipos("compilar") == [] and fake.tipos("invocar") == []
    assert fake.tipos("gravar_watermark") == []
    assert {"mensagem": "sem_meses_novos", "ultimo_mes": "2026-09"} in fake.logs
    # 403 persistente: 1 HEAD + 3 tentativas, e a varredura para no 1º mês ausente (não vê 11).
    assert fake.tipos("head") == [("head", "2026-10")] * 4


def test_agendado_com_um_mes_novo_processa_e_avanca_o_watermark():
    """Protege contra o mês novo não ser processado ou o watermark não sair do lugar."""
    fake = GcpFake(watermark="2026-09", tlc={"2026-10": [200], "2026-11": [404]})

    resultado = rodar({}, fake)

    assert fake.env_do_job() == {"INGESTAO_INICIO": "2026-10", "INGESTAO_FIM": "2026-10"}
    variaveis = fake.compilacao()["codeCompilationConfig"]["vars"]
    assert (variaveis["data_inicio"], variaveis["data_fim"]) == ("2026-10-01", "2026-10-01")
    assert variaveis["ignorar_ausentes"] == "false"
    assert fake.watermark == "2026-10"
    assert resultado["status"] == "processado"


def test_agendado_com_tres_meses_novos_processa_o_lote_numa_execucao():
    """Protege contra processar um mês por semana quando a TLC solta vários de uma vez."""
    fake = GcpFake(watermark="2026-09", tlc={"2026-10": [200], "2026-11": [200], "2026-12": [200]})

    rodar({}, fake, agora=datetime(2027, 1, 15, 9, tzinfo=UTC))

    assert fake.env_do_job() == {"INGESTAO_INICIO": "2026-10", "INGESTAO_FIM": "2026-12"}
    assert len(fake.tipos("job")) == 1 and len(fake.tipos("invocar")) == 1
    assert fake.watermark == "2026-12"


@pytest.mark.parametrize("estado", ["FAILED", "CANCELLED"])
def test_falha_no_dataform_nao_avanca_o_watermark(estado):
    """Protege contra marcar como processado um mês cujo Dataform falhou (two-phase commit)."""
    fake = GcpFake(watermark="2026-09", tlc={"2026-10": [200], "2026-11": [404]}, dataform=estado)

    with pytest.raises(ErroWorkflow, match=f"Dataform terminou em {estado}"):
        rodar({}, fake)

    assert fake.tipos("gravar_watermark") == []
    assert fake.watermark == "2026-09"


def test_invocacao_sem_state_continua_esperando_ate_terminar():
    """Protege contra o proto3 (enum 0 sem a chave "state") derrubar o polling com KeyError."""
    tlc = {"2026-10": [200], "2026-11": [404]}
    fake = GcpFake(watermark="2026-09", tlc=tlc, dataform=[None, "RUNNING", "SUCCEEDED"])

    rodar({}, fake)

    assert fake.watermark == "2026-10"


def test_falha_no_dataform_mostra_o_motivo_real_mesmo_com_acao_sem_state():
    """Protege contra perder o failureReason quando outra ação vem sem "state" (proto3)."""
    fake = GcpFake(watermark="2026-09", tlc={"2026-10": [200], "2026-11": [404]}, dataform="FAILED")
    fake.acoes = [
        {"target": {"name": "kpi_diario"}},  # PENDING omitido pelo proto3
        {"target": {"name": "silver_invariante"}, "state": "FAILED", "failureReason": "boom"},
        {"state": "FAILED"},  # sem target nem motivo
    ]

    with pytest.raises(ErroWorkflow) as erro:
        rodar({}, fake)

    assert "silver_invariante: boom" in erro.value.valor
    assert "acao: sem motivo" in erro.value.valor
    assert "kpi_diario" not in erro.value.valor
    assert fake.watermark == "2026-09"


def test_falha_no_job_nao_chama_o_dataform_nem_avanca_o_watermark():
    """Protege contra o Dataform rodar sobre um GCS incompleto depois de o job falhar."""
    fake = GcpFake(watermark="2026-09", tlc={"2026-10": [200], "2026-11": [404]})
    fake.job_ok = False

    with pytest.raises(ErroWorkflow, match="execução do job falhou"):
        rodar({}, fake)

    assert fake.tipos("compilar") == [] and fake.watermark == "2026-09"


def test_403_passageiro_no_head_e_repetido_antes_de_concluir():
    """Protege contra um rate limit do CloudFront ser lido como "mês não publicado"."""
    fake = GcpFake(watermark="2026-09", tlc={"2026-10": [403, 200], "2026-11": [404]})

    rodar({}, fake)

    assert fake.watermark == "2026-10"


def test_5xx_persistente_no_head_falha_o_workflow():
    """Protege contra uma TLC fora do ar ser lida como "nada publicado" (sucesso falso)."""
    fake = GcpFake(watermark="2026-09", tlc={"2026-10": [503]})

    with pytest.raises(ErroWorkflow):
        rodar({}, fake)

    assert fake.tipos("job") == []


def test_agendado_processa_no_maximo_6_meses_por_execucao():
    """Protege contra um watermark muito atrasado estourar a cota diária do BigQuery."""
    publicados = {f"2026-{m:02d}": [200] for m in range(2, 12)}
    fake = GcpFake(watermark="2026-01", tlc=publicados)

    rodar({}, fake)

    assert fake.env_do_job() == {"INGESTAO_INICIO": "2026-02", "INGESTAO_FIM": "2026-07"}
    assert fake.watermark == "2026-07"
    assert len(fake.tipos("head")) == 6  # nem consulta além do limite


def test_sem_watermark_usa_o_inicial_e_cria_o_workspace_de_estado():
    """Protege contra a 1ª execução agendada falhar porque o estado ainda não existe."""
    fake = GcpFake(watermark=None, workspace=False, tlc={"2026-10": [200], "2026-11": [404]})

    rodar({}, fake)

    assert fake.tipos("criar_workspace") == [("criar_workspace", "estado-scheduler")]
    assert fake.watermark == "2026-10"  # WATERMARK_INICIAL = 2026-09, + 1 mês


@pytest.mark.parametrize("watermark", ["2026-11", "2027-01"])  # em dia, e à frente do relógio
def test_agendado_sem_candidatos_nem_consulta_a_tlc(watermark):
    """Protege contra fazer HEAD (ou pior, rodar o job) quando não há mês a procurar."""
    fake = GcpFake(watermark=watermark)

    resultado = rodar({}, fake)

    assert resultado["status"] == "sem_meses_novos"
    assert fake.tipos("head") == [] and fake.tipos("job") == []


def test_agendado_atravessa_a_virada_do_ano():
    """Protege contra errar o mês seguinte a dezembro (2026-12 -> 2027-01)."""
    fake = GcpFake(watermark="2026-12", tlc={"2027-01": [200], "2027-02": [404]})

    rodar({}, fake, agora=datetime(2027, 3, 3, 9, tzinfo=UTC))

    assert fake.env_do_job() == {"INGESTAO_INICIO": "2027-01", "INGESTAO_FIM": "2027-01"}
    assert fake.watermark == "2027-01"


def test_workspace_existente_sem_arquivo_usa_o_watermark_inicial():
    """Protege contra depender do código de erro do readFile para arquivo ausente."""
    fake = GcpFake(watermark=None, workspace=True, tlc={"2026-10": [200], "2026-11": [404]})

    rodar({}, fake)

    assert fake.tipos("criar_workspace") == [] and fake.tipos("ler_watermark") == []
    assert fake.watermark == "2026-10"
    assert {"mensagem": "watermark lido", "ultimo_mes": "2026-09", "origem": "inicial"} in fake.logs


@pytest.mark.parametrize(
    ("watermark", "mensagem"),
    [
        ("2026-13", "watermark inválido"),
        (202609, "watermark inválido"),
        ("2010-11", "antes de 2010-12"),
    ],
)
def test_watermark_invalido_falha_sem_rodar_nada(watermark, mensagem):
    """Protege contra um watermark adulterado, malformado ou no legado virar uma janela absurda."""
    fake = GcpFake(watermark=watermark)

    with pytest.raises(ErroWorkflow, match=mensagem):
        rodar({}, fake)

    assert fake.tipos("head") == [] and fake.tipos("job") == []


# --- comportamento: modo manual ({"inicio", "fim"}) ------------------------------------


def test_backfill_manual_esparso_nao_le_nem_grava_o_watermark():
    """Protege contra um backfill histórico (2015) mexer no ponteiro do agendamento."""
    fake = GcpFake(watermark="2026-09")

    resultado = rodar({"inicio": "2015-01", "fim": "2015-03"}, fake)

    assert fake.env_do_job() == {"INGESTAO_INICIO": "2015-01", "INGESTAO_FIM": "2015-03"}
    assert fake.compilacao()["gitCommitish"] == "main"
    for tipo in ("workspace", "ler_watermark", "gravar_watermark", "head"):
        assert fake.tipos(tipo) == [], tipo
    assert fake.watermark == "2026-09" and resultado["modo"] == "manual"


def test_backfill_antes_de_2011_e_bloqueado():
    """Protege contra baixar o legado 2009–2010 (raw/yellow_legacy/), que quebra a bronze."""
    fake = GcpFake()

    with pytest.raises(ErroWorkflow, match="período legado 2009-2010 ainda não habilitado"):
        rodar({"inicio": "2010-12", "fim": "2011-02"}, fake)

    assert fake.chamadas == []


def test_backfill_a_partir_de_2011_01_e_aceito():
    """Protege contra o bloqueio do legado barrar também o 1º mês da era 2011+."""
    fake = GcpFake()

    rodar({"inicio": "2011-01", "fim": "2011-01"}, fake)

    assert fake.env_do_job() == {"INGESTAO_INICIO": "2011-01", "INGESTAO_FIM": "2011-01"}


def test_backfill_manual_aceita_12_meses_e_recusa_13():
    """Protege contra um intervalo acidental gigante estourar a cota do BigQuery."""
    fake = GcpFake()
    rodar({"inicio": "2022-01", "fim": "2022-12"}, fake)
    assert fake.env_do_job() == {"INGESTAO_INICIO": "2022-01", "INGESTAO_FIM": "2022-12"}

    fake = GcpFake()
    with pytest.raises(ErroWorkflow, match="13 meses"):
        rodar({"inicio": "2022-01", "fim": "2023-01"}, fake)
    assert fake.chamadas == []


def test_branch_opcional_vira_o_gitcommitish_do_dataform():
    """Protege contra testar uma branch do Dataform e compilar a main sem perceber."""
    fake = GcpFake()

    rodar({"inicio": "2022-01", "fim": "2022-01", "branch": "feat/x"}, fake)

    assert fake.compilacao()["gitCommitish"] == "feat/x"
    assert {"mensagem": "compilando o Dataform fora da main", "branch": "feat/x"} in fake.logs


@pytest.mark.parametrize(
    "entrada",
    [
        {"inicio": "2022-02", "fim": "2022-01"},  # invertido
        {"inicio": "2022-1", "fim": "2022-01"},  # formato
        {"inicio": "2022-01"},  # sem fim
        {"branch": "main"},  # branch sem período
        {"inicio": "2022-01", "fim": "2022-01", "branch": "main; rm"},  # branch suspeita
        {"data_inicio": "2026-01"},  # typo: não pode cair no agendado nem tocar o watermark
        {"inicio": "2022-01", "fim": "2022-01", "brach": "x"},  # chave desconhecida
        {"inicio": 202201, "fim": "2022-01"},  # número em vez de texto
        {"inicio": "2022-01", "fim": "2022-01", "branch": 7},  # branch não é texto
        "2022-01",  # não é objeto
        ["2022-01", "2022-02"],  # não é objeto
    ],
)
def test_entrada_invalida_falha_antes_de_qualquer_chamada(entrada):
    """Protege contra uma entrada malformada disparar o job, o Dataform ou o watermark."""
    fake = GcpFake()

    with pytest.raises(ErroWorkflow):
        rodar(entrada, fake)

    assert fake.chamadas == []


# --- estrutura -------------------------------------------------------------------------


def test_workflow_recebe_um_parametro_de_entrada():
    """Protege contra a entrada do Scheduler ({}) ou do backfill não chegar ao Workflow."""
    assert carregar()["main"]["params"] == ["entrada"]


def test_dataform_compila_a_main_com_as_4_vars_e_roda_sob_a_sa_dataform():
    """Protege contra o Dataform rodar com a janela padrão, a conta errada ou outro projeto."""
    todos = passos(carregar())
    compilacao = todos["compilar_dataform"]["try"]["args"]["body"]
    invocacao = todos["invocar_dataform"]["try"]["args"]["body"]

    assert compilacao["gitCommitish"] == "${branch}"
    assert compilacao["codeCompilationConfig"]["defaultDatabase"] == "${projeto}"
    assert set(compilacao["codeCompilationConfig"]["vars"]) == {
        "data_inicio",
        "data_fim",
        "gcs_bucket",
        "ignorar_ausentes",
    }
    assert invocacao["invocationConfig"]["serviceAccount"] == '${sys.get_env("DATAFORM_SA")}'
    assert invocacao["invocationConfig"]["includedTags"] == ["bronze", "silver", "gold"]


def test_polling_do_dataform_falha_em_failed_e_cancelled():
    """Protege contra o Workflow dar sucesso com o grafo do Dataform falho ou cancelado."""
    texto = yaml.safe_dump(carregar()["aguardar_dataform"])

    assert "SUCCEEDED" in texto and "FAILED" in texto and "CANCELLED" in texto
    assert "raise" in texto


def test_todo_next_aponta_para_um_passo_alcancavel():
    """Protege contra `next` para passo inexistente ou aninhado, que o deploy rejeita."""
    especiais = {"end", "break", "continue", "return"}

    def conferir(bloco: list, visiveis: set[str], onde: str):
        nomes = visiveis | {next(iter(item)) for item in bloco}
        for item in bloco:
            nome, corpo = next(iter(item.items()))
            alvos = [corpo.get("next")] + [c.get("next") for c in corpo.get("switch", [])]
            for alvo in filter(None, alvos):
                assert alvo in nomes | especiais, f"{onde}.{nome}: next {alvo}"
            filhos = [corpo] + corpo.get("switch", []) + [corpo.get("try", {})]
            filhos += [corpo.get("except", {}), corpo.get("for", {})]
            for filho in filhos:
                if "steps" in filho:
                    conferir(filho["steps"], nomes, f"{onde}.{nome}")

    for nome_sub, sub in carregar().items():
        conferir(sub["steps"], set(), nome_sub)


def test_toda_chamada_externa_tem_retry():
    """Protege contra um 503 passageiro da API derrubar o pipeline inteiro."""
    for nome, corpo in passos(carregar()).items():
        chamada = corpo.get("call", "")
        if chamada.startswith(("http.", "googleapis.")):
            raise AssertionError(f"{nome}: chamada externa fora de um try/retry")
        if "try" in corpo:
            assert "retry" in corpo, nome


def test_workflow_sem_projeto_bucket_ou_sa_fixos_e_sem_chamar_o_gcs():
    """Protege contra nomes de dev irem para produção e contra precisar de IAM novo no bucket."""
    texto = PIPELINE.read_text(encoding="utf-8")

    assert not re.search(r"nyc-taxi|iam\.gserviceaccount\.com|-raw\b", texto)
    assert "storage.googleapis.com" not in texto and "googleapis.storage" not in texto
    for variavel in (
        "JOB_INGESTAO",
        "DATAFORM_REPO",
        "DATAFORM_SA",
        "GCS_BUCKET",
        "WATERMARK_INICIAL",
    ):
        assert f'sys.get_env("{variavel}")' in texto


def test_scheduler_autentica_com_oauth_no_fuso_de_sao_paulo_e_manda_entrada_vazia():
    """Protege contra o 401 do OIDC na API do Workflows e contra o cron mandar um período fixo."""
    texto = SCHEDULER.read_text(encoding="utf-8")

    assert "--oauth-service-account-email" in texto
    assert "--oidc" not in texto
    assert "America/Sao_Paulo" in texto
    assert """'{"argument": "{}"}'""" in texto
    assert "workflowexecutions.googleapis.com" in texto
    # Com corpo por arquivo, o padrão do Scheduler seria application/octet-stream.
    assert "--headers=Content-Type=application/json" in texto
    assert "--update-headers=Content-Type=application/json" in texto


def test_scripts_de_deploy_nao_fixam_projeto_nem_usam_chave():
    """Protege contra o deploy apontar para o projeto errado ou usar chave JSON."""
    for script in (SCHEDULER, DEPLOY_WORKFLOW):
        texto = script.read_text(encoding="utf-8")
        assert "nyc-taxi-lab-dev" not in texto, script.name
        assert "keys create" not in texto and ".json" not in texto, script.name
        assert ': "${GCP_PROJECT:?' in texto, script.name  # falha se o projeto não vier
    # O agendado precisa de um ponto de partida enquanto não há watermark.json.
    deploy = DEPLOY_WORKFLOW.read_text(encoding="utf-8")
    assert re.search(r'WATERMARK_INICIAL="\$\{WATERMARK_INICIAL:-\d{4}-\d{2}\}"', deploy)
    assert "WATERMARK_INICIAL inválido" in deploy  # formato conferido antes do deploy
    assert 'WATERMARK_INICIAL: "${WATERMARK_INICIAL}"' in deploy


def test_ignorar_ausentes_e_falso_por_padrao():
    """Protege contra um backfill manual (sem a var) pular mês ausente em vez de falhar."""
    settings = yaml.safe_load(SETTINGS.read_text(encoding="utf-8"))

    assert settings["vars"]["ignorar_ausentes"] == "false"


def test_procedure_da_bronze_so_pula_arquivo_inexistente_com_a_flag():
    """Protege contra a bronze engolir qualquer erro de carga (permissão, schema) como "ausente"."""
    bronze = (RAIZ / "transformations" / "includes" / "bronze.js").read_text(encoding="utf-8")

    assert "ignorar_ausentes BOOL" in bronze
    tratamento = bronze[bronze.index("EXCEPTION WHEN ERROR THEN") :]
    assert "IF ignorar_ausentes AND REGEXP_CONTAINS(" in tratamento
    assert "RAISE;" in tratamento  # qualquer outro erro sobe intacto
    assert "r'not found: uris|" in tratamento  # não "not found" solto (Bucket, Dataset...)
    assert "meses_carregados = 0" in bronze  # bucket errado não vira "nada publicado"
    assert "buraco no meio da janela" in bronze  # só o fim da janela pode faltar
