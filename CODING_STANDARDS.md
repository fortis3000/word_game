# Coding Standards (`CODING_STANDARDS.md`)

Project-specific engineering rules for `word_game` beyond what Ruff and PyMarkdown enforce automatically.

## Logging & Observability (Hard Rules)

- **Always use the project's JSON logger** (`from src.utils.logger import get_logger; logger = get_logger(__name__)`) in `src/`. Never use bare `logging.getLogger()` or `print()` for runtime logging.
- Keep Prometheus metric label cardinality bounded: never put unbounded user input, raw URLs, session IDs, or PII into metric labels (keep 404 grouping under `/unmatched_route` and coarse `client_type` buckets).

## Python Style & Architecture

- Target **Python 3.13+** syntax in new and modified code: use built-in generics (`list[str]`, `dict[int, str]`, `set[int]`) and `X | None` instead of `typing.List`, `typing.Dict`, `typing.Set`, or `typing.Optional`.
- Use `pathlib.Path` instead of `os.path` for filesystem operations.
- Prefer guard clauses and early returns over deeply nested `if`/`else` blocks.
- Use `async`/`await` for I/O-bound service calls (`httpx.AsyncClient`, FastAPI routes, Telegram handlers) and offload CPU-bound embedding calls with `asyncio.to_thread`.
- Do not add `#!/usr/bin/env python3` shebangs to Python scripts; scripts are executed through `uv run`.
- Keep modules focused and decouple core game rules (`WordManager`, `WordGame`) from HTTP/Telegram transport concerns.
- For internal imports in new modules: import classes/exceptions directly (`from src.shared.embedding_client import EmbeddingClient`) and prefer module-qualified imports for function modules where practical.

## Frontend (`src/game/static/`)

- Keep the Web UI **vanilla JavaScript and plain CSS** (`app.js`, `translations.js`, `style.css`); do not introduce Node build pipelines or JS frameworks unless explicitly specified.
- Preserve the `?h=<hash>` / `__*_HASH__` query-parameter conventions in `src/game/static/index.html` so `scripts/stamp_cache.py` continues to version static assets cleanly.
- Maintain multilingual UI strings across all supported languages (`en`, `de`, `ru`) in `src/game/static/js/translations.js`.

## Configuration & Secrets

- Load dictionary paths from `configs/config.yaml` and runtime settings/secrets from environment variables (`EMBEDDING_SERVICE_URL`, `MODEL_PATH`, `EMBEDDINGS_PATH`, `REQUIRE_PRECOMPUTED_EMBEDDINGS`, `GAME_URL`, `TELEGRAM_BOT_TOKEN`, `PROMETHEUS_USER`, `PROMETHEUS_PASSWORD`).
- Never hardcode secrets, tokens, or machine-local absolute paths that break inside Docker containers or isolated Workspaces.

## Testing

- Mirror `src/` structure under `tests/` (`tests/game/`, `tests/data/`, `tests/shared/`, `tests/telegram_bot/`, `tests/utils/`, `tests/embedding_service/`), plus repository documentation checks under `tests/docs/`.
- Test observable behavior at public seams (`WordManager`, `WordGame`, FastAPI routes via `TestClient`, `EmbeddingClient`, `MessageManager`) rather than private helpers.
- Mock `EmbeddingClient` and `SentenceTransformer` at service boundaries so unit tests remain deterministic, fast, and independent of local 2 GB model weights.
- Keep aggregate test coverage at or above CI's **80%** threshold (`--fail-under=80`).

## Documentation & SSOT

- Write all architecture, business process, and call diagrams as fenced `mermaid` code blocks directly inside Markdown files under `docs/`; do not introduce external doc site builders or commit exported diagram images.
- Follow the **SSOT Ownership Matrix** in [`docs/README.md`](docs/README.md): link to the canonical document instead of duplicating facts, constants, CLI flags, or configuration templates.
- Update `docs/architecture/` (C4, BPMN, call diagrams, API/data reference) and `docs/operations/` in the same change whenever routes, service boundaries, gameplay rules, or operational workflows change, and add a new sequential ADR under `docs/adr/` for durable architectural trade-offs.
- Ensure all Markdown changes pass `uv run --no-sync pymarkdown scan .` and `tests/docs/test_docs_integrity.py`.
