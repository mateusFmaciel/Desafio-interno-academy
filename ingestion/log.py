"""Log estruturado: uma linha JSON por evento no stdout.

O Cloud Logging lê o stdout do Cloud Run e entende os campos `severity` e `message`
sozinho, sem biblioteca extra. Os demais campos viram `jsonPayload` filtrável.
"""

import json


def log(severidade: str, mensagem: str, **campos: object) -> None:
    evento = {"severity": severidade, "message": mensagem, **campos}
    print(json.dumps(evento, ensure_ascii=False, default=str), flush=True)
