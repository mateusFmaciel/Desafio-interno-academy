"""Workflow (scheduling/pipeline.yaml), scripts de deploy e a flag ignorar_ausentes, sem GCP.

O Cloud Workflows não roda localmente: estes testes leem o YAML e conferem a estrutura que
garante o comportamento (modos, ordem, vars, retry). A execução real é validada na GCP.
"""

import re
from pathlib import Path

import yaml

from ingestion.periodo import MESES_JANELA

RAIZ = Path(__file__).resolve().parent.parent
PIPELINE = RAIZ / "scheduling" / "pipeline.yaml"
SCHEDULER = RAIZ / "scheduling" / "scheduler.sh"
DEPLOY_WORKFLOW = RAIZ / "scheduling" / "workflow.sh"
SETTINGS = RAIZ / "transformations" / "workflow_settings.yaml"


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


def atribuicoes(no: object) -> dict:
    """Um dict com todas as variáveis de um bloco `assign` (lista de {nome: valor})."""
    return {nome: valor for item in no for nome, valor in item.items()}


def nomes_dos_passos(subworkflow: dict) -> list[str]:
    return [next(iter(item)) for item in subworkflow["steps"]]


def test_workflow_recebe_um_parametro_de_entrada():
    """Protege contra a entrada do Scheduler ({}) ou do backfill não chegar ao Workflow."""
    assert carregar()["main"]["params"] == ["entrada"]


def test_modo_agendado_chama_o_job_sem_overrides_e_ignora_meses_ausentes():
    """Protege contra a janela móvel falhar por mês não publicado, ou o job perder a janela dele."""
    agendado = atribuicoes(passos(carregar())["modo_agendado"]["assign"])

    assert agendado["ignorar_ausentes"] == "true"
    assert agendado["corpo_job"] == {}  # sem containerOverrides: o job usa a própria janela


def test_modo_manual_injeta_o_periodo_no_job_e_e_estrito():
    """Protege contra um backfill rodar a janela móvel ou pular um mês ausente em silêncio."""
    manual = atribuicoes(passos(carregar())["modo_manual"]["assign"])

    assert manual["ignorar_ausentes"] == "false"
    env = manual["corpo_job"]["overrides"]["containerOverrides"][0]["env"]
    assert [variavel["name"] for variavel in env] == ["INGESTAO_INICIO", "INGESTAO_FIM"]
    assert manual["data_inicio"] == '${entrada.inicio + "-01"}'


def test_janela_do_workflow_e_a_mesma_do_job():
    """Protege contra o Dataform processar meses diferentes dos que o job baixou na janela móvel."""
    janela = carregar()["janela_movel"]
    deslocamentos = [
        corpo["args"]["indice"]
        for corpo in passos(janela).values()
        if corpo.get("call") == "primeiro_dia"
    ]

    assert deslocamentos == [f"${{atual - {MESES_JANELA}}}", "${atual - 1}"]


def test_job_termina_antes_do_dataform_comecar():
    """Protege contra o Dataform rodar sobre um GCS incompleto (job ainda rodando ou falho)."""
    ordem = nomes_dos_passos(carregar()["main"])

    assert (
        ordem.index("executar_job") < ordem.index("aguardar_job") < ordem.index("compilar_dataform")
    )
    # Nenhum `except` engole a falha do job: ela derruba o Workflow antes do Dataform.
    todos = passos(carregar()["main"])
    assert "except" not in todos["executar_job"]
    assert "raise" in yaml.safe_dump(carregar()["aguardar_execucao_job"])


def test_dataform_compila_a_main_com_as_4_vars_e_roda_sob_a_sa_dataform():
    """Protege contra o Dataform rodar com a janela padrão, a conta errada ou outro projeto."""
    todos = passos(carregar())
    compilacao = todos["compilar_dataform"]["try"]["args"]["body"]
    invocacao = todos["invocar_dataform"]["try"]["args"]["body"]

    assert compilacao["gitCommitish"] == "main"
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


def test_todo_next_aponta_para_um_passo_existente():
    """Protege contra um `next` para passo inexistente, que o gcloud workflows deploy rejeita."""
    especiais = {"end", "break", "continue", "return"}
    for nome_sub, sub in carregar().items():
        existentes = set(passos(sub["steps"]))
        alvos = re.findall(r"next: (\w+)", yaml.safe_dump(sub))
        for alvo in alvos:
            assert alvo in existentes | especiais, f"{nome_sub}: next {alvo}"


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
    for variavel in ("JOB_INGESTAO", "DATAFORM_REPO", "DATAFORM_SA", "GCS_BUCKET"):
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
