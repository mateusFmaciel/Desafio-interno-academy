"""Utilitário do Dataform (scripts/dataform_api.py) contra uma API REST falsa, sem rede."""

import base64
import json

import httpx
import pytest

from scripts.dataform_api import Dataform, ErroDataform, arquivos_locais, cliente_autenticado

REPO = "projects/p/locations/us-central1/repositories/r"
WS = f"{REPO}/workspaces/sincronizacao-local"
AUTOR = {"name": "Autor", "emailAddress": "autor@exemplo.com"}


class ApiFake:
    """Dataform de mentira: responde por (método, caminho:verbo) e anota os pedidos."""

    def __init__(self, respostas: dict[tuple[str, str], list]):
        self.respostas = respostas  # cada resposta: dict (200), status int ou (status, msg)
        self.pedidos: list[tuple[str, str, dict | None]] = []

    def _atender(self, request: httpx.Request) -> httpx.Response:
        caminho = request.url.path.removeprefix("/v1beta1/")
        corpo = json.loads(request.content) if request.content else None
        self.pedidos.append((request.method, caminho, corpo))
        fila = self.respostas.get((request.method, caminho), [{}])
        resposta = fila.pop(0) if len(fila) > 1 else fila[0]
        if isinstance(resposta, int):
            resposta = (resposta, f"HTTP {resposta}")
        if isinstance(resposta, tuple):
            status, mensagem = resposta
            return httpx.Response(status, json={"error": {"message": mensagem}})
        return httpx.Response(200, json=resposta)

    def cliente(self) -> Dataform:
        http = httpx.Client(
            base_url="https://dataform.googleapis.com/v1beta1/",
            transport=httpx.MockTransport(self._atender),
        )
        return Dataform(http, REPO, esperar=lambda s: None)

    def verbos(self) -> list[str]:
        return [caminho.rsplit("/", 1)[-1] for _, caminho, _ in self.pedidos]


def test_arquivos_locais_levam_so_o_projeto_dataform(tmp_path):
    """Protege contra enviar ao repositório do Dataform o wrapper Docker, node_modules ou lixo."""
    for nome in [
        "workflow_settings.yaml",
        "definitions/silver/a.sqlx",
        "includes/b.js",
        "dataform.sh",
        ".gitignore",
        "node_modules/x/index.js",
    ]:
        (tmp_path / nome).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / nome).write_text(nome, encoding="utf-8")

    assert sorted(arquivos_locais(tmp_path)) == [
        "definitions/silver/a.sqlx",
        "includes/b.js",
        "workflow_settings.yaml",
    ]


def test_workspace_ausente_e_criado(tmp_path):
    """Protege contra a sincronização falhar na 1ª vez, quando o workspace ainda não existe."""
    api = ApiFake({("GET", WS): [404]})

    assert api.cliente().garantir_workspace("sincronizacao-local") == WS

    assert api.pedidos[-1] == ("POST", f"{REPO}/workspaces", {})


def test_sincronizar_escreve_comita_e_faz_push(tmp_path):
    """Protege contra os arquivos ficarem só no workspace, sem chegar à main do repositório."""
    status = {"uncommittedFileChanges": [{"path": "definitions/a.sqlx", "state": "ADDED"}]}
    api = ApiFake({("GET", f"{WS}:fetchFileGitStatuses"): [status]})

    mudancas = api.cliente().sincronizar(
        WS, {"definitions/a.sqlx": b"SELECT 1"}, autor=AUTOR, mensagem="msg"
    )

    assert mudancas == ["definitions/a.sqlx"]
    assert api.verbos() == [
        "sincronizacao-local:reset",
        "sincronizacao-local:pull",
        "sincronizacao-local:writeFile",
        "sincronizacao-local:fetchFileGitStatuses",
        "sincronizacao-local:commit",
        "sincronizacao-local:push",
    ]
    escrita = api.pedidos[2][2]
    assert escrita == {
        "path": "definitions/a.sqlx",
        "contents": base64.b64encode(b"SELECT 1").decode(),
    }
    assert api.pedidos[4][2] == {"author": AUTOR, "commitMessage": "msg"}


def test_primeiro_envio_com_repositorio_vazio_cria_a_main(tmp_path):
    """Protege contra a 1ª sincronização falhar porque a main só nasce no primeiro push."""
    vazio = (400, "Could not pull branch 'main' as it was not found remotely.")
    status = {"uncommittedFileChanges": [{"path": "a.sqlx", "state": "ADDED"}]}
    api = ApiFake(
        {
            ("POST", f"{WS}:pull"): [vazio],
            ("GET", f"{WS}:fetchFileGitStatuses"): [status],
        }
    )

    assert api.cliente().sincronizar(WS, {"a.sqlx": b"x"}, autor=AUTOR, mensagem="m") == ["a.sqlx"]

    assert api.verbos()[-2:] == ["sincronizacao-local:commit", "sincronizacao-local:push"]


def test_outro_erro_no_pull_interrompe_a_sincronizacao(tmp_path):
    """Protege contra sobrescrever a main sem antes trazer o que já está nela."""
    api = ApiFake({("POST", f"{WS}:pull"): [(403, "Permission denied")]})

    with pytest.raises(ErroDataform, match="Permission denied"):
        api.cliente().sincronizar(WS, {"a.sqlx": b"x"}, autor=AUTOR, mensagem="m")

    assert "sincronizacao-local:writeFile" not in api.verbos()


def test_sincronizar_sem_mudanca_nao_cria_commit_vazio(tmp_path):
    """Protege contra um commit vazio (que a API recusa) quando nada mudou desde o último envio."""
    api = ApiFake({("GET", f"{WS}:fetchFileGitStatuses"): [{}]})

    assert api.cliente().sincronizar(WS, {"a.sqlx": b"x"}, autor=AUTOR, mensagem="m") == []

    assert "sincronizacao-local:commit" not in api.verbos()
    assert "sincronizacao-local:push" not in api.verbos()


def test_erro_de_compilacao_impede_a_execucao():
    """Protege contra invocar o grafo (e gastar BigQuery) com um projeto que não compila."""
    erro = {"name": f"{REPO}/compilationResults/c1", "compilationErrors": [{"message": "ruim"}]}
    api = ApiFake({("POST", f"{REPO}/compilationResults"): [erro]})

    with pytest.raises(ErroDataform, match="ruim"):
        api.cliente().executar({"data_inicio": "2022-01-01"}, service_account="sa@p")

    assert ("POST", f"{REPO}/workflowInvocations") not in [(m, c) for m, c, _ in api.pedidos]


def test_execucao_roda_sob_a_service_account_e_espera_terminar():
    """Protege contra rodar o grafo com a identidade errada ou devolver antes do fim."""
    inv = f"{REPO}/workflowInvocations/i1"
    api = ApiFake(
        {
            ("POST", f"{REPO}/compilationResults"): [{"name": f"{REPO}/compilationResults/c1"}],
            ("POST", f"{REPO}/workflowInvocations"): [{"name": inv}],
            ("GET", inv): [{"state": "RUNNING"}, {"state": "SUCCEEDED"}],
        }
    )

    estado = api.cliente().executar(
        {"data_inicio": "2022-01-01"}, service_account="sa@p", tags=["silver"]
    )

    assert estado == "SUCCEEDED"
    compilacao, invocacao = api.pedidos[0][2], api.pedidos[1][2]
    assert compilacao == {
        "gitCommitish": "main",
        "codeCompilationConfig": {"vars": {"data_inicio": "2022-01-01"}},
    }
    assert invocacao["invocationConfig"]["serviceAccount"] == "sa@p"
    assert invocacao["invocationConfig"]["includedTags"] == ["silver"]
    assert [m for m, c, _ in api.pedidos if c == inv] == ["GET", "GET"]


def test_execucao_com_falha_aponta_as_acoes_que_falharam():
    """Protege contra uma falha no Dataform passar como sucesso ou sem dizer qual ação quebrou."""
    inv = f"{REPO}/workflowInvocations/i1"
    falhas = {
        "workflowInvocationActions": [
            {"target": {"name": "ok"}, "state": "SUCCEEDED"},
            {"target": {"name": "yellow_viagens"}, "state": "FAILED", "failureReason": "boom"},
        ]
    }
    api = ApiFake(
        {
            ("POST", f"{REPO}/compilationResults"): [{"name": f"{REPO}/compilationResults/c1"}],
            ("POST", f"{REPO}/workflowInvocations"): [{"name": inv}],
            ("GET", inv): [{"state": "FAILED"}],
            ("GET", f"{inv}:query"): [falhas],
        }
    )

    with pytest.raises(ErroDataform, match="yellow_viagens: boom"):
        api.cliente().executar({}, service_account="sa@p")


def test_token_pronto_em_dataform_token_dispensa_o_adc(monkeypatch):
    """Protege contra exigir ADC numa conta onde só o `gcloud auth print-access-token` funciona."""
    import google.auth

    def adc_proibido(**_):
        raise AssertionError("não deveria consultar o ADC")

    monkeypatch.setattr(google.auth, "default", adc_proibido)
    monkeypatch.setenv(
        "DATAFORM_TOKEN", "  token-do-gcloud" + chr(10)
    )  # saída do gcloud tem quebra

    with cliente_autenticado("https://exemplo.test/") as http:
        assert http.headers["Authorization"] == "Bearer token-do-gcloud"
        assert str(http.base_url) == "https://exemplo.test/"


def test_sem_dataform_token_usa_o_adc(monkeypatch):
    """Protege contra o fallback para o ADC sumir (impersonation local e metadata server)."""
    import google.auth

    class Credenciais:
        token = None

        def refresh(self, _request):
            self.token = "token-do-adc"

    monkeypatch.delenv("DATAFORM_TOKEN", raising=False)
    monkeypatch.setattr(google.auth, "default", lambda **_: (Credenciais(), "projeto"))

    with cliente_autenticado() as http:
        assert http.headers["Authorization"] == "Bearer token-do-adc"
