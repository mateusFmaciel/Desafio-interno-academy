"""Emulador mínimo do Cloud Workflows para testar o scheduling/pipeline.yaml sem a GCP.

Cobre só os construtos que o pipeline usa: assign, switch, for (in/range, break), steps
aninhados, next, return, raise, try/retry/except, subworkflows e expressões ${...}. As
chamadas externas (http.*, googleapis.*, sys.*) vão para um objeto `fake`, que responde e
anota cada chamada. Não é o Workflows de verdade: o deploy na GCP continua sendo a prova
final da sintaxe. Aqui o objetivo é exercitar a LÓGICA (que chamada acontece, em que ordem).

Limites conhecidos (para não confiar demais):
- as expressões rodam no eval do Python. O emulador recusa a sintaxe que só o Python tem
  (if/else inline, lambda, compreensões), mas o Python avalia and/or em curto-circuito. Por
  isso o pipeline usa map.get() nas condições, que é seguro dos dois jeitos;
- o escopo é plano, exceto a variável do `except` (local, como no Workflows);
- o retry padrão repete só os códigos da política ou erros de conexão (sem `code`, com tag).
"""

import base64 as _base64
import json as _json
import re
from datetime import UTC, datetime
from types import SimpleNamespace

RETRY_PADRAO = "http.default_retry"
RETRY_NAO_IDEMPOTENTE = "http.default_retry_non_idempotent"


_AUSENTE = object()


class ErroWorkflow(Exception):
    """Erro levantado no Workflow (raise ou HTTP >= 400); `valor` é o que o except recebe."""

    def __init__(self, valor):
        super().__init__(valor)
        self.valor = valor


class _Retorno(Exception):
    def __init__(self, valor):
        self.valor = valor


class _Pulo(Exception):
    """`next` para um passo que não está no bloco atual: sobe até achar o bloco dele."""

    def __init__(self, alvo):
        self.alvo = alvo


class _Break(Exception):
    pass


# Sintaxe que só o Python aceita: se aparecer numa expressão, o Workflows rejeitaria.
_SO_PYTHON = re.compile(r"\b(if|else|lambda|for|is|import)\b|\.(startswith|endswith|split|join)\(")


class _Mapa(dict):
    """dict com acesso por atributo (`resposta.body.state`), como nas expressões do Workflows."""

    def __getattr__(self, nome):
        try:
            return self[nome]
        except KeyError as erro:
            raise ErroWorkflow({"message": f"KeyError: {nome}", "tags": ["KeyError"]}) from erro


def _embrulhar(valor):
    if isinstance(valor, dict):
        return _Mapa({k: _embrulhar(v) for k, v in valor.items()})
    if isinstance(valor, list):
        return [_embrulhar(v) for v in valor]
    return valor


def _tipo(valor) -> str:
    """get_type() do Workflows."""
    tipos = [(bool, "boolean"), (int, "integer"), (float, "double"), (str, "string")]
    tipos += [(bytes, "bytes"), (dict, "map"), (list, "list")]
    if valor is None:
        return "null"
    return next(nome for tipo, nome in tipos if isinstance(valor, tipo))


def _map_get(mapa, chave):
    """map.get do Workflows: chave simples ou lista de chaves (caminho aninhado)."""
    for parte in chave if isinstance(chave, list) else [chave]:
        if not isinstance(mapa, dict):
            return None
        mapa = mapa.get(parte)
    return _embrulhar(mapa)


def _texto_json(valor) -> str:
    return _json.dumps(valor, ensure_ascii=False, separators=(",", ":"))


class Emulador:
    def __init__(self, definicao: dict, fake, env: dict[str, str], agora: datetime):
        self.definicao = definicao
        self.fake = fake
        self.env = env
        self.agora = agora
        self.funcoes = {
            "true": True,
            "false": False,
            "null": None,
            "sys": SimpleNamespace(get_env=self.env.get, now=lambda: self.agora.timestamp()),
            "time": SimpleNamespace(
                format=lambda t: datetime.fromtimestamp(t, UTC).strftime("%Y-%m-%dT%H:%M:%S.%fZ")
            ),
            "text": SimpleNamespace(
                substring=lambda s, a, b: s[a:b],
                replace_all=lambda s, velho, novo: s.replace(velho, novo),
                match_regex=lambda s, padrao: re.search(padrao, s) is not None,
            ),
            "json": SimpleNamespace(
                encode_to_string=_texto_json,
                encode=lambda v: _texto_json(v).encode(),
                decode=lambda b: _embrulhar(_json.loads(b)),
            ),
            "base64": SimpleNamespace(
                encode=lambda b: _base64.b64encode(b).decode(), decode=_base64.b64decode
            ),
            "map": SimpleNamespace(get=_map_get),
            "get_type": _tipo,
            "list": SimpleNamespace(concat=lambda lista, item: [*lista, item]),
            "http": SimpleNamespace(
                default_retry=RETRY_PADRAO, default_retry_non_idempotent=RETRY_NAO_IDEMPOTENTE
            ),
            "int": int,
            "string": str,
            "len": len,
            "default": lambda valor, padrao: padrao if valor is None else valor,
        }

    # --- expressões -------------------------------------------------------------------
    def avaliar(self, valor, variaveis: dict):
        if isinstance(valor, str) and valor.startswith("${") and valor.endswith("}"):
            sem_textos = re.sub(r'"[^"]*"', '""', valor[2:-1])
            if _SO_PYTHON.search(sem_textos):
                raise AssertionError(f"expressão com sintaxe que o Workflows não tem: {valor}")
            ambiente = {**self.funcoes, **{k: _embrulhar(v) for k, v in variaveis.items()}}
            try:
                return eval(valor[2:-1], {"__builtins__": {}}, ambiente)  # noqa: S307
            except ErroWorkflow:
                raise
            except Exception as erro:  # TypeError, KeyError...: vira erro do Workflow
                raise ErroWorkflow({"message": f"{type(erro).__name__}: {erro}"}) from erro
        if isinstance(valor, dict):
            return {k: self.avaliar(v, variaveis) for k, v in valor.items()}
        if isinstance(valor, list):
            return [self.avaliar(v, variaveis) for v in valor]
        return valor

    # --- execução ---------------------------------------------------------------------
    def rodar(self, entrada=None):
        return self.subworkflow("main", [entrada])

    def subworkflow(self, nome: str, argumentos: list):
        definicao = self.definicao[nome]
        variaveis = dict(zip(definicao.get("params", []), argumentos, strict=True))
        try:
            self._bloco(definicao["steps"], variaveis)
        except _Retorno as retorno:
            return retorno.valor
        return None

    def _bloco(self, passos: list, variaveis: dict):
        nomes = [next(iter(item)) for item in passos]
        i = 0
        while i < len(passos):
            nome, corpo = next(iter(passos[i].items()))
            try:
                proximo = self._passo(corpo, variaveis)
            except _Pulo as pulo:
                if pulo.alvo not in nomes:
                    raise
                proximo = pulo.alvo
            if proximo is None:
                i += 1
            elif proximo == "end":
                raise _Retorno(None)
            elif proximo == "break":
                raise _Break
            elif proximo in nomes:
                i = nomes.index(proximo)
            else:
                raise _Pulo(proximo)

    def _passo(self, corpo: dict, variaveis: dict):
        """Executa um passo; devolve o `next` (ou None para seguir em ordem)."""
        if "try" in corpo:
            self._try(corpo, variaveis)
            return corpo.get("next")
        if "for" in corpo:
            self._for(corpo["for"], variaveis)
            return corpo.get("next")
        if "switch" in corpo:
            for condicao in corpo["switch"]:
                if self.avaliar(condicao["condition"], variaveis):
                    proximo = self._passo(
                        {k: v for k, v in condicao.items() if k != "condition"}, variaveis
                    )
                    return proximo or corpo.get("next")
            return corpo.get("next")
        if "assign" in corpo:
            for item in corpo["assign"]:
                for chave, valor in item.items():
                    variaveis[chave] = self.avaliar(valor, variaveis)
        if "call" in corpo:
            resultado = self._chamar(corpo["call"], corpo.get("args", {}), variaveis)
            if "result" in corpo:
                variaveis[corpo["result"]] = resultado
        if "steps" in corpo:
            self._bloco(corpo["steps"], variaveis)
        if "raise" in corpo:
            raise ErroWorkflow(self.avaliar(corpo["raise"], variaveis))
        if "return" in corpo:
            raise _Retorno(self.avaliar(corpo["return"], variaveis))
        return corpo.get("next")

    def _for(self, laco: dict, variaveis: dict):
        if "range" in laco:
            inicio, fim = (int(self.avaliar(v, variaveis)) for v in laco["range"])
            itens = range(inicio, fim + 1)
        else:
            itens = self.avaliar(laco["in"], variaveis)
        for item in itens:
            variaveis[laco["value"]] = item
            try:
                self._bloco(laco["steps"], variaveis)
            except _Break:
                break

    def _try(self, corpo: dict, variaveis: dict):
        politica = corpo.get("retry")
        tentativas = 0
        while True:
            try:
                bloco = corpo["try"]
                if "steps" in bloco:
                    self._bloco(bloco["steps"], variaveis)
                else:
                    self._passo(bloco, variaveis)
                return
            except ErroWorkflow as erro:
                if politica and self._repetir(politica, erro.valor, tentativas, variaveis):
                    tentativas += 1
                    self.fake.dormir(None)
                    continue
                if "except" not in corpo:
                    raise
                nome_erro = corpo["except"]["as"]
                anterior = variaveis.get(nome_erro, _AUSENTE)
                variaveis[nome_erro] = erro.valor
                try:
                    self._bloco(corpo["except"]["steps"], variaveis)
                finally:  # a variável do except é local ao bloco
                    if anterior is _AUSENTE:
                        variaveis.pop(nome_erro, None)
                    else:
                        variaveis[nome_erro] = anterior
                return

    def _repetir(self, politica, erro, tentativas: int, variaveis: dict) -> bool:
        codigo = erro.get("code") if isinstance(erro, dict) else None
        if politica in (f"${{{RETRY_PADRAO}}}", f"${{{RETRY_NAO_IDEMPOTENTE}}}"):
            repetiveis = {429, 502, 503, 504} if "non_idempotent" not in politica else {429, 503}
            conexao = isinstance(erro, dict) and "ConnectionError" in erro.get("tags", [])
            return tentativas < 5 and (codigo in repetiveis or conexao)
        maximo = politica.get("max_retries", 5)
        predicado = politica["predicate"][2:-1]  # ${nome_do_subworkflow}
        return tentativas < maximo and bool(self.subworkflow(predicado, [erro]))

    def _chamar(self, nome: str, argumentos: dict, variaveis: dict):
        args = self.avaliar(argumentos, variaveis)
        # log_noop é o substituto temporário do sys.log em produção (falta logging.logWriter
        # na SA; ver o fim de scheduling/pipeline.yaml). Os dois contam como "registrar
        # mensagem": o teste confere o que o Workflow emite, não o destino na GCP.
        if nome in ("sys.log", "log_noop"):
            self.fake.log(args.get("json", args.get("text")))
            return None
        if nome in self.definicao:
            parametros = self.definicao[nome].get("params", [])
            faltando = [p for p in parametros if p not in args]
            if faltando:  # o Workflows real falha com argumento ausente
                raise AssertionError(f"{nome}: argumento ausente {faltando}")
            return self.subworkflow(nome, [args[p] for p in parametros])
        if nome == "sys.sleep":
            self.fake.dormir(args["seconds"])
            return None
        if nome.startswith("http."):
            metodo = args.get("method", nome.removeprefix("http.")).upper()
            codigo, corpo = self.fake.http(
                metodo,
                args["url"],
                args.get("body"),
                args.get("query"),
                headers=args.get("headers"),
            )
            if codigo >= 400:
                raise ErroWorkflow({"code": codigo, "message": f"HTTP {codigo}", "body": corpo})
            return {"code": codigo, "body": corpo, "headers": {}}
        if nome == "googleapis.run.v2.projects.locations.jobs.run":
            return self.fake.executar_job(args["name"], args.get("body"))
        if nome == "googleapis.run.v2.projects.locations.jobs.executions.get":
            return self.fake.consultar_execucao(args["name"])
        raise NotImplementedError(f"chamada não emulada: {nome}")
