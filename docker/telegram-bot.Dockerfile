FROM python:3.13-slim

WORKDIR /app

# Dependencies first, so that code changes reuse this layer. uv is only mounted, not copied.
COPY pyproject.toml uv.lock ./
RUN --mount=from=ghcr.io/astral-sh/uv:0.13.5,source=/uv,target=/bin/uv \
    uv sync --locked --no-dev --no-cache --extra telegram
ENV PATH="/app/.venv/bin:$PATH"

COPY configs/ /app/configs/
COPY src/ /app/src/

# Last, so that a new version changes no other layer
ARG APP_VERSION=dev
ENV APP_VERSION=$APP_VERSION
