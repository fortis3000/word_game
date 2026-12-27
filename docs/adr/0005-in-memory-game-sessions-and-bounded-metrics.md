# ADR-0005: In-Memory Game Sessions and Bounded-Cardinality Prometheus Metrics

## Status

Accepted

## Date

2026-12-27

## Context

Each active **Game Session** is short-lived (120-second base clock plus **Bonus Time**) and holds lightweight Python state (`WordManager` sets, score, **Lives**, and timer timestamps). At the same time, operators need production visibility into HTTP latency, request volume, word submissions, and game errors without exposing an unauthenticated metrics endpoint or risking Prometheus time-series cardinality explosions from arbitrary player input or 404 scanner URLs.

## Decision

Keep active **Game Sessions** in a process-local dictionary inside the **Game API** and expose bounded-cardinality Prometheus metrics behind HTTP Basic Auth:

- **Process-local session store**: `GameManager.games: dict[str, WordGame]` stores active sessions keyed by UUIDv4 `session_id` in memory for a single Uvicorn worker; explicit quit (`POST /api/game/{session_id}/stop`) deletes the entry.
- **Bounded Prometheus labels (`src/game/metrics.py`, `src/game/api.py`)**:
  - Collapse all `404` responses to `path="/unmatched_route"` and use FastAPI route templates (`route.path`) for matched routes.
  - Bucket `User-Agent` headers into four fixed `client_type` values (`telegram`, `mobile_browser`, `desktop_browser`, `unknown`) rather than recording raw user agents or PII.
  - Record submitted **Guesses** in structured JSON logs (`src/utils/logger.py`), never in Prometheus labels; restrict `game_errors_total.error_type` to `session_not_found`, `invalid_move`, and `internal_error`.
  - Exclude `/metrics`, `/css`, `/js`, and `/img` from HTTP middleware metric recording.
- **Protected scrape endpoint**: Guard `GET /metrics` (`include_in_schema=False`) with constant-time HTTP Basic Auth (`secrets.compare_digest`) using `PROMETHEUS_USER` and `PROMETHEUS_PASSWORD`, scraped internally by Prometheus over `word-game-net` while binding Prometheus UI to `127.0.0.1:9090`.

## Consequences

### Positive

- **Minimal operational footprint**: No Redis or database service is required to run the game stack, and session operations execute in microseconds in memory.
- **Safe, low-cost observability**: Bounded label domains prevent memory exhaustion in Prometheus even under web-scanner 404 traffic or high word submission volume.
- **Protected metrics surface**: Basic Auth plus loopback-only Prometheus UI binding keeps operational metrics off the public internet.

### Negative and Trade-Offs

- **Non-persistent, single-worker sessions**: Restarting `game-app` drops in-progress games, and horizontal scaling requires sticky routing or migrating `GameManager.games` to an external store in a future ADR.
- **No automatic TTL eviction**: Sessions that reach `game_over=True` without calling `/stop` remain in `GameManager.games` until container restart.

## Alternatives Considered

- **Store Game Sessions in Redis**: Rejected for current single-node traffic because serializing `random.Random` state and maintaining a Redis container adds operational overhead without immediate scaling demand.
- **Unauthenticated `/metrics` or per-word Prometheus labels**: Rejected due to information exposure and unbounded Prometheus cardinality risks.

## References

- [`src/game/api.py`](../../src/game/api.py)
- [`src/game/metrics.py`](../../src/game/metrics.py)
- [`configs/prometheus.yml`](../../configs/prometheus.yml)
- [`docker/docker-compose.yaml`](../../docker/docker-compose.yaml)
- [API, Data, and Metrics Reference](../architecture/api-and-data.md)
