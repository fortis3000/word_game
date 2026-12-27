---
work_item: gh-52
issue_url: https://github.com/fortis3000/word_game/issues/52
artifact: design_plan
created_at: "2026-12-27T12:51:27Z"
---

# Design Plan: Mutation Testing for the Core Game Rules (`gh-52`)

## Deliverable & Structural Map

`make mutation-test` starts a small runner script. The runner copies the working tree to a temporary directory, runs the mutation tool there, reads the results, and compares the score with the floor.

| Path | Action | Responsibility |
| --- | --- | --- |
| `pyproject.toml`, `uv.lock` | Modify | Add the `mutation` extra: `DS_project[test,game]` plus `cosmic-ray`, following the `e2e` extra. Leave `all` unchanged. |
| `configs/mutation.toml` | Create | Cosmic Ray config: the two target modules, the per-mutant timeout, and the test command. |
| `scripts/run_mutation_tests.py` | Create | Copy the tree, run the baseline, run the mutants, print the report, return the exit code. Holds the floor as one named constant, with a `--fail-under` override for local use. |
| `tests/scripts/test_run_mutation_tests.py` | Create | Unit tests for scoring, exit codes, and cleanup, with subprocess calls mocked. |
| `tests/game/test_game_main.py` | Modify | Add the `WordManager` tests from invariant 8 of the Outcome Spec, reusing the file's `clock` fixture and `manager_holding_first_five()` helper. |
| `tests/data/test_loader.py` | Modify | Add the malformed-row test and cover other meaningful survivors in `load_words()` and `load_config()`. |
| `Makefile` | Modify | Add the `mutation-test` target and its `.PHONY` entry. |
| `.github/workflows/mutation.yml` | Create | Weekly and manual run on Python 3.13, with the same setup steps as `test-extended.yml`. Installs only the `mutation` extra and calls `make mutation-test`. |
| `docs/testing.md` | Modify | Mutation testing section, a row in the commands table, and the install command. Refers to the floor's location without repeating its value. |
| `docs/operations/development-and-deployment.md` | Modify | Add `mutation` to the list of extras. |
| `docs/specs/README.md` | Modify | Add `gh-52` to the specification index. |
| `AGENTS.md`, `CODING_STANDARDS.md` | Modify | The updates approved in the Outcome Spec. |

The test command is `python -m pytest -x -q tests/game tests/data/test_loader.py tests/functional`. The fast unit tests come first, so most mutants should be killed before the functional tests start. The runner itself is started by `uv run`, so `python` resolves to the workspace environment.

The temporary copy holds `src/`, `tests/`, `scripts/`, `configs/`, and `pyproject.toml`. It excludes `.git`, `.venv`, `data/`, `models/`, and any `.env` file. Two conditions must hold inside it:

- Tests run with the copy as the current directory, because `src/game/api.py` mounts `src/game/static` by relative path.
- `src` resolves to the copy and not the original tree. The `pythonpath = ["."]` pytest setting should ensure this, but the runner still checks it before testing mutants, because otherwise every mutant would appear to survive.

### Architecture Documents

No updates are needed to `docs/architecture/c4.md`, `docs/architecture/business-process.md`, `docs/architecture/call-diagrams.md`, or `docs/architecture/api-and-data.md`. This is development tooling, and no service, component boundary, lifecycle state, route, or game rule changes. No ADR is proposed either: the tool choice is easy to reverse and is recorded below.

### Order of Work

1. Confirm that the branch contains `b04c709`, then run the existing checks to record a baseline.
2. Add the extra, then confirm the tool facts listed under Dependencies & Risk Notes.
3. Build the runner and its unit tests.
4. Run it once and record the starting score and survivors.
5. Add the behavior tests, then rerun and set the floor from the measured result.
6. Add the workflow and documentation.

## Key Trade-Offs & Decisions

- **Cosmic Ray instead of mutmut.** Two properties of this repository drive the choice. All imports use the `src.` prefix, which mutmut 3 is understood to reject at runtime. The target code also logs heavily with f-strings, and mutmut mutates string literals and call arguments, which would bury real gaps under log-message survivors. The cost is speed: Cosmic Ray starts a new test process for each mutant.
- **A temporary copy instead of mutating in place.** Cosmic Ray edits source files on disk while it runs, so an interrupted run could leave a mutated game rule in the working tree. Copying costs little and removes that risk.
- **A small runner instead of plain Makefile commands.** Isolation, cleanup, the import check, and separate exit codes for "score too low" and "run invalid" are hard to do reliably in Make. The runner must stay thin and use the tool's own commands for generating mutants and running them.
- **Unit and functional tests decide whether a mutant is killed.** `CODING_STANDARDS.md` says higher test levels must not repeat lower ones, and some `WordGame` wiring (**Shuffle**, pause, resume) is tested only in `tests/functional/`. With unit tests alone, that wiring would show up as false gaps and invite duplicate tests. The cost is a slower run for mutants that survive the unit tests. Browser tests are excluded because they need Playwright and are too slow to repeat for every mutant.
- **Extend existing test files instead of adding a new one.** `gh-51` gave each module's rules one home, and the needed fixtures are already there.
- **Two modules instead of all of `src/`.** A narrow start keeps the runtime reasonable and the survivor list readable. Adding a module later is a config change plus a new measured floor.
- **A measured floor instead of a chosen target.** No score has been measured yet, so any number in this plan would be a guess.
- **Weekly instead of per pull request.** Runtime is unknown, and a slow or unstable check would delay unrelated work. The cost is that a regression may take up to a week to show, unless the author runs the command locally.

## Dependencies & Risk Notes

- **Depends on `gh-51`.** The plan uses `tests/support/clock.py`, `tests/functional/`, and `tests/scripts/`, which exist only from `b04c709` onward. The branch had no commits of its own when this was written, so updating it is a fast-forward.
- **Tool facts are unverified.** PyPI and documentation access was denied while writing this plan, so the statements about Cosmic Ray and mutmut come from general knowledge. Before building on them, `execute` must confirm from the installed package that Cosmic Ray:
  - installs on Python 3.13 and accepts a list of target modules;
  - runs against `src.`-prefixed imports;
  - exposes killed, survived, and incomplete or error results in a form the runner can read;
  - reports a timed-out mutant separately or as killed.
- **If any of those checks fails, stop and escalate** as a spec defect. Do not switch tools or relax the scoring rules silently.
- **Coverage now includes `scripts/`.** The new runner counts toward the 80% floor, so its unit tests must cover it properly. It must not be added to the coverage `omit` list.
- **Lockfile changes.** The new extra brings in transitive packages. Use `uv lock` without `--upgrade` so existing pins hold, including the Git-pinned `transformers`.
- **Workspace setup.** The spec workspace had an empty Python 3.14 environment. `execute` needs a hydrated one, preferably on Python 3.13 to match CI, since available mutations can differ between versions.
- **Infinite loops.** Some mutants will never finish. The per-mutant timeout must be well above the measured baseline duration, including the functional tests, so that slow machines do not record false kills.
- **Runtime.** Measure it during `execute`, report it, and set the workflow's job timeout from it.
- **Survivors in `main()`.** The interactive loop in `src/game/main.py` has no tests, so its mutants will survive and lower the score. They are reported rather than suppressed.
- **Documentation checks.** `tests/docs/test_docs_integrity.py` fails on broken links in living docs, so the new index row and any links in `docs/testing.md` must resolve.
- **Reversibility.** Everything here is development tooling. Removing the extra, config, script, and workflow undoes it with no runtime effect.
