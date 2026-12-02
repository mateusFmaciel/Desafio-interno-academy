"""Sincroniza `transformations/` com o repositório do Dataform e executa o grafo na GCP.

O repositório `nyc-taxi-dataform` usa o Git interno do Dataform (sem GitHub e sem Secret
Manager). Este utilitário faz pela API REST o que se faria clicando no console:

    sincronizar: workspace -> writeFile (cada arquivo) -> commit -> push para a main
    executar:    compilation result da main (com as vars) -> workflow invocation sob a
                 sa-dataform -> espera terminar

Credencial: o ADC (`gcloud auth application-default login --impersonate-service-account=...`)
ou um token pronto em `DATAFORM_TOKEN` (`gcloud auth print-access-token`); nunca chave JSON.
Configuração por argumento ou variável de ambiente (GCP_PROJECT, GCP_REGION, DATAFORM_REPO,
DATAFORM_SA).

Uso:
    uv run python -m scripts.dataform_api sincronizar
    uv run python -m scripts.dataform_api executar --inicio 2022-01-01 --fim 2022-01-01
"""

import argparse
import base64
import os
import sys
import time
from collections.abc import Callable
from pathlib import Path

import httpx

API = "https://dataform.googleapis.com/v1beta1/"
RAIZ_PADRAO = Path(__file__).resolve().parent.parent / "transformations"
WORKSPACE_PADRAO = "sincronizacao-local"
# Só o que o Dataform compila. O wrapper Docker, o .gitignore e node_modules ficam de fora.
PASTAS_SINCRONIZADAS = ("definitions", "includes")
ARQUIVOS_RAIZ = ("workflow_settings.yaml",)
ESTADOS_FINAIS = {"SUCCEEDED", "FAILED", "CANCELLED"}


class ErroDataform(Exception):
    """Falha na API do Dataform, na compilação ou na execução do grafo."""


def arquivos_locais(raiz: Path) -> dict[str, bytes]:
    """{caminho relativo (com /): conteúdo} do projeto Dataform."""
    arquivos = {
        nome: (raiz / nome).read_bytes() for nome in ARQUIVOS_RAIZ if (raiz / nome).is_file()
    }
    for pasta in PASTAS_SINCRONIZADAS:
        for arquivo in sorted((raiz / pasta).rglob("*")):
            if arquivo.is_file() and "node_modules" not in arquivo.parts:
                arquivos[arquivo.relative_to(raiz).as_posix()] = arquivo.read_bytes()
    return arquivos


class Dataform:
    def __init__(
        self,
        http: httpx.Client,
        repositorio: str,
        esperar: Callable[[float], None] = time.sleep,
    ):
        self.http = http
        self.repositorio = repositorio  # projects/<p>/locations/<l>/repositories/<r>
        self.esperar = esperar

    # --- sincronização -------------------------------------------------------------
    def garantir_workspace(self, nome: str) -> str:
        workspace = f"{self.repositorio}/workspaces/{nome}"
        resposta = self.http.get(workspace)
        if resposta.status_code == 404:
            self._chamar("POST", f"{self.repositorio}/workspaces", {}, params={"workspaceId": nome})
        else:
            _conferir(resposta)
        return workspace

    def sincronizar(
        self, workspace: str, arquivos: dict[str, bytes], *, autor: dict, mensagem: str
    ) -> list[str]:
        """Grava os arquivos no workspace e publica na main. Devolve os caminhos que mudaram.

        O workspace é exclusivo deste utilitário: o reset descarta o que sobrou de uma
        execução interrompida, e o pull traz o que já está na main.
        """
        self._chamar("POST", f"{workspace}:reset", {"clean": True})
        try:
            self._chamar("POST", f"{workspace}:pull", {"author": autor})
        except ErroDataform as erro:
            # Repositório sem nenhum commit: a main ainda não existe e nasce no primeiro push.
            if "not found remotely" not in str(erro):
                raise
            print("main ainda não existe: este envio cria a branch", file=sys.stderr)
        for caminho, conteudo in arquivos.items():
            corpo = {"path": caminho, "contents": base64.b64encode(conteudo).decode()}
            self._chamar("POST", f"{workspace}:writeFile", corpo)
        status = self._chamar("GET", f"{workspace}:fetchFileGitStatuses")
        mudancas = [item["path"] for item in status.get("uncommittedFileChanges", [])]
        if mudancas:  # a API recusa commit vazio
            self._chamar(
                "POST", f"{workspace}:commit", {"author": autor, "commitMessage": mensagem}
            )
            self._chamar("POST", f"{workspace}:push", {})
        return mudancas

    # --- execução ------------------------------------------------------------------
    def executar(
        self,
        vars_: dict[str, str],
        *,
        service_account: str,
        tags: list[str] | None = None,
        intervalo_s: float = 10.0,
        limite_s: float = 3600.0,
    ) -> str:
        """Compila a main com `vars_`, roda o grafo sob `service_account` e espera o fim."""
        compilacao = self._chamar(
            "POST",
            f"{self.repositorio}/compilationResults",
            {"gitCommitish": "main", "codeCompilationConfig": {"vars": vars_}},
        )
        erros = compilacao.get("compilationErrors", [])
        if erros:
            raise ErroDataform(
                "erro de compilação: " + "; ".join(e.get("message", "") for e in erros)
            )

        config: dict = {"serviceAccount": service_account}
        if tags:
            config["includedTags"] = tags
        invocacao = self._chamar(
            "POST",
            f"{self.repositorio}/workflowInvocations",
            {"compilationResult": compilacao["name"], "invocationConfig": config},
        )["name"]
        print(f"invocação: {invocacao}", file=sys.stderr)

        esperado = 0.0
        while (estado := self._chamar("GET", invocacao).get("state")) not in ESTADOS_FINAIS:
            if esperado >= limite_s:
                raise ErroDataform(f"{invocacao} ainda em {estado} após {limite_s:.0f} s")
            self.esperar(intervalo_s)
            esperado += intervalo_s
        if estado != "SUCCEEDED":
            acoes = self._chamar("GET", f"{invocacao}:query").get("workflowInvocationActions", [])
            falhas = [
                f"{a['target']['name']}: {a.get('failureReason', '')}"
                for a in acoes
                if a.get("state") == "FAILED"
            ]
            raise ErroDataform(f"execução terminou em {estado}: " + "; ".join(falhas))
        return estado

    def _chamar(self, metodo: str, caminho: str, corpo: dict | None = None, params=None) -> dict:
        return _conferir(self.http.request(metodo, caminho, json=corpo, params=params)).json()


def _conferir(resposta: httpx.Response) -> httpx.Response:
    if resposta.is_error:
        raise ErroDataform(f"{resposta.request.method} {resposta.request.url}: {resposta.text}")
    return resposta


def cliente_autenticado(base_url: str = API) -> httpx.Client:
    """Cliente HTTP autenticado.

    - `DATAFORM_TOKEN` definida: usa esse token Bearer pronto (ex.: a saída de
      `gcloud auth print-access-token`), para contas em que o ADC não está configurado.
      O token vale cerca de 1 h e não é renovado aqui.
    - Senão: o ADC (impersonation local; metadata server na GCP).
    """
    token = os.environ.get("DATAFORM_TOKEN", "").strip()
    if not token:
        import google.auth
        import google.auth.transport.requests

        credenciais, _ = google.auth.default(
            scopes=["https://www.googleapis.com/auth/cloud-platform"]
        )
        credenciais.refresh(google.auth.transport.requests.Request())
        token = credenciais.token
    return httpx.Client(
        base_url=base_url,
        headers={"Authorization": f"Bearer {token}"},
        timeout=httpx.Timeout(60.0, connect=10.0),
    )


def main(argv: list[str] | None = None) -> int:
    env = os.environ.get
    parser = argparse.ArgumentParser(prog="python -m scripts.dataform_api", description=__doc__)
    parser.add_argument("--projeto", default=env("GCP_PROJECT"))
    parser.add_argument("--regiao", default=env("GCP_REGION", "us-central1"))
    parser.add_argument("--repositorio", default=env("DATAFORM_REPO"))
    sub = parser.add_subparsers(dest="comando", required=True)

    sinc = sub.add_parser("sincronizar", help="envia transformations/ para a main do Dataform")
    sinc.add_argument("--raiz", type=Path, default=RAIZ_PADRAO)
    sinc.add_argument("--workspace", default=WORKSPACE_PADRAO)
    sinc.add_argument("--mensagem", default="sincroniza transformations/ do repositório local")
    sinc.add_argument("--autor-nome", default=env("DATAFORM_AUTOR_NOME"))
    sinc.add_argument("--autor-email", default=env("DATAFORM_AUTOR_EMAIL"))

    exe = sub.add_parser("executar", help="compila a main e roda o grafo sob a sa-dataform")
    exe.add_argument("--inicio", required=True, help="AAAA-MM-01")
    exe.add_argument("--fim", required=True, help="AAAA-MM-01")
    exe.add_argument("--service-account", default=env("DATAFORM_SA"))
    exe.add_argument("--tags", nargs="*", help="só as ações com estas tags (ex.: bronze silver)")

    args = parser.parse_args(argv)
    faltando = [n for n in ("projeto", "repositorio") if not getattr(args, n)]
    if args.comando == "executar" and not args.service_account:
        faltando.append("service-account")
    if args.comando == "sincronizar":
        faltando += [n for n in ("autor_nome", "autor_email") if not getattr(args, n)]
    if faltando:
        parser.error("defina " + ", ".join(f"--{n}" for n in faltando) + " (ou a variável)")

    repositorio = f"projects/{args.projeto}/locations/{args.regiao}/repositories/{args.repositorio}"
    with cliente_autenticado() as http:
        dataform = Dataform(http, repositorio)
        if args.comando == "sincronizar":
            workspace = dataform.garantir_workspace(args.workspace)
            autor = {"name": args.autor_nome, "emailAddress": args.autor_email}
            mudancas = dataform.sincronizar(
                workspace, arquivos_locais(args.raiz), autor=autor, mensagem=args.mensagem
            )
            print(f"{len(mudancas)} arquivo(s) publicados na main: {mudancas}")
        else:
            vars_ = {"data_inicio": args.inicio, "data_fim": args.fim}
            estado = dataform.executar(vars_, service_account=args.service_account, tags=args.tags)
            print(f"execução terminou: {estado}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
