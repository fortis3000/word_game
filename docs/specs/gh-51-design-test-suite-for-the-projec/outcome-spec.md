---
work_item: gh-51
issue_url: https://github.com/fortis3000/word_game/issues/51
artifact: outcome_spec
created_at: "2026-12-27T16:44:09Z"
---

# Outcome Spec: Layered Test Suite and Browser Testing (`gh-51`)

## Goal & Context

Give the repository one documented test structure, from unit tests up to real phones, where every test has an obvious home and every level has one command. Today the tests cover engine internals well, but nothing exercises the assembled **Game API** or the Web UI, although the recent history contains several iPhone layout fixes. This work reorganizes the existing tests, fills the gaps, and adds automated browser tests for PC, iPhone, and Android profiles plus a short checklist for real devices.

### Current State

These findings come from reading the code. The suite was not executed while drafting (see [Open Questions / Assumptions](#open-questions--assumptions)).

| Finding | Evidence |
| --- | --- |
| Main gameplay paths are untested | No test references `/shuffle`, `/pause`, `/resume`, `/api/health`, **Bonus Time**, the `0.98` rejection, cache headers, `scripts/stamp_cache.py`, or the **Telegram Bot** `inline_query` handler |
| API tests mostly test mocks | `tests/game/test_api.py` replaces `GameManager`, `WordGame`, and `WordManager`, and never runs the app startup |
| The Web UI has no tests | `src/game/static/js/app.js` is 710 lines, including iOS keyboard and viewport workarounds |
| Two test files sit outside the suite | `src/game/test_shuffle.py` is never run by CI; `src/game/test_metrics.py` contains no test functions |
| **Embedding Service** tests run in no CI job | `ci.yml` ignores `tests/embedding_service` |
| **Dictionaries** are absent in CI | `/data/` is gitignored, so tests that start the real app need their own word lists |
| Starting the app edits a tracked file | The startup lifespan rewrites `src/game/static/index.html` through `stamp_cache.main()` |
| Coverage scope is not defined | `[tool.coverage.run]` sets no `source`, so test files can count toward the 80% floor |

## Desired Outcomes & Invariants

1. **Four levels, each with one home, one purpose, and one command.**

   | Level | Location | Proves | Real parts | Runs |
   | --- | --- | --- | --- | --- |
   | Unit | `tests/<component>/` mirroring `src/` | Rules of one module | One module | Every PR |
   | Functional | `tests/functional/` | HTTP journeys through the assembled **Game API** | Everything except the **Embedding Service** | Every PR |
   | Browser | `e2e/` | Player journeys in the Web UI | The above plus a real browser engine | Every PR |
   | Device | Checklist in `docs/testing.md` | What emulation cannot show | Physical phones | Before releasing Web UI changes |

   A behavior is tested at the lowest level that can prove it. Higher levels cover the wiring and do not repeat rule permutations.
2. **One fake, at one boundary.** Functional and browser tests replace only the **Embedding Service**, using a single shared fake that validates traffic with the real `SimilarityRequest` and `SimilarityResponse` models from `src/embedding_service/models.py`. `EmbeddingClient`, `GameManager`, `WordGame`, and `WordManager` stay real. The fake's **Similarity Scores** depend only on the **Guess** and **Target Words**.
3. **Hermetic runs.** Unit, functional, and browser tests need no model weights, no `data/` directory, no secrets, and no internet access once dependencies and browsers are installed. Browser tests block all third-party requests, including Google Fonts and `telegram.org`.
4. **Clean runs.** Running any level leaves `git status --porcelain` unchanged, including `src/game/static/index.html`.
5. **No waiting on real time.** Tests contain no fixed sleeps. The countdown and client timer are driven by a controlled browser clock, and **Game Session** expiry by a patched server duration. Automatic retries are not enabled.
6. **Browser matrix.** The same browser tests run unchanged against four profiles:

   | Profile | Engine | Represents |
   | --- | --- | --- |
   | `desktop-chromium` | Chromium | Chrome and Edge on PC |
   | `desktop-firefox` | Firefox | Firefox on PC |
   | `android` | Chromium with the `Pixel 7` descriptor | Chrome on Android |
   | `iphone` | WebKit with the `iPhone 15` descriptor | Safari on iPhone |

7. **Emulation is not presented as device coverage.** `docs/testing.md` states that these profiles do not run iOS Safari or Android Chrome themselves and cannot open a real on-screen keyboard. The device checklist covers that remainder.
8. **Existing protection is kept.** No existing behavioral assertion is lost. Tests may be moved, merged, or rewritten against public seams, and the implementation summary maps every removed test to its replacement. The 80% floor is not lowered.
9. **Honest coverage scope.** Coverage measures `src/` and `scripts/` only. The only omissions are `src/embedding_service/main.py` (tested in its own job) and `scripts/extract_top2000.py` (one-off data script). If the corrected figure falls below 80%, add tests.
10. **Production behavior is unchanged.** No file under `src/` or `scripts/` changes, except for removing the two misplaced test files. If a new test exposes a product defect, mark it `xfail(strict=True)` with a reason and report it.
11. **The current CI contract still holds.** `.github/workflows/ci.yml` is not modified, and its test command passes without browsers or Playwright installed.

## Scope & Non-Goals

### In Scope

- Test reorganization, the shared fake, functional tests, and unit tests for the gaps listed above.
- The `e2e/` browser suite, its server harness, and an optional `e2e` dependency extra. The extra stays out of `all` so that `ci.yml` does not install it.
- `make` targets for each level, including one that serves the game with the fake on the local network so a phone can open it.
- A new workflow, `.github/workflows/test-extended.yml`, with one job per browser profile and one job for the **Embedding Service** tests.
- `docs/testing.md`: the levels, a "where does my test go" guide, commands, failure debugging, and the device checklist.
- The constitution updates listed below.

### Non-Goals

- Fixing product defects or refactoring `app.js`.
- A Node toolchain or JavaScript test framework.
- Cloud device farms, Appium, iOS Simulator, or Android Emulator automation.
- Pixel-comparison screenshots, load testing, and tests of real model quality.
- Automating the real Telegram clients. Browser tests use a stub of `window.Telegram.WebApp`.

### Proposed Constitution Updates

Applied during `execute`, after sign-off:

- `CODING_STANDARDS.md` (Testing): the four levels, the lowest-level rule, the single fake, no sleeps or retries, unique test file names, and the location of browser tests in `e2e/`.
- `AGENTS.md`: add `e2e/` and `docs/testing.md` to the component map, and state when to run the browser and **Embedding Service** suites. The existing check commands stay as they are.

`GLOSSARY.md` needs no change, because test levels are not game vocabulary.

## Acceptance & Verification

### Deterministic Checks

```bash
uv run --no-sync ruff format --check .
uv run --no-sync ruff check .
uv run --no-sync pymarkdown scan .
uv run --no-sync python -m coverage run -m pytest -v tests --ignore=tests/embedding_service
uv run --no-sync python -m coverage report -m --fail-under=80
```

With the `e2e` extra and Playwright browsers installed, all four profiles pass:

```bash
make test-e2e
```

With the `embedding` extra installed:

```bash
uv run --no-sync python -m pytest -v tests/embedding_service
```

### Functional Test Cases

All run through HTTP against the started app with small fixture **Dictionaries**.

1. **Start**: `en`, `de`, and `ru` each return 5 **Target Words** from the matching **Dictionary**, 5 **Lives**, and about 120 seconds.
2. **Successful Guess**: a match clears the word, refills to 5, adds `int(score * 100)`, and adds 2 seconds per cleared word. When all 5 words match, only 3 are cleared.
3. **Missed Guess**: costs one life; the fifth miss returns `game_over: true`.
4. **Rejected Guess**: a score above `0.98` returns 400 and leaves score, **Lives**, and **Target Words** unchanged. An empty word or one over 100 characters returns 422. Case and surrounding spaces are normalized.
5. **Shuffle**: returns 400 below 200 points; otherwise costs 200 and replaces all **Target Words**.
6. **Pause and resume**: paused time does not reduce the remaining time.
7. **Stop**: returns score and words found; the session then returns 404.
8. **PvP Challenge**: two sessions with the same **Seed** and language receive the same **Target Words** at the start and after the same **Guesses**.
9. **Embedding Service failure**: returns 500 and costs no life.
10. **HTTP surface**: health, `/metrics` authentication, the `/unmatched_route` grouping, client type labels, and cache headers for HTML and hashed assets.

### New Unit Test Cases

1. `scripts/stamp_cache.py` stamps all three assets, replaces placeholders, and is idempotent, using temporary files.
2. The `inline_query` handler produces three language challenges with `<seed>_<lang>` links, and a score card for `score <value> <seed>`.

### Browser Test Cases

Each runs on all four profiles. Any uncaught JavaScript exception fails the test.

1. **Full journey**: choose a language, start, watch the countdown, clear words, quit, and see the matching summary.
2. **Guess feedback**: a match updates words and score; a miss updates **Lives**; invalid input is not sent to the server.
3. **Game over**: losing the last life shows the game-over screen, and "Play Again" starts a new session. After time expires, the next **Guess** shows the game-over screen.
4. **Shuffle**: the button is disabled below 200 points and works above it.
5. **Help during play**: opening help pauses the timer, and closing it resumes the game.
6. **PvP link**: `?seed=&lang=` starts automatically, and two separate browser contexts show the same **Target Words**.
7. **Languages**: the interface switches between `en`, `de`, and `ru`, and all three have the same translation keys.
8. **Telegram**: with the stub, sharing calls `switchInlineQuery` with the score and **Seed**; without it, the fallback message appears.
9. **Layout**: in the start, game, and help screens nothing overflows horizontally. In the game screen, the score bar, input, and action buttons are fully visible.
10. **Reduced height**: with the viewport shortened to 400 px, as an open keyboard would do, the input stays visible and the page stays at scroll position 0.

### Proof That the Suite Works

- `git status --porcelain` gives the same output before and after each level.
- `python -m pytest tests --ignore=tests/embedding_service` passes in an environment without Playwright.
- For at least one rule in each automated level, temporarily breaking the product code makes a test fail. The implementation summary records which rules were tried, and the changes are reverted.

### Device Checklist Content

`docs/testing.md` contains a list that one person can follow on one iPhone (Safari and Telegram) and one Android phone (Chrome and Telegram): the keyboard does not cover the input or push the score bar off screen, the page does not scroll or zoom while typing, safe areas around the notch and home bar are respected, rotation and returning from the background keep the game usable, and sharing opens the Telegram chat picker. Each run records date, commit, device, OS version, and result.

### Human Follow-Up

After merging, a repository admin decides whether to make the new workflow jobs required checks. An agent cannot change that setting.

## Open Questions / Assumptions

### Questions for Sign-Off

1. **Are manual checks on physical phones acceptable for the device level?** Proposed default: yes, using the checklist above. The alternative is a paid cloud device service, which automates real iPhones but adds cost, a secret, and slower, less stable runs. That would be a separate work item.
2. **Should `.github/workflows/ci.yml` stay untouched?** Proposed default: yes, with the new jobs in a separate workflow, because the file is on the tamper watchlist. One consequence needs your attention: its formatting step runs `ruff format .` without `--check`, so it never fails on badly formatted code. Fixing that needs your explicit approval to edit the file.

### Assumptions

- The draft environment had no installed dependencies, and the package download was blocked. The current pass rate, corrected coverage figure, and Markdown lint result are therefore unknown. `execute` records the baseline before changing any tests.
- `execute` needs network access to update `uv.lock` and download browsers. If it has none, it reports the browser suite as unverified.
- Two behaviors look unintended and are candidates for separate issues. This work does not fix them, and the tests do not lock them in:
  - When the timer reaches `0:00`, the Web UI stays on the game screen until the next **Guess**.
  - Shared score links carry the **Seed** without a language, so the recipient has to choose one, and a different choice gives different words.

## Amendments

- 2026-12-27, from human feedback during `execute`: the `desktop-firefox` profile is deferred. Invariant 6 and `make test-e2e` require `desktop-chromium`, `android`, and `iphone`. The Firefox profile stays runnable by name, is left out of CI, and is tracked in [the follow-up ticket](follow-up-firefox.md).
