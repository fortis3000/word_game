# Word Similarity Game 🎳

[![CI](https://github.com/fortis3000/word_game/actions/workflows/ci.yml/badge.svg)](https://github.com/fortis3000/word_game/actions/workflows/ci.yml)

**Can you find the secret word?** Test your vocabulary and intuition in this AI-powered word discovery game. Every word you submit is compared to a hidden target—the closer your word's meaning, the higher your score.

**[🌐 Play on the Web](https://verbotinbox.com/)** | **[🚀 Play on Telegram](https://t.me/learn_words_game_dev_bot)**

---

## 🎮 Game Overview

Dive into a world of semantic puzzles where your goal is to uncover hidden
words using hints provided by a powerful AI.

- **Play Anywhere**: Seamlessly switch between the sleek **Web interface** and the **Telegram Bot**.
- **PvP Challenges**: Invite friends to a duel! Challenge links ensure you both face the **exact same words**, creating a fair and competitive environment.
- **Score Sharing**: Brag about your best streaks and high scores with beautiful, shareable scorecards.

---

## ⚔ Features

- **Seeded Gameplay**: Challenges use matching seeds so players encounter the identical sequence of words and refills.
- **Multilingual Support**: Play in English, German, or Russian.
- **Real-time Feedback**: Instant similarity calculations powered by advanced language models.
- **Bonus Time**: Every correct guess adds time to your clock - how long can you survive?

---

## Pre-Calculated Embeddings

Dictionary **Target Words** can be precomputed offline so the **Embedding Service** serves them from memory without per-request CPU inference:

```bash
uv run --extra embedding python scripts/precompute_embeddings.py --model-path models/embeddinggemma300
```

This writes paired `<lang>.meta.json` and `<lang>.f32` artifacts to `data/processed/embeddings/` (or run `make precompute-embeddings`). At runtime, configure `EMBEDDINGS_PATH` to override the artifact directory and set `REQUIRE_PRECOMPUTED_EMBEDDINGS=true` to fail startup if configured language artifacts are missing or stale.

---

## Testing

Run `make test` for the unit and functional tests. The test levels, browser tests and the device checklist are described in [docs/testing.md](docs/testing.md).
