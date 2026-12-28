# Project Conventions (`AGENTS.md`)

Guidance for coding agents and **Software Factory** automated **Runs** working in the **Word Similarity Game** repository (`fortis3000/word_game`, default branch `master`).

## Architecture & Component Map

Three decoupled services plus shared utilities and a vanilla Web UI:

- **Game API & Web UI** (`src/game/`): FastAPI app (`api.py`), core game engine (`main.py`: `WordManager`, `WordGame`, `GameState`), **Live Duel** engine (`duel.py`), its **Perk** rules (`perks.py`) and its WebSocket transport (`duel_socket.py`), Prometheus instrumentation (`metrics.py`), and static frontend (`static/index.html`, `static/js/theme.js`, `static/js/app.js`, `static/js/duel.js`, `static/js/translations.js`, `static/css/theme.css`, `static/css/style.css`). Startup lifespan runs `scripts/stamp_cache.py` to hash static assets.
- **Embedding Service** (`src/embedding_service/`): FastAPI microservice (`main.py`, `models.py`) serving `/v1/embeddings`, `/v1/get_similarity`, and `/health` using a local `SentenceTransformer` model.
- **Telegram Bot** (`src/telegram_bot/`): Launcher and inline PvP challenge/score bot (`__main__.py`, `message_manager.py`, `locales/`).
- **Data, Shared & Utils**: Dictionary/config loading (`src/data/loader.py`, `configs/config.yaml`), pre-calculated embedding storage and offline generation (`src/data/embeddings.py`, `scripts/precompute_embeddings.py`), async HTTP client (`src/shared/embedding_client.py`), and structured JSON logging (`src/utils/logger.py`).
- **Embedding Model Evaluation** (`src/evaluation/`, `scripts/evaluate_embeddings.py`): offline comparison of embedding models on the **Embedding Benchmark** (`benchmarks/embedding_quality/`), run by an operator with local model weights.
- **Theme Workbench** (`tools/theme_workbench/`): local page to preview, edit, and export the **Theme** on the real Web UI (`make theme-workbench`). Never served in production. See `docs/theme.md`.
- **Releases** (`scripts/release.sh`, `.github/workflows/release.yml`): publishes a tested commit as a GitHub Release, started by hand. `make deploy` puts a version live, and `src/utils/version.py` reports it. Automated **Runs** never release or deploy.
- **Tests** (`tests/`, `e2e/`): unit and functional tests in `tests/`, browser tests in `e2e/`. The levels and the device checklist are described in `docs/testing.md`.

## Domain Language & Standards

- Use canonical domain terms from [`GLOSSARY.md`](GLOSSARY.md) consistently in code, tests, comments, and specs.
- Follow every rule in [`CODING_STANDARDS.md`](CODING_STANDARDS.md) (especially custom JSON logging, modern Python 3.13+ typing, vanilla JS frontend, boundary-mocked tests, and SSOT documentation rules).

## Documentation & Architecture

- Start at [`docs/README.md`](docs/README.md) for the documentation index and **SSOT Ownership Matrix**.
- Keep living architecture diagrams and references under `docs/architecture/` (`c4.md`, `business-process.md`, `call-diagrams.md`, `api-and-data.md`), operational runbooks under `docs/operations/`, accepted decisions under [`docs/adr/README.md`](docs/adr/README.md), and work-item specs under [`docs/specs/README.md`](docs/specs/README.md).
- Automated documentation integrity checks (relative links, heading anchors, Mermaid blocks, ADR indexing, orphan docs, SSOT guards, and FastAPI route sync) live in `tests/docs/test_docs_integrity.py` and run as part of the standard `pytest` CI command below.

## Tooling & Verification Rules

- **Always use `uv` (`uv run --no-sync ...`)** inside hydrated Workspaces; never invoke bare `python` or `python3`, and avoid plain `uv run` without `--no-sync` (which can strip optional extras or hit the network).
- Run all repository **Deterministic Checks** matching `.github/workflows/ci.yml` before finishing implementation:

```bash
uv run --no-sync ruff format --check .
uv run --no-sync ruff check .
uv run --no-sync pymarkdown scan .
uv run --no-sync python -m coverage run -m pytest -v tests --ignore=tests/embedding_service
uv run --no-sync python -m coverage report -m --fail-under=80
```

- Notice `python -m pytest` is required so the repository root is on `sys.path` (`from src...` imports).
- `tests/embedding_service/` requires the heavy `embedding` extra (PyTorch / `sentence-transformers`) and is excluded from the fast CI test check unless explicitly working on `src/embedding_service/`.
- Every Markdown file (including specs under `docs/specs/`) must pass `uv run --no-sync pymarkdown scan .` (`MD013` line-length is disabled in `pyproject.toml`).
- Run `make test-e2e` when changing `src/game/` or `e2e/` (needs the `e2e` extra and Playwright browsers).
- Run `make test-embedding` when changing `src/embedding_service/` or `src/data/embeddings.py` (needs the `embedding` extra).
- Run `make mutation-test` when changing `src/game/main.py` or `src/data/loader.py` (needs the `mutation` extra). It stays separate from the required Deterministic Checks.
- Run `make check-images` when changing `docker/`, `pyproject.toml` or `uv.lock` (needs Docker).
- Never weaken checks, lower the 80% coverage floor, or bypass existing tests to make a run pass; escalate spec defects instead.
