---
work_item: gh-47
issue_url: https://github.com/fortis3000/word_game/issues/47
artifact: outcome_spec
created_at: "2026-12-27T10:51:11Z"
---

# Outcome Spec: Offline Pre-Calculated Dictionary Embeddings (`gh-47`)

## Goal & Context

Currently, every time a player submits a **Guess**, the **Embedding Service** invokes CPU `SentenceTransformer.encode()` for both the player's **Guess** (`text1`) and all 5 active **Target Words** (`text2`), even though **Target Words** are drawn exclusively from the static **Dictionaries** configured in `configs/config.yaml`. This work introduces an offline precomputation pipeline and an in-memory pre-calculated embedding store so **Target Words** (and any **Guess** already present in the configured **Dictionaries**) are served from memory with zero per-request model inference. The change eliminates ~83%–100% of CPU embedding forward passes per gameplay round while preserving exact **Similarity Score** parity and seamless fallback for unseen words.

## Desired Outcomes & Invariants

1. **Offline Precomputation CLI (`scripts/precompute_embeddings.py`)**: An offline Python script reads `configs/config.yaml`, loads every configured language **Dictionary** through `src.data.loader.load_words()`, deduplicates exact word strings in deterministic first-seen order, encodes them with the configured `SentenceTransformer` model (`google/embeddinggemma-300M`, `truncate_dim=768`, `dtype="float32"`, `normalize_embeddings=True`, `local_files_only=True`), and writes per-language artifacts under the configured embeddings directory (`data/processed/embeddings/` by default).
   - Supports `--config`, `--output-dir`, `--model-path`, `--lang` (repeatable or comma-separated subset), `--batch-size` (default `64`), and `--force`.
   - Idempotent: computes the SHA-256 hash of each source **Dictionary** CSV and skips recomputing languages whose existing artifact already matches `dict_sha256`, logical `model_name`, `embedding_dim`, `dtype`, and `normalized`, unless `--force` is passed.
   - Writes each artifact atomically (write sibling temporary files, then `Path.replace()`) so interrupted runs never leave partial or corrupt files on disk.
2. **Exact Word Keying & Numerical Equivalence**: Pre-calculated vectors are keyed by the exact word strings returned by `load_words()` (preserving capitalization and German articles such as `"Die Zeit"`, `"Service"`, and `"ДНК"` to match the case-sensitive SentencePiece tokenizer). Cosine **Similarity Scores** computed from pre-calculated vectors MUST match live `model.encode(..., normalize_embeddings=True)` cosine similarities within `atol <= 1e-5` (`float32`).
3. **Zero Model Inference for Pre-Calculated Words on `/v1/get_similarity`**: When handling `POST /v1/get_similarity`, the **Embedding Service** resolves `request.text1` and every entry in `request.text2` against the in-memory pre-calculated store first.
   - Words present in the store MUST NOT be passed to `model.encode()`.
   - Only unique words absent from the store are encoded in a single batched `asyncio.to_thread(model.encode, ...)` call.
   - If `request.text1` and all entries in `request.text2` are found in the store, `model.encode()` MUST be called zero times.
   - Returned `similarity_score` values MUST preserve the exact length and input ordering of `request.text2` (including repeated entries) and continue returning `[]` when `request.text2` is empty.
4. **Unified Store Reuse on `/v1/embeddings`**: `POST /v1/embeddings` uses the same store-first resolution path as `/v1/get_similarity` so known **Dictionary** words are returned directly from memory while unseen texts invoke `model.encode()`, preserving OpenAI-compatible response shape, indices, and input ordering.
5. **Self-Describing, Pickle-Free, Stdlib-Readable Artifact Format**: Each configured language produces a paired artifact in `data/processed/embeddings/`:
   - `<lang>.meta.json`: UTF-8 JSON manifest containing `format_version` (`1`), logical `model_name` (from config, never a machine-local filesystem path like `/app/model`), `embedding_dim` (`768`), `dtype` (`"float32"`), `normalized` (`true`), `source_dict`, `dict_sha256`, `created_at` (ISO-8601 UTC), and ordered `words: list[str]`.
   - `<lang>.f32`: Raw contiguous little-endian IEEE-754 `float32` matrix of exact byte length `len(words) * embedding_dim * 4`.
   - Store I/O, schema validation, staleness checks, and lookup live in `src/data/embeddings.py` using Python stdlib only (no top-level `torch`, `sentence-transformers`, or `numpy` imports) so fast CI unit tests run without heavy ML extras, while `Embedding Service` converts loaded bytes directly into contiguous NumPy `float32` arrays for vectorized dot products.
6. **Startup Validation, Corruption Fail-Fast & Missing/Stale Policy**: During **Embedding Service** `lifespan` startup, pre-calculated artifacts are loaded from `EMBEDDINGS_PATH` (env override) or `configs/config.yaml` (`data.embeddings_path`).
   - **Always fail fast (`RuntimeError`)** on corrupt JSON, unsupported `format_version`, truncated or oversized `.f32` byte lengths, mismatched `embedding_dim`, mismatched logical `model_name`, `normalized != true`, or non-unit vector norms (`abs(norm - 1.0) > 1e-3`).
   - **Missing or stale (`dict_sha256` mismatch) artifacts**: By default (`REQUIRE_PRECOMPUTED_EMBEDDINGS=false`), emit a structured JSON `WARNING` and proceed with graceful fallback (valid loaded vectors remain usable; any missing words fall back to live `model.encode()`). When `REQUIRE_PRECOMPUTED_EMBEDDINGS=true`, missing or stale artifacts for any configured language MUST raise `RuntimeError` at startup.
7. **Backwards-Compatible Contracts & Determinism**: `Game API` (`src/game/api.py`), `WordGame` / `WordManager` (`src/game/main.py`), `EmbeddingClient` (`src/shared/embedding_client.py`), **Telegram Bot**, Web UI, **PvP Challenge** **Seed** determinism, and `GET /health` exact JSON response (`{"status": "healthy", "model": "loaded", "version": "1.0.0"}`) remain completely unchanged.
8. **Configuration & Container Readiness**:
   - `configs/config.yaml` adds `data.embeddings_path: "data/processed/embeddings"` and an `embeddings` section (`model_name`, `dimension`, `dtype`, `normalize`) without altering existing `data` keys.
   - `docker/docker-compose.yaml` mounts `../data:/app/data:ro` into `embedding-service` and supports `EMBEDDINGS_PATH` and `REQUIRE_PRECOMPUTED_EMBEDDINGS`.
   - `docker/embeddinggemma-cpu.Dockerfile` continues to build cleanly in CI without requiring untracked `data/` files at build time.
9. **Project Standards Compliance**: All new and modified Python code follows `CODING_STANDARDS.md`: structured JSON logging via `src.utils.logger.get_logger(__name__)` (no `print()` or bare `logging.getLogger()`), Python 3.13+ type syntax, `pathlib.Path`, `asyncio.to_thread` for CPU-bound encoding, and no `#!/usr/bin/env python3` shebangs.

## Scope & Non-Goals

### In Scope

- Pre-calculated embedding store module (`src/data/embeddings.py`) with stdlib serialization, validation, SHA-256 staleness checking, and O(1) exact-word lookup.
- Offline precomputation CLI (`scripts/precompute_embeddings.py`) and optional `Makefile` convenience target (`precompute-embeddings`) plus brief operator instructions in `README.md`.
- **Embedding Service** integration (`src/embedding_service/main.py`): startup loading/validation, unified store-first `resolve_embeddings()` path for `/v1/get_similarity` and `/v1/embeddings`, vectorized cosine similarity, and removal of unused `@lru_cache` `encode_text`.
- Configuration and Docker Compose updates (`configs/config.yaml`, `docker/docker-compose.yaml`, `.env.example` comments if helpful).
- Automated unit and integration tests covering store I/O, validation, offline script behavior, and **Embedding Service** endpoints with mocked encoders (`tests/data/test_embeddings.py`, `tests/data/test_precompute_embeddings.py`, `tests/embedding_service/test_embedding_service_main.py`).
- Proposed **Project Constitution** / tooling updates (applied during `execute` only after Sign-Off):
  - `GLOSSARY.md`: define **Pre-Calculated Embeddings**.
  - `CODING_STANDARDS.md`: document `EMBEDDINGS_PATH` and `REQUIRE_PRECOMPUTED_EMBEDDINGS` under Configuration & Secrets.
  - `AGENTS.md`: list `src/data/embeddings.py` and `scripts/precompute_embeddings.py` in the Architecture & Component Map.
  - `pyproject.toml`: enable `[tool.pymarkdown.extensions.front-matter]` (`enabled = true`) so `pymarkdown scan .` parses YAML frontmatter in `docs/specs/` without false-positive Setext heading violations.

### Non-Goals

- Editing, deduplicating, or normalizing existing CSV files under `data/dicts/` (changing row counts would break **PvP Challenge** **Seed** draws).
- Downloading the 2.3 GB `google/embeddinggemma-300M` model or generating/committing real model-computed binary embedding files during automated `execute` Runs (model weights are gitignored and absent in CI and isolated Workspaces).
- Moving **Similarity Score** math into **Game API** or modifying `EmbeddingClient`, `WordGame`, `WordManager`, **Telegram Bot**, or static frontend assets (unless Open Question 1 selects Option B).
- Changing the embedding model, dimensionality (`768`), quantization (`float16`/int8), or introducing an external vector database/cache (FAISS, Redis, Qdrant, SQLite).
- Modifying `.github/workflows/ci.yml` (on the Declared Tamper Watchlist).
- Persistently caching arbitrary user **Guesses** across restarts or precomputing unconfigured dictionaries (`data/dicts/DE/all_words/top1000.csv`).

## Acceptance & Verification

### Deterministic Checks

All repository checks matching `.github/workflows/ci.yml` and `AGENTS.md` MUST pass:

```bash
uv run --no-sync ruff format --check .
uv run --no-sync ruff check .
uv run --no-sync pymarkdown scan .
uv run --no-sync python -m coverage run -m pytest -v tests --ignore=tests/embedding_service
uv run --no-sync python -m coverage report -m --fail-under=80
```

Because `src/embedding_service/` is modified, the embedding service test suite MUST also pass when run in an environment with the `embedding` extra installed:

```bash
uv run --no-sync python -m pytest -v tests/embedding_service
```

### Behavioral Test Cases

1. **Store round-trip & exact casing (`tests/data/test_embeddings.py`)**: Saving and reloading `<lang>.meta.json` + `<lang>.f32` preserves exact word keys (`"Die Zeit"`, `"Service"`, `"ДНК"`, `"время"`), `float32` vector values within `atol <= 1e-6`, and all manifest fields.
2. **Atomic write safety (`tests/data/test_embeddings.py`)**: Writing an artifact leaves no temporary sibling files; a simulated write error preserves any previously valid artifact intact.
3. **Validation & corruption fail-fast (`tests/data/test_embeddings.py`)**: Loading rejects corrupt JSON, unsupported `format_version`, mismatched `embedding_dim`, mismatched logical `model_name`, `normalized=false`, truncated/oversized `.f32` byte count, and non-unit vector norm (`> 1e-3` deviation) with `ValueError`/`RuntimeError`.
4. **Staleness detection & multi-language merge (`tests/data/test_embeddings.py`)**: Modifying a source CSV triggers `dict_sha256` staleness detection; loading `en`, `de`, and `ru` artifacts merges them cleanly into one `EmbeddingStore` with O(1) lookup, including overlapping exact words across languages.
5. **Offline script generation, deduplication & idempotency (`tests/data/test_precompute_embeddings.py`)**: Running the offline precomputation pipeline with a fake deterministic encoder loads configured dictionaries via `load_words()`, deduplicates duplicate entries in first-seen order, records logical `model_name` (not local filesystem `model_path`), writes valid artifacts, skips up-to-date languages on re-run without `--force`, regenerates on `--force`, and restricts scope with `--lang`.
6. **Zero target-word inference on `/v1/get_similarity` (`tests/embedding_service/test_embedding_service_main.py`)**:
   - Pre-calculated `text2` + unseen `text1`: `model.encode` is called once with ONLY `[text1]`, and returned scores match full live encoding within `atol <= 1e-5`.
   - Pre-calculated `text1` + pre-calculated `text2`: `model.encode` is called zero times, and returned scores match live encoding within `atol <= 1e-5`.
   - Mixed `text2` (pre-calculated + unseen + duplicate words): `model.encode` is called once with only the unique unseen strings, and scores match exact `text2` order and length.
7. **Store reuse on `/v1/embeddings` (`tests/embedding_service/test_embedding_service_main.py`)**: Pre-calculated words are returned without calling `model.encode`; mixed known/unknown batches encode only misses and preserve response indices and order.
8. **Startup policy enforcement (`tests/embedding_service/test_embedding_service_main.py`)**:
   - Missing embeddings directory: boots cleanly with warning when `REQUIRE_PRECOMPUTED_EMBEDDINGS=false`; raises `RuntimeError` when `REQUIRE_PRECOMPUTED_EMBEDDINGS=true`.
   - Stale `dict_sha256`: warns and keeps valid vectors loaded when `REQUIRE_PRECOMPUTED_EMBEDDINGS=false`; raises `RuntimeError` when `REQUIRE_PRECOMPUTED_EMBEDDINGS=true`.
   - Corrupt `.f32` or mismatched `model_name`/`embedding_dim`: always raises `RuntimeError` at startup.
9. **Regression & contract preservation**: Existing `GET /health`, `POST /v1/embeddings`, `POST /v1/get_similarity`, `tests/game/`, `tests/shared/`, `tests/data/`, `tests/telegram_bot/`, and `tests/utils/` suites pass without weakening any assertions.

### Operator Post-Merge Verification (Out-of-Band With Model Weights)

On a host holding `models/embeddinggemma300`, run `uv run --extra embedding python scripts/precompute_embeddings.py --model-path models/embeddinggemma300`, verify `data/processed/embeddings/{en,de,ru}.{meta.json,f32}` exist (~17 MB total), start the stack with `docker compose`, and confirm `/v1/get_similarity` serves **Target Words** from memory with zero target-word inference.

## Open Questions / Assumptions

1. **Q1 — Runtime ownership (`Embedding Service` vs. `Game API`)**: Should the **Embedding Service** load the pre-calculated embeddings and serve `/v1/get_similarity` from memory (preserving `Game API`, `EmbeddingClient`, and `GLOSSARY.md` boundaries), or should the **Game API** load pre-calculated embeddings locally and switch `EmbeddingClient` to call `/v1/embeddings` for only the player's **Guess**?
   - **Proposed Default**: **Embedding Service** owns the pre-calculated store (Option A). It keeps all embedding/model validation encapsulated in one service, guarantees zero model-space drift against the loaded `SentenceTransformer`, avoids adding vector math to `Game API`, and keeps existing `EmbeddingClient` and game tests unchanged.
2. **Q2 — Git tracking vs. offline generation under gitignored `data/`**: Should pre-calculated embedding artifacts remain gitignored under `data/processed/embeddings/` (matching `/data/` in `.gitignore` and Docker `../data:/app/data` volume mounts, generated offline via `scripts/precompute_embeddings.py`), or should a dedicated path be un-ignored so the ~17 MB `float32` (or ~8.5 MB `float16`) binaries are committed to Git after local generation with the model weights?
   - **Proposed Default**: Keep generated binaries gitignored under `data/processed/embeddings/` and mount `../data:/app/data:ro` into `embedding-service`; automated `execute` delivers and tests the complete offline generator and runtime loader without needing the 2.3 GB model weights.
3. **Q3 — Startup failure mode when pre-calculated files are absent or stale**: Should startup default to graceful fallback with a structured `WARNING` (plus an opt-in `REQUIRE_PRECOMPUTED_EMBEDDINGS=true` strict flag for production), while always failing fast on corrupt or incompatible files — or should missing/stale artifacts fail fast by default?
   - **Proposed Default**: Graceful fallback with `WARNING` by default (keeping local dev, CI, and existing test fixtures seamless) plus `REQUIRE_PRECOMPUTED_EMBEDDINGS=true` strict mode for production deploys; corrupt/incompatible artifacts always fail fast.
4. **Q4 — Storage format (`<lang>.meta.json` + `<lang>.f32` vs. NumPy `.npz`)**: Should pre-calculated artifacts use paired JSON manifests and raw little-endian `float32` binaries (`<lang>.meta.json` + `<lang>.f32`, readable via Python stdlib in lightweight CI tests and loaded directly via `np.fromfile` in **Embedding Service**), or single-file NumPy `.npz` archives (`allow_pickle=False`, requiring `numpy` for all readers/tests)?
   - **Proposed Default**: Paired `<lang>.meta.json` + `<lang>.f32` so `src/data/embeddings.py` and `tests/data/test_embeddings.py` execute in the fast CI suite without adding `numpy` to base or `game` dependencies.
