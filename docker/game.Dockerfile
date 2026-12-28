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
