# Development and Deployment Runbook

This document is the Single Source of Truth (SSOT) for local setup, running services directly or via Docker Compose, offline **Pre-Calculated Embeddings** generation, embedding model evaluation, static asset cache stamping, operational environment configuration, Prometheus monitoring, and disk usage. For CI verification commands see [`AGENTS.md`](../../AGENTS.md); for HTTP schemas and data formats see [API, Data & Metrics Reference](../architecture/api-and-data.md).

## Prerequisites and Dependency Setup

The repository targets **Python 3.13+** and uses `uv` with optional dependency groups defined in [`pyproject.toml`](../../pyproject.toml):

- `game` — FastAPI, Uvicorn, `httpx`, `prometheus-client`, `websockets`
- `embedding` — `sentence-transformers`, pinned `transformers`, FastAPI, Uvicorn (heavy PyTorch extra)
- `telegram` — `python-telegram-bot`, `aiohttp`
- `lint` — `ruff`, `pymarkdownlnt`
- `test` — `pytest`, `pytest-asyncio`, `pytest-cov`
- `e2e` — browser test dependencies (see the [Testing Guide](../testing.md))
- `mutation` — mutation testing tool and the dependencies of the tests it runs (see the [Testing Guide](../testing.md#mutation-testing))

Install dependencies for local development:

```bash
# Fast local development (Game API, Telegram Bot, linting, tests)
uv sync --extra game --extra telegram --extra lint --extra test

# Full stack including local PyTorch / SentenceTransformer weights
uv sync --all-extras
```

Always execute Python tools inside the workspace via `uv run --no-sync ...` (or `uv run --extra <group> ...` when activating a specific extra).

## Running Services Locally (Without Docker)

Start each service in its own terminal from the repository root:

```bash
# 1. Embedding Service (requires local model weights at MODEL_PATH)
MODEL_PATH="models/embeddinggemma300" \
  uv run --extra embedding uvicorn src.embedding_service.main:app --host 0.0.0.0 --port 8000

# 2. Game API and Web UI (uses EMBEDDING_SERVICE_URL, default http://localhost:8000)
uv run --extra game uvicorn src.game.api:app --host 0.0.0.0 --port 8080 --reload

# 3. Telegram Bot (optional; requires a valid BotFather token)
TELEGRAM_BOT_TOKEN="<token>" GAME_URL="http://localhost:8080" \
  uv run --extra telegram python -m src.telegram_bot
```

Note that running `src/game/api.py` directly (`uv run --extra game python -m src.game.api`) defaults to port `8001`, whereas Docker Compose runs Uvicorn on port `8080`.

## Running with Docker Compose

1. Copy [`.env.example`](../../.env.example) to `.env` at the repository root and set required secrets (`TELEGRAM_BOT_TOKEN`, `PROMETHEUS_PASSWORD`, and optionally `HF_TOKEN`).
2. Place the local `google/embeddinggemma-300M` model directory at `models/embeddinggemma300/`.
3. Precompute dictionary embeddings (recommended before startup; see below).
4. Build and start the stack defined in [`docker/docker-compose.yaml`](../../docker/docker-compose.yaml):

```bash
make deploy
```

`make deploy` is also the command for every later deployment. It works in this order and stops at the first error:

1. Build the images.
2. Start the stack in the background and wait until all services are running and the **Embedding Service** is healthy.
3. Remove untagged images and build cache that was not used for 24 hours, then print Docker's disk usage.

If a step fails, nothing is removed. Only the **Embedding Service** has a health check, so a **Telegram Bot** that crashes shortly after starting can go unnoticed. Check the services and their logs with:

```bash
docker compose -f docker/docker-compose.yaml ps
docker compose -f docker/docker-compose.yaml logs --tail 50
```

Running Compose directly still works, but skips the cleanup.

**What gets installed**: each image installs the locked versions of its one runtime extra (`embedding`, `game` or `telegram`). The `lint`, `test`, `e2e` and `mutation` extras never reach the server. The server itself needs only Git, Make and Docker with Compose, so do not run `uv sync` there.

**No automatic restart**: no service sets a Compose `restart` policy. After a server reboot or a crash, start the stack again with `docker compose -f docker/docker-compose.yaml up -d`.

**Rollback**: check out the previous commit and run `make deploy` again. The old images are already removed, but the dependency layer is reused if the dependencies did not change and it is still in the build cache.

Exposed host endpoints under the default Compose file:

- **Web UI & Game API**: `http://localhost:80` (container port `8080`)
- **Embedding Service**: `http://localhost:8000` (container port `8000`, Docker `HEALTHCHECK` on `GET /health`)
- **Prometheus UI**: `http://127.0.0.1:9090` (loopback-only bind)
- **Telegram Bot**: outbound long-polling only (no exposed ports)

## Live Duel Requirements

**Live Duels** use a WebSocket on the same port as the rest of the **Game API**. Limits and close codes are in the [API reference](../architecture/api-and-data.md#live-duels).

- **Proxy**: the HTTPS proxy in front of the **Game API** is not part of this repository. It must forward WebSocket upgrades for `/api/duel/` (HTTP/1.1 with the `Upgrade` and `Connection` headers). Its idle timeout must be longer than Uvicorn's 20-second ping interval. If it blocks upgrades, solo play still works, but every duel stays on "Connecting…".
- **One worker**: run Uvicorn with a single worker. Players on different workers would not find each other.
- **Restarts**: a restart or deployment ends every running duel.
- **WebSocket package**: Uvicorn refuses WebSocket connections unless `websockets` is installed. It is part of the `game` extra. After building the image, check it:

```bash
docker compose -f docker/docker-compose.yaml run --rm --no-deps game-app \
  .venv/bin/python -c "import websockets; print(websockets.__version__)"
```

After each deployment, play one **Live Duel** through the public HTTPS address.

## Offline Pre-Calculated Embeddings Workflow

**Pre-Calculated Embeddings** eliminate CPU inference for known **Dictionary** words during gameplay. Model and dictionary paths are controlled by [`configs/config.yaml`](../../configs/config.yaml).

### Generating Artifacts

Run this on a development machine, not on the server. It installs PyTorch into a local `.venv`, which would take up space next to the copy in the image. Run the CLI directly or via the `Makefile` shortcut:

```bash
# Using the Makefile target (uses MODEL_PATH env var or config model_name)
make precompute-embeddings

# Explicit local model path and options
uv run --extra embedding python scripts/precompute_embeddings.py \
  --model-path models/embeddinggemma300 \
  --batch-size 64
```

Key CLI flags in `scripts/precompute_embeddings.py`:

| Flag | Default | Purpose |
| --- | --- | --- |
| `--config` | `configs/config.yaml` | Path to YAML configuration file |
| `--output-dir` | `data.embeddings_path` (`data/processed/embeddings`) | Override destination directory for `<lang>.meta.json` and `<lang>.f32` |
| `--model-path` | `MODEL_PATH` env var or `embeddings.model_name` | Local `SentenceTransformer` model directory (`local_files_only=True`) |
| `--lang` | All configured languages | Repeatable or comma-separated subset (for example `--lang en,de`) |
| `--batch-size` | `64` | Number of words per `model.encode()` batch |
| `--force` | `false` | Recompute even when the existing artifact matches the source CSV `dict_sha256` |

Then copy the artifacts to the server and restart the **Embedding Service**. Both machines need the same **Dictionary** files, or the artifacts count as stale.

```bash
# On the development machine, from the repository root
rsync -av data/processed/embeddings/ <server>:<repository>/data/processed/embeddings/

# On the server
docker compose -f docker/docker-compose.yaml restart embedding-service
```

### Freshness and Failure Modes

- **Idempotency**: When `--force` is omitted, languages whose existing artifact passes validation and matches `dict_sha256`, `model_name`, `embedding_dim`, `dtype`, and `normalized` are skipped without loading the model.
- **Atomicity**: Each language writes sibling temporary files with `os.fsync()` and swaps them via `Path.replace()` (`.f32` then `.meta.json`).
- **Startup strictness**: At **Embedding Service** startup, corrupt or schema-mismatched artifacts always raise `RuntimeError` (fail-fast). Missing or stale (`dict_sha256` mismatch) artifacts log a structured JSON warning and fall back to live CPU inference unless `REQUIRE_PRECOMPUTED_EMBEDDINGS=true`, which turns missing or stale artifacts into a startup `RuntimeError`.

## Evaluating Embedding Models

Run an evaluation before changing the configured embedding model. It scores the current model (the *baseline*) and any candidates on the **Embedding Benchmark**. KPIs, verdicts and file formats are defined in [API, Data & Metrics Reference](../architecture/api-and-data.md#evaluation-kpis).

Automated tests use fake encoders, so they prove that the pipeline is correct but say nothing about a real model. Only a run with local weights does.

### Running an Evaluation

1. Accept the model's license if it has one, and download its weights to a directory under `models/`. The tool never downloads a model.
2. Add the candidate under `embedding_evaluation.candidates` in [`configs/config.yaml`](../../configs/config.yaml). The file holds a commented example. With no candidates, the report covers the baseline only.
3. Run:

```bash
MODEL_PATH="models/embeddinggemma300" make evaluate-embeddings

# Or call the script directly to pass options
uv run --extra embedding python scripts/evaluate_embeddings.py \
  --baseline-path models/embeddinggemma300 \
  --candidate org/model
```

| Flag | Default | Purpose |
| --- | --- | --- |
| `--config` | `configs/config.yaml` | Path to YAML configuration file |
| `--baseline-path` | `MODEL_PATH` env var or `embeddings.model_name` | Local directory of the configured model |
| `--candidate` | All configured candidates | Evaluate only this `model_name` (repeatable) |
| `--output-dir` | `embedding_evaluation.output_dir` | Override the report directory |
| `--fail-on-regression` | `false` | Turn a regression or a missed KPI floor into exit code `1` |

| Exit code | Meaning |
| --- | --- |
| `0` | Run completed |
| `1` | `--fail-on-regression` is set, and a candidate regressed or any model missed a floor |
| `2` | Invalid input or a model failure; no report is written |

`make` reports any failure as its own exit code `2`, so scripts should call the Python command.

Models are judged as drop-in replacements, without prompts or prefixes. A model that needs a prompt would first need a change in the **Embedding Service**.

### Reading a Report

1. Start with the verdict and the **Ordering Score** in the first table. `no_clear_difference` is common for similar models: the benchmark is small, so it cannot separate them.
2. Look at the KPIs by language. A gain in one language can hide a loss in another.
3. Compare the balanced accuracy at the current and the suggested threshold. The second one is optimistic, because the threshold is chosen on the same rows.
4. Read the worst-scored rows. If a label is wrong, correct the benchmark in a pull request and run again. Do not change labels to favor a model.
5. Check latency, load time and disk size. They are only comparable within one run on an otherwise idle machine.

Commit both report files when they support a decision.

### Switching the Model

1. Commit the evaluation report that supports the switch.
2. Change `model_name` and `dimension` under `embeddings` in [`configs/config.yaml`](../../configs/config.yaml), and remove the model from `candidates`.
3. Point `MODEL_PATH` at the new weights. For Docker Compose, also change the model mount in [`docker/docker-compose.yaml`](../../docker/docker-compose.yaml).
4. Review the match threshold in `src/game/rules.py` against the Suggested Threshold. An `improvement` verdict does not mean that the model works at the current value. A change alters gameplay and needs its own review.
5. Run `make precompute-embeddings` and [copy the result to the server](#generating-artifacts). Existing **Pre-Calculated Embeddings** belong to the old model, and the **Embedding Service** refuses to start with them.
6. Run `make deploy`, because the **Embedding Service** image contains `configs/`. Then check `GET /health`.

## Static Asset Cache Stamping and Cache Headers

To avoid stale CSS/JS in browsers and Telegram WebViews without introducing a JS bundler, `scripts/stamp_cache.py` hashes `theme.css`, `style.css`, `theme.js`, `app.js`, `duel.js`, and `translations.js` (first 8 hex characters of MD5) and updates their `?h=<hash>` query strings in `src/game/static/index.html`.

- Runs automatically during `docker/game.Dockerfile` build and inside the **Game API** FastAPI `lifespan` on startup/reload.
- Can also be run manually after editing static assets:

```bash
uv run --no-sync python scripts/stamp_cache.py
```

To change colors or fonts, follow the [Theme Guide](../theme.md).

`cache_control_middleware` in `src/game/api.py` enforces two complementary caching rules:

- **HTML routes** (`/` and `*.html`): `Cache-Control: no-cache, no-store, must-revalidate` and `Pragma: no-cache` so clients always fetch the latest hashed asset URLs.
- **Hashed static assets** (requests containing `?h=`): `Cache-Control: public, max-age=31536000, immutable`.

## Environment Variables Reference

The authoritative template and defaults live in [`.env.example`](../../.env.example). The table below summarizes operational usage across services without duplicating `.env.example` values:

| Variable | Consumed By | Operational Purpose |
| --- | --- | --- |
| `MODEL_PATH` | **Embedding Service**, `scripts/precompute_embeddings.py`, `scripts/evaluate_embeddings.py` (baseline) | Local filesystem path to `google/embeddinggemma-300M` weights (`local_files_only=True`) |
| `CONFIG_PATH` | **Embedding Service** | Optional override for `configs/config.yaml` path |
| `EMBEDDINGS_PATH` | **Embedding Service** | Directory containing paired `<lang>.meta.json` and `<lang>.f32` artifacts |
| `REQUIRE_PRECOMPUTED_EMBEDDINGS` | **Embedding Service** | Set `true`/`1` to fail startup on missing or stale artifacts instead of falling back |
| `EMBEDDING_SERVICE_URL` | **Game API** | Base URL for `EmbeddingClient` (default `http://localhost:8000`; Compose uses `http://embedding-service:8000`) |
| `GAME_URL` | **Telegram Bot** | Public HTTPS URL opened by Telegram WebApp buttons (with optional `?seed=&lang=`) |
| `TELEGRAM_BOT_TOKEN` | **Telegram Bot** | BotFather API token; required to start the bot |
| `PROMETHEUS_USER` / `PROMETHEUS_PASSWORD` | **Game API**, Prometheus container | HTTP Basic Auth credentials protecting `GET /metrics` (Compose entrypoint writes `PROMETHEUS_PASSWORD` to `/prometheus/prom_password`) |
| `HF_TOKEN` / `DOMAIN_NAME` | Deployment / model download | External deployment settings reserved in `.env.example` |

## Monitoring and Health Checks

- **Game API liveness**: `curl -f http://localhost:80/api/health` (returns `{"status": "ok"}`).
- **Embedding Service readiness**: `curl -f http://localhost:8000/health` (runs a live `model.encode(["test"])` check and returns `200` or `503`).
- **Authenticated metrics scrape**:

```bash
curl -u "${PROMETHEUS_USER}:${PROMETHEUS_PASSWORD}" http://localhost:80/metrics
```

- **Prometheus UI**: open `http://127.0.0.1:9090` on the Docker host (or via SSH port forwarding) to inspect scrape target health (`game-app:8080`, configured in [`configs/prometheus.yml`](../../configs/prometheus.yml)) and query `http_requests_total`, `http_request_duration_seconds`, `game_words_submitted_total`, `game_errors_total`, `game_duels_total`, and `game_perks_total`.

## Disk Usage

The server has a 40 GB SSD. The reasons for the limits are in [ADR-0008](../adr/0008-bounded-disk-usage-on-a-single-server.md).

### What Uses Space

Start with an overview:

```bash
df -h /
docker system df
```

| Item | Measure | Limit or cleanup |
| --- | --- | --- |
| Container logs | `sudo du -sh /var/lib/docker/containers` | At most 50 MB per container, 200 MB in total, set in `docker/docker-compose.yaml` |
| Prometheus data | `docker system df -v` (volume `prometheus_data`) | 15 days or 1 GB, whichever comes first, set in `docker/docker-compose.yaml` |
| Images | `docker image ls` | `make deploy` removes replaced images |
| Build cache | `docker builder du` | `make deploy` removes what was not used for 24 hours. To remove all of it: `docker builder prune -af` |
| System logs | `journalctl --disk-usage` | Set `SystemMaxUse=200M` in `/etc/systemd/journald.conf`, then `sudo systemctl restart systemd-journald` |
| Reverse proxy logs | `sudo du -sh /var/log/*` | Check that `logrotate` or the proxy itself rotates them |
| Leftover Python environment | `du -sh .venv` | Not needed on the server: `rm -rf .venv` |
| `uv` cache | `du -sh ~/.cache/uv` | Not needed on the server: `uv cache clean` |
| Model files | `du -sh models/* models/*/.git` | Delete evaluated candidates that are no longer needed, and a `.git` directory inside a model folder. Keep the files of the model in use |

**Never run** `docker compose down -v` or `docker system prune --volumes`. Both can delete the Prometheus history.

### First Deployment with These Limits

1. Record the output of `df -h /` and `docker system df`.
2. Save old container logs if you still need them. The first deployment recreates every container, which **permanently deletes its current logs** and ends running **Live Duels**.
3. If the disk is nearly full, make room for a complete new set of images. Neither command affects running containers:

```bash
docker image prune -f
docker builder prune -af
```

4. Run `make deploy`.
5. Check `GET /health` of the **Embedding Service** and play one game in each language, because its image now installs the locked package versions.
6. Record both outputs again and compare.

After the next change that only touches code, the build output should show the dependency step as `CACHED`.

## Routine Maintenance Commands

- **Format, lint, and Markdown scan**: `make precommit` (runs `precommit.sh`: `ruff format`, `ruff check --fix`, `pymarkdown scan .`).
- **Clean local caches**: `make clean`.
- **Full CI verification checks**: see [`AGENTS.md`](../../AGENTS.md).
