---
work_item: gh-57
issue_url: https://github.com/fortis3000/word_game/issues/57
artifact: design_plan
created_at: "2026-12-28T08:59:33Z"
---

# Design Plan: Perks for Live Duels (`gh-57`)

This plan covers structure and wire contract. Required behavior is defined in the [Outcome Spec](outcome-spec.md) and is not repeated here.

## Deliverable & Structural Map

### Execution Flow

```mermaid
sequenceDiagram
    participant A as Player A (duel.js)
    participant D as Duel (duel.py)
    participant P as Perk rules (perks.py)
    participant B as Player B (duel.js)

    A->>D: perk (id 3, knock_out)
    D->>D: Take the lock of A's seat only
    D->>P: May A use it on B now?
    alt Refused
        D-->>A: error (reply_to 3, code), nothing charged
    else Allowed
        D->>P: Charge A and start the effect on B, without awaiting
        D-->>A: state (reply_to 3, perk_event by you)
        D-->>B: state (knocked_out_seconds, perk_event by opponent)
        D->>D: Wake the supervisor, because a new deadline exists
        B->>D: guess (id 9)
        D-->>B: error (reply_to 9, knocked_out)
        D->>P: Supervisor: effect is over
        D-->>B: state (no longer knocked out)
        D-->>A: state
    end
```

### Message Contract

This extends the [Live Duel reference](../../architecture/api-and-data.md#live-duels), which stays the SSOT once implemented.

**New client message**: `{"type": "perk", "id": 3, "perk": "knock_out"}`, where `perk` is `block_word`, `knock_out` or `extra_time`.

**New fields in `state`**:

- `you.perks`: `null` unless the player is playing. Otherwise:
  - `credits`: number of **Perk Credits**.
  - `gold_positions`: indexes into `you.game.current_words` of the same message.
  - `blocked`: `null`, or `position` (same indexing) and `seconds_remaining`.
  - `knocked_out_seconds`: remaining seconds, or `null`.
  - `offers`: for each Perk, `cost` in points, `seconds` (duration or time gained) and `available_in`, the seconds until it can be used on this opponent again (`0` when ready).
- `perk_event`: `null`, or `perk`, `by` (`you` or `opponent`) and `seconds`. Like the round fields, it is set only in the message caused by the use, so the client shows each message once.

`opponent` gets no new fields.

**New `error` codes**: `knocked_out`, `word_blocked` and `perk_unavailable`. `not_enough_score` also covers Perks. When several apply, the order is `not_active`, `knocked_out`, `perk_unavailable`, `not_enough_score`.

### File-by-File Deliverable Map

| Path | Action | Responsibility |
| --- | --- | --- |
| `src/game/perks.py` | Create | `Perk` enum, frozen `PerkConfig` (all tunable values), and per-player Perk state: credits, gold card IDs, blocked card, knock-out, recovery. Plain synchronous rules that take `now` as an argument. |
| `src/game/duel.py` | Modify | `PerkCommand`, new views and codes, `DuelConfig.perks`, charging and applying in `_play`, and effect deadlines in the supervisor. |
| `src/game/main.py` | Modify | `WordManager`: spend points, add time, and skip blocked card IDs in `process_guess`. `WordGame.play_round` passes them through. Defaults keep solo behavior and `GameState` unchanged. |
| `src/game/metrics.py` | Modify | `game_perks_total{perk, payment}` |
| `src/game/static/js/duel.js` | Modify | Perk buttons, countdowns, messages, board marks, error texts |
| `src/game/static/index.html`, `css/style.css`, `js/translations.js`, `js/app.js` | Modify | Perk row above the input (hidden in solo play), knock-out notice inside the words area, strings, How to Play entry |
| `tests/game/test_perks.py` | Create | Perk rules without a duel |
| `tests/game/test_duel.py`, `test_game_main.py`, `tests/functional/test_live_duel.py`, `e2e/test_live_duel.py` | Modify | Behavior listed in the Outcome Spec, at the level given there |

`src/game/duel_socket.py` needs no change: Perks go through the same ordered queue as other commands.

### Documentation Updates

| Path | Update |
| --- | --- |
| `docs/architecture/c4.md` | L3: Perk rules component and its relation to `Duel` |
| `docs/architecture/business-process.md` | Process 5: earning, using, refusing and ending a Perk |
| `docs/architecture/call-diagrams.md` | New sequence for Perk use, based on the one above; `word_blocked` and `knocked_out` in the **Guess** sequence |
| `docs/architecture/api-and-data.md` | Messages, codes, Perk settings and metric |
| `docs/testing.md` | Two device checklist items |
| `docs/adr/0008-*.md`, `docs/adr/README.md` | New decision and index row |
| `docs/README.md`, `docs/specs/README.md` | ADR range, SSOT row for `PerkConfig`, spec index row |
| `GLOSSARY.md`, `AGENTS.md` | Updates proposed in the Outcome Spec |

## Key Trade-Offs & Decisions

1. **Credits and points pay for the same three buttons**:
   - *Rationale*: One command and one refusal path serve both ways of earning. Dropping either way at sign-off removes little code and leaves the rest intact.
   - *Trade-off*: The player cannot save a credit and pay points instead.
2. **Gold by Deck position, not by chance**:
   - *Rationale*: After `init_game`, both seats hold the same remaining **Deck**. Every 8th card of it gives both players the same **Gold Words** without touching the **Deck** or its random generator.
   - *Trade-off*: A player who counts words can predict the next one. This gives no advantage over the opponent, who can do the same.
3. **A blocked-only Guess is an error, not a miss**:
   - *Rationale*: The contract already says that errors never change score, **Lives** or board. A lost **Life** for a correct **Guess** would look like a bug.
   - *Trade-off*: A block is slightly weaker, because probing it is free.
4. **Effects are state, messages are one-time**:
   - *Rationale*: Reconnecting still needs no replay (ADR-0007). A player who was offline misses the message but sees the running effect with its remaining time.
   - *Trade-off*: Every `state` message grows by the Perk settings, which is negligible at this size.
5. **The knock-out covers the words only in the UI**:
   - *Rationale*: The server enforces what matters, the refused commands. Withholding words would complicate every view.
   - *Trade-off*: A modified client could still read its own words during those 5 seconds.
6. **Perk rules in their own module**:
   - *Rationale*: `duel.py` is already over 600 lines, and rules that take `now` can be tested without timers.
   - *Trade-off*: `DuelConfig` refers to a second settings class.

## Dependencies & Risk Notes

### Engine Pitfalls

- **Identify cards by ID or position, never by text**: 195 words occur more than once in the German **Dictionary**, so one board can show the same word twice.
- **Never touch `current_words` from the opponent's command**: `play_round` pairs scores with that set after awaiting the **Embedding Service**. Take the blocked IDs once, before the await.
- **Do not take the opponent's lock**: Their **Guess** may hold it for up to 10 seconds. Apply effects in one step without awaiting.
- **Check effects against the current time**: A command can arrive after an effect's end but before the supervisor wakes up.
- **Clear every deadline that has passed**: `_next_deadline` returning a past time makes the supervisor loop without pause.
- **Exception order**: `_play` turns `ValueError` into `too_similar`. Give the blocked-only case its own exception, and raise it before any state changes.
- **Recovery runs from the scheduled end of an effect**, even if **Shuffle** ended a block early. Otherwise the button would reveal the **Shuffle** and its timing.

### Web UI Pitfalls

- **One pending command**: `sendDuelCommand` silently drops input while another command is pending. Track a pending Perk separately, so that a press during a slow **Guess** is still sent.
- **Kept text**: `showDuelCommandError` clears the input for most codes. The new codes must keep it.
- **No redraw**: `renderDuelGame` redraws the board for every answered command. Exclude Perk answers, and add gold and lock marks to the existing elements.
- **Focus on phones**: A tap on a button normally closes the keyboard. Prevent the default action of the button's `mousedown`, and do not disable the input during a knock-out. iOS does not reopen the keyboard from code.
- **Overlay**: Reusing `countdown-overlay` would cover messages and the leave button. Keep the knock-out notice inside the words area.
- **Little height**: With the keyboard open, the Perk row competes with the words. Keep it to one compact row.

### Verification

- **Browser clock**: It is paused in the browser tests, but effects end in real server time. Wait for the pushed state, with a timeout above the effect's duration, and add no fixed sleeps.
- **Gold in tests**: A **Gold Word** frequency of 1 makes every refill gold, so no test depends on **Deck** order.
- **Balance**: Prices are untested guesses. Compare `payment="points"` with `payment="credit"` after release before changing them.
