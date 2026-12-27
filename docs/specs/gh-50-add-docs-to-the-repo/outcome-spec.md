---
work_item: gh-50
issue_url: https://github.com/fortis3000/word_game/issues/50
artifact: outcome_spec
created_at: "2026-12-27T12:10:41Z"
---

# Outcome Spec: Maintainable Repository Documentation & SSOT Structure (`gh-50`)

## Goal & Context

The repository currently scatters project knowledge across `README.md`, `AGENTS.md`, `CODING_STANDARDS.md`, `GLOSSARY.md`, and a drifted `.gemini/GEMINI.md`, with no structured `docs/` documentation covering system architecture, business processes, runtime call flows, Architecture Decision Records (ADRs), or how future development specifications fit into the repo. This work establishes a maintainable, Markdown-and-Mermaid documentation architecture under `docs/` that accurately captures the current state of the **Word Similarity Game** (`Game API`, Web UI / Telegram Mini App, **Embedding Service**, **Telegram Bot**, offline **Pre-Calculated Embeddings** pipeline, and Prometheus monitoring) while auditing and consolidating duplicate information into a strict Single Source of Truth (SSOT). A pure-Python integrity test suite wired into the existing CI test run will prevent link rot, orphan docs, and API documentation drift over time.

## Desired Outcomes & Invariants

1. **Maintainable `docs/` Structure & SSOT Hub (`docs/README.md`)**: Establish a cohesive Markdown-only documentation tree under `docs/` anchored by `docs/README.md`:
   - `docs/README.md` serves as the documentation hub, navigation index, **SSOT Ownership Matrix** (mapping every knowledge domain across root files and `docs/` to exactly one authoritative file), and concise doc-maintenance workflow.
   - Subdirectories separate living architecture (`docs/architecture/`), operational runbooks (`docs/operations/`), immutable architectural decision history (`docs/adr/`), and future development specifications (`docs/specs/`).
   - Every living Markdown document under `docs/` MUST be linked from `docs/README.md` or its section index (`docs/adr/README.md`, `docs/specs/README.md`) with zero broken relative links or heading anchors.
2. **C4 & Deployment Architecture Diagrams in Mermaid (`docs/architecture/c4.md`)**: Document the exact current architecture using Mermaid diagrams exclusively:
   - **C4 Level 1 — System Context (`C4Context`)**: Players (Web Browser and Telegram Client), Operator/Developer, Word Similarity Game Platform (`verbotinbox.com`), Telegram Platform (Bot API & WebApp SDK), and Local/HuggingFace Model Weights (`google/embeddinggemma-300M`).
   - **C4 Level 2 — Container (`C4Container`)**: Vanilla Web UI / Telegram Mini App, **Game API** (`src/game/api.py`), **Embedding Service** (`src/embedding_service/main.py`), **Telegram Bot** (`src/telegram_bot/`), Prometheus (`configs/prometheus.yml`), offline `scripts/precompute_embeddings.py`, and filesystem stores (**Dictionaries**, **Pre-Calculated Embeddings**, local model weights) with labeled protocols and transports.
   - **C4 Level 3 — Component (`C4Component`)**: Two focused component diagrams covering (a) **Game API & Web UI** (`GameManager`, `WordGame`, `WordManager`, `EmbeddingClient`, middleware, `scripts/stamp_cache.py`, `src/data/loader.py`, static UI) and (b) **Embedding Service & Data Pipeline** (FastAPI routes, `EmbeddingService.resolve_embeddings()`, immutable `EmbeddingStore` / float32 NumPy matrix, `SentenceTransformer` via `asyncio.to_thread`, `src/data/embeddings.py`).
   - **Deployment Topology (`C4Deployment` or Mermaid `flowchart`)**: Docker Compose bridge network (`word-game-net`), container-to-host port mappings (`80:8080`, `8000:8000`, `127.0.0.1:9090:9090`), mounted volumes, `prometheus_data`, container `HEALTHCHECK`, and `depends_on` graph — truthfully documenting actual runtime details (such as `docker/game.Dockerfile` `EXPOSE 8001` vs Compose `--port 8080`, and `telegram-bot` `depends_on` `embedding-service`).
3. **BPMN Business Process Diagrams in Mermaid (`docs/architecture/business-process.md`)**: Document end-to-end business workflows using BPMN-mapped Mermaid `flowchart` diagrams with explicit swimlane `subgraph` pools/lanes and a concise BPMN-to-Mermaid notation legend:
   - **Solo Gameplay Lifecycle**: language selection (`en`/`de`/`ru`), 3-second countdown, `POST /api/game/start`, seeded **Deck** initialization (5 **Target Words**, 5 **Lives**, 120s base timer), client input check (`isValidInput`), `POST /api/game/{session_id}/play`, store-first similarity calculation, gateways for `> 0.98` rejection (HTTP 400), matches cleared (`>= 0.6`, up to 3 words, `round_score += int(score * 100)`, `+2s`/word **Bonus Time**, **Deck** refill) vs zero-match miss (`-1` **Lives**), optional actions (**Shuffle** costing `200` points, **How to Play** `/pause` & `/resume`, manual Quit `/stop` -> Summary Screen), and Game Over gates (`lives <= 0`, `time_remaining <= 0`, or empty **Deck** and active board).
   - **PvP Challenge & Score Sharing Process**: Telegram inline query (`@botname` -> 8-char UUID **Seed** + `en`/`de`/`ru` challenge cards), deep link `https://t.me/<bot>?start=<seed>_<lang>`, `/start` WebApp launch (`?seed=&lang=`), auto-start seeded **Game Session**, identical **Deck** draws, and `Share Score` (`Telegram.WebApp.switchInlineQuery("score <score> <seed>")` on native Telegram vs fallback toast on Web/standalone browsers).
   - **Offline Dictionary & Pre-Calculated Embeddings Lifecycle**: CSV extraction/update -> `scripts/precompute_embeddings.py` -> SHA-256 freshness gateway (skip unchanged unless `--force` vs batched encoding + atomic `Path.replace()`) -> **Embedding Service** startup validation gateways (corrupt/mismatch -> fail-fast `RuntimeError`; missing/stale under `REQUIRE_PRECOMPUTED_EMBEDDINGS=true` -> fail-fast; `false` -> structured JSON warning + live model fallback).
4. **Call (Sequence) Diagrams in Mermaid (`docs/architecture/call-diagrams.md`)**: Document key runtime and operational call flows using Mermaid `sequenceDiagram` blocks with concrete HTTP verbs, routes, status codes, internal class/method invocations, and `alt`/`opt` paths:
   - **Service Startup & Cache Stamping**: **Game API** `lifespan` (`stamp_cache.main()` -> `GameManager` -> `load_config`/`load_words` -> `EmbeddingClient.__aenter__`) and **Embedding Service** `lifespan` (`load_model` -> `load_configured_embeddings`).
   - **Start Game Session**: Web UI -> `POST /api/game/start` -> `GameManager.create_game` -> `WordManager.init_game(seed)` -> `StartGameResponse`.
   - **Play Round & Store-First Similarity Resolution**: Web UI -> `POST /api/game/{session_id}/play` -> `metrics_middleware` -> `WordGame.play_round` -> `EmbeddingClient.get_similarities` -> `POST /v1/get_similarity` -> `EmbeddingService.resolve_embeddings` (0 `model.encode` calls on full store hit vs single batched `asyncio.to_thread(model.encode)` on misses) -> dot product -> `WordManager.process_guess` -> `GameState` or HTTP `400`/`404`/`500`.
   - **Session Controls**: `/shuffle`, `/pause`, `/resume`, and `/stop` calls from Web UI through **Game API** into `WordGame` / `WordManager` and in-memory session cleanup.
   - **Telegram Bot Interactions**: Inline queries (`score` vs new **PvP Challenge**) and `/start` deep-link WebApp launch via Telegram Bot API polling.
   - **Observability & Health Probes**: Prometheus Basic-Auth scrape of `GET /metrics`, Docker healthcheck on **Embedding Service** `GET /health`, and `GET /api/health`.
5. **Canonical Current-State API, Data & Operations Documentation (`docs/architecture/api-and-data.md`, `docs/operations/development-and-deployment.md`)**:
   - `docs/architecture/api-and-data.md` is the SSOT for all **Game API** and **Embedding Service** HTTP endpoints (matching `src/game/api.py` and `src/embedding_service/main.py` verbatim), core gameplay constants (`WordManager` and `WordGame`), **Dictionary** CSV format (`id,word`), `configs/config.yaml` structure, **Pre-Calculated Embeddings** paired artifact format (`<lang>.meta.json` + `<lang>.f32`), Prometheus metric names/labels, and factual notes on current runtime constraints (in-memory sessions, retained `MessageManager`/`messages.json` localization files).
   - `docs/operations/development-and-deployment.md` is the SSOT for local development (`uv` setup, running services locally vs Docker Compose), offline embedding precomputation (`scripts/precompute_embeddings.py`, `make precompute-embeddings`), static asset cache-stamping (`scripts/stamp_cache.py`) and HTTP cache headers, operational environment-variable guidance (referencing `.env.example` and `configs/config.yaml` rather than duplicating full files), and Prometheus scrape inspection.
6. **Architecture Decision Records (`docs/adr/`)**: Establish a maintainable ADR log grounded exclusively in real decisions evidenced in this repository:
   - `docs/adr/README.md` (index table, lifecycle statuses `Proposed` / `Accepted` / `Deprecated` / `Superseded`, and rule to supersede rather than rewrite accepted ADRs).
   - `docs/adr/template.md` (lightweight MADR template with `Status`, `Date`, `Context`, `Decision`, `Consequences`, `Alternatives Considered`, and `References`).
   - Five initial `Accepted` baseline ADRs: `0001-decoupled-embedding-microservice.md`, `0002-deterministic-seeded-deck-pvp.md`, `0003-vanilla-js-web-app-and-cache-stamping.md`, `0004-offline-precalculated-dictionary-embeddings.md`, and `0005-in-memory-game-sessions-and-bounded-metrics.md`.
7. **Future Development Specifications Framework (`docs/specs/`)**: Integrate `docs/specs/` into the maintainable documentation structure:
   - `docs/specs/README.md` defines how future development work is specified under `docs/specs/<work-item>-<slug>/`, documents the spec lifecycle (`Draft` -> `Spec Sign-Off` -> `Execute` -> `Historical Archive`), clarifies that GitHub Issues are SSOT for backlog prioritization while `docs/architecture/` and `docs/adr/` hold living truth, and indexes existing specs (`gh-47`, `gh-50`).
   - Reusable templates `docs/specs/templates/outcome-spec.md` and `docs/specs/templates/design-plan.md` match the repository's YAML frontmatter and section structure.
   - Historical spec archives under `docs/specs/gh-47-make-embeddings-pre-calculated-o/` MUST remain completely unmodified.
8. **Strict SSOT Deduplication Across Repository Docs**: Remove duplicated and drifted information so every fact has a single canonical owner:
   - **`.gemini/GEMINI.md`**: Eliminate duplicated/stale rules (`Python 3.12+`, outdated top-level `dicts/`, incomplete `make precommit` description) by replacing it with a slim pointer delegating to `AGENTS.md`, `CODING_STANDARDS.md`, `GLOSSARY.md`, and `docs/README.md` (see Open Question 2).
   - **`README.md`**: Keep the public game pitch, live Web/Telegram links, and feature overview; add a concise `## Documentation` index linking to `docs/README.md` and key doc sections; condense `## Pre-Calculated Embeddings` into a 1–2 sentence pointer to `docs/operations/development-and-deployment.md` so CLI flags and environment variables are not duplicated.
   - **`GLOSSARY.md`**: Remains the sole SSOT for domain terminology; all `docs/` pages use canonical terms consistently and link to `GLOSSARY.md` instead of redefining them.
   - **`AGENTS.md` & `CODING_STANDARDS.md`** (proposed constitution updates applied in `execute` after Sign-Off): Add concise links to `docs/` and documentation/SSOT rules without duplicating diagrams or runbooks.
9. **Automated Documentation Integrity Verification (`tests/docs/test_docs_integrity.py`)**: Add a fast, pure-stdlib `pytest` test module (automatically executed by existing CI without touching `.github/workflows/ci.yml` or adding dependencies) that enforces:
   - Required docs and templates exist.
   - Zero broken relative file links and heading anchors across all living Markdown files (excluding historical spec archives `docs/specs/gh-*/`).
   - Balanced, non-empty `mermaid` fenced code blocks and expected diagram types in `c4.md`, `business-process.md`, and `call-diagrams.md`.
   - Sequential ADR numbering, required ADR sections, and 100% indexing in `docs/adr/README.md`.
   - Zero orphan living docs under `docs/` and zero stale SSOT regressions (such as `Python 3.12` or top-level `dicts/` in `.gemini/GEMINI.md`).
   - Static AST check ensuring every FastAPI `@app.<method>` route path in `src/game/api.py` and `src/embedding_service/main.py` is documented in `docs/architecture/api-and-data.md`.

## Scope & Non-Goals

### In Scope

- Documentation hub and SSOT matrix (`docs/README.md`).
- Mermaid architecture, BPMN, call diagrams, and API/data reference (`docs/architecture/c4.md`, `docs/architecture/business-process.md`, `docs/architecture/call-diagrams.md`, `docs/architecture/api-and-data.md`).
- Local development, precomputation, cache stamping, Docker Compose, and monitoring runbook (`docs/operations/development-and-deployment.md`).
- ADR framework and five baseline ADRs (`docs/adr/README.md`, `docs/adr/template.md`, `docs/adr/0001-*.md` through `docs/adr/0005-*.md`).
- Future development specs guide and templates (`docs/specs/README.md`, `docs/specs/templates/outcome-spec.md`, `docs/specs/templates/design-plan.md`).
- SSOT deduplication updates in `README.md` and `.gemini/GEMINI.md`.
- Pure-stdlib automated documentation integrity test suite (`tests/docs/test_docs_integrity.py`).
- Proposed **Project Constitution** updates (applied during `execute` only after Spec Sign-Off):
  - `AGENTS.md`: add a concise `## Documentation & Architecture` reference pointing to `docs/README.md`, `docs/architecture/`, `docs/operations/`, `docs/adr/`, and `docs/specs/`, and note `tests/docs/test_docs_integrity.py`.
  - `CODING_STANDARDS.md`: add a `## Documentation & SSOT` section requiring Mermaid-in-Markdown diagrams, adherence to the SSOT Ownership Matrix in `docs/README.md`, keeping `docs/architecture/` and `docs/adr/` synchronized with architectural changes, and passing `pymarkdown scan .` + `tests/docs/test_docs_integrity.py`.

### Non-Goals

- Modifying runtime application behavior, API contracts, Dockerfiles, `configs/config.yaml`, `scripts/`, or `src/` production code.
- Introducing static site generators (MkDocs, Sphinx, Docusaurus), Node/npm build pipelines, or `mermaid-cli` / Puppeteer dependencies into the repo or CI.
- Modifying `.github/workflows/ci.yml` (on the Declared Tamper Watchlist).
- Editing or deleting historical spec archives (`docs/specs/gh-47-make-embeddings-pre-calculated-o/`).
- Fabricating speculative future feature specs not grounded in user requirements or repository issues (unless specifically provided during Spec Sign-Off; see Open Question 1).
- Creating a second glossary or copying `CODING_STANDARDS.md` / `.env.example` / `configs/config.yaml` contents verbatim into `docs/`.

## Acceptance & Verification

### Deterministic Checks

All repository checks matching `.github/workflows/ci.yml` and `AGENTS.md` MUST pass:

```bash
uv run --no-sync ruff format --check .
uv run --no-sync ruff check .
uv run --no-sync pymarkdown scan .
uv run --no-sync python -m coverage run -m pytest -v tests --ignore=tests/embedding_service
uv run --no-sync python -m coverage report -m --fail-under=80
```

### Behavioral Test Cases (`tests/docs/test_docs_integrity.py`)

1. **Documentation tree completeness**: Verifies every required file under `docs/` (`README.md`, `architecture/{c4,business-process,call-diagrams,api-and-data}.md`, `operations/development-and-deployment.md`, `adr/{README,template}.md`, `specs/{README,templates/outcome-spec,templates/design-plan}.md`) exists and is non-empty.
2. **Zero broken internal links & anchors**: Extracts all Markdown relative links across living docs (`README.md`, `AGENTS.md`, `CODING_STANDARDS.md`, `GLOSSARY.md`, `.gemini/GEMINI.md` if present, and `docs/**/*.md` excluding `docs/specs/gh-*/`) outside fenced code blocks and asserts every target path exists and every `#fragment` matches a generated GitHub-style heading slug in the target file.
3. **Mermaid diagram coverage & fence integrity**: Verifies every `mermaid` fenced code block across `docs/architecture/` is cleanly balanced and non-empty, `c4.md` contains `C4Context`, `C4Container`, `C4Component`, and a deployment diagram, `business-process.md` contains BPMN-style `flowchart` diagrams with `subgraph` swimlanes, and `call-diagrams.md` contains `sequenceDiagram` blocks covering startup, gameplay, Telegram PvP, and monitoring/health.
4. **ADR conventions & index sync**: Verifies `docs/adr/NNNN-*.md` files are sequentially numbered starting at `0001` (at least 5 baseline ADRs), contain required headings (`Status`, `Date`, `Context`, `Decision`, `Consequences`), and every ADR file is linked from `docs/adr/README.md`.
5. **Orphan doc & SSOT regression guards**: Verifies every living Markdown file under `docs/` is linked from `docs/README.md` or its section index, `README.md` links to `docs/README.md`, and `.gemini/GEMINI.md` (if retained as a pointer) links to `AGENTS.md` / `CODING_STANDARDS.md` / `GLOSSARY.md` without stale `Python 3.12` or top-level `dicts/` text.
6. **API route drift prevention**: Statically parses `@app.get` and `@app.post` decorators in `src/game/api.py` and `src/embedding_service/main.py` using Python's `ast` module (no heavy ML imports) and verifies every route path is documented in `docs/architecture/api-and-data.md`.
7. **Historical archive preservation**: Confirms `docs/specs/gh-47-make-embeddings-pre-calculated-o/` remains intact and untouched.

## Open Questions / Assumptions

1. **Scope of "specs of future development" (`docs/specs/`)**: The repository currently has no in-code roadmap or TODO backlog (only completed `gh-47` in `docs/specs/`). Should `gh-50` deliver the maintainable specification guide, spec index, lifecycle policy, and reusable templates (`docs/specs/README.md`, `docs/specs/templates/{outcome-spec,design-plan}.md`) while keeping GitHub Issues as the SSOT for the feature backlog, OR do you want a `docs/specs/roadmap.md` or specific draft future feature specs seeded now?
   - **Proposed default**: Deliver the specification framework, index, and reusable templates only (no speculative feature specs fabricated); if you want specific upcoming features captured in a roadmap or draft specs, please list them during Spec Sign-Off.
2. **SSOT disposition of `.gemini/GEMINI.md`**: `.gemini/GEMINI.md` currently duplicates `AGENTS.md` and `CODING_STANDARDS.md` with stale claims (`Python 3.12+`, outdated top-level `dicts/` directory, incomplete `make precommit` description). Should we replace `.gemini/GEMINI.md` with a slim ~15-line pointer referencing `AGENTS.md`, `CODING_STANDARDS.md`, `GLOSSARY.md`, and `docs/README.md`, OR delete `.gemini/GEMINI.md` outright?
   - **Proposed default**: Replace `.gemini/GEMINI.md` with a slim pointer to the canonical root documents so Gemini CLI auto-discovery continues working with zero duplicated or stale rules.
