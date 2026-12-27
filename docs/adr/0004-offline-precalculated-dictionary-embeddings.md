# ADR-0004: Offline Pre-Calculated Dictionary Embeddings in Embedding Service

## Status

Accepted

## Date

2026-12-27

## Context

In every gameplay round, the **Game API** compares one player **Guess** against up to 5 active **Target Words** drawn from static language **Dictionaries** (`en`, `de`, `ru`). Re-encoding all 5 **Target Words** on CPU with `google/embeddinggemma-300M` on every request wastes ~83%–100% of inference compute and adds avoidable round-trip latency, even though the dictionary vocabulary only changes offline.

## Decision

Precompute unit-normalized `float32` embeddings for all configured **Dictionary** words offline and load them into an immutable in-memory store owned by the **Embedding Service** (originally specified in [`docs/specs/gh-47-make-embeddings-pre-calculated-o/`](../specs/gh-47-make-embeddings-pre-calculated-o/outcome-spec.md)):

- **Storage & validation layer (`src/data/embeddings.py`)**: Pure Python stdlib + Pydantic (zero top-level PyTorch/NumPy imports) managing paired `<lang>.meta.json` manifests and raw little-endian `<lang>.f32` matrices with atomic temp-file + `Path.replace()` writes, SHA-256 dictionary freshness checks, and unit-norm verification.
- **Offline CLI (`scripts/precompute_embeddings.py`)**: Reads `configs/config.yaml`, skips unchanged dictionaries via `dict_sha256` unless `--force` is passed, and batch-encodes exact dictionary strings preserving case and articles.
- **Store-first resolution (`EmbeddingService.resolve_embeddings`)**: Looks up exact input strings in a write-protected NumPy `float32` matrix first, batch-encodes only unique misses via `asyncio.to_thread(model.encode, ...)`, and computes cosine similarity via matrix dot product on both `/v1/get_similarity` and `/v1/embeddings`.
- **Fail-fast vs fallback startup policy**: Corrupt or metadata-mismatched artifacts always raise `RuntimeError`; missing or stale artifacts warn and fall back to live inference unless `REQUIRE_PRECOMPUTED_EMBEDDINGS=true`.

## Consequences

### Positive

- **83%–100% fewer CPU forward passes per round**: All **Target Words** (and any **Guess** present in a configured **Dictionary**) hit memory in O(1) time with zero `model.encode()` calls.
- **Zero wire-protocol breakage**: Keeping ownership inside the **Embedding Service** preserves the exact `POST /v1/get_similarity` and `POST /v1/embeddings` contracts for **Game API** callers.
- **Safe, pickle-free, CI-friendly artifacts**: JSON + raw IEEE-754 `float32` files avoid `pickle` deserialization risks and are fully unit-tested without PyTorch.

### Negative and Trade-Offs

- **Offline regeneration step**: Operators must run `make precompute-embeddings` (or `scripts/precompute_embeddings.py`) after editing a **Dictionary** CSV or changing embedding model settings.
- **Case-sensitive exact matching**: Lookup keys match exact strings from `load_words()`, so differing capitalization falls back to live encoding.

## Alternatives Considered

- **Precompute and cache vectors inside the Game API**: Rejected because it would split vector math and model-version validation across two services and bloat the **Game API** contract.
- **Serialize embeddings with Python `pickle` or `.npz` files**: Rejected due to `pickle` security risks and unnecessary NumPy dependency in pure-Python storage tests.
- **In-memory LRU cache only (lazy runtime caching)**: Rejected because cold restarts still incur repeated CPU spikes across ~6,000 dictionary words and lack explicit SHA-256 staleness guarantees.

## References

- [`src/data/embeddings.py`](../../src/data/embeddings.py)
- [`scripts/precompute_embeddings.py`](../../scripts/precompute_embeddings.py)
- [`src/embedding_service/main.py`](../../src/embedding_service/main.py)
- [API, Data, and Metrics Reference](../architecture/api-and-data.md)
- [Development and Deployment Runbook](../operations/development-and-deployment.md)
