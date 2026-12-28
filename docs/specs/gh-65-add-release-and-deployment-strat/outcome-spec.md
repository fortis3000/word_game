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
2. **One step to release**: A GitHub Actions workflow named "Release", started by hand, picks the next version and publishes a GitHub Release. GitHub generates the notes from the pull requests merged since the previous release. Publishing a release changes nothing on the server.
3. **Only tested code is released**: The workflow stops with a clear message and creates nothing if:
   - it was not started on `master`,
   - `CI` or `Extended tests` has not succeeded for that exact commit, or
   - the commit already has a release.
4. **The server runs what was deployed**: The **Game API** and **Telegram Bot** run the code and configs built into their images. Compose no longer mounts `src/` or `configs/` over them, so every code change goes live through `make deploy`. `data/`, `models/` and `configs/prometheus.yml` stay mounted.
5. **Services report their version**: `GET /api/health` returns `{"status": "ok", "version": "<version>"}`. `GET /health` of the **Embedding Service** returns the same version instead of the fixed `1.0.0`. The **Telegram Bot** logs it at startup. Anything not built by `make deploy` reports `dev`.
6. **The version cannot mislead**: `make deploy` takes the version from Git, not from the operator. A release shows its tag. Any other commit also shows its commit hash, and uncommitted changes to tracked files add `-dirty`. If Git cannot provide a version, `make deploy` stops before building.
7. **A broken Game API fails the deployment**: The game image gets a health check on `GET /api/health`, and `make deploy` waits for it, as it already does for the **Embedding Service**.
8. **Deployments leave a history**: Each `make deploy` that finishes or fails its start step adds one line to `deployments.log` in the server's checkout: UTC time, version, commit, and `ok` or `failed`. A failed build adds nothing, because the running services did not change. Git ignores the file, and no Make target or script shortens or deletes it.
9. **Rollback is a normal deployment**: Rolling back means checking out an older release tag and running `make deploy`. It is recorded like any other deployment.
10. **Restarts keep the version**: After a server reboot, `docker compose -f docker/docker-compose.yaml up -d` starts the same images with the same version.
11. **Nothing gets heavier**: A new version does not reinstall dependencies. The disk limits and cleanup order of [ADR-0008](../../adr/0008-bounded-disk-usage-on-a-single-server.md) still hold, and no volumes are deleted.
12. **No new infrastructure or access**: No registry, no server credentials in GitHub, no new Python packages. The server's existing read-only access to the repository contents is enough for every step on the server. The workflow uses only GitHub's built-in token, with `contents: write` and `actions: read`.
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
- `docs/adr/`: add ADR-0009 on date-based releases and manual deployments. It also records the findings on automatic deployment and the access token, because specs are not kept up to date.

### Non-Goals

- Deploying automatically after a release. The Design Plan has the [investigation and estimate](design-plan.md#automatic-deployment-investigation).
- Sending deployment records to GitHub, unless question 1 below is answered differently.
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
2. On the server, deploy that release by following the runbook, with the existing read-only access to GitHub. `https://verbotinbox.com/api/health` must show its version, and `deployments.log` must have one `ok` line.
3. After the second release, roll back to the first one and forward again. Confirm that both appear in the history.

## Open Questions / Assumptions

Questions 1, 2, 3 and 5 of the first review are answered and included above. "Yes to 1 to 3" is read as accepting the proposed defaults: nobody changes code on the server without `make deploy`, versions are dates, and deploying stays manual. If someone does change code on the server directly, say so before sign-off, because invariant 4 ends that. The server can fetch tags with `git` and `gh`.

1. **Should the server get an access token to show deployments on GitHub?** (non-blocking, question 4 of the first review) The token would let `make deploy` send each result to GitHub, in addition to the file on the server.
   - **For**: The history survives the loss of the server. Everyone with access to the repository sees it without logging in to the server, including failed deployments.
   - **Against**: It is a second secret on the server that has to be renewed when it expires. `make deploy` needs extra code that copes with GitHub being down. A stolen token could create false deployment records, but could not change code or releases.
   - **Proposed default**: No token for now. As long as one person deploys, the file is enough, and an occasional copy of it covers the loss of the server. A yes changes invariants 8 and 12. Details are in the [Design Plan](design-plan.md#access-token-for-deployment-records).
2. **Should automatic deployment become a separate Work Item?** (non-blocking) There is a safe way: the server checks GitHub for a new release every few minutes and deploys it itself. This needs no new secrets and no access from GitHub to the server. In return, anyone who can publish a release can run code on the server.
   - **Proposed default**: Yes, after the three steps under Human Review have worked once. It would reuse everything built here and add roughly 400 lines, half of them tests.
