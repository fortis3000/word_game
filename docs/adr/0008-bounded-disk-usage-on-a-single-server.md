# ADR-0008: Bounded Disk Usage on a Single Small Server

## Status

Accepted

## Date

2026-12-27

## Context

All services run on one server with a 40 GB SSD, which also builds the images. Nothing limited how much disk space container logs, metrics, old images and build cache could take. Every code change reinstalled all dependencies, including PyTorch, and left the previous copy on disk. On Linux, `uv.lock` also selected PyTorch with GPU packages, although [ADR-0001](0001-decoupled-embedding-microservice.md) commits to CPU inference.

## Decision

Everything the deployment writes to disk has a limit or is cleaned up by the deployment itself:

- **Logs**: every Compose service uses Docker's `local` log driver with a size limit. What the services log does not change.
- **Metrics**: Prometheus has explicit time and size limits.
- **Images**: Dockerfiles install dependencies from `uv.lock` in one layer before copying code. `uv` is mounted during that step and `git` is removed within it, so neither stays in the image. Builds are single-stage and use no cache mounts.
- **PyTorch**: Linux installs it from its CPU package index. This is set once in `pyproject.toml` and applies to images, the server, CI and development.
- **Cleanup**: `make deploy` removes untagged images and old build cache, but only after the new stack is up. It never touches volumes.

The values are in [`docker/docker-compose.yaml`](../../docker/docker-compose.yaml) and the [`Makefile`](../../Makefile).

## Consequences

### Positive

- Log size no longer depends on traffic, and a code change adds little to the disk.
- Images contain the same package versions that the tests use.
- The limits are versioned and tested, and nothing has to be installed on the server.

### Negative and Trade-Offs

- Older logs are lost once the limit is reached, and other tools cannot read the log files directly.
- A dependency change downloads every package again.
- Running Compose directly skips the cleanup.
- The cleanup covers the whole Docker installation, so other projects on the same server may rebuild more slowly.
- Old images are gone after a deployment, so a rollback has to rebuild.
- Linux developers with a GPU have to override the PyTorch source.
- PyTorch is pinned to an exact version, so an upgrade needs an edit in `pyproject.toml`.

## Alternatives Considered

- **Log less**: rejected because it only delays the problem, while a limit holds under any traffic.
- **`json-file` driver with limits**: rejected because `local` also compresses rotated files, and `docker compose logs` works with both.
- **Limits in Docker's global settings**: rejected because they are not versioned with the project.
- **Multi-stage builds**: rejected because a server that also builds would keep the Python environment twice, in the build cache and in the image.
- **Cache mounts**: rejected because they speed up builds by keeping downloads on the disk this decision protects.
- **Scheduled cleanup job**: rejected because deployments create the waste, so they can remove it.
- **Build in CI and pull from a registry**: postponed. It would remove the build cache from the server, but needs a registry and credentials.

## References

- [`docker/check_images.sh`](../../docker/check_images.sh)
- [`tests/docker/test_disk_limits.py`](../../tests/docker/test_disk_limits.py)
- [Disk Usage runbook](../operations/development-and-deployment.md#disk-usage)
- [C4 and Deployment Architecture](../architecture/c4.md)
