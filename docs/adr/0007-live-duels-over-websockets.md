# ADR-0007: Live Duels over WebSockets with In-Memory State

## Status

Accepted

## Date

2026-12-27

## Context

A **PvP Challenge** lets players compare scores afterwards, but not play against each other in real time. A **Live Duel** needs a common start, live opponent progress, detection of lost connections, and one result that both players trust. [ADR-0002](0002-deterministic-seeded-deck-pvp.md) rejected WebSockets for asynchronous play. Its reasons do not apply to real-time play, and it stays Accepted for **PvP Challenges**.

## Decision

Run **Live Duels** inside the **Game API** process and connect each player with one WebSocket:

- **Mirrored boards**: each player gets their own `WordGame` built from one server-generated **Seed**. The existing rules are reused, and one player's actions never change the other board.
- **The server decides**: one supervisor task per duel runs the countdown, expired clocks, the grace period and removal. Clients only display the last state.
- **Full state in every message**: start, update and reconnect share one code path.
- **Seat tokens**: each player proves their seat with a secret sent in the first message, never in a URL. Players never receive the opponent's words, **Guesses** or the **Seed**.
- **In-memory and bounded**: duels live in `DuelManager`, separate from `GameManager.games`, with a fixed limit and automatic removal. This keeps the single-worker model of [ADR-0005](0005-in-memory-game-sessions-and-bounded-metrics.md).
- **Transport kept apart**: `src/game/duel.py` holds the rules and reaches players through a small `send`/`close` interface. `src/game/duel_socket.py` implements it for WebSockets.

## Consequences

### Positive

- Updates and lost connections are noticed without polling.
- Scoring rules exist once, and the engine is testable without a network.
- A stalled player cannot delay the opponent, because every connection has its own bounded queue.

### Negative and Trade-Offs

- A restart of the **Game API** ends running duels, and only one worker is supported.
- The `game` extra needs the `websockets` package, and the public proxy must forward WebSocket upgrades.
- A silent network loss is noticed only after a failed WebSocket ping, so a forfeit can take longer than the grace period.
- Creating a duel needs no login, so one client could use up the limit.

## Alternatives Considered

- **One shared board**: rejected because it rewards typing speed and connection quality, and needs conflict handling between players.
- **Server-Sent Events with `POST` commands**: rejected because each player would use two channels, which makes order and presence less reliable.
- **Polling**: rejected because of latency and constant load.
- **State in Redis**: rejected because duels last minutes and one process is enough.

## References

- [`src/game/duel.py`](../../src/game/duel.py)
- [`src/game/duel_socket.py`](../../src/game/duel_socket.py)
- [`src/game/static/js/duel.js`](../../src/game/static/js/duel.js)
- [Live Duel reference](../architecture/api-and-data.md#live-duels)
