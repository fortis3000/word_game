FROM python:3.13-slim

WORKDIR /app

# Dependencies first, so that code changes reuse this layer. uv is only mounted, and git (needed
# for the pinned transformers commit) is removed in the same step, so neither stays in the image.
COPY pyproject.toml uv.lock ./
RUN --mount=from=ghcr.io/astral-sh/uv:0.13.5,source=/uv,target=/bin/uv \
    apt-get update && apt-get install -y --no-install-recommends git \
    && uv sync --locked --no-dev --no-cache --extra embedding \
    && apt-get purge -y --auto-remove git && rm -rf /var/lib/apt/lists/*
ENV PATH="/app/.venv/bin:$PATH"

COPY configs/ /app/configs/
COPY src/ /app/src/

# Expose the port
EXPOSE 8000

# urlopen raises on error responses and failed connections, so the command exits with 1
HEALTHCHECK --interval=30s --timeout=10s --start-period=40s --retries=3 \
  CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://localhost:8000/health')"]

# Last, so that a new version changes no other layer
ARG APP_VERSION=dev
ENV APP_VERSION=$APP_VERSION
