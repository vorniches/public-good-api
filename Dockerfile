# Public Good API: REST (/v1) and MCP (/mcp) in one container.
# At start the server downloads the latest release database from GitHub Releases, checks
# its SHA-256 against manifest.json and switches to new releases as they appear.
#
#   docker build -t public-good-api .
#   docker run -p 8000:8000 -v public-good-data:/data public-good-api

FROM python:3.14-slim

COPY --from=ghcr.io/astral-sh/uv:0.12 /uv /usr/local/bin/uv

ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never \
    PATH="/app/.venv/bin:$PATH"

WORKDIR /app
COPY pyproject.toml uv.lock README.md ./
RUN uv sync --frozen --no-dev --no-install-project
COPY src ./src
COPY curated ./curated
RUN uv sync --frozen --no-dev

RUN useradd --create-home --uid 10001 app && mkdir /data && chown app /data
USER app

ENV PG_HOST=0.0.0.0 \
    PG_PORT=8000 \
    PG_RELEASE_DIR=/data \
    PG_CHECK_INTERVAL=3600
VOLUME ["/data"]
EXPOSE 8000

HEALTHCHECK --interval=60s --timeout=5s --start-period=180s \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/healthz', timeout=4)"

CMD ["public-good", "serve"]
