"""Reads the Docker files and runs Make targets with a stub ``docker`` command."""

from dataclasses import dataclass
import os
from pathlib import Path
import subprocess

import yaml

from tests.support.git import git_environment

REPO_ROOT = Path(__file__).resolve().parents[2]
DOCKER_DIR = REPO_ROOT / "docker"
DOCKERFILES = sorted(DOCKER_DIR.glob("*.Dockerfile"))


def compose_services() -> dict[str, dict]:
    return yaml.safe_load((DOCKER_DIR / "docker-compose.yaml").read_text())["services"]


def instructions(dockerfile: Path) -> list[str]:
    """Return Dockerfile instructions without comments, one string per instruction."""
    lines = [
        line for line in dockerfile.read_text().splitlines() if not line.lstrip().startswith("#")
    ]
    joined = "\n".join(lines).replace("\\\n", " ")
    return [" ".join(line.split()) for line in joined.splitlines() if line.strip()]


@dataclass
class DockerStub:
    """A ``docker`` command that records its arguments and fails on request."""

    directory: Path

    @property
    def log(self) -> Path:
        return self.directory / "calls.log"

    @property
    def deploy_log(self) -> Path:
        """Replaces the real ``deployments.log`` in every command."""
        return self.directory / "deployments.log"

    def run(self, *command: str, fail_on: str = "", cwd: Path = REPO_ROOT) -> tuple[int, list[str]]:
        """Return the exit code and all ``docker`` calls so far."""
        self.directory.mkdir(exist_ok=True)
        stub = self.directory / "docker"
        stub.write_text(
            "#!/bin/sh\n"
            'echo "$*" >> "$STUB_LOG"\n'
            'if [ -n "$STUB_FAIL_ON" ]; then\n'
            '  case "$*" in *"$STUB_FAIL_ON"*) exit 1 ;; esac\n'
            "fi\n"
        )
        stub.chmod(0o755)
        env = git_environment() | {
            "PATH": f"{self.directory}{os.pathsep}{os.environ['PATH']}",
            "STUB_LOG": str(self.log),
            "STUB_FAIL_ON": fail_on,
            "DEPLOY_LOG": str(self.deploy_log),
        }
        result = subprocess.run(command, cwd=cwd, env=env, capture_output=True, text=True)
        calls = self.log.read_text().splitlines() if self.log.exists() else []
        return result.returncode, calls
