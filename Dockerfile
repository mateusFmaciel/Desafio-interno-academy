# Imagem do Cloud Run Job `ingestao-yellow` (python -m ingestion).
FROM python:3.12-slim

# uv fixado na mesma versão usada localmente: o `uv.lock` é instalado exatamente.
COPY --from=ghcr.io/astral-sh/uv:0.13.3 /uv /usr/local/bin/uv

WORKDIR /app
ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never \
    PYTHONUNBUFFERED=1

# Dependências antes do código: mudar só o código reaproveita a camada em cache.
COPY pyproject.toml uv.lock .python-version ./
RUN uv sync --locked --no-dev --no-install-project

COPY ingestion/ ingestion/

ENV PATH="/app/.venv/bin:$PATH"
# Sem root: o job só precisa escrever no /tmp (arquivos temporários do download).
USER nobody
ENTRYPOINT ["python", "-m", "ingestion"]
