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
- **Live Duels**: Play 1vs1 in real time. Both players start together on the same words and watch each other's score.
- **Score Sharing**: Brag about your best streaks and high scores with beautiful, shareable scorecards.

---

## ⚔ Features

- **Seeded Gameplay**: Challenges use matching seeds so players encounter the identical sequence of words and refills.
- **Multilingual Support**: Play in English, German, or Russian.
- **Real-time Feedback**: Instant similarity calculations powered by advanced language models.
- **Bonus Time**: Every correct guess adds time to your clock - how long can you survive?

---

## Pre-Calculated Embeddings

Dictionary **Target Words** can be precomputed offline so the **Embedding Service** serves them from memory without per-request CPU inference. See the [Development and Deployment Runbook](docs/operations/development-and-deployment.md#offline-pre-calculated-embeddings-workflow) for CLI flags, `make precompute-embeddings`, and startup freshness settings.

---

## Documentation

Full technical documentation lives under [`docs/`](docs/README.md):

- [Documentation Hub & SSOT Matrix](docs/README.md) — Navigation index and single-source-of-truth ownership across the repository.
- [C4 & Deployment Architecture](docs/architecture/c4.md) — System context, container, component, and Docker Compose topology diagrams in Mermaid.
- [Business Process Diagrams (BPMN)](docs/architecture/business-process.md) — Solo gameplay, **PvP Challenge**, and offline embedding workflows.
- [Call Diagrams](docs/architecture/call-diagrams.md) — Runtime HTTP and internal sequence flows.
- [API, Data & Metrics Reference](docs/architecture/api-and-data.md) — Endpoints, schemas, gameplay constants, and Prometheus metrics.
- [Development & Deployment Runbook](docs/operations/development-and-deployment.md) — Local `uv` setup, Docker Compose, precomputation, cache stamping, and monitoring.
- [Architecture Decision Records](docs/adr/README.md) — Accepted architectural decisions and template.
- [Future Development Specifications](docs/specs/README.md) — Specification lifecycle, index, and reusable templates.

---

## Testing

Run `make test` for the unit and functional tests. The test levels, browser tests and the device checklist are described in [docs/testing.md](docs/testing.md).
