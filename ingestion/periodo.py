"""Meses de referência. Um mês é um `date` no dia 1, o mesmo valor da partição `dt`."""

from datetime import date, datetime

PRIMEIRO_MES = date(2009, 1, 1)
MESES_JANELA = 5


def ler_mes(texto: str) -> date:
    try:
        return datetime.strptime(texto, "%Y-%m").date()
    except ValueError as erro:
        raise ValueError(f"mês inválido: {texto!r} (use AAAA-MM)") from erro


def somar_meses(mes: date, n: int) -> date:
    total = mes.year * 12 + (mes.month - 1) + n
    return date(total // 12, total % 12 + 1, 1)


def intervalo(inicio: date, fim: date) -> list[date]:
    """Todos os meses de `inicio` a `fim`, inclusive."""
    if inicio > fim:
        raise ValueError(f"início {inicio:%Y-%m} depois do fim {fim:%Y-%m}")
    if inicio < PRIMEIRO_MES:
        raise ValueError(f"a TLC só tem dados a partir de {PRIMEIRO_MES:%Y-%m}")
    meses = []
    mes = inicio
    while mes <= fim:
        meses.append(mes)
        mes = somar_meses(mes, 1)
    return meses


def janela_movel(hoje: date, n: int = MESES_JANELA) -> list[date]:
    """Os `n` meses anteriores ao mês de `hoje`.

    O mês corrente fica de fora porque a TLC só publica um mês depois que ele termina
    (com cerca de 2 meses de atraso). A janela pega de novo os meses atrasados.
    """
    atual = hoje.replace(day=1)
    return intervalo(somar_meses(atual, -n), somar_meses(atual, -1))


def eh_recente(mes: date, hoje: date, n: int = MESES_JANELA) -> bool:
    """Mês dentro da janela móvel (ou depois dela): um 403 nele quer dizer "não publicado"."""
    return mes >= somar_meses(hoje.replace(day=1), -n)
