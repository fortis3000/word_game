---
work_item: gh-51
issue_url: https://github.com/fortis3000/word_game/issues/51
artifact: design_plan
created_at: "2026-12-27T16:44:09Z"
---

# Design Plan: Layered Test Suite and Browser Testing (`gh-51`)

## Deliverable & Structural Map

### How the Levels Share Code

```mermaid
flowchart LR
    Fake["Fake Embedding Service"]
    Dicts["Fixture Dictionaries"]
    Functional["tests/functional"] -->|"in process"| App["Real Game API"]
    Browser["e2e tests"] --> Stack["e2e/stack.py"]
    Phone["Phone on local network"] --> Serve["make serve-fake"]
    Serve --> Stack
    Stack -->|"local ports"| App
    App -->|"EmbeddingClient"| Fake
    App --> Dicts
```

### Target Layout

```text
tests/
├── support/
│   ├── fake_embedding.py      # the only fake Embedding Service
│   ├── game_app.py            # patches needed to start the app hermetically
│   └── dicts/{en,de,ru}.csv   # small fixture Dictionaries
├── data/ game/ scripts/ shared/ telegram_bot/ utils/   # unit
├── embedding_service/         # unit, needs the embedding extra
└── functional/                # Game API journeys
e2e/
├── stack.py                   # starts the game and the fake on local ports
├── serve.py                   # runs the stack for manual use
├── conftest.py                # server, page, and request-blocking fixtures
├── game_page.py               # page object: selectors and player actions
└── test_*.py
```

### File Changes

| Path | Action | Notes |
| --- | --- | --- |
| `tests/support/fake_embedding.py` | Create | FastAPI app serving `/v1/get_similarity` with the real request and response models |
| `tests/support/game_app.py` | Create | One context manager that points `src.game.api.load_config` at the fixture **Dictionaries** and disables `stamp_cache.main` |
| `tests/support/dicts/*.csv` | Create | At least 30 distinct words per language, in the `id,word` format; must not be under a gitignored path |
| `tests/functional/conftest.py`, `test_*.py` | Create | `TestClient(app)` used as a context manager so that startup runs |
| `tests/scripts/test_stamp_cache.py` | Create | Uses temporary files only |
| `tests/telegram_bot/test_telegram_bot_main.py` | Modify | Add `inline_query` cases |
| `tests/game/test_game_main.py` | Modify | Remove `load_words` cases already covered by `tests/data/test_loader.py` (move the empty-file case there), drop the `TEST_WORD_ID_*` constants, and test refills through `process_guess` instead of `_add_random_words` |
| `tests/game/test_pvp.py` | Modify | Compare refills after real guesses instead of private calls |
| `tests/game/test_api.py`, `test_lives_integration.py` | Replace | Move their assertions into `tests/functional/` |
| `src/game/test_shuffle.py` | Move | To `tests/game/test_shuffle.py`, in pytest style |
| `src/game/test_metrics.py` | Delete | Has no tests; the functional `/metrics` test covers the subject |
| `e2e/` | Create | As shown in the layout |
| `pyproject.toml`, `uv.lock` | Modify | Add the `e2e` extra with `pytest-playwright`, `testpaths = ["tests"]`, and the coverage scope |
| `Makefile` | Modify | See Commands |
| `.github/workflows/test-extended.yml` | Create | Browser matrix and **Embedding Service** jobs |
| `.gitignore` | Modify | Ignore `test-results/` |
| `docs/testing.md`, `README.md` | Create, modify | Guide and device checklist; one link from the README |
| `AGENTS.md`, `CODING_STANDARDS.md` | Modify after sign-off | As listed in the Outcome Spec |

### Fake Scoring Rules

The **Guess** selects the outcome, which keeps each test readable without per-test mock setup.

| **Guess** | Result |
| --- | --- |
| `matchone` | `0.9` for the first **Target Word**, `0.1` for the rest |
| `matchthree` | `0.9` for the first three |
| `matchall` | `0.9` for all |
| Equal to a **Target Word**, ignoring case | `1.0` for that word |
| `servicefail` | HTTP 500 |
| Anything else | `0.1` for all |

One `matchthree` scores 270 points, enough to test **Shuffle** in a single step.

### Commands

| Target | Runs |
| --- | --- |
| `make test` | Unit and functional tests with coverage, identical to the `ci.yml` command |
| `make test-embedding` | `tests/embedding_service` |
| `make test-e2e-<profile>` | One browser profile |
| `make test-e2e` | All four profiles |
| `make serve-fake` | The game with the fake, on `0.0.0.0:8080`, for a phone on the same network |

Profiles map directly to the `--browser` and `--device` options of `pytest-playwright`. The workflow calls the `make` targets, so the mapping is defined only once.

### Workflow

`test-extended.yml` runs on pull requests and pushes to `master`, with read-only permissions, no secrets, and a 15-minute limit per browser job. Browser jobs keep a trace and screenshot for failed tests and upload them as artifacts. One failing profile does not cancel the others.

### Architecture Documentation

`docs/architecture/` does not exist, and this work changes no runtime component or flow, so no architecture documents need updating.

## Key Trade-Offs & Decisions

1. **Extend the mirrored layout instead of sorting everything into `unit/`, `integration/`, and `functional/`.** `CODING_STANDARDS.md` already requires tests to mirror `src/`, and `ci.yml` refers to `tests/embedding_service` by path. Adding only the missing levels avoids moving most files. The cost is that "unit" is implied by location, which `docs/testing.md` explains.
2. **Browser tests in top-level `e2e/`, not `tests/e2e/`.** `ci.yml` collects everything under `tests` and will not have Playwright. A separate directory keeps that command working without skip rules or hidden pytest options. It also keeps Playwright's event loop away from the `pytest-asyncio` tests. The cost is a second test root.
3. **Playwright for Python instead of Selenium, Cypress, or the Node version of Playwright.** It covers Chromium, Firefox, and WebKit with device profiles and a controllable clock, and it fits the existing `uv` and `pytest` tooling. No Node toolchain is needed. JavaScript helpers such as `isValidInput` can be checked through `page.evaluate`.
4. **Desktop Safari is left out.** The `iphone` profile already exercises WebKit. A fifth profile can be added with one line if a desktop Safari defect appears.
5. **Run the servers in the test process, not in Docker Compose.** This allows patching the session duration and the word lists without adding test hooks to production code, and it avoids the 2 GB model. The cost is that Docker networking and images are not tested; `ci.yml` builds two of the three images.
6. **A fake service instead of mocked client methods.** Using the real models on both sides makes a change to the request or response format fail quickly. It does not prove that the real service's scoring is right, which remains the job of `tests/embedding_service`.
7. **All profiles on every pull request.** Mobile layout has been a repeated source of fixes, so finding problems before merge is worth the extra CI jobs. If they prove too slow, `desktop-firefox` is the first candidate to run only on `master`.

## Dependencies & Risk Notes

- **Order of work**: record the baseline test and coverage results first. Then add the support code and functional tests, migrate the old tests, correct the coverage scope, and finally add the browser suite, workflow, and documentation. Old tests are removed only after their replacements pass.
- **Coverage may drop** once test files stop counting. The new functional and `inline_query` tests should offset this, but the result is unmeasured. The floor stays at 80%.
- **In-process transport**: functional tests route `EmbeddingClient` to the fake with `httpx.ASGITransport` by patching `httpx.AsyncClient` before app startup. The browser stack uses `EMBEDDING_SERVICE_URL` and real local ports.
- **Shared global state**: the app keeps state in `app.state` and in the global Prometheus registry. Functional tests start the app per test and compare metric values before and after rather than absolute numbers.
- **Test file names**: most test directories have no `__init__.py`, so pytest's default import mode requires unique file names across `tests/`.
- **Clock control**: install Playwright's clock before loading the page. It affects only the browser, so server expiry is tested by patching `WordManager.GAME_DURATION`.
- **Word order**: **Target Words** are held in a set. PvP tests compare them without relying on order.
- **Embedding job**: `tests/embedding_service` has not been running in CI and may already fail. If it does, report the failure and do not edit assertions to make it pass.
- **Local network server**: `make serve-fake` listens on all interfaces, has no real data, and is for temporary use on a trusted network. Telegram requires HTTPS, so its checklist items use a deployed environment.
- **Rollback**: everything is additive or limited to tests, so reverting the change restores the previous state without affecting the deployed game.
