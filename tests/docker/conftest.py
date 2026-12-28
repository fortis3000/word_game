"""A stub ``docker`` command and a checkout to deploy from."""

import shutil

import pytest

from tests.support.docker import REPO_ROOT, DockerStub
from tests.support.git import GitRepository, create_repository


@pytest.fixture
def docker_stub(tmp_path) -> DockerStub:
    return DockerStub(tmp_path / "stub")


@pytest.fixture
def checkout(tmp_path) -> GitRepository:
    """A repository with this Makefile, checked out at release ``v2026.12.28``."""
    repository = create_repository(tmp_path / "checkout")
    for name in ("Makefile", ".gitignore"):
        shutil.copy(REPO_ROOT / name, repository.path)
    repository.commit()
    repository.git("tag", "v2026.12.28")
    return repository
