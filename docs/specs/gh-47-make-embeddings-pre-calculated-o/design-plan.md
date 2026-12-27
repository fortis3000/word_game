---
work_item: gh-47
issue_url: https://github.com/fortis3000/word_game/issues/47
artifact: design_plan
created_at: "2026-12-27T10:51:11Z"
---

# Design Plan: Offline Pre-Calculated Dictionary Embeddings (`gh-47`)

## Deliverable & Structural Map

### Target Architecture & Execution Flow

```mermaid
flowchart LR
    subgraph Offline["Offline Precomputation"]
        CSV["data/dicts/*/top2000.csv"] --> Script["scripts/precompute_embeddings.py"]
        Cfg["configs/config.yaml"] --> Script
        ModelFile["models/embeddinggemma300"] --> Script
        Script --> Artifacts["data/processed/embeddings/{lang}.meta.json + .f32"]
    end

    subgraph Runtime["Embedding Service Runtime"]
        Artifacts --> Store["EmbeddingStore (immutable in-memory float32 matrix)"]
        GameAPI["Game API (EmbeddingClient)"] -->|"POST /v1/get_similarity"| Endpoint["resolve_embeddings()"]
        Endpoint -->|"O(1) exact lookup"| Store
        Endpoint -->|"Cache misses only (typically Guess)"| LiveModel["SentenceTransformer.encode (asyncio.to_thread)"]
        Store --> Dot["Vectorized cosine dot product"]
        LiveModel --> Dot
        Dot -->|"SimilarityResponse"| GameAPI
    end
```

### Component & File Map

| Path | Action | Responsibility & Public Seams |
| --- | --- | --- |
| `src/data/embeddings.py` | Create | Pure-Python stdlib artifact schema, I/O, validation, and lookup: `EmbeddingArtifactMeta` (Pydantic model), `EmbeddingStore` (immutable mapping `word -> index` + flat `float32` buffer/rows, `get()`, `contains()`, `from_artifacts()`), `compute_file_sha256(path)`, `save_embeddings(...)` (atomic write), `load_embedding_artifact(...)`, and `load_configured_embeddings(config, embeddings_dir, expected_model_name, expected_dim, require_precomputed)`. Zero top-level `numpy`/`torch`/`sentence-transformers` imports. |
| `scripts/precompute_embeddings.py` | Create | Offline CLI tool (no shebang; invoked via `uv run --extra embedding python scripts/precompute_embeddings.py`). Exposes pure testable function `precompute_dictionaries(config, encode_fn, output_dir, languages=None, force=False)` alongside CLI `main()` that lazy-imports `SentenceTransformer` with `device="cpu"`, `truncate_dim=dimension`, `backend="torch"`, `local_files_only=True`, `model_kwargs={"dtype": "float32"}`. Deduplicates words via `dict.fromkeys(load_words(path).values())`. |
| `src/embedding_service/main.py` | Modify | Extend `EmbeddingService` to load `EmbeddingStore` during `lifespan` startup into an immutable `dict[str, int]` + contiguous `np.ndarray` (`float32`, shape `(N, D)`). Add `async def resolve_embeddings(self, texts: list[str]) -> np.ndarray` that serves store hits from memory and batches only unique misses through `asyncio.to_thread(model.encode, ...)`. Use `resolve_embeddings` in both `/v1/get_similarity` (computing similarity via `(emb1 @ emb2.T)[0].tolist()`) and `/v1/embeddings`. Remove unused `@lru_cache` `encode_text`. Keep `GET /health` payload unchanged. |
| `configs/config.yaml` | Modify | Add `data.embeddings_path: "data/processed/embeddings"` and `embeddings: {model_name: "google/embeddinggemma-300M", dimension: 768, dtype: "float32", normalize: true}` while preserving all existing `data` keys. |
| `docker/docker-compose.yaml` | Modify | Mount `../data:/app/data:ro` on `embedding-service` and pass optional `EMBEDDINGS_PATH` / `REQUIRE_PRECOMPUTED_EMBEDDINGS` environment variables. |
| `Makefile` & `README.md` | Modify | Add `precompute-embeddings` convenience target and concise offline precomputation instructions for operators. |
| `tests/data/test_embeddings.py` | Create | Fast CI unit tests (no `numpy`/`torch`) for round-trip serialization, exact casing, atomic writes, corruption/mismatch fail-fast, staleness detection, and multi-language store merging. |
| `tests/data/test_precompute_embeddings.py` | Create | Fast CI unit tests for `precompute_dictionaries()` using an injected deterministic fake encoder (deduplication, logical `model_name` recording, idempotency, `--force`, `--lang` filtering). |
| `tests/embedding_service/test_embedding_service_main.py` | Modify | Add integration tests for `/v1/get_similarity` (all-target hits, full hits with 0 `model.encode` calls, mixed hits with duplicate words, numerical parity `atol <= 1e-5`), `/v1/embeddings` store reuse, and startup missing/stale/corrupt/strict modes. |
| `GLOSSARY.md`, `CODING_STANDARDS.md`, `AGENTS.md`, `pyproject.toml` | Proposed (apply in `execute` after Sign-Off) | Add **Pre-Calculated Embeddings** glossary entry, document `EMBEDDINGS_PATH` and `REQUIRE_PRECOMPUTED_EMBEDDINGS`, update component map, and enable `[tool.pymarkdown.extensions.front-matter]` (`enabled = true`). |

### Architecture Documentation Note

The repository does not currently contain `docs/architecture/c4.md`, `docs/architecture/business-process.md`, or other files under `docs/architecture/`. Therefore, no existing architecture documents require updates in `execute`; the Mermaid diagram above documents the updated offline-to-runtime data flow directly within this plan.

## Key Trade-Offs & Decisions

1. **Embedding Service Ownership (Option A, Recommended) vs. Game API Ownership (Option B)**:
   - *Choice*: Keep pre-calculated embeddings and **Similarity Score** computation inside **Embedding Service** (`src/embedding_service/`).
   - *Rationale*: Preserves the existing **GLOSSARY.md** boundary (**Embedding Service** owns embeddings, model identity, and cosine similarity), allows direct startup validation of artifact `model_name` and `embedding_dim` against the loaded `SentenceTransformer`, eliminates cross-service vector-space drift risk, avoids adding `numpy` or vector math to `Game API`, and leaves `EmbeddingClient`, `WordGame`, and all existing game/client tests intact.
   - *Trade-off*: When a user's **Guess** happens to be a **Dictionary** word, the request still makes one local HTTP call (`~1-5 ms` over Docker bridge) instead of `~0.1 ms` in-process, which is negligible compared to the `~50-200 ms` CPU model inference eliminated for the 5 **Target Words** (and the **Guess** itself incurs 0 model inference inside **Embedding Service**).
2. **Exact Word String Keys vs. Integer Dictionary Row IDs**:
   - *Choice*: Key stored vectors by exact word string as loaded by `load_words()` (case-sensitive, unmodified).
   - *Rationale*: All 1,997 German entries (`"Die Zeit"`), 152 English entries (`"Service"`), and 1 Russian entry (`"ДНК"`) contain uppercase letters, and `google/embeddinggemma-300M` uses a case-sensitive tokenizer. Exact strings guarantee numerical parity (`atol <= 1e-5`) with live `model.encode()`, automatically deduplicate repeated CSV rows (226 duplicates in German, 209 in Russian), work directly with the existing `/v1/get_similarity` string payload, and ensure a stale CSV edit can never map a shifted row ID to the wrong word's vector.
3. **Paired `<lang>.meta.json` + `<lang>.f32` vs. NumPy `.npz` or `.safetensors`**:
   - *Choice*: Self-describing UTF-8 JSON manifest (`<lang>.meta.json`) paired with a contiguous little-endian `float32` binary matrix (`<lang>.f32`).
   - *Rationale*: Readable and writable with Python stdlib (`json`, `array`, `hashlib`), enabling comprehensive unit tests under `tests/data/` to run in CI's default fast test command (`pytest tests --ignore=tests/embedding_service`) without pulling `numpy` or `torch` into base/`game` dependencies. Inside **Embedding Service**, `np.fromfile(path, dtype="<f4").reshape(n, dim)` loads ~6 MB in `<2 ms` with zero pickle attack surface, while `.meta.json` stays directly human-inspectable. Compression (e.g., `np.savez_compressed`) is intentionally omitted because high-entropy unit `float32` mantissas compress poorly (<10%) while adding load latency.
4. **`float32` vs. `float16` Vector Storage**:
   - *Choice*: Store full `float32` unit vectors matching `SentenceTransformer` runtime `model_kwargs={"dtype": "float32"}`.
   - *Rationale*: Across all three configured **Dictionaries** (`en`: 1,980; `de`: 1,771; `ru`: 1,785 -> ~5,536 unique words × 768 dims), total footprint is only ~17.0 MB on disk and in RAM. Keeping `float32` avoids `~1e-3` quantization drift that could alter borderline gameplay matches around the `0.6` clear threshold or `0.98` too-similar rejection threshold.
5. **Logical `model_name` vs. Machine-Local `MODEL_PATH` in Metadata**:
   - *Choice*: Validate artifacts against the logical `model_name` configured in `configs/config.yaml` (`"google/embeddinggemma-300M"`), NOT the filesystem path `MODEL_PATH`.
   - *Rationale*: Offline generation on a developer/operator host typically uses `models/embeddinggemma300`, whereas Docker mounts it at `/app/model`. Recording the logical identifier avoids false mismatches across environments while still catching real model swaps.
6. **Gitignored Generated Artifacts Under `data/processed/embeddings/` vs. Committing Binaries**:
   - *Choice*: Keep generated `.meta.json`/`.f32` artifacts gitignored under `data/processed/embeddings/` (consistent with `/data/` in `.gitignore` and `../data:/app/data` volume mounts).
   - *Rationale*: Keeps binary vectors out of Git history, matches how `data/dicts/` and `models/` are already managed, and fits the physical constraint that automated `execute` Runs and CI do not have access to the 2.3 GB `models/` directory.

## Dependencies & Risk Notes

- **PyMarkdown YAML Frontmatter Support (`pyproject.toml`)**: `pyproject.toml` disables `MD013` but does not currently enable `[tool.pymarkdown.extensions.front-matter]` (`enabled = true`). Without that setting, `uv run --no-sync pymarkdown scan .` treats `---` YAML frontmatter blocks in `docs/specs/` as Setext headings and fails with `MD003`/`MD022`/`MD041`. During `execute`, enabling `front-matter` in `pyproject.toml` resolves this cleanly across all specs.
- **No Real Model Weights in Automated Workspaces or CI**: `models/` (2.3 GB) is excluded from `.worktreeinclude` and Git, and `SentenceTransformer` uses `local_files_only=True`. Automated tests MUST inject deterministic fake/mock encoders and never trigger network downloads from HuggingFace.
- **CI Coverage & `tests/embedding_service/` Exclusion**: `.github/workflows/ci.yml` (Declared Tamper Watchlist) runs `pytest -v tests --ignore=tests/embedding_service` with `--fail-under=80`. Keeping `src/data/embeddings.py` and `precompute_dictionaries()` decoupled from top-level `torch`/`sentence-transformers`/`numpy` imports ensures they are exercised and measured in CI's default `testing` job, while `tests/embedding_service/test_embedding_service_main.py` validates FastAPI + NumPy behavior under the `embedding` extra.
- **Docker Build Isolation in CI**: CI builds `docker/embeddinggemma-cpu.Dockerfile` without untracked `data/` files present. Do NOT add `COPY data/` to `docker/embeddinggemma-cpu.Dockerfile`; rely on the runtime bind mount (`../data:/app/data:ro`) in `docker/docker-compose.yaml`.
- **Thread Safety Under Async Concurrency**: Loading `EmbeddingStore` once during FastAPI `lifespan` and exposing only read-only lookup structures (`dict[str, int]` + immutable `float32` `np.ndarray` with `flags.writeable = False`) guarantees lock-free safety across concurrent `/v1/get_similarity` and `/v1/embeddings` requests without mutating shared state.
- **Cosine Similarity Consistency**: Pre-calculated vectors are normalized on save and verified unit-length on load (`abs(norm - 1.0) <= 1e-3`); live-encoded misses use `normalize_embeddings=True`. Computing `(emb1 @ emb2.T)[0].tolist()` matches `SentenceTransformer.similarity()` within `1e-5` and aligns with the existing `np.dot` mock in `tests/embedding_service/test_embedding_service_main.py`.
