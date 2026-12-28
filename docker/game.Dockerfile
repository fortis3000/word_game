FROM python:3.13-slim

WORKDIR /app

# Dependencies first, so that code changes reuse this layer. uv is only mounted, not copied.
COPY pyproject.toml uv.lock ./
RUN --mount=from=ghcr.io/astral-sh/uv:0.13.5,source=/uv,target=/bin/uv \
    uv sync --locked --no-dev --no-cache --extra game
ENV PATH="/app/.venv/bin:$PATH"

COPY configs/ /app/configs/
COPY scripts/ /app/scripts/
COPY src/ /app/src/

# Stamp cache-busting hashes into index.html
RUN python scripts/stamp_cache.py

# Expose port
EXPOSE 8001

# urlopen raises on error responses and failed connections, so the command exits with 1
HEALTHCHECK --interval=30s --timeout=10s --start-period=40s --retries=3 \
  CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://localhost:8080/api/health')"]

# Last, so that a new version changes no other layer
ARG APP_VERSION=dev
ENV APP_VERSION=$APP_VERSION
