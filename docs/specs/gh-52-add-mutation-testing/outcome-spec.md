---
work_item: gh-52
issue_url: https://github.com/fortis3000/word_game/issues/52
artifact: outcome_spec
created_at: "2026-12-27T12:51:27Z"
---

# Outcome Spec: Mutation Testing for the Core Game Rules (`gh-52`)

## Goal & Context

CI enforces 80% line coverage, but coverage only shows that a line ran, not that a test would notice if it were wrong. This work adds a repeatable mutation testing command for the core game rules, uses it to close the test gaps it exposes, and records a score floor so the tests cannot silently weaken.

This spec targets `master` at `b04c709`, which includes the layered test suite from `gh-51`. That suite already pins the `0.98` rejection, **Bonus Time** for one **Guess**, a single pause, expiry, and the 200-point **Shuffle** cost. Reading the new tests still shows gaps: nothing checks a **Similarity Score** equal to the threshold, score or **Bonus Time** adding up over several **Guesses**, more than one pause, or malformed **Dictionary** rows. Mutation testing finds such gaps systematically.

## Desired Outcomes & Invariants

1. **One command**: `make mutation-test` runs mutation testing end to end by calling `uv run --no-sync python scripts/run_mutation_tests.py`. It needs no network access, model weights, `data/` directory, secrets, `embedding` or `e2e` extra, or running services.
2. **Initial targets**: exactly `src/game/main.py` and `src/data/loader.py` are mutated. The target list lives in one config file, so adding a module needs no code change.
3. **The working tree is never mutated**: mutation runs in a temporary copy of the working tree that includes uncommitted edits. `git status --porcelain` is identical before and after a run, including a run that fails or is interrupted with Ctrl-C.
4. **Baseline first**: the selected tests run once against unmutated code. If they fail, the command stops without testing any mutant.
5. **Defined score**: mutation score is `100 * killed / (killed + survived)`. A mutant that times out counts as killed. If any mutant has no result, or ends in a tool error, the run is invalid and reports no passing score. A run with zero mutants is also invalid.
6. **Exit codes**: `0` when the score is at or above the floor, `1` when it is below, and `2` for a baseline failure or an invalid run.
7. **Actionable report**: each run prints the killed, survived, and total counts, the score, the floor, and the file, line, and diff of every surviving mutant.
8. **Stronger tests**: new unit tests pin the behaviors below, which no unit or functional test checks at `b04c709`. They use the public methods of `WordManager` and `load_words()`, and control time with the existing `FakeClock` in `tests/support/clock.py`:
   - A **Similarity Score** exactly equal to the threshold clears the **Target Word**.
   - The total score adds up over several successful **Guesses**.
   - **Bonus Time** adds up over several successful **Guesses**.
   - Paused time adds up over at least two pause/resume cycles.
   - Resuming a **Game Session** that is not paused has no effect.
   - `load_words()` skips a row with fewer than two columns and keeps the words around it.

   Further tests are added where the first mutation run shows a meaningful survivor. Behavior already pinned by an existing unit or functional test is not tested again.
9. **Measured floor**: after the new tests land, the floor is set to the measured score rounded down to a whole percent. The execute report states the measured counts. The floor is never estimated, and later changes may raise it but not lower it without human approval.
10. **Survivors are explained**: the execute report lists the remaining survivors, grouped as equivalent mutants, the interactive `main()` loop, or accepted gaps. Production code is not changed or annotated just to raise the score.
11. **Existing behavior is unchanged**: no game rule, API contract, or **PvP Challenge** **Seed** sequence changes. If a new test exposes a product defect, it is marked `xfail(strict=True)` with a reason, as `docs/testing.md` prescribes, and reported. It is not fixed here.
12. **Pull request CI is unchanged**: neither `.github/workflows/ci.yml` nor `.github/workflows/test-extended.yml` is edited. Mutation testing runs in its own workflow, weekly and on manual dispatch, and does not block pull requests.
13. **Isolated dependency**: the tool is in a new `mutation` optional extra, locked in `uv.lock`. Like `e2e`, it is not part of `all`, so `ci.yml` does not install it. Existing locked versions do not change.

## Scope & Non-Goals

### In Scope

- `pyproject.toml` and `uv.lock`: the `mutation` extra.
- `configs/mutation.toml`: targets, test command, and per-mutant timeout.
- `scripts/run_mutation_tests.py`, with unit tests in `tests/scripts/test_run_mutation_tests.py`.
- `Makefile`: the `mutation-test` target.
- `.github/workflows/mutation.yml`: the scheduled and manual workflow.
- New behavior tests in `tests/game/test_game_main.py` and `tests/data/test_loader.py`.
- `docs/testing.md`: a mutation testing section covering the command, what it measures, how to read survivors, and how the floor changes. This file owns test commands, so `README.md` is not edited.
- `docs/operations/development-and-deployment.md`: the `mutation` entry in the list of extras.
- `docs/specs/README.md`: a `gh-52` row in the specification index.
- The `AGENTS.md` and `CODING_STANDARDS.md` updates below, once approved at Spec Sign-Off.

### Proposed Constitution Updates

- `AGENTS.md` (Tooling & Verification Rules): run `make mutation-test` when changing `src/game/main.py` or `src/data/loader.py` (needs the `mutation` extra). It stays separate from the required Deterministic Checks.
- `CODING_STANDARDS.md` (Testing): do not lower the mutation score floor without human approval, and do not change production code only to raise the score.

`GLOSSARY.md` needs no change, because mutation testing is not game vocabulary.

### Non-Goals

- Mutating `src/game/api.py`, `src/embedding_service/`, `src/telegram_bot/`, `src/data/embeddings.py`, `scripts/`, or the JavaScript Web UI.
- Reaching a 100% mutation score.
- Making mutation testing a required pull request check, or adding it as a fifth test level.
- Reorganizing the `gh-51` test suite.
- Refactoring production code.

## Acceptance & Verification

**Precondition**: the branch must contain `b04c709`. `git merge-base --is-ancestor b04c709 HEAD` must exit `0` before `execute` starts work. If it does not, stop and ask for the rebase.

The workspace needs the `lint`, `test`, `telegram`, `game`, and `mutation` extras, installed in one `uv sync` call because `uv sync` removes extras that are not listed. All existing Deterministic Checks must pass:

```bash
uv run --no-sync ruff format --check .
uv run --no-sync ruff check .
uv run --no-sync pymarkdown scan .
uv run --no-sync python -m coverage run -m pytest -v tests --ignore=tests/embedding_service
uv run --no-sync python -m coverage report -m --fail-under=80
```

| Check | Proves |
| --- | --- |
| `make mutation-test` completes with exit code `0`; its counts and score are quoted in the execute report | 1, 2, 5, 7, 9 |
| `git status --porcelain` output matches before and after a full run and after a run interrupted partway | 3 |
| Runner unit tests, with the mutation tool's subprocess calls mocked: at floor, below floor, baseline failure, missing results, tool error, timeout counted as killed, zero mutants | 4, 5, 6 |
| Runner unit test: the source tree is unchanged and the temporary copy is removed when a run raises an exception | 3 |
| One or more new tests for each behavior listed in invariant 8 | 8 |
| Before and after mutation runs: the execute report names the mutants that the new tests kill | 8 |
| The standard test command passes in an environment without the `mutation` extra | 12, 13 |
| `git diff b04c709 --stat -- src .github/workflows/ci.yml .github/workflows/test-extended.yml` is empty | 10, 11, 12 |
| Review of the `uv.lock` diff: only packages needed by `mutation` are added | 13 |
| Review of `mutation.yml`: only `schedule` and `workflow_dispatch` triggers, read-only `contents` permission, and an explicit job timeout | 12 |

The `git diff` check assumes that `master` has not moved past `b04c709`. If it has, compare against the merge base with `master` instead.

The workflow itself can only be exercised on GitHub after merge. The execute report must say that it has not been run.

## Open Questions / Assumptions

No open questions. The human feedback on the first draft was "rebase on the latest master and proceed". It raised no objection to the proposed defaults, so they are adopted as assumptions:

- **The issue adds no further requirements.** Its body and comments were never readable while writing this spec; only the title, "Add mutation testing", was available. If the issue does say more, raise it at Spec Sign-Off.
- **Mutation testing does not block pull requests.** It runs weekly and on demand. Reconsider once its runtime and stability are known.
- **The two initial target modules are right.** They hold the game rules and **Dictionary** loading, and their tests are fast and deterministic.

Further assumptions:

- `execute` runs in a workspace with network access to PyPI, or one already hydrated with the new extra. The spec workspace had an empty `.venv`, so no baseline test run, coverage figure, Markdown lint result, or mutation score exists yet. The gaps in invariant 8 come from reading the tests.
- `b04c709` is the latest `master` known locally. The remote could not be contacted to confirm that nothing newer exists.
