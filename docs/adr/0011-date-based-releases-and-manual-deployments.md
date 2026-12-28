# ADR-0011: Date-Based Releases and Manual Deployments

## Status

Accepted

## Date

2026-12-28

## Context

Nobody could tell which version was live, what had changed, or what to roll back to. There were no version tags, the services reported no real version, and `make deploy` kept no record. Compose also mounted the server's `src/` and `configs/` over the code in the images, so a `git pull` changed the live game without a deployment.

One person runs one server ([ADR-0008](0008-bounded-disk-usage-on-a-single-server.md)). The server can only read the repository on GitHub. A solution should need no new service and no new secret.

## Decision

- **Version**: a **Release** is a Git tag `vYYYY.MM.DD` on a tested commit of `master`, with `.2`, `.3` and so on for more releases on the same UTC day. The tag is the only place where a version is set.
- **Release**: a GitHub Actions workflow, started by hand, checks the commit, chooses the version and publishes a GitHub Release with generated notes. It never touches the server.
- **Deployment**: the operator checks out a tag on the server and runs `make deploy`. A rollback is the same with an older tag.
- **Images**: services run the code and configs of their image. `make deploy` takes the version from Git and builds it into the last image layer.
- **History**: `make deploy` adds one line per **Deployment** to `deployments.log` on the server. It accepts any commit, but the recorded version shows when it was not a **Release**.

This removes the `src/` mount that [ADR-0003](0003-vanilla-js-web-app-and-cache-stamping.md) describes as a trade-off. The rest of that decision still holds.

## Consequences

### Positive

- The health responses show what is live, and the history shows what to roll back to.
- No registry, no server access from GitHub, and no new secret or package.
- A new version does not reinstall dependencies.
- Each later extension, such as automatic deployment, adds to these pieces without replacing them.

### Negative and Trade-Offs

- A date does not show how big a change is. The notes do.
- Commits pushed directly to `master` are not listed in the notes, only in the comparison link.
- Changing code on the server needs a build.
- A rollback builds the old version again, and does not restore model files or **Pre-Calculated Embeddings**.
- The history exists only on the server and is lost with it, unless someone copies it.
- The workflow can only be tried for real on `master`, so its logic is in a script with tests.

## Alternatives Considered

- **Semantic versions**: rejected because no other software depends on this project, so nobody needs to know if an upgrade is compatible.
- **`CHANGELOG.md`**: rejected because it would repeat the pull request titles.
- **Release tools such as `release-please`**: rejected because they need a strict commit message format that this project does not use.
- **Version in `pyproject.toml`**: rejected because the Dockerfiles copy this file before installing, so every release would reinstall PyTorch.
- **Version as a Compose environment variable**: rejected because starting the stack after a reboot would recreate the containers with a wrong version.
- **Refusing to deploy unreleased commits**: rejected because `make deploy` is also used for first-time setup and emergencies.
- **Deployment records on GitHub**: postponed until a second person needs the history. The server would need a token with `Deployments: write`. That is a second secret to renew, and a stolen one could create false records, but not change code. It should be separate from the read-only access, so that a problem with it cannot block `git fetch`.
- **Automatic deployment**: postponed until a release, a deployment and a rollback have worked by hand. The safest way is a timer on the server that looks for new releases, because it needs no new access. SSH access or a GitHub runner on the server would let GitHub run commands there. With a timer, anyone who can publish a release can run code on the server. It therefore needs two-factor login for everyone with write access, protection for `master` and `v*` tags, a lock against parallel deployments, and a memory of releases it already tried.
- **Images from a registry**: postponed, as in ADR-0008.

## References

- [`scripts/release.sh`](../../scripts/release.sh)
- [`.github/workflows/release.yml`](../../.github/workflows/release.yml)
- [`Makefile`](../../Makefile)
- [`src/utils/version.py`](../../src/utils/version.py)
- [Releasing and Deploying runbook](../operations/development-and-deployment.md#releasing-and-deploying)
