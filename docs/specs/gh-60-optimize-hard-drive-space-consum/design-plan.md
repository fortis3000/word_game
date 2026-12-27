---
work_item: gh-60
issue_url: https://github.com/fortis3000/word_game/issues/60
artifact: design_plan
created_at: "2026-12-27T21:57:35Z"
---

# Design Plan: Bounded Disk Usage on the Server (`gh-60`)

## Deliverable & Structural Map

### What Uses the Disk Today

| Cause | Evidence | Fix |
| --- | --- | --- |
| Every code change reinstalls all dependencies | All three Dockerfiles run `COPY src/` before the install step, so any code change invalidates it. The old image and its build cache stay on disk | Install first, copy code after; clean up in `make deploy` |
| GPU packages that are never used | `uv.lock` resolves PyTorch for Linux with CUDA. For `x86_64`, the `embedding` extra is 2.8 GB of compressed wheels, of which 2.2 GB is GPU-only. The image avoids this, but `make precompute-embeddings` on the server does not | CPU-only PyTorch in `pyproject.toml` |
| Unlimited container logs | Compose sets no log options. One **Guess** writes about 4.5 KB across both services, so 1 GB is roughly 220,000 guesses. Health checks and metric scrapes add about 2 MB a day | `local` log driver with a size limit |
| Build tools inside images | `uv`, `git`, `curl` and the `uv` cache stay in the final images | Mount `uv` during the build; remove `git` in the same step |
| Prometheus data | 15 days by default, with no size limit | Explicit time and size limits |
| Items outside this repository | System logs, proxy logs, a host `.venv`, and unused model files. `.worktreeinclude` puts `models/` at 2.3 GB; if the weights were cloned with Git, `.git` holds a second copy | Runbook section |

Wheel sizes come from `uv.lock`. The log figure comes from running the real `WordGame` with stand-ins for its third-party libraries and made-up scores, then adding Docker's default JSON wrapper, so treat it as approximate. Image sizes, build cache and actual server usage were **not** measured, because this Workspace had no access to Docker or the server.

At the measured rate, logs alone would need a lot of traffic to fill the disk. Images and build cache are the more likely cause, but only the server can confirm it.

### Deployment Flow

```mermaid
flowchart LR
    Start["make deploy"] --> Build["Build images"]
    Build --> Up["Start stack and wait"]
    Up --> Healthy{"Running and healthy?"}
    Healthy -->|"No"| Fail["Exit with error, delete nothing"]
    Healthy -->|"Yes"| Prune["Remove untagged images and old build cache"]
    Prune --> Report["Print Docker disk usage"]
```

### Dockerfile Shape

All three Dockerfiles follow this pattern. The example is the **Embedding Service**; the other two do not need `git`.

```dockerfile
FROM python:3.13-slim
WORKDIR /app
COPY pyproject.toml uv.lock ./
RUN --mount=from=ghcr.io/astral-sh/uv:<version>,source=/uv,target=/bin/uv \
    apt-get update && apt-get install -y --no-install-recommends git \
    && uv sync --locked --no-cache --extra embedding \
    && apt-get purge -y --auto-remove git && rm -rf /var/lib/apt/lists/*
ENV PATH="/app/.venv/bin:$PATH"
COPY configs/ /app/configs/
COPY src/ /app/src/
```

### File-by-File Map

| Path | Action | Responsibility |
| --- | --- | --- |
| `docker/embeddinggemma-cpu.Dockerfile` | Modify | The pattern above, and a health check using Python's `urllib` with the same timing |
| `docker/game.Dockerfile`, `docker/telegram-bot.Dockerfile` | Modify | The same pattern. The game image still runs `scripts/stamp_cache.py` after copying code |
| `docker/docker-compose.yaml` | Modify | One shared logging block used by all four services, Prometheus retention flags, and commands without `uv run` |
| `docker/check_images.sh` | Create | Build each Dockerfile, check the image contents, print sizes. Needs no `.env`, and removes the images it built |
| `pyproject.toml`, `uv.lock` | Modify | CPU-only PyTorch source for Linux |
| `Makefile` | Modify | `deploy` and `check-images` targets |
| `.github/workflows/docker-images.yml` | Create | Run `make check-images` on pull requests that change `docker/`, `pyproject.toml`, `uv.lock` or the workflow, and on manual dispatch |
| `tests/docker/test_disk_limits.py` | Create | Static tests 1 to 6 and the health check test from the Outcome Spec |
| `docs/operations/development-and-deployment.md` | Modify | `make deploy`, the new "Disk Usage" section, first-rollout steps, rollback, and advice to precompute embeddings off the server |
| `docs/architecture/c4.md` | Modify | Deployment topology: health check label, log and metrics limits, and deployment notes |
| `docs/architecture/business-process.md` | Modify | Process 3: generate **Pre-Calculated Embeddings** off the server, then copy them to it |
| `docs/architecture/call-diagrams.md` | Review | The health check flow stays the same. Update only if it names `curl` |
| `docs/adr/0008-bounded-disk-usage-on-a-single-server.md` | Create | Record the decisions below |
| `docs/adr/README.md`, `docs/README.md`, `docs/specs/README.md` | Modify | Index entries, including the ADR range in `docs/README.md` |
| `docs/testing.md` | Modify | `make check-images` and `tests/docker/` |
| `AGENTS.md`, `CODING_STANDARDS.md` | Modify | The updates approved in the Outcome Spec |

`docs/architecture/api-and-data.md` needs no change.

### Runbook: Disk Usage Section

- **Before the first deployment**: if the disk is nearly full, free space first with `docker image prune -f` and `docker builder prune -af`. Neither affects running containers. The first build needs room for a complete new set of images.
- **First deployment**: it recreates every container, which deletes the current logs and ends running **Live Duels**.
- **Precomputing**: run `make precompute-embeddings` on a development machine and copy `data/processed/embeddings/` to the server. If it was ever run on the server, delete the leftover `.venv` and clear the `uv` cache.
- **System logs**: set `SystemMaxUse=200M` for journald, and check that the reverse proxy rotates its logs.
- **Model files**: remove evaluated candidates that are no longer needed, and a `.git` directory inside the model folder.
- **Never run**: `docker compose down -v` or `docker system prune --volumes`. Both can delete the Prometheus history.

## Key Trade-Offs & Decisions

1. **Limit log size instead of removing log lines.** A limit holds under any traffic. Fewer lines would only delay the problem, and most of them are in `src/game/main.py`, where edits also require mutation testing. The cost is that older logs disappear: the game container keeps roughly its last 17,000 guesses.
2. **`local` log driver instead of `json-file` with limits.** It compresses rotated files, and `docker compose logs` still works. The cost is that other tools cannot read the files directly. Nothing in this repository does.
3. **Limits in Compose instead of Docker's global settings.** They are versioned, tested, and apply on the next deployment. Containers started outside this Compose file are not covered.
4. **Single-stage builds instead of multi-stage.** Multi-stage is the usual advice for small images. On a server that also builds, it keeps the Python environment twice: once in the builder's cache and once in the image. Mounting `uv` and removing `git` within one step gives the same small image with one copy.
5. **No cache mounts, for the same reason.** They speed up rebuilds by keeping downloaded packages on the disk we are trying to free. The cost is a full download when dependencies change.
6. **CPU-only PyTorch in `pyproject.toml` instead of a flag in one Dockerfile.** One setting then covers the image, the server, CI and Linux development. `torch` must become a direct dependency of the `embedding` extra, because `uv` applies a package source only to declared dependencies. The cost is that Linux GPU users would have to override it; [ADR-0001](../../adr/0001-decoupled-embedding-microservice.md) already commits to CPU inference.
7. **Fixed `uv` version, floating Python base image.** `uv:latest` changes often, and each change would reinstall everything. `python:3.13-slim` also changes, but it brings security updates, and `make deploy` removes what it replaces.
8. **Clean up in `make deploy` instead of a scheduled job.** Deployments create the waste, so they should remove it, and nothing has to be installed on the server. The cost is that running Compose directly skips the cleanup.
9. **Keep building on the server.** Building in CI and pulling from a registry would remove the build cache completely, but it needs a registry, credentials, and changes to `ci.yml`. Reconsider it if usage is still too high after this work.

## Dependencies & Risk Notes

- **Package downloads are required.** Updating the lockfile needs PyPI, GitHub and `download.pytorch.org`. PyPI file downloads were denied in this Workspace. If `execute` cannot reach them, it must escalate and not edit `uv.lock` by hand.
- **Lockfile changes must stay small.** Use `uv lock` without `--upgrade`, and keep PyTorch at the same version. If the CPU index lacks that version for either architecture, stop and escalate.
- **Embedding Service versions may change.** The image currently installs the newest versions allowed at build time, so locking may move some packages back. The locked versions are the ones the tests use. After rollout, check `/health` and play one game in each language.
- **Hidden dependencies.** `sentence-transformers` or `transformers` might call `git` or `curl` at runtime. The import checks in `make check-images` and the health check on the server cover this.
- **Working directory.** The images no longer install the project itself. Imports from `src` rely on starting in `/app`, which `uvicorn` and `python -m` both support.
- **Build cache cleanup.** `--filter until=24h` is used because size-based flags differ between Docker versions. If the filter removes more than expected, the next build is slower but still correct.
- **Shared Docker host.** Removing untagged images and old build cache affects the whole Docker installation. This is safe for running containers, but other projects on the server would rebuild more slowly.
- **Rollback.** Old images are removed after a successful deployment, so rolling back means checking out the previous commit and running `make deploy`. If dependencies did not change, this reuses the cached layers.
- **CI.** The `build_docker_images` job in `ci.yml` keeps working unchanged, but it does not build the game image. The new workflow does.
