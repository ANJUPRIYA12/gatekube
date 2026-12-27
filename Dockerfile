# syntax=docker/dockerfile:1.7
# Search/answer API image. Models are downloaded at build time, never at start-up.
# PYTHON_IMAGE=python:3.13 (full, has git) is for sandboxes where apt mirrors are blocked.
ARG PYTHON_IMAGE=python:3.13-slim
FROM ${PYTHON_IMAGE} AS base
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 \
    UV_LINK_MODE=copy UV_COMPILE_BYTECODE=1 UV_PYTHON_DOWNLOADS=never \
    HF_HUB_DISABLE_XET=1 MODEL_CACHE_DIR=/models
WORKDIR /app

# Optional corporate/sandbox CA (build secret "ca"); ignored when not given.
FROM base AS build
RUN --mount=type=secret,id=ca,required=false \
    if [ -f /run/secrets/ca ]; then export PIP_CERT=/run/secrets/ca; fi; \
    pip install --no-cache-dir "uv>=0.11,<0.12"
COPY pyproject.toml uv.lock README.md ./
RUN --mount=type=secret,id=ca,required=false \
    if [ -f /run/secrets/ca ]; then export SSL_CERT_FILE=/run/secrets/ca; fi; \
    uv sync --frozen --no-dev --extra models --no-install-project
COPY src ./src
COPY prompts ./prompts
COPY config ./config
RUN --mount=type=secret,id=ca,required=false \
    if [ -f /run/secrets/ca ]; then export SSL_CERT_FILE=/run/secrets/ca; fi; \
    uv sync --frozen --no-dev --extra models
ARG EMBED_MODEL=BAAI/bge-small-en-v1.5
ARG RERANK_MODEL=Xenova/ms-marco-MiniLM-L-6-v2
RUN --mount=type=secret,id=ca,required=false \
    if [ -f /run/secrets/ca ]; then export SSL_CERT_FILE=/run/secrets/ca REQUESTS_CA_BUNDLE=/run/secrets/ca; fi; \
    EMBED_MODEL=$EMBED_MODEL RERANK_MODEL=$RERANK_MODEL \
    .venv/bin/python -c "from gatekube.models.loader import get_embedder, get_reranker; get_embedder(); get_reranker()"

FROM base AS runtime
# git: `gatekube fetch` (index job), the update poller and consumer read kubernetes/website.
RUN command -v git >/dev/null || { apt-get update -qq \
    && apt-get install -y -qq --no-install-recommends git >/dev/null \
    && rm -rf /var/lib/apt/lists/*; }
RUN useradd --uid 10001 --create-home app && mkdir /data && chown app /data
COPY --from=build --chown=app /app /app
COPY --from=build --chown=app /models /models
USER app
ENV PATH=/app/.venv/bin:$PATH HF_HUB_OFFLINE=1 MALLOC_ARENA_MAX=2
EXPOSE 8000
HEALTHCHECK --interval=10s --timeout=3s CMD python -c "import urllib.request,sys; urllib.request.urlopen('http://127.0.0.1:8000/healthz')" || exit 1
CMD ["uvicorn", "gatekube.api:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "1"]
