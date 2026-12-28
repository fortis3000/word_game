# Project Glossary (`GLOSSARY.md`)

Canonical domain vocabulary for the **Word Similarity Game** (`word_game` / `verbotinbox.com`).

## Language

**Game Session**:
One active playthrough tracked by a unique `session_id` in the **Game API**, holding a `WordGame` instance, its **Deck**, **Lives**, score, and timer until game over or explicit stop. A **Live Duel** owns its two sessions, which have no public `session_id`.
_Avoid_: Match, room, lobby

**Target Words**:
The active set of words currently displayed to the player (default 5) that can be cleared by submitting semantically close **Guesses**.
_Avoid_: Board words, prompt words, active pool

**Deck**:
The ordered sequence of word IDs drawn from a language **Dictionary** (shuffled by the session's **Seed**) used to deal initial **Target Words** and refill cleared slots without repeats.
_Avoid_: Queue, bag, word bank

**Seed**:
An optional string or integer used to initialize the **Deck** RNG so multiple players receive the exact same sequence of **Target Words** and refills.
_Avoid_: Game code, salt, challenge token

**PvP Challenge**:
An asynchronous competitive mode where players share a link carrying a **Seed** and language code (`<seed>_<lang>` in Telegram deep links, `?seed=&lang=` on Web) to compare scores on identical **Deck** draws. For real-time play see **Live Duel**.
_Avoid_: Multiplayer mode, duel room

**Live Duel**:
A real-time contest between exactly two players who start together on identical **Decks**, each in their own **Game Session**, see each other's progress live, and receive one server-decided result.
_Avoid_: Match, room, lobby, multiplayer mode

**Perk**:
A one-time action in a **Live Duel** that hinders the opponent for a few seconds (Block Word, Knock-Out) or extends the player's own clock (Extra Time).
_Avoid_: Power-up, booster, bonus, ability

**Gold Word**:
A highlighted **Target Word** in a **Live Duel** that earns one **Perk Credit** when cleared.
_Avoid_: Bonus word, special word

**Perk Credit**:
The right to use one **Perk** without paying points.
_Avoid_: Token, coin, charge

**Guess**:
A player-submitted word (trimmed and lowercased) scored for semantic closeness against every current **Target Word**.
_Avoid_: Answer, move, input string

**Similarity Score**:
The cosine similarity computed by the **Embedding Service** between a **Guess** and a **Target Word**; scores at or above the threshold clear up to 3 words (`round_score += int(score * 100)`), while scores above `0.98` are rejected as too similar / already on screen.
_Avoid_: Distance, confidence, match rank

**Bonus Time**:
Extra seconds (`+2s` per cleared **Target Word**) added to a **Game Session**'s base 120-second clock on each successful **Guess**.
_Avoid_: Time boost, extension

**Lives**:
The player's remaining miss allowance (starting at 5); decremented by 1 whenever a valid **Guess** clears zero **Target Words**, ending the **Game Session** at 0.
_Avoid_: Hearts, attempts, health

**Shuffle**:
A player action costing 200 points that discards all current **Target Words** and draws fresh replacements from the **Deck**.
_Avoid_: Reroll, skip, reset

**Dictionary**:
A per-language CSV word list (`en`, `de`, `ru`) configured in `configs/config.yaml` under `data/dicts/` and loaded into `{id: word}` mappings.
_Avoid_: Corpus, lexicon, vocab file

**Pre-Calculated Embeddings**:
Offline-generated unit-length `float32` vectors for configured **Dictionary** words stored as paired `<lang>.meta.json` and `<lang>.f32` files under `data/processed/embeddings/` and loaded into memory by the **Embedding Service** to avoid per-request inference for known words.
_Avoid_: Embedding cache, vector dump, static index

**Embedding Benchmark**:
The versioned word pairs under `benchmarks/embedding_quality/`, labeled by how a **Guess** relates to a **Target Word**, used to compare embedding models offline.
_Avoid_: Test set, golden data, eval corpus

**Ordering Score**:
The primary KPI for choosing an embedding model: how reliably it ranks close pairs above related pairs, and related pairs above unrelated ones, on the **Embedding Benchmark** (1.0 is perfect, 0.5 is chance).
_Avoid_: Accuracy, model score, quality score

**Embedding Service**:
The standalone FastAPI microservice (`src/embedding_service/`) hosting the local sentence-transformer model and exposing `/v1/embeddings`, `/v1/get_similarity`, and `/health`.
_Avoid_: Model server, AI backend

**Game API**:
The FastAPI service (`src/game/api.py`) managing **Game Sessions**, exposing Prometheus `/metrics`, and serving the vanilla JS/CSS Web UI.
_Avoid_: Web server, game backend

**Release**:
A tested commit on `master`, published on GitHub with a date-based version tag and notes.
_Avoid_: build, milestone

**Deployment**:
Replacing the running services on the server with one version through `make deploy`. A rollback is a **Deployment** of an older **Release**.
_Avoid_: rollout, publish

**Theme**:
The colors, fonts, and base text size of the Web UI, defined once with a light and a dark variant.
_Avoid_: skin, style, color scheme

**Theme Workbench**:
The local developer page for previewing and editing a **Theme** on the real Web UI and exporting it.
_Avoid_: playground, theme editor, design tool

**Telegram Bot**:
The Telegram interface (`src/telegram_bot/`) that opens the Web App via `/start`, forwards `<seed>_<lang>` deep links, and serves inline **PvP Challenge** and score-sharing cards.
_Avoid_: Chat client, bot service
