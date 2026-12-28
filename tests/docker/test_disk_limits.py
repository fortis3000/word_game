"""Disk limits of the deployment: Compose settings, Dockerfiles, lockfile and Make targets.

Nothing here needs Docker. A stub ``docker`` command records what the scripts would run.
"""

from pathlib import Path
import re
import shlex
import tomllib

from packaging.markers import Marker
import pytest

from tests.support.docker import (
    DOCKER_DIR,
    DOCKERFILES,
    REPO_ROOT,
    compose_services,
    instructions,
)

CPU_INDEX = "https://download.pytorch.org/whl/cpu"
UV_MOUNT_RE = re.compile(r"--mount=from=ghcr\.io/astral-sh/uv:(\S+?),source=/uv,target=/bin/uv")

every_dockerfile = pytest.mark.parametrize("dockerfile", DOCKERFILES, ids=lambda path: path.stem)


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


def test_deploy_cleans_up_after_the_stack_is_healthy(docker_stub, checkout):
    exit_code, calls = docker_stub.run("make", "deploy", cwd=checkout.path)

    compose = "compose -f docker/docker-compose.yaml"
    assert exit_code == 0
    assert calls == [
        f"{compose} build --build-arg APP_VERSION=v2026.12.28",
        f"{compose} up -d --wait",
        "image prune -f",
        "builder prune -f --filter until=24h",
        "system df",
    ]


@pytest.mark.parametrize("failing_step", [" build", " up "])
def test_failed_deploy_deletes_nothing(docker_stub, checkout, failing_step):
    exit_code, calls = docker_stub.run("make", "deploy", fail_on=failing_step, cwd=checkout.path)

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
