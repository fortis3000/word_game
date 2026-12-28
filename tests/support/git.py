"""Temporary Git repositories, independent of the developer's Git settings."""

from dataclasses import dataclass
import os
from pathlib import Path
import subprocess


def git_environment() -> dict[str, str]:
    """Return the environment without variables that point Git to another repository."""
    env = {name: value for name, value in os.environ.items() if not name.startswith("GIT_")}
    identity = {
        f"GIT_{role}_{field}": value
        for role in ("AUTHOR", "COMMITTER")
        for field, value in (("NAME", "Test"), ("EMAIL", "test@example.com"))
    }
    return env | identity | {"GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1"}


@dataclass
class GitRepository:
    path: Path

    def git(self, *arguments: str) -> str:
        result = subprocess.run(
            ["git", *arguments],
            cwd=self.path,
            env=git_environment(),
            capture_output=True,
            text=True,
            check=True,
        )
        return result.stdout.strip()

    def commit(self) -> str:
        """Commit all files, also without a change, and return the commit hash."""
        self.git("add", "--all")
        self.git("commit", "--quiet", "--allow-empty", "--message", "Change")
        return self.git("rev-parse", "HEAD")


def create_repository(path: Path) -> GitRepository:
    path.mkdir()
    repository = GitRepository(path)
    repository.git("init", "--quiet", "--initial-branch", "master")
    return repository
