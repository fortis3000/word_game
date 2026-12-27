---
work_item: gh-60
issue_url: https://github.com/fortis3000/word_game/issues/60
artifact: outcome_spec
created_at: "2026-12-27T21:57:35Z"
---

# Outcome Spec: Bounded Disk Usage on the Server (`gh-60`)

## Goal & Context

The server has a 40 GB SSD, and nothing in the current setup limits how much of it container logs, old images and build cache can take. The largest cause visible in the repository is the Dockerfile order: every deployment that changes code reinstalls all dependencies, including PyTorch, and leaves the previous copy on disk. This work gives each of these a limit, makes the images smaller, and adds one deployment command that cleans up after itself.

The findings and their evidence are in the [Design Plan](design-plan.md#what-uses-the-disk-today). They come from the repository only, because the server was not accessible.

## Desired Outcomes & Invariants

1. **Logs are bounded**: Every service in `docker/docker-compose.yaml` uses Docker's `local` log driver with `max-size: 10m` and `max-file: "5"`. That is at most 50 MB per container and 200 MB in total. `docker compose logs` keeps working.
2. **Metrics are bounded**: Prometheus sets both `--storage.tsdb.retention.time=15d` and `--storage.tsdb.retention.size=1GB`. 15 days is today's implicit default.
3. **Code changes do not reinstall dependencies**: In all three Dockerfiles, the dependency layer depends only on the base image, a fixed `uv` version, `pyproject.toml` and `uv.lock`. Application code and configs are copied after it.
4. **No GPU packages on Linux**: `uv.lock` contains no `nvidia-*`, `cuda-*` or `triton` packages, and PyTorch for Linux comes from its CPU package index on both `x86_64` and `aarch64`. Locked versions of all other packages stay the same, and macOS keeps using PyPI.
5. **Images install from the lockfile**: All three images install exactly the versions in `uv.lock`. Today the **Embedding Service** image ignores it.
6. **Images hold only what runs**: No image contains `uv`, `git`, or a package download cache. The **Embedding Service** health check no longer needs `curl`, and keeps its endpoint, timing and pass/fail behavior.
7. **Containers do not install at startup**: Services start directly from the image's virtual environment, not through `uv run`.
8. **One deployment command**: `make deploy` builds the images, starts the stack and waits until it is running and healthy. Only then does it remove untagged images and build cache unused for 24 hours, and print Docker's disk usage. If any step fails, it exits with an error and skips the cleanup.
9. **Data is never at risk**: No Make target, script or runbook step deletes Docker volumes, `data/`, or the model weights in use.
10. **The game behaves the same**: Ports, routes, environment variables, bind mounts, startup order and log messages do not change.
11. **The runbook covers the rest of the disk**: A "Disk Usage" section lists each thing that uses space, how to measure it, and its limit or cleanup command. It covers the items outside this repository: system logs, reverse proxy logs, a leftover `.venv` or `uv` cache, and unused model files.

## Scope & Non-Goals

### In Scope

- `docker/docker-compose.yaml` and the three Dockerfiles.
- The CPU-only PyTorch source in `pyproject.toml` and the updated `uv.lock`.
- `make deploy`, `make check-images`, and a workflow that builds and checks the images when their inputs change.
- Tests for the limits, the living documentation, and a new ADR, as listed in the [Design Plan](design-plan.md).

### Proposed Constitution Updates

To be applied by `execute` once approved at Spec Sign-Off:

- `CODING_STANDARDS.md`: add a "Containers" section. Every Compose service has a log size limit. Dockerfiles install dependencies from `uv.lock` before copying code, and do not use cache mounts. PyTorch on Linux stays CPU-only.
- `CODING_STANDARDS.md`: add `tests/docker/` to the unit test folders. It covers `docker/` and the deployment target.
- `AGENTS.md`: run `make check-images` when changing `docker/`, `pyproject.toml` or `uv.lock` (needs Docker).
- `docs/adr/`: add ADR-0008 on bounded disk usage on a single small server.

No `GLOSSARY.md` changes are needed.

### Non-Goals

- Building images in CI and pulling them from a registry.
- Changing what the services log. A size limit solves the disk problem without touching the game rules.
- Changing the embedding model, its weights, or the pinned `transformers` commit.
- Reducing RAM usage.
- Changing server settings automatically. Steps outside the repository are documented for the operator.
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

Also run `uv lock --check`, `make test-embedding` (the PyTorch source changes) and `make check-images`.

### Behavioral Test Cases

Tests 1 to 6 are static checks in `tests/docker/` and need no Docker.

1. **Log limits (1)**: every service in the Compose file, including any added later, has the required driver and options.
2. **Metrics limits (2)**: the Prometheus command contains both retention flags.
3. **Layer order (3, 5)**: in each Dockerfile, only `pyproject.toml` and `uv.lock` are copied before the dependency install. The install uses the lockfile, the `uv` version is fixed, and there is no cache mount.
4. **CPU-only lockfile (4)**: `uv.lock` has no GPU packages, and the Linux PyTorch wheels cover both architectures.
5. **Startup commands (7)**: no Compose command starts with `uv`.
6. **Safe deployment (8, 9)**: `make deploy` cleans up only after the start step succeeds. Its commands contain no volume removal, no `system prune`, and no removal of tagged images.
7. **Image contents (5, 6, 7)**: `make check-images` builds all three images. In each one it imports the service's main libraries and confirms that `uv`, `git` and the package cache are absent. In the **Embedding Service** image it also confirms that `torch.version.cuda` is `None`. It prints the image sizes.
8. **Health check (6)**: the new health check command succeeds on a `200` response, and fails on `503` or a refused connection.

### Human Review

- The pull request states the image sizes printed by the new workflow. If `execute` has no Docker access, it MUST say so and MUST NOT estimate them.
- After merge, the operator follows the runbook on the server and posts `df -h /` and `docker system df` from before and after to the issue. The operator then deploys a code-only change and confirms that the dependency step is reported as `CACHED`. `execute` MUST list these steps as outstanding.

## Open Questions / Assumptions

1. **Are images built on the server itself, from a Git checkout?** (blocking) The runbook describes `docker compose up --build`, but the real procedure is not recorded.
   - **Proposed default**: Yes. `make deploy` replaces that command.
2. **Can older logs be deleted, including the record of submitted Guesses?** (blocking) The first deployment removes all current container logs, and this cannot be undone. After that, only the newest 50 MB per container is kept.
   - **Proposed default**: Yes. Docker already deletes a container's logs whenever it is recreated. If you want to keep the old ones, copy them off the server first.
3. **What is using the space on the server now?** (non-blocking) If the main cause is outside Docker, the runbook steps matter more than the code changes. This read-only command shows it: `df -h /; docker system df -v; sudo du -sh /var/lib/docker/containers; journalctl --disk-usage; du -sh .venv models ~/.cache/uv`.
   - **Proposed default**: Proceed without it, and measure during rollout.
4. **Is 15 days of metrics, up to 1 GB, enough?** (non-blocking)
   - **Proposed default**: Yes.
5. **Should the Embedding Service stop being reachable from the internet?** (non-blocking) Compose publishes port `8000` on all network interfaces without authentication, and the service writes each request to its log twice. Outsiders can therefore use its CPU and, until this work ships, fill the disk. The game itself uses only the internal network.
   - **Proposed default**: Handle it in a separate issue, because something outside this repository may use the port. The log limit already removes the disk risk.
