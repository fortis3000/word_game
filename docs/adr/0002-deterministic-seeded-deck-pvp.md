# ADR-0002: Stateless PvP Challenges via Deterministic Seeded Decks

## Status

Accepted

## Date

2026-12-27

## Context

Players want to compete against friends in a **PvP Challenge** across Telegram chats and Web browsers, facing the exact same sequence of **Target Words** and refills to compare scores fairly. Maintaining synchronized multiplayer lobbies, WebSocket connections, or a shared match database would add substantial infrastructure and operational complexity for an asynchronous turn-independent word game.

## Decision

Implement **PvP Challenges** statelessly by seeding a deterministic **Deck** per **Game Session** and passing the **Seed** and language code through URL and Telegram deep-link parameters:

- `WordManager.init_game(seed)` creates an isolated `random.Random(seed)` instance, sorts all dictionary word IDs, shuffles them deterministically into `self.deck`, and deals initial **Target Words** and refills sequentially from the front of the **Deck**.
- **Telegram Bot** inline queries generate an 8-character UUID **Seed** and construct deep links (`https://t.me/<bot>?start=<seed>_<lang>` for new challenges, and `https://t.me/<bot>?start=<seed>` when sharing scores).
- `/start` forwards the **Seed** and language to the Web App URL (`?seed=<seed>&lang=<lang>`), and `src/game/static/js/app.js` detects `?lang=` to auto-start the seeded **Game Session** via `POST /api/game/start?lang=<lang>&seed=<seed>`.

## Consequences

### Positive

- **Zero shared multiplayer state**: No database, lobby registry, or WebSocket broker is required to guarantee fair identical **Deck** draws across players.
- **Asynchronous play**: Friends can accept a challenge hours later from a Telegram chat message or shared link and still receive the exact same words.
- **Deterministic testability**: Unit and integration tests (`tests/game/test_pvp.py`) can assert exact word-sequence reproducibility for any given **Seed**.

### Negative and Trade-Offs

- **No server-side leaderboard or anti-cheat verification**: Shared scores are transmitted through Telegram inline queries (`score <score> <seed>`) rather than persisted on the server.
- **Dictionary stability dependency**: Modifying or reordering a language **Dictionary** CSV changes the deterministic **Deck** produced for historical **Seeds**.

## Alternatives Considered

- **Stateful multiplayer rooms with WebSockets and a database**: Rejected as disproportionate infrastructure overhead for asynchronous score comparison.
- **Server-generated challenge tokens stored in Redis/Postgres**: Rejected to avoid introducing stateful external storage dependencies for challenge links.

## References

- [`src/game/main.py`](../../src/game/main.py)
- [`src/telegram_bot/__main__.py`](../../src/telegram_bot/__main__.py)
- [`src/game/static/js/app.js`](../../src/game/static/js/app.js)
- [Business Process Diagrams (BPMN)](../architecture/business-process.md)
