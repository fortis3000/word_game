"""Disk limits of the deployment: Compose settings, Dockerfiles, lockfile and Make targets.

Nothing here needs Docker. A stub ``docker`` command records what the scripts would run.
"""

from dataclasses import dataclass
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
import os
from pathlib import Path
import re
import shlex
import subprocess
import sys
import threading
import tomllib

from packaging.markers import Marker
import pytest
import yaml

REPO_ROOT = Path(__file__).resolve().parents[2]
DOCKER_DIR = REPO_ROOT / "docker"
DOCKERFILES = sorted(DOCKER_DIR.glob("*.Dockerfile"))
CPU_INDEX = "https://download.pytorch.org/whl/cpu"
UV_MOUNT_RE = re.compile(r"--mount=from=ghcr\.io/astral-sh/uv:(\S+?),source=/uv,target=/bin/uv")

every_dockerfile = pytest.mark.parametrize("dockerfile", DOCKERFILES, ids=lambda path: path.stem)


def compose_services() -> dict[str, dict]:
    return yaml.safe_load((DOCKER_DIR / "docker-compose.yaml").read_text())["services"]


def instructions(dockerfile: Path) -> list[str]:
    """Return Dockerfile instructions without comments, one string per instruction."""
    lines = [
        line for line in dockerfile.read_text().splitlines() if not line.lstrip().startswith("#")
    ]
    joined = "\n".join(lines).replace("\\\n", " ")
    return [" ".join(line.split()) for line in joined.splitlines() if line.strip()]


def install_position(steps: list[str]) -> int:
    positions = [i for i, step in enumerate(steps) if step.startswith("RUN") and "uv sync" in step]
    assert len(positions) == 1, "expected exactly one dependency install step"
    return positions[0]


# Compose


def test_every_service_limits_its_log_size():
    services = compose_services()

    assert services
    for name, service in services.items():
        assert service.get("logging") == {
            "driver": "local",
            "options": {"max-size": "10m", "max-file": "5"},
        }, name


def test_prometheus_limits_metrics_by_time_and_size():
    command = compose_services()["prometheus"]["command"]

    assert "--storage.tsdb.retention.time=15d" in command
    assert "--storage.tsdb.retention.size=1GB" in command


def test_services_start_without_uv():
    for name, service in compose_services().items():
        command = service["command"]
        words = shlex.split(command) if isinstance(command, str) else command
        assert Path(words[0]).name not in {"uv", "uvx"}, name


# Dockerfiles


def test_all_dockerfiles_are_checked():
    built = {
        Path(service["build"]["dockerfile"]).name
        for service in compose_services().values()
        if "build" in service
    }

    assert {path.name for path in DOCKERFILES} == built


@every_dockerfile
def test_dependency_layer_depends_only_on_the_lockfile(dockerfile):
    steps = instructions(dockerfile)
    before_install = steps[: install_position(steps)]
    copied = [
        source
        for step in before_install
        if step.startswith(("COPY", "ADD"))
        for source in step.split()[1:-1]
    ]

    assert sorted(copied) == ["pyproject.toml", "uv.lock"]


@every_dockerfile
def test_dependencies_come_from_the_lockfile_and_leave_no_cache(dockerfile):
    steps = instructions(dockerfile)
    install = steps[install_position(steps)]

    assert "--locked" in install
    assert "--no-cache" in install
    assert "pip install" not in " ".join(steps)
    assert "type=cache" not in " ".join(steps)


@every_dockerfile
def test_uv_is_mounted_at_a_fixed_version_and_never_copied(dockerfile):
    steps = instructions(dockerfile)
    mount = UV_MOUNT_RE.search(steps[install_position(steps)])

    assert mount and re.fullmatch(r"\d+\.\d+\.\d+", mount.group(1))
    assert not [step for step in steps if step.startswith("COPY --from")]


def test_images_install_one_runtime_extra_and_no_development_tools():
    extras = {}
    for path in DOCKERFILES:
        steps = instructions(path)
        install = steps[install_position(steps)]
        extras[path.stem] = re.findall(r"--extra (\S+)", install)
        # Without this flag, uv also installs a "dev" dependency group as soon as one exists
        assert "--no-dev" in install.split(), path.name
        assert "--all-extras" not in install, path.name

    assert extras == {
        "embeddinggemma-cpu": ["embedding"],
        "game": ["game"],
        "telegram-bot": ["telegram"],
    }


def test_all_dockerfiles_use_the_same_uv_version():
    assert len({UV_MOUNT_RE.search(path.read_text()).group(1) for path in DOCKERFILES}) == 1


# Lockfile


@pytest.fixture(scope="module")
def locked_packages() -> list[dict]:
    return tomllib.loads((REPO_ROOT / "uv.lock").read_text())["package"]


def test_lockfile_has_no_gpu_packages(locked_packages):
    names = {package["name"] for package in locked_packages}

    assert not {n for n in names if n.startswith(("nvidia-", "cuda-")) or n == "triton"}


@pytest.mark.parametrize("machine", ["x86_64", "aarch64"])
def test_linux_gets_pytorch_from_the_cpu_index(locked_packages, machine):
    project = next(package for package in locked_packages if package["name"] == "ds-project")
    linux = {"sys_platform": "linux", "platform_system": "Linux", "platform_machine": machine}
    selected = [
        dependency
        for dependency in project["optional-dependencies"]["embedding"]
        if dependency["name"] == "torch"
        and ("marker" not in dependency or Marker(dependency["marker"]).evaluate(linux))
    ]

    assert [dependency.get("source") for dependency in selected] == [{"registry": CPU_INDEX}]
    torch = next(
        package
        for package in locked_packages
        if package["name"] == "torch" and package["source"] == {"registry": CPU_INDEX}
    )
    urls = [wheel["url"] for wheel in torch["wheels"]]
    assert [url for url in urls if re.search(rf"-cp313-cp313-\w*linux\w*_{machine}\.whl", url)]


# Make targets and scripts


@dataclass
class DockerStub:
    """A ``docker`` command that records its arguments and fails on request."""

    directory: Path

    @property
    def log(self) -> Path:
        return self.directory / "calls.log"

    def run(self, *command: str, fail_on: str = "") -> tuple[int, list[str]]:
        stub = self.directory / "docker"
        stub.write_text(
            "#!/bin/sh\n"
            'echo "$*" >> "$STUB_LOG"\n'
            'if [ -n "$STUB_FAIL_ON" ]; then\n'
            '  case "$*" in *"$STUB_FAIL_ON"*) exit 1 ;; esac\n'
            "fi\n"
        )
        stub.chmod(0o755)
        env = os.environ | {
            "PATH": f"{self.directory}{os.pathsep}{os.environ['PATH']}",
            "STUB_LOG": str(self.log),
            "STUB_FAIL_ON": fail_on,
        }
        result = subprocess.run(command, cwd=REPO_ROOT, env=env, capture_output=True, text=True)
        return result.returncode, self.log.read_text().splitlines()


@pytest.fixture
def docker_stub(tmp_path) -> DockerStub:
    return DockerStub(tmp_path)


def test_deploy_cleans_up_after_the_stack_is_healthy(docker_stub):
    exit_code, calls = docker_stub.run("make", "deploy")

    compose = "compose -f docker/docker-compose.yaml"
    assert exit_code == 0
    assert calls == [
        f"{compose} build",
        f"{compose} up -d --wait",
        "image prune -f",
        "builder prune -f --filter until=24h",
        "system df",
    ]


@pytest.mark.parametrize("failing_step", [" build", " up "])
def test_failed_deploy_deletes_nothing(docker_stub, failing_step):
    exit_code, calls = docker_stub.run("make", "deploy", fail_on=failing_step)

    assert exit_code != 0
    assert failing_step in calls[-1]
    assert not [call for call in calls if "prune" in call]


def test_commands_never_delete_volumes_or_tagged_images():
    text = "\n".join(
        path.read_text() for path in [REPO_ROOT / "Makefile", *sorted(DOCKER_DIR.glob("*.sh"))]
    )

    for forbidden in (
        r"\bdown\b.*(\s-v\b|--volumes)",
        r"system prune",
        r"volume (rm|prune)",
        r"image prune.*(\s-\w*a|--all)",
        r"rm .*\b(data|models)\b",
    ):
        assert not re.search(forbidden, text), forbidden


@pytest.mark.parametrize("failing_step", ["", "run "])
def test_image_check_removes_the_images_it_built(docker_stub, failing_step):
    exit_code, calls = docker_stub.run("make", "check-images", fail_on=failing_step)

    built = {re.search(r"-t (\S+)", call).group(1) for call in calls if call.startswith("build")}
    removed = {call.split()[-1] for call in calls if call.startswith("image rm")}
    assert (exit_code == 0) == (failing_step == "")
    assert built and built == removed
    if not failing_step:
        assert len(built) == len(DOCKERFILES)


# Health check of the Embedding Service


@pytest.fixture
def health_server():
    """Serve ``GET /health`` with a status chosen by the test."""

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(self.server.status if self.path == "/health" else 404)
            self.end_headers()

        def log_message(self, *args):
            pass

    server = HTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever)
    thread.start()
    yield server
    server.shutdown()
    thread.join()
    server.server_close()


def run_health_check(port: int) -> int:
    """Run the command from the Dockerfile, with this Python and another port."""
    steps = instructions(DOCKER_DIR / "embeddinggemma-cpu.Dockerfile")
    health_check = next(step for step in steps if step.startswith("HEALTHCHECK"))
    options, command = health_check.split(" CMD ", 1)
    assert options.split()[1:] == [
        "--interval=30s",
        "--timeout=10s",
        "--start-period=40s",
        "--retries=3",
    ]
    program, *arguments = json.loads(command)
    assert program == "python"
    assert "localhost:8000/health" in arguments[-1]
    arguments[-1] = arguments[-1].replace(":8000", f":{port}")
    return subprocess.run([sys.executable, *arguments], capture_output=True).returncode


@pytest.mark.parametrize(("status", "healthy"), [(200, True), (503, False)])
def test_health_check_follows_the_response_status(health_server, status, healthy):
    health_server.status = status

    assert (run_health_check(health_server.server_port) == 0) == healthy


def test_health_check_fails_when_the_connection_is_refused(health_server):
    port = health_server.server_port
    health_server.shutdown()
    health_server.server_close()

    assert run_health_check(port) != 0
