# Stage 1: Build React + TypeScript + Vite SPA
FROM node:24-alpine AS web-builder
WORKDIR /build/web
COPY web/package.json web/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY web/index.html web/tsconfig.json web/vite.config.ts ./
COPY web/public ./public
COPY web/src ./src
COPY web/scripts ./scripts
RUN npm run check:i18n && npm run build

# Stage 2: Runtime Python 3.14 non-root OCI image
FROM python:3.14-slim-bookworm AS runtime
WORKDIR /app

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    WEB_DIST_DIR=/app/web/dist

RUN pip install --no-cache-dir uv==0.9.18 \
    && groupadd --system contextbridge \
    && useradd --system --gid contextbridge --create-home contextbridge

COPY pyproject.toml uv.lock README.md alembic.ini ./
COPY migrations ./migrations
COPY src ./src
RUN uv sync --frozen --no-dev --no-editable \
    && cp -r .venv/bin/contextbridge /usr/local/bin/contextbridge || true

COPY --from=web-builder /build/web/dist /app/web/dist

RUN chown -R contextbridge:contextbridge /app
USER contextbridge

EXPOSE 8000

HEALTHCHECK --interval=15s --timeout=5s --start-period=15s --retries=3 \
  CMD ["/app/.venv/bin/python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/healthz', timeout=3).read()"]

ENTRYPOINT ["/app/.venv/bin/contextbridge"]
CMD ["--transport", "http"]
