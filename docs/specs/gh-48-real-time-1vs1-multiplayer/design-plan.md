---
work_item: gh-48
issue_url: https://github.com/fortis3000/word_game/issues/48
artifact: design_plan
created_at: "2026-12-27T16:58:30Z"
---

# Design Plan: Real-Time 1vs1 Live Duel (`gh-48`)

This plan covers structure and wire contract. Required behavior is defined in the [Outcome Spec](outcome-spec.md) and is not repeated here.

## Deliverable & Structural Map

### Component Flow

```mermaid
flowchart LR
    A["Player A (duel.js)"] <-->|"WebSocket"| R["Duel routes (api.py)"]
    B["Player B (duel.js)"] <-->|"WebSocket"| R
    R --> DM["DuelManager (duel.py)"]
    DM --> D["Duel: seed, lang, status, supervisor task"]
    D --> GA["Seat A: WordGame + WordManager"]
    D --> GB["Seat B: WordGame + WordManager"]
    GA --> EC["Shared EmbeddingClient"]
    GB --> EC
    EC -->|"POST /v1/get_similarity"| ES["Embedding Service"]
```

### Duel Lifecycle

```mermaid
stateDiagram-v2
    [*] --> waiting: create
    waiting --> countdown: both seats connected
    waiting --> finished: leave (cancelled) or 10 min (expired)
    countdown --> active: 3 s elapsed, deal both boards
    countdown --> finished: leave (cancelled)
    active --> finished: both done (score)
    active --> finished: leave or grace over (forfeit or abandoned)
    finished --> [*]: evicted
```

### HTTP and WebSocket Contract

| Method | Path | Success | Errors |
| --- | --- | --- | --- |
| `POST` | `/api/duel?lang=en` | `{duel_id, player_token}` | `400` unsupported language, `503` at capacity |
| `GET` | `/api/duel/{duel_id}` | `{status, lang, joinable}`; no side effects | `404` |
| `POST` | `/api/duel/{duel_id}/join` | `{player_token}` | `404`, `409` seat taken or duel no longer waiting |
| `WS` | `/api/duel/{duel_id}/ws` | See messages below | Close codes below |

`duel_id` is `secrets.token_hex(8)` and `player_token` is `secrets.token_urlsafe(32)`, compared with `secrets.compare_digest`. The **Seed** comes from `secrets` and is unrelated to `duel_id`.

**Client messages** (JSON text; `id` is a client-chosen integer):

| Message | Meaning |
| --- | --- |
| `{"type": "hello", "token": "..."}` | Must be the first message, within 5 seconds |
| `{"type": "guess", "id": 1, "word": "..."}` | Submit a **Guess** |
| `{"type": "shuffle", "id": 2}` | **Shuffle** own board |
| `{"type": "leave"}` | Deliberately leave |

**Server messages**:

- `state` is always a complete view for that player, so reconnecting needs no replay:
  - `status`, `lang`, `countdown_remaining`, and `reply_to` (the command `id` it answers, or `null`).
  - `you`: `finished` and `game`, which is the existing `GameState` or `null` before the start. Round fields (`removed_words`, `added_words`, `similarities`, `round_score`) are filled only when `reply_to` is set.
  - `opponent`: `joined`, `connected`, `finished`, `total_score`, `lives`, `time_remaining`.
  - `result`: `null`, or `outcome` (`win`, `loss`, `draw`, `none`), `reason` (`score`, `forfeit`, `abandoned`, `cancelled`, `expired`), `your_score`, `opponent_score`.
- `error` carries `reply_to` and a fixed `code`: `too_similar`, `not_enough_score`, `not_active`, `bad_message`, `internal_error`.

**Close codes**: `4401` missing or wrong token, `4404` unknown duel, `4409` replaced by a newer connection. The client does not reconnect after any of these. Accept the socket before closing it; otherwise browsers see a failed handshake and not the code.

### File-by-File Deliverable Map

| Path | Action | Responsibility |
| --- | --- | --- |
| `src/game/duel.py` | Create | `DuelConfig` (all timing and capacity constants), `Duel`, `DuelManager`, and message models. No FastAPI import; talks to connections through a small send/close interface. |
| `src/game/main.py` | Modify | Add a read-only `WordGame.get_state() -> GameState`. No rule changes. |
| `src/game/api.py` | Modify | Create `DuelManager` in `lifespan` and shut it down there. Add the four routes with `@app.` decorators, so the docs route check sees them. |
| `src/game/metrics.py` | Modify | Add `game_duels_total{event}`, where `event` is `created`, `started`, or one of the five `reason` values. Reuse `game_words_submitted_total` and the existing `game_errors_total` types. |
| `src/game/static/js/duel.js` | Create | Connection, reconnect with backoff, duel screens, and sharing. Reuses `showScreen`, `updateUI`, `getText`, and `isValidInput`. |
| `src/game/static/js/app.js` | Modify | Route submit, **Shuffle**, and quit to the duel when one is running. Check `?duel=` before the `?lang=` auto-start. |
| `src/game/static/index.html`, `css/style.css`, `js/translations.js` | Modify | New screens, opponent strip, and strings in three languages. |
| `scripts/stamp_cache.py` | Modify | Register `duel.js` for `?h=` stamping. |
| `pyproject.toml`, `uv.lock` | Modify | Add `websockets` to the `game` extra and regenerate the lock with `uv lock`. |
| `tests/game/test_duel.py`, `tests/game/test_duel_api.py` | Create | Engine tests, and route and WebSocket tests. |
| `tests/game/test_translations.py` | Create | Key parity across languages. |
| `tests/docs/test_docs_integrity.py` | Modify | Include `websocket` decorators in the route check. |

### Documentation Updates

| Path | Update |
| --- | --- |
| `docs/architecture/c4.md` | L1 player description; L2 WebSocket link between Web UI and **Game API**; L3 `DuelManager` and `duel.js` components |
| `docs/architecture/business-process.md` | New Process 4: **Live Duel**, including invite, play, disconnect, and result paths |
| `docs/architecture/call-diagrams.md` | New sequences: create, join, and synchronized start; live **Guess** with opponent update; disconnect and reconnect |
| `docs/architecture/api-and-data.md` | Routes, messages, close codes, constants, metric, and in-memory limits. Becomes the SSOT for the contract above. |
| `docs/operations/development-and-deployment.md` | Proxy must forward WebSocket upgrades; a restart ends running duels; single worker required |
| `docs/adr/0006-*.md`, `docs/adr/README.md` | New decision and index row |
| `docs/README.md`, `docs/specs/README.md`, `README.md` | ADR range, spec index row, one-line feature mention |
| `GLOSSARY.md`, `AGENTS.md`, `CODING_STANDARDS.md` | Updates proposed in the Outcome Spec |

## Key Trade-Offs & Decisions

1. **Mirrored boards, not one shared board**:
   - *Rationale*: Reuses `WordManager` and its seeded **Deck** unchanged, and a player's result depends on their own play. No cross-player conflict handling is needed.
   - *Trade-off*: Players interact only through visible progress. Choosing a shared board at sign-off would invalidate this plan's engine design.
2. **WebSocket, not Server-Sent Events or polling**:
   - *Rationale*: One ordered, two-way channel carries commands, updates, and presence. Disconnect detection, which the forfeit rule needs, comes with it.
   - *Trade-off*: Adds the `websockets` dependency and requires proxy support. Server-Sent Events with `POST` commands would avoid the dependency but split each player across two channels and make presence less reliable.
3. **In-memory state in the existing Game API process**:
   - *Rationale*: Duels last minutes, and this matches ADR-0005. Redis would add a service without a current scaling need.
   - *Trade-off*: Deployments end running duels, and only one worker is supported.
4. **Full state in every message, not incremental events**:
   - *Rationale*: Payloads are tiny, and start, update, and reconnect share one code path.
   - *Trade-off*: The client must compare `current_words` and re-render its board only when they change.
5. **Token in the first message, not in the URL**:
   - *Rationale*: Browsers cannot set WebSocket headers, and URLs end up in access logs.
   - *Trade-off*: Needs a short handshake timeout.
6. **Seat token in `localStorage`, keyed by duel ID**:
   - *Rationale*: Survives reloads and Mini App restarts, and stops creators from joining themselves by accident. Remove entries when a duel ends or is unknown.
   - *Trade-off*: Testing both seats on one machine needs two browser profiles or a private window.
7. **Separate `duel.js`**:
   - *Rationale*: `app.js` already holds the whole solo flow. A second plain script keeps the buildless approach of ADR-0003.
   - *Trade-off*: One more asset to register for cache stamping.

## Dependencies & Risk Notes

### Engine Pitfalls

- **Misaligned scores**: `WordGame.play_round` awaits the **Embedding Service** and then pairs the scores with the *current* board. A **Shuffle** or second **Guess** in between would score the wrong words. Hold one `asyncio.Lock` per seat around each command. A per-connection loop is not enough, because a replaced connection may still have a command in flight.
- **Starting clocks**: `WordManager.init_game` deals and starts the clock together. Call it for both seats back to back, with no `await` between, when the countdown ends. Do not create boards earlier.
- **Time running out**: Solo play only notices on the next request. Each duel needs one supervisor task that sleeps until its next deadline and recalculates after every change, since **Bonus Time** moves the deadline.
- **Frozen results**: Copy the final score when a seat finishes. Ignore the outcome of any command that completes later.
- **Slow receivers**: Give each connection a bounded outgoing queue and its own writer task. If the queue fills up, close the connection and let the client reconnect.
- **Supervisor errors**: Log unexpected exceptions and end the duel as `abandoned`, so no duel is left running or stuck in memory. Cancel all supervisors on shutdown.
- **Half-open connections**: Uvicorn's default ping settings detect a dead peer after some delay. The 30-second grace period starts at detection, so a silent network loss takes longer than 30 seconds to become a forfeit.

### Testing

- Keep most coverage in `test_duel.py` with fake connections and a short `DuelConfig`.
- Two WebSocket clients must share one event loop. Use `with TestClient(app) as client:`; without the context manager, each connection gets its own loop and shared `asyncio` objects break.
- That context manager runs `lifespan`. Patch `GameManager`, `EmbeddingClient`, and `stamp_cache.main` in those tests: `data/dicts/` is not in Git, so it is missing in CI, and stamping rewrites `index.html` in the working tree.

### Environment and Operations

- **Lockfile**: `uv lock` and the following sync need access to PyPI. If `execute` has no network, escalate instead of editing `uv.lock` by hand.
- **Game image**: CI does not build `docker/game.Dockerfile`. Build it once by hand to confirm that `websockets` is installed.
- **Proxy**: The public HTTPS proxy is outside this repository. If it blocks WebSocket upgrades, **Live Duels** fail in production while solo play still works.
- **Telegram sharing**: Use `openTelegramLink` with Telegram's share URL, and not `switchInlineQuery`, which hands over to the bot's inline mode. Older Telegram clients may close the Mini App when sharing; the stored seat token lets the creator return through their own link.
- **Unauthenticated creation**: Anyone can create duels, so an abuser could fill the 500 slots. This is accepted for the first version, as solo sessions have no limit at all.
