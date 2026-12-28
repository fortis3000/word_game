# API, Data, and Metrics Reference

This document is the Single Source of Truth (SSOT) for HTTP and WebSocket endpoints, request/response schemas, core gameplay constants, data/artifact formats, and Prometheus metrics across the **Word Similarity Game**. Domain vocabulary is defined in [`GLOSSARY.md`](../../GLOSSARY.md); runtime flows are illustrated in [Call Diagrams](call-diagrams.md).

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
| `POST` | `/api/duel` | Query: `lang: str = "en"` | `200 OK` `{"duel_id": str, "player_token": str}` | `400` (unsupported language), `503` (limit of **Live Duels** reached) |
| `GET` | `/api/duel/{duel_id}` | Path: `duel_id` | `200 OK` `{"status": str, "lang": str, "joinable": bool}`; takes no seat | `404` (unknown duel) |
| `POST` | `/api/duel/{duel_id}/join` | Path: `duel_id` | `200 OK` `{"player_token": str}` | `404` (unknown duel), `409` (seat taken, or no longer waiting) |
| `WS` | `/api/duel/{duel_id}/ws` | See [Live Duels](#live-duels) | See [Live Duels](#live-duels) | Close codes in [Live Duels](#live-duels) |
| `GET` | `/api/health` | None | `200 OK` `{"status": "ok", "version": str}` | — |
| `GET` | `/metrics` | HTTP Basic Auth (`PROMETHEUS_USER`, `PROMETHEUS_PASSWORD`); `include_in_schema=False` | `200 OK` Prometheus text exposition | `401 Unauthorized` (`WWW-Authenticate: Basic`) |

`version` in both health responses is the deployed version, or `dev` outside a **Deployment** (see the [runbook](../operations/development-and-deployment.md#versions)).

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

## Live Duels

The rules are in `src/game/duel.py`, the WebSocket transport in `src/game/duel_socket.py`. The invite link is `/?duel=<duel_id>`. The `player_token` is the secret of one seat: it is sent only in the `hello` message, never in a URL, and never to the opponent. The solo `/api/game/{session_id}/*` routes cannot reach a **Live Duel**.

### Client Messages

JSON text. `id` is an integer chosen by the client.

| Message | Meaning |
| --- | --- |
| `{"type": "hello", "token": "..."}` | Must be the first message |
| `{"type": "guess", "id": 1, "word": "..."}` | Submit a **Guess** (1 to 100 characters, trimmed and lowercased) |
| `{"type": "shuffle", "id": 2}` | **Shuffle** the player's own board |
| `{"type": "perk", "id": 3, "perk": "knock_out"}` | Use a **Perk**: `block_word`, `knock_out` or `extra_time` |
| `{"type": "leave"}` | Leave on purpose |

Commands of one player run one at a time, in order. `leave` does not wait for them.

### Server Messages

`state` is always the complete view of one player:

- `status`: `waiting`, `countdown`, `active` or `finished`.
- `lang`, and `countdown_remaining` in seconds (`null` outside the countdown).
- `reply_to`: the command `id` this message answers, or `null`.
- `you`: `finished`, `perks` (see [Perks](#perks)) and `game`, a `GameState`, or `null` before the start. Round fields are filled only when `reply_to` answers a **Guess** or **Shuffle**.
- `opponent`: `joined`, `connected`, `finished`, `total_score`, `lives` and `time_remaining`. The last two are `null` before the start.
- `perk_event`: `null`, or the **Perk** that was just used: `perk`, `by` (`you` or `opponent`) and `seconds`. It is set only in the message caused by the use.
- `result`: `null` until the end, then `outcome` (`win`, `loss`, `draw`, `none`), `reason`, `your_score` and `opponent_score`.

| `reason` | Cause | Winner |
| --- | --- | --- |
| `score` | Both players finished | Higher score, or a draw |
| `forfeit` | An unfinished player left, or stayed away past the grace period | The opponent |
| `abandoned` | The grace period ended while the opponent was also away and unfinished, or an internal failure | None |
| `cancelled` | A player left before the start | None |
| `expired` | The duel did not start before the invitation ended | None |

`error` carries `reply_to` and a `code`. An error never changes score, **Perk Credits**, **Lives** or board.

| `code` | Meaning |
| --- | --- |
| `too_similar` | The **Guess** is on screen or too similar to a **Target Word** |
| `word_blocked` | The **Guess** matches only the blocked word |
| `knocked_out` | The player is knocked out; every command except `leave` gets this |
| `perk_unavailable` | The opponent is disconnected, finished, under the same effect, or recovering from it |
| `not_enough_score` | Not enough points for **Shuffle**, or neither a **Perk Credit** nor enough points for a **Perk** |
| `not_active` | The duel is not running, or the player has finished |
| `bad_message` | Malformed message or unknown **Perk** |
| `internal_error` | The **Guess** could not be scored |

When several apply to a **Perk**, the order is `not_active`, `knocked_out`, `perk_unavailable`, `not_enough_score`.

### Perks

The rules are in `src/game/perks.py`. A **Perk** costs one **Perk Credit** if the player has one, and otherwise points. Only the server starts and ends effects.

| **Perk** | Effect | Seconds | Price in points |
| --- | --- | --- | --- |
| `block_word` | One random **Target Word** of the opponent cannot be cleared; their **Shuffle** ends it early | `10` | `200` |
| `knock_out` | The opponent can only `leave`; their clock keeps running | `5` | `200` |
| `extra_time` | Extends the player's own clock | `+10` | `200` |

- **Gold Words**: every `8`th card dealt after the opening ones, the same cards for both players. Clearing one with a **Guess** earns a **Perk Credit**; a **Shuffle** does not.
- **Recovery**: the same effect can hit the same player again `10` seconds after its scheduled end, even if a **Shuffle** ended it early.
- A **Guess** that is already being scored when an effect starts is not affected by it.

`PerkConfig` in `src/game/perks.py` is the only place that defines these values. Clients display what they receive.

`you.perks` is `null` unless the player is playing. Positions are indexes into `you.game.current_words` of the same message.

- `credits`: number of **Perk Credits**.
- `gold_positions`: positions of the **Gold Words** on the player's own board.
- `blocked`: `null`, or `position` and `seconds_remaining` of the blocked word.
- `knocked_out_seconds`: remaining seconds, or `null`.
- `offers`: for each **Perk**, `cost` in points, `seconds`, and `available_in`, the seconds until it can hit this opponent again (`0` when ready).

The `opponent` view shows none of this.

### Close Codes

| Code | Meaning | Client reconnects |
| --- | --- | --- |
| `1000` | The duel was removed | Not needed after a result |
| `1013` | The client read too slowly | Yes |
| `4401` | Missing, late or wrong token | No |
| `4404` | Unknown duel | No |
| `4409` | Replaced by a newer connection to the same seat | No |

### Limits

`DuelConfig` in `src/game/duel.py` is the only place that defines them. Its `perks` field holds the [Perk settings](#perks).

| Limit | Value |
| --- | --- |
| Countdown | `3` seconds |
| Grace period after a lost connection | `30` seconds |
| Invitation | `10` minutes from creation |
| Retention of a completed duel | `5` minutes; cancelled and expired duels are removed at once |
| Simultaneous duels | `500` |
| Wait for `hello` | `5` seconds |

## Embedding Service Endpoints (`src/embedding_service/main.py`)

The **Embedding Service** exposes OpenAI-compatible embeddings, pairwise cosine similarity, and a live-model health check.

| Method | Path | Request Model | Success Response | Error Responses |
| --- | --- | --- | --- | --- |
| `POST` | `/v1/embeddings` | `EmbeddingRequest` (`input: str \| list[str]`, `model: str = "embeddinggemma-300m"`, `encoding_format: str \| None = "float"`) | `200 OK` `EmbeddingResponse` (`object="list"`, `model`, `data`, `usage`) | `422` (validation), `500` (encoding failure) |
| `POST` | `/v1/get_similarity` | `SimilarityRequest` (`text1: str`, `text2: list[str]`, `model: str \| None = "embeddinggemma-300m"`, `encoding_format: str \| None = "float"`) | `200 OK` `SimilarityResponse` (`similarity_score: list[float]`) | `422` (validation), `500` (similarity failure) |
| `GET` | `/health` | None | `200 OK` `{"status": "healthy", "model": "loaded", "version": str}` | `503 Service Unavailable` (model not loaded or `model.encode(["test"])` failed) |

### Embedding Service Behavior Notes

- Both `/v1/embeddings` and `/v1/get_similarity` resolve inputs through `EmbeddingService.resolve_embeddings()`, performing O(1) exact-string lookups in the immutable in-memory **Pre-Calculated Embeddings** matrix first and batch-encoding only unique misses via `asyncio.to_thread(model.encode, unique_misses, convert_to_numpy=True, normalize_embeddings=True)`.
- When `text2` is empty on `/v1/get_similarity`, the endpoint immediately returns `{"similarity_score": []}` without invoking the model.
- `EmbeddingClient.get_similarities()` (`src/shared/embedding_client.py`) calls `POST {api_url}/v1/get_similarity` with a `10.0`-second timeout.

## Core Gameplay Constants and Rules

Values are defined across `src/game/rules.py`, `src/game/main.py` and `src/game/static/js/app.js`.

| Rule / Constant | Value | Authoritative Source |
| --- | --- | --- |
| Active **Target Words** per board | `5` (`target_words_count=5`) | `WordManager.__init__` / `GameManager.create_game` |
| Initial **Lives** | `5` (`initial_lives=5`) | `WordManager.__init__` |
| Base session duration | `120` seconds (`GAME_DURATION`) | `WordManager.GAME_DURATION` |
| **Bonus Time** per cleared **Target Word** | `+2` seconds (`BONUS_TIME`) | `WordManager.BONUS_TIME` |
| **Similarity Score** match threshold (runtime) | `0.6` (default of `WordGame`; overrides `WordManager.process_guess` default `0.5`) | `SIMILARITY_THRESHOLD` in `src/game/rules.py` |
| Maximum **Target Words** cleared per **Guess** | `3` (`max_remove=3`) | `WordManager.process_guess` |
| Too-similar / on-screen rejection threshold | `score > 0.98` (raises `ValueError` -> HTTP `400`) | `TOO_SIMILAR_THRESHOLD` in `src/game/rules.py` |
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
- `embedding_evaluation`: settings of the offline model comparison. Unknown keys are rejected.
  - `datasets`: benchmark CSV per language; must cover the same languages as `data.languages`.
  - `output_dir`: report directory.
  - `seed`: seed for boards, bootstrap and the guesses used to measure latency.
  - `bootstrap_samples`, `latency_samples`: sample counts.
  - `kpi_floors`: optional limits for macro KPIs, each between 0 and 1: `min_ordering_score`, `min_board_hit_rate`, `min_clear_rate`, `max_false_clear_rate`.
  - `candidates`: models to compare, each with `model_name`, `model_path` and `dimension`. Names must be unique and may not be absolute paths.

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

### Embedding Benchmark (`benchmarks/embedding_quality/`)

One UTF-8 CSV per language, `<lang>.csv`, tracked in Git and validated by `src/evaluation/dataset.py`. The labels are first-party judgments written for this project. They are not human-rated survey data.

```csv
target,guess,relation,topic
sea,ocean,close,nature
sea,wave,related,nature
```

- `target`: an exact **Dictionary** string, with case and German article. Each target has one topic.
- `guess`: trimmed and lowercased, as the **Game API** sends it, with more than 2 letters.
- `relation`: one of the labels below.
- `topic`: groups targets, so that boards can use words from other topics.

| `relation` | Meaning | Expected game behavior |
| --- | --- | --- |
| `close` | Synonym or near-synonym | Clears the **Target Word** |
| `related` | Same topic or a clear association | Either outcome is acceptable |
| `unrelated` | No meaningful link | Does not clear |
| `lookalike` | Similar spelling, unrelated meaning | Does not clear |
| `same_word` | The **Target Word** itself, lowercased and without a German article | Rejected as too similar |

A malformed file stops the run with the file and line number. Targets missing from the **Dictionary** only cause a warning and are listed in the report. Minimum sizes are checked by `tests/evaluation/test_shipped_benchmark.py`.

### Evaluation KPIs

Computed by `src/evaluation/kpis.py`. "Negative" means `unrelated` plus `lookalike`. `T` and `R` are the match threshold and the too-similar limit from [Core Gameplay Constants](#core-gameplay-constants-and-rules). Score-based KPIs are reported per language and as an unweighted mean over languages (*macro*).

| KPI | Role | Definition |
| --- | --- | --- |
| **Ordering Score** | Primary, decides ranking | Mean of ROC-AUC(`close` over `related`) and ROC-AUC(`related` over negative); ties count 0.5 |
| Board Hit Rate | Guardrail | Share of `close` and `related` rows whose target scores strictly highest on a 5-word board |
| Clear Rate | Gameplay at `T` | Share of `close` rows with `T <= score <= R` |
| False Clear Rate | Gameplay at `T` | Share of negative rows with `score >= T`; also reported for `lookalike` alone |
| Related Clear Rate | Informational | Share of `related` rows with `T <= score <= R` |
| Too-Similar Error Rate | Informational | Share of `close` and `related` rows with `score > R` |
| Same-Word Rejection Rate | Informational | Share of `same_word` rows with `score > R` |
| Suggested Threshold | Informational | Lowest threshold from `0.00` to `R`, in steps of `0.01`, with the best macro balanced accuracy, `(Clear Rate + 1 - False Clear Rate) / 2` |
| Guess Latency | Informational | p50 and p95 milliseconds to encode one guess on CPU, after warm-up |
| Load Time, Disk Size | Informational | Seconds to load the model; bytes on disk, or `null` when the path is not a directory |

A board holds the intended target and 4 targets from other topics that are not labeled `close`, `related` or `same_word` for the guess. All models see the same boards.

Each candidate gets a verdict from a paired bootstrap that resamples rows within each language and relation (`src/evaluation/compare.py`). The first matching rule applies:

1. `regression`: in any language, the 95% confidence interval of the difference in Ordering Score or Board Hit Rate lies entirely below 0.
2. `improvement`: the interval for the macro Ordering Score lies entirely above 0.
3. `no_clear_difference`: anything else.

KPI floors are checked for every model, including the baseline, and do not affect the verdict.

### Evaluation Reports (`reports/embedding_evaluation/`)

Each completed run writes `<UTC timestamp>.json` and `<UTC timestamp>.md`, for example `20261227T180000Z.json`. The schema is `EvaluationReport` in `src/evaluation/report.py` (`FORMAT_VERSION = 1`):

- Run: `created_at`, `seed`, `bootstrap_samples`, `match_threshold`, `too_similar_threshold`, `kpi_floors` (`null` when not configured) and `environment`.
- `datasets`: path, SHA-256, rows per relation and `missing_targets` for each language.
- `models`: the baseline first, then each candidate with its KPIs, `suggested_threshold`, `latency`, `load_seconds`, `disk_bytes`, `floors`, `comparison` (`null` for the baseline) and `rows`.
- `rows`: every benchmark row with its score, board scores and `lost_comparisons`, the share of its Ordering Score comparisons that the row loses. The Markdown lists the 10 worst rows per model and language by this value.

Reports name models by `model_name` and contain no absolute local paths. With the same vectors, benchmark and config, only `created_at`, `latency`, `load_seconds` and `environment` can differ between runs.

## Prometheus Metrics Catalog (`src/game/metrics.py`)

Exposed on `GET /metrics` (protected by HTTP Basic Auth) and scraped every `15s` by Prometheus ([`configs/prometheus.yml`](../../configs/prometheus.yml)). Static paths (`/css`, `/js`, `/img`) and `/metrics` itself are excluded from HTTP middleware recording.

| Metric Name | Type | Labels | Cardinality Guardrails |
| --- | --- | --- | --- |
| `http_requests_total` | `Counter` | `method`, `path`, `status_code`, `client_type` | `404` paths collapse to `/unmatched_route`; matched routes use FastAPI route templates (`route.path`) |
| `http_request_duration_seconds` | `Histogram` | `method`, `path`, `status_code`, `client_type` | Same bounded `path` and `client_type` buckets |
| `game_errors_total` | `Counter` | `error_type`, `client_type` | `error_type` is strictly one of `session_not_found`, `invalid_move`, `internal_error` |
| `game_words_submitted_total` | `Counter` | `client_type` | Submitted word text is logged in structured JSON logs, never placed in metric labels |
| `game_duels_total` | `Counter` | `event` | `event` is `created`, `started`, or the `reason` a **Live Duel** ended; never a duel ID or **Seed** |
| `game_perks_total` | `Counter` | `perk`, `payment` | `perk` is one of the three **Perks**, `payment` is `credit` or `points` |

`get_client_type(user_agent)` maps the `User-Agent` header into four fixed buckets: `telegram`, `mobile_browser`, `desktop_browser`, and `unknown`.

## Current Runtime Constraints and Implementation Notes

- **In-memory session store**: `GameManager.games` is a process-local Python dictionary. Restarting the **Game API** drops active **Game Sessions**, and scaling beyond a single Uvicorn worker without sticky routing or external storage would split session state (see [ADR-0005](../adr/0005-in-memory-game-sessions-and-bounded-metrics.md)). Sessions that finish naturally via `game_over=True` remain in `manager.games` until process restart unless `POST /api/game/{session_id}/stop` is invoked.
- **In-memory Live Duels**: `DuelManager` has the same process-local limits. A restart ends running duels, and a second worker would not know them. Unlike solo sessions, ended duels are removed automatically (see [ADR-0007](../adr/0007-live-duels-over-websockets.md)).
- **Retained Telegram localization helper**: `src/telegram_bot/message_manager.py` (`MessageManager`) and `src/telegram_bot/locales/messages.json` remain instantiated in `src/telegram_bot/__main__.py` and covered by unit tests, while the active `/start`, `/help`, and inline query handlers currently emit hardcoded English messages directly.
- **Game Over timer enforcement**: Client-side JavaScript ticks a 1-second display timer down to `0:00`, while authoritative expiration (`get_time_remaining() <= 0`) is enforced server-side on the next **Game API** interaction. In a **Live Duel** the server ends the game by itself when the clock runs out.
