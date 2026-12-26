# syntax=docker/dockerfile:1
# One image runs the API (which also serves the web app), the worker and migrations.
# Behind a TLS-inspecting proxy, pass its CA: --secret id=ca,src=/path/to/ca.pem

FROM node:22-bookworm-slim AS web
WORKDIR /src/apps/web
COPY apps/web/package.json apps/web/package-lock.json ./
RUN --mount=type=secret,id=ca,required=false \
    if [ -f /run/secrets/ca ]; then export NODE_EXTRA_CA_CERTS=/run/secrets/ca; fi; \
    npm ci --no-audit --no-fund
COPY apps/web ./
RUN npm run build

FROM python:3.12-slim-bookworm AS deps
COPY --from=ghcr.io/astral-sh/uv:0.9 /uv /bin/uv
WORKDIR /app
COPY pyproject.toml uv.lock ./
RUN --mount=type=secret,id=ca,required=false \
    if [ -f /run/secrets/ca ]; then export SSL_CERT_FILE=/run/secrets/ca; fi; \
    UV_LINK_MODE=copy UV_COMPILE_BYTECODE=1 UV_PYTHON_DOWNLOADS=never uv sync --frozen --no-dev

FROM python:3.12-slim-bookworm
RUN useradd --uid 10001 --create-home wanger && mkdir -p /data/uploads && chown -R wanger /data
WORKDIR /app
COPY --from=deps /app/.venv ./.venv
COPY alembic.ini LICENSE ./
COPY backend ./backend
COPY migrations ./migrations
COPY packages/sdk ./packages/sdk
COPY --from=web /src/apps/web/dist ./web
ENV PATH=/app/.venv/bin:$PATH PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 \
    WANGER_STATIC_DIR=/app/web WANGER_UPLOAD_DIR=/data/uploads
USER wanger
VOLUME /data/uploads
EXPOSE 8000
HEALTHCHECK --interval=15s --timeout=5s --start-period=20s \
  CMD ["python", "-c", "import urllib.request as u; u.urlopen('http://127.0.0.1:8000/ready', timeout=4)"]
CMD ["uvicorn", "backend.api.main:app", "--host", "0.0.0.0", "--port", "8000", "--no-server-header"]
