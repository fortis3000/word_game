"""``make deploy``, the version in the images, mounts and health checks.

Nothing here needs Docker. ``make deploy`` runs in a temporary repository with a stub ``docker``.
"""

from datetime import UTC, datetime, timedelta
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
from pathlib import PurePosixPath
import re
import shutil
import subprocess
import sys
import threading

import pytest

from tests.support.docker import DOCKER_DIR, DOCKERFILES, compose_services, instructions

BUILD = "compose -f docker/docker-compose.yaml build --build-arg APP_VERSION="


def built_version(calls: list[str]) -> str:
    builds = [call.removeprefix(BUILD) for call in calls if call.startswith(BUILD)]
    assert len(builds) == 1, calls
    return builds[0]


# Version


def test_a_release_is_deployed_under_its_tag(docker_stub, checkout):
    exit_code, calls = docker_stub.run("make", "deploy", cwd=checkout.path)

    assert exit_code == 0
    assert built_version(calls) == "v2026.12.28"


def test_an_unreleased_commit_shows_its_hash(docker_stub, checkout):
    commit = checkout.commit()

    _, calls = docker_stub.run("make", "deploy", cwd=checkout.path)

    assert built_version(calls) == f"v2026.12.28-1-g{commit[:7]}"


def test_a_commit_before_the_first_release_shows_only_its_hash(docker_stub, checkout):
    checkout.git("tag", "--delete", "v2026.12.28")
    checkout.git("tag", "unrelated-tag")

    _, calls = docker_stub.run("make", "deploy", cwd=checkout.path)

    assert built_version(calls) == checkout.git("rev-parse", "HEAD")[:7]


def test_uncommitted_changes_to_tracked_files_are_visible(docker_stub, checkout):
    (checkout.path / "untracked.txt").touch()
    _, calls = docker_stub.run("make", "deploy", cwd=checkout.path)
    assert built_version(calls) == "v2026.12.28"
    docker_stub.log.unlink()

    with (checkout.path / "Makefile").open("a") as makefile:
        makefile.write("# local change\n")
    _, calls = docker_stub.run("make", "deploy", cwd=checkout.path)

    assert built_version(calls) == "v2026.12.28-dirty"


def test_the_operator_cannot_choose_the_version(docker_stub, checkout):
    overrides = [f"{name}=v1" for name in ("version", "VERSION", "APP_VERSION", "commit", "result")]

    _, calls = docker_stub.run("make", "deploy", *overrides, cwd=checkout.path)

    assert built_version(calls) == "v2026.12.28"
    assert docker_stub.deploy_log.read_text().split()[1:] == [
        "v2026.12.28",
        checkout.git("rev-parse", "HEAD"),
        "ok",
    ]


def test_deployment_stops_before_building_without_a_version(docker_stub, checkout):
    shutil.rmtree(checkout.path / ".git")

    exit_code, calls = docker_stub.run("make", "deploy", cwd=checkout.path)

    assert exit_code != 0
    assert calls == []
    assert not docker_stub.deploy_log.exists()


# History


def test_history_line_has_utc_time_version_commit_and_result(docker_stub, checkout, monkeypatch):
    monkeypatch.setenv("TZ", "Asia/Tokyo")

    docker_stub.run("make", "deploy", cwd=checkout.path)

    time, *rest = docker_stub.deploy_log.read_text().removesuffix("\n").split(" ")
    assert rest == ["v2026.12.28", checkout.git("rev-parse", "HEAD"), "ok"]
    assert re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ", time)
    assert abs(datetime.now(UTC) - datetime.fromisoformat(time)) < timedelta(minutes=5)


def test_failed_start_is_recorded_and_fails(docker_stub, checkout):
    exit_code, calls = docker_stub.run("make", "deploy", fail_on=" up ", cwd=checkout.path)

    assert exit_code != 0
    assert " up " in calls[-1]
    assert docker_stub.deploy_log.read_text().endswith(" failed\n")


def test_failed_build_is_not_recorded(docker_stub, checkout):
    exit_code, calls = docker_stub.run("make", "deploy", fail_on=" build", cwd=checkout.path)

    assert exit_code != 0
    assert len(calls) == 1
    assert not docker_stub.deploy_log.exists()


def test_success_is_recorded_before_the_cleanup(docker_stub, checkout):
    exit_code, _ = docker_stub.run("make", "deploy", fail_on="image prune", cwd=checkout.path)

    assert exit_code != 0
    assert docker_stub.deploy_log.read_text().endswith(" ok\n")


def test_rollback_adds_a_line_and_keeps_the_earlier_ones(docker_stub, checkout):
    checkout.commit()
    checkout.git("tag", "v2026.12.30")
    docker_stub.run("make", "deploy", cwd=checkout.path)

    checkout.git("checkout", "--quiet", "v2026.12.28")
    docker_stub.run("make", "deploy", cwd=checkout.path)

    history = [line.split()[1] for line in docker_stub.deploy_log.read_text().splitlines()]
    assert history == ["v2026.12.30", "v2026.12.28"]


def test_history_is_kept_in_the_checkout_and_ignored_by_git(docker_stub, checkout):
    command = ("env", "-u", "DEPLOY_LOG", "make", "deploy")

    exit_code, _ = docker_stub.run(*command, cwd=checkout.path)

    assert exit_code == 0
    assert (checkout.path / "deployments.log").read_text().endswith(" ok\n")
    assert checkout.git("status", "--porcelain") == ""


# Images and mounts


@pytest.mark.parametrize("dockerfile", DOCKERFILES, ids=lambda path: path.stem)
def test_version_is_the_last_layer_and_defaults_to_dev(dockerfile):
    steps = instructions(dockerfile)

    assert steps[-2:] == ["ARG APP_VERSION=dev", "ENV APP_VERSION=$APP_VERSION"]
    assert len([step for step in steps if "APP_VERSION" in step]) == 2


def test_services_run_the_code_and_configs_of_their_image():
    built = {name: service for name, service in compose_services().items() if "build" in service}
    assert set(built) == {"embedding-service", "game-app", "telegram-bot"}

    for name, service in built.items():
        for volume in service["volumes"]:
            target = PurePosixPath(volume.split(":")[1])
            # A mount hides the image's files if it lies above, on or below their directory
            for directory in map(PurePosixPath, ("/app/src", "/app/configs")):
                hides = target.is_relative_to(directory) or directory.is_relative_to(target)
                assert not hides, f"{name}: {volume}"


def test_data_model_and_prometheus_settings_stay_mounted():
    sources = {
        name: {volume.split(":")[0] for volume in service["volumes"]}
        for name, service in compose_services().items()
    }

    assert sources == {
        "embedding-service": {"../data", "../models/embeddinggemma300"},
        "game-app": {"../data"},
        "telegram-bot": {"../data"},
        "prometheus": {"../configs/prometheus.yml", "prometheus_data"},
    }


# Health checks

HEALTH_CHECKS = {
    "embeddinggemma-cpu": ("localhost:8000", "/health"),
    "game": ("localhost:8080", "/api/health"),
}

every_health_check = pytest.mark.parametrize("image", HEALTH_CHECKS)


@pytest.fixture
def health_server(image):
    """Serve the image's health route with a status chosen by the test."""
    _, path = HEALTH_CHECKS[image]

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(self.server.status if self.path == path else 404)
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


def health_check_command(image: str) -> list[str]:
    """Return the command from the Dockerfile, after checking its options and address."""
    steps = instructions(DOCKER_DIR / f"{image}.Dockerfile")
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
    assert f"'http://{''.join(HEALTH_CHECKS[image])}'" in arguments[-1]
    return arguments


def run_health_check(image: str, port: int) -> int:
    """Run the command from the Dockerfile, with this Python and another port."""
    *options, code = health_check_command(image)
    host, _ = HEALTH_CHECKS[image]
    code = code.replace(host, f"localhost:{port}")
    return subprocess.run([sys.executable, *options, code], capture_output=True).returncode


@every_health_check
def test_health_check_calls_the_health_route_on_the_service_port(image):
    port = HEALTH_CHECKS[image][0].split(":")[1]
    command = next(
        service["command"]
        for service in compose_services().values()
        if service.get("build", {}).get("dockerfile") == f"docker/{image}.Dockerfile"
    )

    assert health_check_command(image)
    assert command[command.index("--port") + 1] == port


@every_health_check
@pytest.mark.parametrize(("status", "healthy"), [(200, True), (503, False)])
def test_health_check_follows_the_response_status(health_server, image, status, healthy):
    health_server.status = status

    assert (run_health_check(image, health_server.server_port) == 0) == healthy


@every_health_check
def test_health_check_fails_when_the_connection_is_refused(health_server, image):
    port = health_server.server_port
    health_server.shutdown()
    health_server.server_close()

    assert run_health_check(image, port) != 0
