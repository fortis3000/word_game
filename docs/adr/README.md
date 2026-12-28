# Architecture Decision Records (ADRs)

This directory is the Single Source of Truth (SSOT) for durable architectural decisions made in the **Word Similarity Game** repository.

## ADR Index

| ID | Decision | Status | Date |
| --- | --- | --- | --- |
| [0001](0001-decoupled-embedding-microservice.md) | Decoupled FastAPI Embedding Service for Local CPU Inference | Accepted | 2026-12-27 |
| [0002](0002-deterministic-seeded-deck-pvp.md) | Stateless PvP Challenges via Deterministic Seeded Decks | Accepted | 2026-12-27 |
| [0003](0003-vanilla-js-web-app-and-cache-stamping.md) | Buildless Vanilla JS Web UI with MD5 Cache Stamping | Accepted | 2026-12-27 |
| [0004](0004-offline-precalculated-dictionary-embeddings.md) | Offline Pre-Calculated Dictionary Embeddings in Embedding Service | Accepted | 2026-12-27 |
| [0005](0005-in-memory-game-sessions-and-bounded-metrics.md) | In-Memory Game Sessions and Bounded-Cardinality Prometheus Metrics | Accepted | 2026-12-27 |
| [0006](0006-offline-embedding-model-evaluation.md) | Offline Embedding Model Evaluation on a First-Party Benchmark | Accepted | 2026-12-27 |
| [0007](0007-live-duels-over-websockets.md) | Live Duels over WebSockets with In-Memory State | Accepted | 2026-12-27 |
| [0008](0008-bounded-disk-usage-on-a-single-server.md) | Bounded Disk Usage on a Single Small Server | Accepted | 2026-12-27 |
| [0009](0009-timed-perk-effects-between-players.md) | Timed, Server-Owned Perk Effects Between Players | Accepted | 2026-12-28 |
| [0010](0010-replaceable-theme-file-and-local-workbench.md) | One Replaceable Theme File and a Local Theme Workbench | Accepted | 2026-12-28 |
| [0011](0011-date-based-releases-and-manual-deployments.md) | Date-Based Releases and Manual Deployments | Accepted | 2026-12-28 |

## Lifecycle and Governance

### Statuses

- **Proposed**: Under review or tied to an active design plan; not yet implemented.
- **Accepted**: Active decision reflected in the codebase.
- **Deprecated**: No longer recommended, pending removal or replacement.
- **Superseded**: Replaced by a newer ADR (must link to the superseding ADR ID).

### Immutability and Authoring Rules

1. **Never rewrite history**: Once an ADR is `Accepted`, do not silently alter its original decision or rationale. When an architectural decision changes, create a new sequentially numbered ADR (`NNNN-short-kebab-title.md`), mark the old ADR `Superseded by NNNN`, and update the index table above.
2. **Start from the template**: Copy [`template.md`](template.md) and preserve all required sections (`Status`, `Date`, `Context`, `Decision`, `Consequences`, `Alternatives Considered`, `References`).
3. **Keep ADRs focused**: Record architectural trade-offs and durable boundaries here; keep living diagrams in [`docs/architecture/`](../architecture/c4.md) and operational steps in [`docs/operations/development-and-deployment.md`](../operations/development-and-deployment.md).
