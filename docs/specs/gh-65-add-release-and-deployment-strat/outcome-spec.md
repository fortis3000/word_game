---
work_item: gh-65
issue_url: https://github.com/fortis3000/word_game/issues/65
artifact: outcome_spec
created_at: "2026-12-28T13:01:14Z"
---

# Outcome Spec: Releases and Deployment History (`gh-65`)

## Goal & Context

Nobody can currently tell which version of the game is live, what changed since the last deployment, or what to roll back to. The checkout has no version tags, no service reports a real version, and `make deploy` keeps no record. This work adds dated releases on GitHub, makes the running services report their version, and records every deployment, using only GitHub and the existing `make deploy`.

The current state, the options considered and later extensions are in the [Design Plan](design-plan.md).

## Desired Outcomes & Invariants

1. **One version, one source**: A release is a commit on `master` with a Git tag `vYYYY.MM.DD` (UTC date). Further releases on the same day add `.2`, `.3` and so on. The tag is the only place where the version is set. `version` in `pyproject.toml` does not change.
2. **One step to release**: A GitHub Actions workflow named "Release", started by hand, picks the next version and publishes a GitHub Release. GitHub generates the notes from the pull requests merged since the previous release.
3. **Only tested code is released**: The workflow stops with a clear message and creates nothing if:
   - it was not started on `master`,
   - `CI` or `Extended tests` has not succeeded for that exact commit, or
   - the commit already has a release.
4. **The server runs what was deployed**: The **Game API** and **Telegram Bot** run the code and configs built into their images. Compose no longer mounts `src/` or `configs/` over them. `data/`, `models/` and `configs/prometheus.yml` stay mounted.
5. **Services report their version**: `GET /api/health` returns `{"status": "ok", "version": "<version>"}`. `GET /health` of the **Embedding Service** returns the same version instead of the fixed `1.0.0`. The **Telegram Bot** logs it at startup. Anything not built by `make deploy` reports `dev`.
6. **The version cannot mislead**: `make deploy` takes the version from Git, not from the operator. A release shows its tag. Any other commit also shows its commit hash, and uncommitted changes to tracked files add `-dirty`. If Git cannot provide a version, `make deploy` stops before building.
7. **A broken Game API fails the deployment**: The game image gets a health check on `GET /api/health`, and `make deploy` waits for it, as it already does for the **Embedding Service**.
8. **Deployments leave a history**: Each `make deploy` that finishes or fails its start step adds one line to `deployments.log` in the server's checkout: UTC time, version, commit, and `ok` or `failed`. A failed build adds nothing, because the running services did not change. Git ignores the file, and no Make target or script shortens or deletes it.
9. **Rollback is a normal deployment**: Rolling back means checking out an older release tag and running `make deploy`. It is recorded like any other deployment.
10. **Restarts keep the version**: After a server reboot, `docker compose -f docker/docker-compose.yaml up -d` starts the same images with the same version.
11. **Nothing gets heavier**: A new version does not reinstall dependencies. The disk limits and cleanup order of [ADR-0008](../../adr/0008-bounded-disk-usage-on-a-single-server.md) still hold, and no volumes are deleted.
12. **No new infrastructure**: No registry, no server credentials in GitHub, no new Python packages. The workflow uses only GitHub's built-in token, with `contents: write` and `actions: read`.
13. **The game plays the same**: Routes, ports, rules and the Web UI do not change, apart from the version in the two health responses.

## Scope & Non-Goals

### In Scope

- The "Release" workflow and its script.
- Changes to `make deploy`, the Compose mounts and the three Dockerfiles.
- The version in both health responses and in the bot's startup log.
- Tests, living documentation and a new ADR, as listed in the [Design Plan](design-plan.md#file-by-file-map).

### Proposed Constitution Updates

To be applied by `execute` once approved at Spec Sign-Off:

- `GLOSSARY.md`: add two terms.
  - **Release**: a tested commit on `master`, published on GitHub with a date-based version tag and notes. _Avoid_: build, milestone.
  - **Deployment**: replacing the running services on the server with one version through `make deploy`. A rollback is a **Deployment** of an older **Release**. _Avoid_: rollout, publish.
- `CODING_STANDARDS.md`, "Containers": services built from this repository run code and configs from their image, so Compose does not mount `src/` or `configs/` over them.
- `CODING_STANDARDS.md`, new "Releases" section: the Git tag is the only version, so do not change `version` in `pyproject.toml` for a release. Pull request titles appear in the release notes, so write them for a reader.
- `CODING_STANDARDS.md`, "Configuration & Secrets": add `APP_VERSION`, which the image build sets.
- `AGENTS.md`: add the release script and workflow to the component map, and state that automated **Runs** never release or deploy.
- `docs/adr/`: add ADR-0009 on date-based releases and manual deployments.

### Non-Goals

- Deploying automatically after a release.
- Building images in CI or pulling them from a registry.
- A `CHANGELOG.md`, release branches, or a staging environment.
- Recreating releases or deployments from before this work.
- Versioning `data/` or `models/`. Git does not track their contents, so a release covers code, configs and Python packages only.
- Pinning the Prometheus image or the Python base image.
- Automatic restarts after a reboot.
- Editing `.github/workflows/ci.yml`.

## Acceptance & Verification

### Deterministic Checks

```bash
uv run --no-sync ruff format --check .
uv run --no-sync ruff check .
uv run --no-sync pymarkdown scan .
uv run --no-sync python -m coverage run -m pytest -v tests --ignore=tests/embedding_service
uv run --no-sync python -m coverage report -m --fail-under=80
```

Also run `make test-embedding`, `make test-e2e` and `make check-images`, because the changes touch `src/embedding_service/`, `src/game/` and `docker/`.

### Behavioral Test Cases

Tests 1 to 6 need neither Docker nor GitHub. They use stub commands, like the existing tests in `tests/docker/`.

1. **Version choice (1)**: the first release of a day gets `vYYYY.MM.DD`, the next one `.2`, and the one after `.10` gets `.11`. The date comes from a stub, not from the real clock.
2. **Release checks (2, 3)**: a commit that passed both workflows is published with generated notes and that exact commit as the target. Nothing is created on another branch, for a commit that already has a release, or when either workflow failed, is still running, or never ran.
3. **Workflow settings (2, 12)**: the workflow starts only by hand and requests exactly the two permissions above.
4. **Deployment steps (6, 7, 8, 11)**: `make deploy` passes the Git version to the build, starts the stack, records `ok`, and only then cleans up. A failed start records `failed`, exits with an error and skips the cleanup. A failed build, or a missing version, records nothing. The tests write to a temporary log, never to the real `deployments.log`.
5. **Images and mounts (4, 5, 11)**: no service built from this repository mounts `src/` or `configs/`. In all three Dockerfiles, the version defaults to `dev` and is set after the dependency install and the code.
6. **Health (5, 7)**: `GET /api/health` returns the configured version, and `dev` without one. The game image's health check succeeds on `200` and fails on an error response or a refused connection.
7. **Embedding Service version (5)**: `GET /health` returns the configured version (`make test-embedding`).
8. **Built images (5)**: `make check-images` passes a test version to each build and confirms that the container sees it.

Three existing tests encode behavior that this spec changes: the exact response of `GET /api/health`, the `1.0.0` in the **Embedding Service** test, and the exact list of `make deploy` commands. Update them to the new behavior without loosening them.

### Human Review

GitHub can only start the workflow by hand once it is on `master`, so the steps below happen after merge. `execute` MUST list them as outstanding.

1. Start the "Release" workflow, then check the tag and notes of the first release.
2. On the server, deploy that release by following the runbook. `https://verbotinbox.com/api/health` must show its version, and `deployments.log` must have one `ok` line.
3. After the second release, roll back to the first one and forward again. Confirm that both appear in the history.

## Open Questions / Assumptions

1. **Does anyone edit or update code on the server without running `make deploy`?** (blocking) Today the game and the bot run the server's checkout directly, so `git pull` changes the live Web UI at once. This work removes that, because otherwise the reported version could be wrong.
   - **Proposed default**: No. Every change goes through `make deploy`. A code-only deployment stays quick, because dependencies are cached.
2. **Are date-based versions right, such as `v2026.12.28`?** (blocking) They are hard to change once releases exist. The alternative is `v1.4.0`, where someone decides for each release how big the change is.
   - **Proposed default**: Yes. No other software depends on this project's version numbers, and a date shows at a glance how old the live version is.
3. **Should deploying stay a manual step on the server?** (blocking) Automatic deployment needs server access from GitHub. Each deployment also ends all running **Game Sessions** and **Live Duels**, so the timing matters.
   - **Proposed default**: Yes. The Design Plan describes how to add automation later.
4. **Is it enough to keep the deployment history on the server?** (non-blocking) It is lost if the server is lost. Releases and their notes stay on GitHub either way, and anyone can look up the live version.
   - **Proposed default**: Yes. Showing it on GitHub would need an access token on the server.
5. **Can the server fetch tags from GitHub?** (non-blocking) The server was not accessible, so this assumes a Git checkout with working `git fetch`, as `gh-60` did.
   - **Proposed default**: Yes.
