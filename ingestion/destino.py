"""Destinos do bruto: pasta local (desenvolvimento) ou bucket do GCS (produção).

Os dois têm a mesma interface, então o job não sabe para onde está gravando, e os
testes usam a pasta local em `tmp_path`.
"""

import shutil
from pathlib import Path
from typing import Protocol


class Destino(Protocol):
    def existe(self, caminho: str) -> bool: ...

    def enviar(self, arquivo: Path, caminho: str) -> None: ...


class DestinoLocal:
    def __init__(self, raiz: Path):
        self.raiz = Path(raiz)

    def existe(self, caminho: str) -> bool:
        return (self.raiz / caminho).exists()

    def enviar(self, arquivo: Path, caminho: str) -> None:
        alvo = self.raiz / caminho
        alvo.parent.mkdir(parents=True, exist_ok=True)
        parcial = alvo.with_name(alvo.name + ".parcial")
        shutil.copyfile(arquivo, parcial)
        parcial.replace(alvo)  # troca atômica: nunca fica um arquivo pela metade


class DestinoGcs:
    """Bucket do GCS. O client vem do ADC (sa-ingestao); nunca de chave JSON."""

    def __init__(self, bucket: str, client=None):
        if client is None:
            from google.cloud import storage  # importa só quando o destino é o GCS

            client = storage.Client()
        self.bucket = client.bucket(bucket)

    def existe(self, caminho: str) -> bool:
        return self.bucket.blob(caminho).exists()

    def enviar(self, arquivo: Path, caminho: str) -> None:
        # O objeto só aparece no bucket quando o upload termina: não há arquivo parcial.
        self.bucket.blob(caminho).upload_from_filename(str(arquivo))
