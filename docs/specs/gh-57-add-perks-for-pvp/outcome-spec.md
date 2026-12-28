---
work_item: gh-57
issue_url: https://github.com/fortis3000/word_game/issues/57
artifact: outcome_spec
created_at: "2026-12-28T08:59:33Z"
---

# Outcome Spec: Perks for Live Duels (`gh-57`)

## Goal & Context

In a **Live Duel** the two players only watch each other's progress; nothing one player does affects the other. This work adds three **Perks** that a player earns during play and uses to slow the opponent down or to gain time. Every effect is announced to both players, so that nobody mistakes it for a bug.

**Perk**, **Gold Word** and **Perk Credit** are proposed glossary terms (see [Proposed Constitution Updates](#proposed-constitution-updates)). Structure and wire contract are in the [Design Plan](design-plan.md).

## Desired Outcomes & Invariants

### Earning and Using Perks

1. **Three Perks**, with these starting values:

   | Perk | Effect | Duration | Price |
   | --- | --- | --- | --- |
   | Block Word | One of the opponent's **Target Words** cannot be cleared | 10 s | 200 points |
   | Knock-Out | The opponent cannot **Guess**, **Shuffle** or use Perks, while their clock keeps running | 5 s | 200 points |
   | Extra Time | Adds time to the player's own clock | +10 s | 200 points |

2. **Two ways to pay**: A Perk costs one **Perk Credit** if the player has one, and otherwise its price in points. Points spent are gone from the final score, as with **Shuffle**.
3. **Gold Words earn credits**: Every 8th word dealt after the opening five is a **Gold Word** and is highlighted on the board. Clearing it gives the normal points and **Bonus Time** plus one **Perk Credit**. Discarding it with **Shuffle** gives nothing. The same cards are gold for both players.
4. **All or nothing**: Payment and effect happen in one server step. A refused Perk costs nothing.
5. **When a Perk is refused**: The player is not playing, is knocked out, or can pay with neither credit nor points. Block Word and Knock-Out are also refused while the opponent is disconnected, finished or already under the same effect, and for 10 seconds after that effect's scheduled end. This recovery prevents locking a player out by repetition. The two effects may overlap.

### Effects

1. **Block Word**: The server picks the word at random. It stays readable, marked with a lock and the remaining time. A **Guess** clears other matching words as usual. If it matches only the blocked word, it is refused with an explanation and costs no **Life**. A **Shuffle** discards the blocked word and so ends the block.
2. **Knock-Out**: The server refuses every command except leaving. A notice with the remaining time covers the player's words.
3. **Limits of every Perk**: A Perk never changes the opponent's words, score, **Lives** or clock. Both players' words still come from the same **Deck** in the same order.
4. **A Guess in progress counts**: A **Guess** the server is already scoring when an effect starts is completed as if the effect were not there. Neither player's Perk ever waits for the other player's **Guess**.
5. **Server time decides**: The server ends each effect by itself and tells the client. Reloading or disconnecting neither ends nor extends an effect. Effects end when the player's game ends.
6. **Nothing useful leaks**: A player never learns which word is blocked on the opponent's board, the opponent's **Gold Words** or their **Perk Credits**. Gold is revealed only for words already on the player's own board.

### Notifications

1. **Both players are told**: Each Perk used shows a message to both players, including Extra Time, because the opponent sees that clock jump. It names the Perk, who used it and for how long, and appears within 1 second under normal network conditions.
2. **Lasting effects stay visible**: A blocked word and a knock-out show their remaining time until they end, also after a reload.
3. **No silent refusals**: Unavailable Perks look unavailable. Pressing an available Perk always leads to its effect or to a message, even while a **Guess** is being scored.
4. **Typing is never disturbed**: No Perk, effect or message clears typed text, moves focus, closes the on-screen keyboard or redraws the player's board. During a knock-out the player can keep typing. A submission is refused and its text is kept.
5. **Clear to everyone**: Gold, blocked and knocked-out states are shown with an icon or text, never by color alone. Every string exists in `en`, `de` and `ru`. How to Play explains Perks and **Gold Words** without quoting numbers.

### Operation

1. **Tweakable in one place**: Each duration, each Perk's price, the **Gold Word** frequency and the 10-second recovery are separate named settings. Changing one needs no other change in code or UI text, because the client shows the values it gets from the server.
2. **Bounded metrics**: Perk use is counted by Perk and by payment (`credit` or `points`), so that prices can be tuned from data. No other labels are added.
3. **No change elsewhere**: Solo play and **PvP Challenges** keep their rules, routes and response fields.

## Scope & Non-Goals

### In Scope

- Perk rules, messages and metric in the **Game API**, for **Live Duels** only.
- Web UI: Perk buttons, **Gold Words**, effect indicators and messages, also inside the Telegram Mini App.
- Tests, architecture docs, device checklist and `ADR-0008`.

### Non-Goals

- Perks in solo play or in **PvP Challenges**, which have no opponent online to affect.
- Choosing the word to block. The player would have to see the opponent's board.
- Further Perks, Perk inventories, or a switch to play a **Live Duel** without Perks.
- Changing scoring, **Lives**, **Bonus Time** or **Shuffle**.
- New dependencies, and any edit to `.github/workflows/ci.yml`.

## Acceptance & Verification

### Deterministic Checks

All commands MUST pass, with no check weakened:

```bash
uv run --no-sync ruff format --check .
uv run --no-sync ruff check .
uv run --no-sync pymarkdown scan .
uv run --no-sync python -m coverage run -m pytest -v tests --ignore=tests/embedding_service
uv run --no-sync python -m coverage report -m --fail-under=80
make test-e2e
make mutation-test
```

`make mutation-test` applies because `src/game/main.py` changes. Its floor stays at its current value or higher.

### Automated Behavioral Tests

| Level | Area | Test must prove |
| --- | --- | --- |
| Unit | Payment | A credit is used before points. Exactly 200 points is enough and 199 is not. A refused Perk leaves score, credits and both boards unchanged. |
| Unit | Gold Words | The opening five are never gold, and both players get the same gold cards after different play. Clearing one adds a credit; shuffling it away does not. |
| Unit | Block Word | The blocked word survives a matching **Guess** while other matches clear. A **Guess** that matches only the blocked word costs nothing. **Shuffle** ends the block. |
| Unit | Duplicate words | With the same word on the board twice, only one card is blocked or gold. The German **Dictionary** contains such words. |
| Unit | Knock-Out | **Guess**, **Shuffle** and Perks are refused and cost nothing, leaving still works, and the clock keeps running. |
| Unit | Extra Time | The player's own clock gains the configured time, and the duel ends at the new deadline without client traffic. |
| Unit | Refusals | Every case under "When a Perk is refused", including the recovery time, and use again after it. |
| Unit | Timing | Each effect ends by itself with no client message, and both players are updated. The duel's supervisor does not run in a busy loop afterwards. |
| Unit | In progress | With a **Guess** held at the **Embedding Service**, the opponent's Knock-Out and Block Word take effect at once and the held **Guess** still scores. |
| Unit | Secrecy | Everything the user of Block Word receives contains no opponent word and no opponent credits. The fields of the opponent view are unchanged. |
| Unit | Reconnect | A reconnect during each effect restores it with the correct remaining time. |
| Unit | Tuning | Changed settings alter the behavior and the values sent to the client. |
| Functional | Wiring | Over WebSocket, a player earns points, uses a Perk, and both players receive the notification. An unknown Perk gets `bad_message`. |
| Browser | Knock-Out | Both players see their message. The opponent's typed text and focus survive, submission is refused, and play resumes when the server ends the effect. |
| Browser | Block and gold | Lock, remaining time and gold marking appear on the right words without redrawing the board, and return after a reload. |
| Browser | Layout | In each language and profile, the Perk buttons, input and opponent strip are visible without horizontal overflow. The input stays visible at reduced height. |

Existing tests MUST still pass without loosened assertions, in particular those for secrecy, common **Deck** and undisturbed typing.

### Manual Checks

These join the device checklist in `docs/testing.md`:

1. In a **Live Duel** between two phones, use each Perk while the opponent is typing. The keyboard stays open on both phones, and the opponent can say what happened without help.
2. With the keyboard open, words, Perk buttons and input are all usable on the smaller phone.

### Proposed Constitution Updates

`execute` applies these after Spec Sign-Off:

- **`GLOSSARY.md`**, new terms:
  - **Perk**: "A one-time action in a **Live Duel** that hinders the opponent for a few seconds (Block Word, Knock-Out) or extends the player's own clock (Extra Time)." _Avoid_: Power-up, booster, bonus, ability.
  - **Gold Word**: "A highlighted **Target Word** in a **Live Duel** that earns one **Perk Credit** when cleared." _Avoid_: Bonus word, special word.
  - **Perk Credit**: "The right to use one **Perk** without paying points." _Avoid_: Token, coin, charge.
- **`AGENTS.md`**: Add `src/game/perks.py` to the component map.
- **`docs/adr/`**: Add `ADR-0008` for timed, server-owned effects between players. It narrows one statement of [ADR-0007](../../adr/0007-live-duels-over-websockets.md), that one player's actions never change the other board. ADR-0007 stays Accepted.

## Open Questions / Assumptions

1. **(Blocking) Which ways to earn a Perk should ship: points, Gold Words, or both?** The issue lists them as possibilities.
   - **Proposed default**: Both, sharing one set of buttons. Points give every player access; **Gold Words** add something to compete for.
2. **Is 200 points the right price?** A cleared word earns 60 to 98 points, so 200 points is 3 to 4 cleared words. A 5-second knock-out rarely costs the opponent that much, so buying a Perk will usually lower the buyer's chance of winning.
   - **Proposed default**: Keep 200 as in the issue. Free Perks from **Gold Words** are then the main source. Tune each price after watching the new metric.
3. **Is changing a setting in code, followed by a deployment, "tweakable" enough?**
   - **Proposed default**: Yes, next to the other **Live Duel** limits, which work the same way. Environment variables would be a small addition.

**Assumptions**: "PvP mode" means **Live Duel**. The **Gold Word** frequency and the 10-second recovery are starting values not given in the issue.
