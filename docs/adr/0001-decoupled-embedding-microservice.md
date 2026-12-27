# ADR-0001: Decoupled FastAPI Embedding Service for Local CPU Inference

## Status

Accepted

## Date

2026-12-27

## Context

The **Word Similarity Game** scores player **Guesses** against active **Target Words** using dense semantic embeddings from a local `google/embeddinggemma-300M` (`768`-dim) `SentenceTransformer` model running on PyTorch CPU. Loading PyTorch and ~2 GB of model weights directly inside the **Game API** would slow down **Game API** restarts, couple web/game dependencies to heavy ML packages, block the FastAPI event loop during CPU inference, and make CI unit tests impractical without PyTorch installed.

## Decision

Isolate model loading and semantic similarity computation into a standalone FastAPI microservice (`src/embedding_service/`), packaged under the optional `embedding` dependency extra in [`pyproject.toml`](../../pyproject.toml) and deployed in its own Docker container (`docker/embeddinggemma-cpu.Dockerfile`).

- The **Embedding Service** loads local weights with `local_files_only=True` on CPU (`dtype="float32"`, `truncate_dim=768`) during startup lifespan and offloads synchronous `model.encode()` calls using `asyncio.to_thread()`.
- The **Game API** communicates with the **Embedding Service** strictly over HTTP via `EmbeddingClient` (`src/shared/embedding_client.py`) calling `POST /v1/get_similarity` with a `10.0`-second timeout.
- Fast CI tests run against `tests/` while excluding `tests/embedding_service/` and mocking `EmbeddingClient` at the service seam.

## Consequences

### Positive

- **Fast iteration and CI**: **Game API** and **Telegram Bot** code can be developed, tested, and restarted in milliseconds without installing PyTorch or reloading 2 GB model weights.
- **Independent packaging and healthchecks**: Each service installs only its own `uv` extra (`game`, `embedding`, `telegram`), and Docker independently probes `GET /health` on the **Embedding Service**.
- **Responsive async event loop**: Offloading `model.encode()` via `asyncio.to_thread()` prevents CPU inference from freezing concurrent HTTP handling.

### Negative and Trade-Offs

- **Network hop and serialization overhead**: Every round incurs an internal HTTP POST over the `word-game-net` Docker bridge network.
- **Multi-container deployment**: Local full-stack execution requires starting two HTTP services (or running Docker Compose) and configuring `EMBEDDING_SERVICE_URL`.

## Alternatives Considered

- **Embed `SentenceTransformer` directly inside `src/game/api.py`**: Rejected because it couples gameplay API restarts and CI tests to PyTorch and multi-gigabyte model initialization.
- **Call a hosted third-party embeddings API**: Rejected to avoid per-guess latency variability, external API costs, and third-party availability dependencies for gameplay.

## References

- [`src/embedding_service/main.py`](../../src/embedding_service/main.py)
- [`src/shared/embedding_client.py`](../../src/shared/embedding_client.py)
- [`docker/embeddinggemma-cpu.Dockerfile`](../../docker/embeddinggemma-cpu.Dockerfile)
- [C4 and Deployment Architecture](../architecture/c4.md)
