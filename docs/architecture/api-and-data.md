# API, Data, and Metrics Reference

This document is the Single Source of Truth (SSOT) for HTTP endpoints, request/response schemas, core gameplay constants, data/artifact formats, and Prometheus metrics across the **Word Similarity Game**. Domain vocabulary is defined in [`GLOSSARY.md`](../../GLOSSARY.md); runtime flows are illustrated in [Call Diagrams](call-diagrams.md).

## Game API Endpoints (`src/game/api.py`)

The **Game API** exposes JSON gameplay endpoints, a liveness check, a Basic-Auth Prometheus scrape endpoint, and mounts the static Web UI (`src/game/static/`) at `/`.

| Method | Path | Request / Parameters | Success Response | Error Responses |
| --- | --- | --- | --- | --- |
| `POST` | `/api/game/start` | Query: `lang: str = "en"`, `seed: str \| None = None` | `200 OK` `StartGameResponse` | — (unknown `lang` falls back to first loaded language) |
| `POST` | `/api/game/{session_id}/play` | Body: `PlayRequest` (`{"word": str}`, `min_length=1`, `max_length=100`) | `200 OK` `GameState` | `400` (`> 0.98` too similar / on screen), `404` (session not found), `422` (validation), `500` (upstream/internal) |
| `POST` | `/api/game/{session_id}/shuffle` | Path: `session_id` | `200 OK` `GameState` (`similarities={}`, `round_score=0`) | `400` (`total_score < 200`), `404` (session not found), `500` (internal) |
| `POST` | `/api/game/{session_id}/pause` | Path: `session_id` | `200 OK` `{"status": "paused"}` | `404` (session not found) |
| `POST` | `/api/game/{session_id}/resume` | Path: `session_id` | `200 OK` `{"status": "resumed"}` | `404` (session not found) |
| `POST` | `/api/game/{session_id}/stop` | Path: `session_id` | `200 OK` `{"total_score": int, "words_found": int, "session_id": str}` | `404` (session not found) |
| `GET` | `/api/health` | None | `200 OK` `{"status": "ok"}` | — |
| `GET` | `/metrics` | HTTP Basic Auth (`PROMETHEUS_USER`, `PROMETHEUS_PASSWORD`); `include_in_schema=False` | `200 OK` Prometheus text exposition | `401 Unauthorized` (`WWW-Authenticate: Basic`) |

### Game API Models

- **`StartGameResponse`** (`src/game/api.py`):
  - `session_id: str` — UUIDv4 identifying the active **Game Session**.
  - `game_state: GameState` — initial board state (`round_score=0`, `total_score=0`, `removed_words=[]`, `added_words=[]`, `similarities={}`, `game_over=False`).
- **`PlayRequest`** (`src/game/api.py`):
  - `word: str` — required, length `1..100`; trimmed and lowercased server-side before embedding lookup.
- **`GameState`** (`src/game/main.py`):
  - `current_words: list[str]` — active **Target Words** currently displayed (up to 5).
  - `removed_words: list[str]` — **Target Words** cleared (or discarded on **Shuffle**) in this step.
  - `added_words: list[str]` — replacement words drawn from the **Deck**.
  - `similarities: dict[str, float]` — mapping from pre-round **Target Word** to cosine **Similarity Score** (`{}` after start or **Shuffle**).
  - `round_score: int` — points earned in this round.
  - `total_score: int` — cumulative session score.
  - `lives: int` — remaining **Lives**.
  - `time_remaining: float` — remaining seconds (floored at `0.0`).
  - `game_over: bool` — `true` when `lives <= 0`, `time_remaining <= 0`, or both `deck` and `current_words` are empty.

## Embedding Service Endpoints (`src/embedding_service/main.py`)

The **Embedding Service** exposes OpenAI-compatible embeddings, pairwise cosine similarity, and a live-model health check.

| Method | Path | Request Model | Success Response | Error Responses |
| --- | --- | --- | --- | --- |
| `POST` | `/v1/embeddings` | `EmbeddingRequest` (`input: str \| list[str]`, `model: str = "embeddinggemma-300m"`, `encoding_format: str \| None = "float"`) | `200 OK` `EmbeddingResponse` (`object="list"`, `model`, `data`, `usage`) | `422` (validation), `500` (encoding failure) |
| `POST` | `/v1/get_similarity` | `SimilarityRequest` (`text1: str`, `text2: list[str]`, `model: str \| None = "embeddinggemma-300m"`, `encoding_format: str \| None = "float"`) | `200 OK` `SimilarityResponse` (`similarity_score: list[float]`) | `422` (validation), `500` (similarity failure) |
| `GET` | `/health` | None | `200 OK` `{"status": "healthy", "model": "loaded", "version": "1.0.0"}` | `503 Service Unavailable` (model not loaded or `model.encode(["test"])` failed) |

### Embedding Service Behavior Notes

- Both `/v1/embeddings` and `/v1/get_similarity` resolve inputs through `EmbeddingService.resolve_embeddings()`, performing O(1) exact-string lookups in the immutable in-memory **Pre-Calculated Embeddings** matrix first and batch-encoding only unique misses via `asyncio.to_thread(model.encode, unique_misses, convert_to_numpy=True, normalize_embeddings=True)`.
- When `text2` is empty on `/v1/get_similarity`, the endpoint immediately returns `{"similarity_score": []}` without invoking the model.
- `EmbeddingClient.get_similarities()` (`src/shared/embedding_client.py`) calls `POST {api_url}/v1/get_similarity` with a `10.0`-second timeout.

## Core Gameplay Constants and Rules

Values are defined across `src/game/main.py` and `src/game/static/js/app.js`.

| Rule / Constant | Value | Authoritative Source |
| --- | --- | --- |
| Active **Target Words** per board | `5` (`target_words_count=5`) | `WordManager.__init__` / `GameManager.create_game` |
| Initial **Lives** | `5` (`initial_lives=5`) | `WordManager.__init__` |
| Base session duration | `120` seconds (`GAME_DURATION`) | `WordManager.GAME_DURATION` |
| **Bonus Time** per cleared **Target Word** | `+2` seconds (`BONUS_TIME`) | `WordManager.BONUS_TIME` |
| **Similarity Score** match threshold (runtime) | `0.6` (`WordGame.similarity_threshold`; overrides `WordManager.process_guess` default `0.5`) | `WordGame.__init__` / `WordManager.process_guess` |
| Maximum **Target Words** cleared per **Guess** | `3` (`max_remove=3`) | `WordManager.process_guess` |
| Too-similar / on-screen rejection threshold | `score > 0.98` (raises `ValueError` -> HTTP `400`) | `WordManager.process_guess` |
| Round score formula | `sum(int(score * 100))` across cleared words | `WordManager.process_guess` |
| **Shuffle** score cost | `200` points (`COST = 200`) | `WordManager.shuffle_active_words` |
| Client-side input validation (`isValidInput`) | At least one Unicode letter token with length `> 2` and `>= 2` unique lowercase letters | `src/game/static/js/app.js` |
| Pre-game countdown | `3` seconds | `src/game/static/js/app.js` |

## Data and Artifact Formats

### Configuration (`configs/config.yaml`)

[`configs/config.yaml`](../../configs/config.yaml) is the SSOT for configured language **Dictionaries** and embedding model parameters:

- `data.languages`: maps ISO language codes (`en`, `de`, `ru`) to CSV paths under `data/dicts/`.
- `data.default_dict`: fallback **Dictionary** path (`data/dicts/DE/nouns/top2000.csv`) used by the CLI demo in `src/game/main.py` and when `data.languages` is empty.
- `data.embeddings_path`: default directory for **Pre-Calculated Embeddings** (`data/processed/embeddings`).
- `embeddings`: declares logical `model_name` (`google/embeddinggemma-300M`), `dimension` (`768`), `dtype` (`float32`), and `normalize` (`true`).

### Language Dictionaries (`data/dicts/`)

Each **Dictionary** is a UTF-8 CSV file with an `id,word` header:

```csv
id,word
1,time
2,year
```

- `src/data/loader.py:load_words()` skips the first header line, splits each line on `,`, and maps a 0-based sequential row index to the second column (`parts[1]`) verbatim (preserving capitalization and German noun articles such as `Die Zeit`).
- `scripts/extract_top2000.py` converts tab-separated raw German noun lists (`data/raw/DE/nouns/top2000.csv`) into this `id,word` CSV schema.

### Pre-Calculated Embeddings (`data/processed/embeddings/`)

Defined and validated in pure Python by `src/data/embeddings.py` (`FORMAT_VERSION = 1`, `EXPECTED_DTYPE = "float32"`, `FLOAT32_BYTES = 4`, `NORM_TOLERANCE = 1e-3`). Each language `<lang>` consists of two atomically replaced sibling files:

1. **`<lang>.meta.json`** (`EmbeddingArtifactMeta` Pydantic schema):
   - `format_version`: `1`
   - `model_name`: logical model identifier from `configs/config.yaml` (never a machine-local path)
   - `embedding_dim`: `768`
   - `dtype`: `"float32"`
   - `normalized`: `true`
   - `source_dict`: configured relative CSV path
   - `dict_sha256`: hex SHA-256 digest of the source **Dictionary** CSV at precomputation time
   - `created_at`: ISO-8601 UTC timestamp (`...Z`)
   - `words`: ordered, duplicate-free `list[str]` matching row order in `<lang>.f32`
2. **`<lang>.f32`**:
   - Raw contiguous little-endian IEEE-754 `float32` binary matrix of exact byte length `len(words) * embedding_dim * 4`.
   - Every vector must be finite and unit-length (`abs(norm - 1.0) <= 1e-3`) so cosine similarity equals the dot product.

## Prometheus Metrics Catalog (`src/game/metrics.py`)

Exposed on `GET /metrics` (protected by HTTP Basic Auth) and scraped every `15s` by Prometheus ([`configs/prometheus.yml`](../../configs/prometheus.yml)). Static paths (`/css`, `/js`, `/img`) and `/metrics` itself are excluded from HTTP middleware recording.

| Metric Name | Type | Labels | Cardinality Guardrails |
| --- | --- | --- | --- |
| `http_requests_total` | `Counter` | `method`, `path`, `status_code`, `client_type` | `404` paths collapse to `/unmatched_route`; matched routes use FastAPI route templates (`route.path`) |
| `http_request_duration_seconds` | `Histogram` | `method`, `path`, `status_code`, `client_type` | Same bounded `path` and `client_type` buckets |
| `game_errors_total` | `Counter` | `error_type`, `client_type` | `error_type` is strictly one of `session_not_found`, `invalid_move`, `internal_error` |
| `game_words_submitted_total` | `Counter` | `client_type` | Submitted word text is logged in structured JSON logs, never placed in metric labels |

`get_client_type(user_agent)` maps the `User-Agent` header into four fixed buckets: `telegram`, `mobile_browser`, `desktop_browser`, and `unknown`.

## Current Runtime Constraints and Implementation Notes

- **In-memory session store**: `GameManager.games` is a process-local Python dictionary. Restarting the **Game API** drops active **Game Sessions**, and scaling beyond a single Uvicorn worker without sticky routing or external storage would split session state (see [ADR-0005](../adr/0005-in-memory-game-sessions-and-bounded-metrics.md)). Sessions that finish naturally via `game_over=True` remain in `manager.games` until process restart unless `POST /api/game/{session_id}/stop` is invoked.
- **Retained Telegram localization helper**: `src/telegram_bot/message_manager.py` (`MessageManager`) and `src/telegram_bot/locales/messages.json` remain instantiated in `src/telegram_bot/__main__.py` and covered by unit tests, while the active `/start`, `/help`, and inline query handlers currently emit hardcoded English messages directly.
- **Game Over timer enforcement**: Client-side JavaScript ticks a 1-second display timer down to `0:00`, while authoritative expiration (`get_time_remaining() <= 0`) is enforced server-side on the next **Game API** interaction.
