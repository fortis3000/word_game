# ADR-0009: Timed, Server-Owned Perk Effects Between Players

## Status

Accepted

## Date

2026-12-28

## Context

[ADR-0007](0007-live-duels-over-websockets.md) states that one player's actions never change the other board. A **Perk** lets a player hinder the opponent for a few seconds, so the two **Game Sessions** of a **Live Duel** are no longer fully independent. The effects must be fair, must survive reloads, and must not look like a bug.

## Decision

Treat every effect as state of the affected player, owned by the server and limited in time:

- **Narrowed isolation**: a **Perk** may restrict what the opponent can do for a while. It still never changes their words, score, **Lives**, clock or **Deck** order. The rest of ADR-0007 is unchanged, and it stays Accepted.
- **Time decides**: an effect is stored as its scheduled end and compared with the current time on every command. The supervisor of the duel only announces the end. Clients display countdowns but end nothing.
- **One step, no foreign lock**: payment and effect happen without awaiting, and never wait for the lock of the opponent's seat. A **Guess** that is already being scored is completed as if the effect were not there.
- **State and messages are separate**: running effects are part of every `state` message, so reconnecting needs no replay. The announcement of a use is sent once, to both players.
- **Nothing useful leaks**: the user of a **Perk** learns neither the blocked word, nor whether a **Shuffle** ended the block early, nor the opponent's **Gold Words** and **Perk Credits**.
- **Gold by position**: **Gold Words** are chosen by their position in the **Deck**, which both players share. No random draw is added.

## Consequences

### Positive

- Effects cannot be shortened by reloading, and end on time without client traffic.
- A slow **Embedding Service** response for one player never delays the other player's **Perk**.
- The rules live in `src/game/perks.py` and take the time as an argument, so they are testable without timers.

### Negative and Trade-Offs

- A **Guess** submitted just before a Knock-Out still counts, which can surprise its user.
- During a Knock-Out only the Web UI covers the words. A modified client could still read its own words.
- A player who is offline when a **Perk** is used misses the announcement and sees only the running effect.
- A player who counts dealt words can predict the next **Gold Word**. The opponent can do the same.

## Alternatives Considered

- **Client-side timers for effects**: rejected because a reload or a modified client could end an effect.
- **Changing the opponent's board, for example by removing a word**: rejected because it breaks the common **Deck** and conflicts with a **Guess** being scored for that board.
- **Queueing effects behind the opponent's running Guess**: rejected because a slow request could delay an effect by seconds.
- **Random Gold Words per player**: rejected because luck would decide who gets more **Perk Credits**.

## References

- [`src/game/perks.py`](../../src/game/perks.py)
- [`src/game/duel.py`](../../src/game/duel.py)
- [`src/game/static/js/duel.js`](../../src/game/static/js/duel.js)
- [Perk reference](../architecture/api-and-data.md#perks)
