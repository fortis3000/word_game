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

- Keep the Web UI **vanilla JavaScript and plain CSS** (`theme.js`, `app.js`, `duel.js`, `translations.js`, `theme.css`, `style.css`); do not introduce Node build pipelines or JS frameworks unless explicitly specified.
- Preserve the `?h=<hash>` / `__*_HASH__` query-parameter conventions in `src/game/static/index.html` so `scripts/stamp_cache.py` continues to version static assets cleanly.
- Maintain multilingual UI strings across all supported languages (`en`, `de`, `ru`) in `src/game/static/js/translations.js`.
- Take colors and fonts only from the tokens in `theme.css`. Combine only the color pairs listed in `tools/theme_workbench/contrast_pairs.json`; tests enforce their contrast minimums. [`docs/theme.md`](docs/theme.md) is the guide.
- Never use color as the only cue. Add an icon, a border, a shape, or a number.
- Icons are inline SVG, hidden from screen readers, and stand next to a text label or on a control with an accessible name. Do not use emoji as icons.

## Configuration & Secrets

- Load dictionary paths from `configs/config.yaml` and runtime settings/secrets from environment variables (`EMBEDDING_SERVICE_URL`, `MODEL_PATH`, `EMBEDDINGS_PATH`, `REQUIRE_PRECOMPUTED_EMBEDDINGS`, `GAME_URL`, `TELEGRAM_BOT_TOKEN`, `PROMETHEUS_USER`, `PROMETHEUS_PASSWORD`). The image build sets `APP_VERSION`; read it only through `src/utils/version.py`.
- Do not change the configured embedding model without an evaluation report from `make evaluate-embeddings` that compares the new model with the current one.
- Never hardcode secrets, tokens, or machine-local absolute paths that break inside Docker containers or isolated Workspaces.

## Containers

The reasons are in [ADR-0008](docs/adr/0008-bounded-disk-usage-on-a-single-server.md) and [ADR-0011](docs/adr/0011-date-based-releases-and-manual-deployments.md).

- Every service in `docker/docker-compose.yaml` has a log size limit.
- Dockerfiles install dependencies from `uv.lock` before copying code, and do not use cache mounts.
- PyTorch on Linux stays CPU-only.
- Services built from this repository run the code and configs from their image. Compose does not mount `src/` or `configs/` over them.

## Releases

- The Git tag is the only version. Do not change `version` in `pyproject.toml` for a **Release**.
- Pull request titles appear in the release notes, so write them for a reader.

## Testing

`docs/testing.md` is the guide; these are the binding rules.

- Four levels, each with one home: **unit** (`tests/<component>/`, mirroring `src/` and `scripts/`, with `tests/evaluation/` covering both `src/evaluation/` and `scripts/evaluate_embeddings.py`, plus repository documentation checks under `tests/docs/` and checks of `docker/` and the deployment target under `tests/docker/`), **functional** (`tests/functional/`, HTTP journeys through the assembled **Game API**), **browser** (`e2e/`, player journeys in the Web UI), and **device** (the checklist in `docs/testing.md`).
- Test a behavior at the lowest level that can prove it. Higher levels cover the wiring and do not repeat rule permutations.
- Test observable behavior at public seams (`WordManager`, `WordGame`, FastAPI routes via `TestClient`, `EmbeddingClient`, `MessageManager`) rather than private helpers.
- Functional and browser tests replace only the **Embedding Service**, with the single fake in `tests/support/fake_embedding.py`. Unit tests mock `EmbeddingClient` and `SentenceTransformer` at service boundaries, so no test needs model weights, `data/`, secrets, or internet access.
- No fixed sleeps and no automatic retries. Control the browser clock and the server clock or session duration instead.
- Test file names are unique across `tests/`.
- Running tests must not modify tracked files.
- Keep coverage of `src/` and `scripts/` at or above CI's **80%** threshold (`--fail-under=80`).
- Do not lower the mutation score floor without human approval, and do not change production code only to raise the score.

## Documentation & SSOT

- Write all architecture, business process, and call diagrams as fenced `mermaid` code blocks directly inside Markdown files under `docs/`; do not introduce external doc site builders or commit exported diagram images.
- Follow the **SSOT Ownership Matrix** in [`docs/README.md`](docs/README.md): link to the canonical document instead of duplicating facts, constants, CLI flags, or configuration templates.
- Update `docs/architecture/` (C4, BPMN, call diagrams, API/data reference) and `docs/operations/` in the same change whenever routes, service boundaries, gameplay rules, or operational workflows change, and add a new sequential ADR under `docs/adr/` for durable architectural trade-offs.
- Ensure all Markdown changes pass `uv run --no-sync pymarkdown scan .` and `tests/docs/test_docs_integrity.py`.
