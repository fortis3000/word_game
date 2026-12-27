---
work_item: gh-48
issue_url: https://github.com/fortis3000/word_game/issues/48
artifact: outcome_spec
created_at: "2026-12-27T16:58:30Z"
---

# Outcome Spec: Real-Time 1vs1 Live Duel (`gh-48`)

## Goal & Context

Today a **PvP Challenge** only lets two players run separate **Game Sessions** on the same **Seed** and compare final scores afterwards. This work adds a **Live Duel**: two players start at the same moment, play the same words, watch each other's progress as it happens, and get one server-decided result. Solo play and the existing **PvP Challenge** keep working exactly as they do now.

**Live Duel** is a proposed glossary term (see [Proposed Constitution Updates](#proposed-constitution-updates)). The internal structure and wire contract are in the [Design Plan](design-plan.md).

## Desired Outcomes & Invariants

### Fair Play

1. **Same words for both players**: The server generates one **Seed** and one language per **Live Duel** and gives each player their own **Game Session** built from them. Both start with the same 5 **Target Words**, and at any moment the words dealt to either player are a prefix of the same **Deck** order. This holds whatever either player guesses, misses, or **Shuffles**. One player's actions never change the other player's board.
2. **Same start**: Play starts only after both players are connected and a 3-second server-run countdown has ended. Both boards are dealt and both clocks started in one server step. No **Target Word** is sent to either player before that.
3. **Existing rules apply**: **Similarity Score** thresholds, scoring, **Lives**, **Bonus Time**, and **Shuffle** cost are the existing `WordManager` / `WordGame` rules, reused rather than copied. A **Guess** is trimmed, lowercased, and limited to 1–100 characters, as in solo play.
4. **No pausing**: A player's clock cannot be paused. Opening How to Play during a **Live Duel** leaves the clock running, and the solo `/api/game/{session_id}/*` endpoints cannot reach a **Live Duel** session.
5. **Nothing useful leaks**: A player's client never receives the opponent's **Target Words** or **Guesses**, or the **Seed**. (The boards match, so any of these would let a player copy or preview answers.)

### Live Experience

1. **Live opponent progress**: Each player continuously sees the opponent's score, **Lives**, remaining time, and whether they are connected or finished. Changes are pushed by the server without polling and appear within 1 second under normal network conditions.
2. **The opponent never interrupts typing**: An opponent update must not clear the input, move focus, or re-animate the player's own board.
3. **Independent processing**: One player's commands are processed one at a time, in order. A slow **Guess** or a stalled connection on one side never delays the other side.
4. **Failures cost nothing**: If the **Embedding Service** fails, the **Guess** is rejected with a generic error and score, **Lives**, and board stay unchanged. Internal error text is never sent to the client.

### Joining

1. **Invite link**: A player picks a language, creates a **Live Duel**, and gets a link of the form `/?duel=` followed by the duel ID. The waiting screen always shows the link and offers a share or copy action.
2. **Opening a link is harmless**: Loading the link takes no seat; the second player must press Join. This stops chat link-preview crawlers from using up the invitation.
3. **Exactly two players**: The first successful Join takes the second seat. Any later attempt is refused with a clear message, including when two arrive together. If the creator opens their own link in the same browser, they return to their own seat.
4. **Sharing does not kill the duel**: The creator may lose their connection while waiting, for example when switching to a chat app to send the link. The invitation stays valid for 10 minutes from creation, then expires.

### Ending

1. **The server decides**: Each player finishes when their **Game Session** is over (no **Lives**, no time, or no words left). The server detects time running out by itself, without waiting for another request. The final score is frozen at that point.
2. **Result**: The **Live Duel** ends when both players have finished. The higher final score wins and equal scores are a draw. Both players receive the same result with both scores. A player who finishes first sees the opponent's progress until the end.
3. **Leaving and disconnecting** follow this table:

   | Phase | Player chooses to leave | Connection lost |
   | --- | --- | --- |
   | Waiting | Duel cancelled | Tolerated until the invitation expires |
   | Countdown | Duel cancelled, no winner | Duel continues; 30-second grace period starts |
   | Active, player not finished | Forfeit: opponent wins at once, whatever the score | Clock keeps running; not back within 30 seconds means forfeit |
   | Active, player already finished | Score stands | Score stands |

   If the grace period ends while the opponent is also disconnected and unfinished, the duel is abandoned with no winner. If a disconnected player's clock runs out first, they finish normally with their current score.

4. **Reconnecting restores everything**: A player who reloads or reconnects in time returns to the same seat with the current board, score, **Lives**, clock, and opponent progress. If the same seat is opened twice, the newest connection wins and the older one stops without retrying.
5. **The leave action is deliberate**: Leaving an active **Live Duel** requires confirmation. Closing or backgrounding the page counts as a lost connection, not as leaving.

### Operation

1. **Bounded memory**: Every **Live Duel** is eventually removed: expired or cancelled ones when they end, completed ones 5 minutes after the result. At most 500 exist at once; beyond that, creation is refused with `503`.
2. **Private seats**: Each player holds a secret, unguessable token for their seat. Tokens never appear in URLs, logs, metrics, or anything sent to the other player.
3. **Bounded metrics**: **Live Duel** metrics use only fixed label values. Duel IDs, words, and **Seeds** never become labels.
4. **WebSocket support is really present**: The `game` dependency set includes a WebSocket implementation for Uvicorn. `uv.lock` has none today, and tests that use FastAPI's `TestClient` would pass without one while production refused every connection.
5. **No regressions**: Existing `/api/game/*` routes, `?seed=&lang=` links, Telegram deep links, and score sharing behave as before.
6. **All languages**: Every new UI string exists in `en`, `de`, and `ru`.

## Scope & Non-Goals

### In Scope

- **Live Duel** engine, HTTP and WebSocket endpoints in the **Game API**, and bounded metrics.
- Web UI: create, waiting, join, live opponent strip, and result screens. They also work inside the Telegram Mini App.
- Sharing the plain web link, using Telegram's share dialog when inside Telegram.
- One new runtime dependency (`websockets`) in the `game` extra, with `uv.lock` regenerated.
- Automated tests, architecture docs, runbook, and `ADR-0006`.

### Non-Goals

- Public matchmaking, more than two players, spectators, chat, nicknames, accounts, rankings, or duel history.
- One-tap rematch. Players create a new **Live Duel** instead.
- **Telegram Bot** changes such as a native invitation card or a `/start` deep link for **Live Duels**.
- Surviving a **Game API** restart, or running more than one worker. This keeps the limits in [ADR-0005](../../adr/0005-in-memory-game-sessions-and-bounded-metrics.md).
- Changing solo rules, solo session cleanup, or the **Embedding Service**.
- A JavaScript build or test toolchain, and any edit to `.github/workflows/ci.yml`.

## Acceptance & Verification

### Deterministic Checks

All commands MUST pass, with no check weakened:

```bash
uv run --no-sync ruff format --check .
uv run --no-sync ruff check .
uv run --no-sync pymarkdown scan .
uv run --no-sync python -m coverage run -m pytest -v tests --ignore=tests/embedding_service
uv run --no-sync python -m coverage report -m --fail-under=80
```

### Automated Behavioral Tests

Tests mock `EmbeddingClient`, use small in-memory **Dictionaries**, and shorten timers through configuration instead of sleeping for real durations.

| Area | Test must prove |
| --- | --- |
| Same words | After different mixes of clears, misses, and **Shuffles**, each player's dealt words equal the first *n* cards of one common **Deck**. Acting on one board leaves the other unchanged. |
| Start | No words are sent while waiting or counting down. Both players then receive the same 5 words with a full clock. |
| Secrecy | Messages captured on each side contain no opponent words or guesses, no **Seed**, and no opponent token. |
| Live updates | A guess by one player produces an opponent update on the other connection with no message sent by that side. |
| Independence | With one player's embedding call blocked, the other player's guess still completes. Two commands from one player run in order. |
| Failure | An embedding error leaves score, **Lives**, and board unchanged and returns only a generic error. |
| Joining | Reading duel status takes no seat; the second Join succeeds; a third, and one of two simultaneous Joins, gets `409`; an unknown duel gets `404`; an unsupported language gets `400`. |
| Waiting | The duel survives a creator disconnect and reconnect, and expires at its deadline. |
| Finishing | With no client traffic, an expired clock ends the player's game. Win, loss, and draw are correct and consistent on both sides. |
| Late guess | A **Guess** still being scored when the player finishes does not change the frozen score or the result. |
| Leaving | Every cell in the leaving and disconnecting table, plus the abandoned case. |
| Reconnect | A reconnect restores the full state. A second connection replaces the first. A wrong token is refused. |
| Isolation | Solo `play`, `pause`, `resume`, and `stop` return `404` for a duel ID, and duel sessions are absent from `GameManager.games`. |
| Limits | Ended duels are removed after their retention time, and creation past the limit gets `503`. |
| Runtime support | `uvicorn.protocols.websockets.auto.AutoWebSocketsProtocol` is not `None`. |
| UI strings | The `en`, `de`, and `ru` key sets in `translations.js` are identical. |
| Docs | The route-sync test in `tests/docs/test_docs_integrity.py` also covers WebSocket routes. |

Existing tests under `tests/game/`, `tests/telegram_bot/`, and `tests/docs/` MUST still pass without loosened assertions.

### Manual Checks

The repository has no browser test tooling, so a person confirms these with the real services and two separate browsers, at least one of them on a phone:

1. Create, share, join, and finish a **Live Duel** in each language. Compare the first 5 words on both screens.
2. While one player types, the other scores repeatedly. The typed text, focus, and on-screen keyboard are undisturbed.
3. On the phone, switch to another app while waiting and return. The duel is still there.
4. Reload mid-game and resume. Turn off the network for over 30 seconds and see the opponent win.
5. Inside Telegram, share the link and confirm that the Mini App stays usable. Open the link from the chat and join.
6. Play one solo game and one existing `?seed=&lang=` challenge from start to finish.
7. After deployment, confirm that a **Live Duel** connects through the public HTTPS address.

### Proposed Constitution Updates

`execute` applies these after Spec Sign-Off:

- **`GLOSSARY.md`**: Add **Live Duel**: "A real-time contest between exactly two players who start together on identical **Decks**, each in their own **Game Session**, see each other's progress live, and receive one server-decided result." _Avoid_: match, room, lobby, multiplayer mode.
- **`GLOSSARY.md`**: Describe **PvP Challenge** as asynchronous and point to **Live Duel** for real-time play. Note in **Game Session** that a **Live Duel** owns its two sessions, which have no public `session_id`.
- **`AGENTS.md`**: Add the new engine module and UI script to the component map.
- **`CODING_STANDARDS.md`**: Add the new UI script to the list of vanilla frontend files.
- **`docs/adr/`**: Add `ADR-0006` for real-time play over WebSockets with in-memory state. ADR-0002 stays Accepted for asynchronous **PvP Challenges**.

## Open Questions / Assumptions

1. **(Blocking) Does each player get their own copy of the board, or do both race on one shared board?** "The same set of words" fits either reading, and they are different games.
   - **Proposed default**: Own copy. Both get the same words in the same order and progress at their own pace. On a shared board, whoever answers first removes the word for both, which rewards typing speed and connection quality.
2. **Should clocks be individual or shared?** With today's rules, **Bonus Time** makes the better player's game last longer, so the other may wait at the end.
   - **Proposed default**: Individual clocks with **Bonus Time**, as in solo play. The waiting player watches live progress and may leave without losing their score.
3. **Is playing by invite link enough for the first version?**
   - **Proposed default**: Yes. Random matchmaking needs enough simultaneous players and is left for a later work item.
4. **Is a plain web link enough for Telegram players?**
   - **Proposed default**: Yes. A native Telegram invitation card is a follow-up.
5. **Does the HTTPS proxy in front of `verbotinbox.com` forward WebSocket connections?** Its configuration is not in this repository.
   - **Proposed default**: Assume yes. The runbook will state the requirement, and manual check 7 confirms it.

**Assumptions**: The 3-second countdown, 30-second grace period, 10-minute invitation, 5-minute result retention, and 500-duel limit are starting values kept as named constants in one place.
