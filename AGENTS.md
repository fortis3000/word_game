# Project Conventions (`AGENTS.md`)

Guidance for coding agents and **Software Factory** automated **Runs** working in the **Word Similarity Game** repository (`fortis3000/word_game`, default branch `master`).

## Architecture & Component Map

Three decoupled services plus shared utilities and a vanilla Web UI:

- **Game API & Web UI** (`src/game/`): FastAPI app (`api.py`), core game engine (`main.py`: `WordManager`, `WordGame`, `GameState`), Prometheus instrumentation (`metrics.py`), and static frontend (`static/index.html`, `static/js/app.js`, `static/js/translations.js`, `static/css/style.css`). Startup lifespan runs `scripts/stamp_cache.py` to hash static assets.
- **Embedding Service** (`src/embedding_service/`): FastAPI microservice (`main.py`, `models.py`) serving `/v1/embeddings`, `/v1/get_similarity`, and `/health` using a local `SentenceTransformer` model.
- **Telegram Bot** (`src/telegram_bot/`): Launcher and inline PvP challenge/score bot (`__main__.py`, `message_manager.py`, `locales/`).
- **Data, Shared & Utils**: Dictionary/config loading (`src/data/loader.py`, `configs/config.yaml`), pre-calculated embedding storage and offline generation (`src/data/embeddings.py`, `scripts/precompute_embeddings.py`), async HTTP client (`src/shared/embedding_client.py`), and structured JSON logging (`src/utils/logger.py`).
- **Tests** (`tests/`, `e2e/`): unit and functional tests in `tests/`, browser tests in `e2e/`. The levels and the device checklist are described in `docs/testing.md`.

## Domain Language & Standards

- Use canonical domain terms from `GLOSSARY.md` consistently in code, tests, comments, and specs.
- Follow every rule in `CODING_STANDARDS.md` (especially custom JSON logging, modern Python 3.13+ typing, vanilla JS frontend, and boundary-mocked tests).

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
- Never weaken checks, lower the 80% coverage floor, or bypass existing tests to make a run pass; escalate spec defects instead.
