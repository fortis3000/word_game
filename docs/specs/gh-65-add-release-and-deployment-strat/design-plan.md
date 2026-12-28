---
work_item: gh-65
issue_url: https://github.com/fortis3000/word_game/issues/65
artifact: design_plan
created_at: "2026-12-28T13:01:14Z"
---

# Design Plan: Releases and Deployment History (`gh-65`)

## Deliverable & Structural Map

### Current State

| Finding | Evidence | Consequence |
| --- | --- | --- |
| No releases | The local clone has no Git tags. `pyproject.toml` still has the template's `0.0.1` | Nothing to name in a deployment or rollback |
| No real version at runtime | `GET /api/health` returns only a status. The **Embedding Service** always answers `1.0.0` | Nobody can tell what is live |
| The images are not what runs | Compose mounts `../src` over the code in `game-app` and `telegram-bot`, and `../configs` over the bot's configs | A `git pull` changes the live Web UI without a deployment, so any recorded version could be wrong |
| Deployments leave no trace | `make deploy` builds, starts and cleans up, but records nothing | The version to roll back to has to be guessed |
| A broken **Game API** can pass | Only the **Embedding Service** has a health check | A history would record broken deployments as successful |
| A version in `pyproject.toml` would be costly | All three Dockerfiles copy `pyproject.toml` and `uv.lock` before installing, and both contain the project version | Every release would reinstall all packages, including PyTorch |

The maintainer confirmed that the server uses `git` and `gh` with read-only access to the repository contents, and accepted that every change goes through `make deploy`.

GitHub, its documentation and the server were not accessible from this Workspace. Existing GitHub Releases, whether the repository is public, and its settings are therefore unverified. Statements below about GitHub permissions, runners and notifications come from general knowledge. Check them against GitHub's documentation before building on them.

### Release and Deployment Flow

```mermaid
flowchart LR
    subgraph GitHub["GitHub"]
        Merge["Merge pull request to master"] --> Checks["CI and Extended tests"]
        Checks --> Start["Operator starts the Release workflow"]
        Start --> Gate{"On master, checks passed, not yet released?"}
        Gate -->|"No"| Stop["Stop, create nothing"]
        Gate -->|"Yes"| Publish["Create tag and GitHub Release with notes"]
    end
    subgraph Server["Server"]
        Checkout["Fetch and check out a release tag"] --> Build["make deploy: build images with the version"]
        Build --> Up["Start stack and wait until healthy"]
        Up -->|"Healthy"| Ok["Record ok, then clean up"]
        Up -->|"Failed"| Failed["Record failed, exit with error"]
        Failed --> Previous["Pick the last ok version in deployments.log"]
        Previous --> Checkout
    end
    Publish --> Checkout
```

### Operator Commands

Release: on GitHub, open Actions, choose "Release", and run it on `master`.

Deploy, or roll back with an older tag:

```bash
git fetch --tags
git checkout v2026.12.28
make deploy
curl https://verbotinbox.com/api/health
```

`gh release list` shows the available versions, and `gh release view <version>` shows the notes. Reading them needs no more than the server's current access.

A fix for a live problem takes the same path: merge, release, deploy. If that is too slow, roll back first.

### Shape of the Changes

These sketches show the intent and have not been run.

`scripts/release.sh`, called by the workflow after a checkout with full history:

1. Stop unless the workflow runs on `master`.
2. Stop if the commit already has a `v*` tag.
3. For `ci.yml` and `test-extended.yml`, stop unless the latest push run for this commit succeeded (`gh run list --workflow … --commit … --event push`).
4. Choose the version from the UTC date and the existing tags. Compare the suffix as a number, so that `.10` comes after `.9`.
5. Run `gh release create <version> --target <commit> --title <version> --generate-notes`.

End of each Dockerfile, after the code is copied, so that a new version changes only the last layer:

```dockerfile
ARG APP_VERSION=dev
ENV APP_VERSION=$APP_VERSION
```

`make deploy`:

```make
DEPLOY_LOG ?= deployments.log

# 1. version = git describe --tags --match 'v*' --always --dirty; stop if it is empty
# 2. docker compose build --build-arg APP_VERSION=<version>
# 3. docker compose up -d --wait, then append "<UTC time> <version> <commit> ok|failed"
# 4. stop here if step 3 failed; otherwise clean up as today
```

Example history:

```text
2026-12-28T18:02:11Z v2026.12.28 1f0c2ab… ok
2026-12-30T09:15:40Z v2026.12.30 77de901… failed
2026-12-30T09:21:03Z v2026.12.28 1f0c2ab… ok
```

### File-by-File Map

| Path | Action | Responsibility |
| --- | --- | --- |
| `.github/workflows/release.yml` | Create | Manual start only, the two permissions, one release at a time, and a call to the script |
| `scripts/release.sh` | Create | The five steps above |
| `Makefile` | Modify | `deploy` as above. `DEPLOY_LOG` exists so that tests can use a temporary file |
| `docker/docker-compose.yaml` | Modify | Remove the `../src` mounts from `game-app` and `telegram-bot`, and the `../configs` mount from `telegram-bot` |
| `docker/*.Dockerfile` | Modify | `APP_VERSION` in all three. The game image also gets a health check, written like the one in the **Embedding Service** image but on port `8080` and `/api/health` |
| `docker/check_images.sh` | Modify | Build with a test version and check it inside each container |
| `src/utils/version.py` | Create | Read `APP_VERSION` in one place, with `dev` as the default |
| `src/game/api.py`, `src/embedding_service/main.py`, `src/telegram_bot/__main__.py` | Modify | Report the version. In the **Embedding Service** this replaces `1.0.0` in both the health response and the FastAPI metadata |
| `tests/scripts/test_release.py` | Create | Tests 1 to 3 of the Outcome Spec |
| `tests/docker/test_deployment.py` | Create | Tests 4 to 6, except the `/api/health` response |
| `tests/docker/test_disk_limits.py` | Modify | The new `make deploy` commands, with a temporary `DEPLOY_LOG` in every test that runs the target. Share the Docker stub instead of copying it |
| `tests/functional/test_http_surface.py`, `tests/embedding_service/test_embedding_service_main.py` | Modify | The version in both health responses |
| `docs/operations/development-and-deployment.md` | Modify | New "Releasing and Deploying" section that replaces the current deployment and rollback paragraphs: release, deploy, verify, roll back, read the history, first rollout. Add `APP_VERSION` to the variable table |
| `docs/architecture/c4.md` | Modify | GitHub as an external system. In the deployment topology: removed mounts, the new health check, `deployments.log`. Rewrite the notes on mounts and health checks |
| `docs/architecture/business-process.md` | Modify | New Process 6: Release, Deployment and Rollback |
| `docs/architecture/call-diagrams.md` | Modify | Section 6: the version in both health responses, and the **Game API** health check |
| `docs/architecture/api-and-data.md` | Modify | Both health responses |
| `docs/adr/0009-date-based-releases-and-manual-deployments.md` | Create | The decisions below, including the findings on the access token and automatic deployment. Mention that the mount described in ADR-0003 is gone |
| `docs/adr/README.md`, `docs/README.md`, `docs/specs/README.md` | Modify | Index entries, the ADR range, and an ownership row naming GitHub Releases as the source for release history |
| `docs/testing.md` | Modify | What the new tests cover, and that device checklist results go into the release notes |
| `AGENTS.md`, `CODING_STANDARDS.md`, `GLOSSARY.md` | Modify | The updates approved in the Outcome Spec |

`.gitignore` and `.dockerignore` already exclude `*.log`, so `deployments.log` needs no new entry.

## Key Trade-Offs & Decisions

1. **Dates instead of semantic versions.** Semantic versions tell dependent software whether an upgrade is safe, and nothing depends on this project. Dates need no decision and can be computed. The cost is that the number does not show how big a change is; the notes do.
2. **GitHub Releases instead of a `CHANGELOG.md`.** Notes come from pull request titles, so there is no second text to maintain. The cost is that commits pushed directly to `master` appear only in the comparison link. 8 of the 39 commits so far have no pull request number in their title.
3. **A workflow instead of a local `make release`.** The workflow always sees the commit that GitHub tested, and needs no tools or clean checkout on the operator's machine. It is also the natural place for later automation. The cost is that it can only be tried for real after merging, so its logic lives in a script that tests can run.
4. **No release tool such as `release-please` or `semantic-release`.** They derive versions from a strict commit message format that recent commits do not follow, and they add configuration for problems this project does not have.
5. **Manual deployment instead of automatic.** The first releases should show that the steps work before anything runs them unattended. A deployment also ends all running games ([ADR-0005](../../adr/0005-in-memory-game-sessions-and-bounded-metrics.md), [ADR-0007](../../adr/0007-live-duels-over-websockets.md)), so a person should pick the moment. A safe way to automate this later is [described below](#automatic-deployment-investigation).
6. **Remove the code mounts.** Without this, a recorded version would only describe the checkout at deployment time. The cost is that code edits on the server need a build. Local development uses Uvicorn with `--reload` and is not affected.
7. **Version built into the image instead of a Compose environment variable.** With a variable, the documented `docker compose up -d` after a reboot would recreate every container with the wrong version, because Compose compares the configuration. This was confirmed with `docker compose config --hash`: a changed environment variable gives a different hash, and a changed build argument does not.
8. **A text file on the server instead of GitHub's deployment records.** It needs no token and works when GitHub is down. The cost is that it is visible only on the server and lost with it. The alternative is [described below](#access-token-for-deployment-records). At under 100 bytes per line it needs no size limit.
9. **Warn through the version instead of blocking unreleased code.** `make deploy` also serves first-time setup and emergencies, so it accepts any commit. The health response and the history then show that it was not a release.
10. **Rollback rebuilds.** Keeping old images would make it faster, but works against [ADR-0008](../../adr/0008-bounded-disk-usage-on-a-single-server.md). If the dependencies did not change and are still in the build cache, only the code layers are rebuilt.

### Access Token for Deployment Records

The server's current GitHub access can only read the repository. GitHub can also show deployments on the repository page, under an environment such as "production", with version, time and result. To send them, the server needs a token with one more permission, `Deployments: write`, limited to this repository. `make deploy` would write to the file as planned and then send the same record to GitHub.

| For | Against |
| --- | --- |
| The history survives the loss of the server | A second secret on the server. When it expires, records are missing until someone renews it |
| Everyone with access to the repository sees the history without logging in to the server | More code in `make deploy`, with tests. A GitHub outage must not fail a deployment |
| Failed deployments are visible, which the health response alone does not show | A stolen token can create false deployment records. It cannot change code or releases, because that needs `Contents: write` |
| A later monitoring or automation step can read the records from GitHub | A personal token belongs to one person, so all records carry that person's name |

**Recommendation**: no token for now. As long as one person deploys, the file answers the same questions, and an occasional copy of it to another machine covers the loss of the server. The token becomes worthwhile when a second person needs the history.

**If the answer is yes**: use a separate token instead of extending the current one, so that a problem with it cannot block `git fetch`. The size is about 30 lines plus tests. Invariants 8 and 12 of the Outcome Spec change.

### Automatic Deployment (Investigation)

**Result**: There is a safe way, if the server fetches releases itself instead of letting GitHub in. It is not part of this work.

| Option | New access | Main risk | Size |
| --- | --- | --- | --- |
| **Server checks GitHub for new releases** (recommended) | None. The current read-only access is enough | Anyone who can publish a release can run code on the server | Small: one script, a timer, one workflow step |
| GitHub logs in to the server over SSH | An SSH key stored in GitHub, and an SSH port that accepts GitHub's many changing addresses | A leaked key opens the server, unless it is restricted to one command | Small to medium: one job, a restricted user, key renewal |
| GitHub's runner installed on the server | A permanent GitHub agent with Docker access | Any workflow that targets the runner executes on the server. In a public repository, this can include pull requests from strangers | Medium: installation, updates, isolation |
| Images from a registry, with an updater on the server | Registry credentials, and an updater with Docker access | Changes to Compose or `configs/prometheus.yml` are missed, because only images are updated | Large: builds move to CI |

The recommended option would work like this:

1. The operator starts the "Release" workflow at a quiet moment, because it now also leads to a deployment.
2. A systemd timer on the server asks GitHub for the latest release every 5 minutes.
3. If that release is on `master` and was never tried before, the server checks it out and runs `make deploy`. Because it tries each release only once, it neither repeats a failed release nor undoes a rollback.
4. The workflow waits until `https://verbotinbox.com/api/health` shows the new version, and fails after a time limit. GitHub then notifies the person who started it.

It is only safe under these conditions:

- **GitHub accounts protect the server.** Docker access is equivalent to root access. Today a person still has to check out a release before it runs. Without that step, everyone with write access needs two-factor login, `master` needs protection, and only the workflow should be able to create `v*` tags.
- **Some releases stay manual.** If a release needs new model files or a new value in `.env`, the operator stops the timer first and deploys by hand.
- **Only one deployment runs at a time.** `make deploy` needs a lock against a manual and an automatic run at the same moment.
- **The timer remembers what it tried.** A failed build leaves no line in `deployments.log`, so that file alone is not enough.
- **The script survives its own update.** Checking out a release also replaces the running script, so it must be loaded completely first.
- **The check in step 4 has a gap.** It sees only the **Game API**. If the **Telegram Bot** fails to start, the workflow still succeeds, and only `deployments.log` shows the failure.

Estimate for the recommended option:

| Item | Estimate |
| --- | --- |
| Code and documentation | About 400 lines: script 60, timer files 20, workflow step 15, tests 200, runbook, diagrams and a new ADR 100 |
| Agent time | A few minutes of writing for one **Run**, plus the checks, which could not be timed in this Workspace |
| Work for the maintainer | One review, the GitHub settings above, installing and enabling the timer, and watching the first automatic deployment |
| Running cost | No new service or secret. 288 small requests to GitHub per day, and a few minutes of workflow time per release |
| Benefit | Saves one login and three commands per release, and reports a failed deployment on GitHub |

**Recommendation**: a separate **Work Item**, after a manual release, a deployment and a rollback have each worked once. It adds to the code from this work without replacing any, but it changes the rule that publishing a release does not touch the server.

### Later Extensions

None of these is part of this work. Each one adds to the pieces above without replacing them.

| Extension | Worth it when | Builds on |
| --- | --- | --- |
| Deploy automatically after a release | The manual steps have worked once | A timer on the server that runs the same commands, as described above |
| Build in CI and pull from a registry | Builds strain the server, or rollbacks must be faster | The release tag becomes the image tag |
| Show deployments on GitHub | A second person needs the history | `make deploy` sends the same record to GitHub, as described above |
| Group release notes by type | Notes become too long to scan | Pull request labels and a `.github/release.yml` file |

## Dependencies & Risk Notes

- **First release**: with no earlier tag, the generated notes may list every pull request so far. The operator can edit them on GitHub. Rollback targets exist only from this release on; an older commit can still be deployed by its hash, but it uses the old `make deploy` and leaves no record.
- **First deployment on the server**: until now, the running container could rewrite `src/game/static/index.html` in the checkout, which can block `git checkout`. The committed hashes currently match the files, so no difference is expected. The runbook should start with `git status` and explain `git restore` for this file.
- **Expired access on the server**: if the repository is private and the read-only token expires, `git fetch` fails and no new release can be deployed. The running services are not affected, and rolling back to a tag that was already fetched still works. The runbook should say how to renew the token.
- **Data is not versioned**: if a release switches the embedding model, rolling back also needs the previous model weights and **Pre-Calculated Embeddings**. Otherwise the **Embedding Service** refuses to start. The runbook must say so.
- **Version override**: Make lets `make deploy VERSION=…` replace a variable, which would put a false version on the current checkout. Compute the version inside the recipe, or protect it with `override`.
- **Git ownership**: running `make deploy` with `sudo` in a checkout owned by another user can make Git refuse to answer. Invariant 6 turns this into an early stop.
- **Interrupted deployments**: pressing Ctrl-C during the start step can leave no record. The live version is still visible in the health response.
- **More health traffic**: the new check calls `GET /api/health` every 30 seconds. This adds access log lines, which the log limit covers, and requests in `http_requests_total` under the existing path label.
- **Release permissions**: anyone with write access to the repository can start the workflow.
- **`APP_VERSION` in `.env`**: Compose passes `.env` to the containers, so a value there would hide the real version. The runbook must say not to set it.
- **Game image in CI**: `ci.yml` does not build the game image, and `docker-images.yml` runs only when image inputs change. A game image that fails to build is then first noticed by `make deploy`, before the running services change.
