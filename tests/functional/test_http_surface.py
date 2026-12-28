"""Health, metrics and cache headers of the started Game API."""

import pytest
from prometheus_client import REGISTRY

from src.game import api


def request_count(method: str, path: str, status_code: int, client_type: str) -> float:
    labels = {
        "method": method,
        "path": path,
        "status_code": str(status_code),
        "client_type": client_type,
    }
    # The registry is global, so tests compare before and after.
    return REGISTRY.get_sample_value("http_requests_total", labels) or 0.0


def test_health_reports_the_running_version(client, monkeypatch):
    monkeypatch.setenv("APP_VERSION", "v2026.12.28")

    response = client.get("/api/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok", "version": "v2026.12.28"}


def test_health_reports_dev_without_a_version(client, monkeypatch):
    monkeypatch.delenv("APP_VERSION", raising=False)

    assert client.get("/api/health").json() == {"status": "ok", "version": "dev"}


def test_metrics_requires_the_configured_credentials(client):
    assert client.get("/metrics").status_code == 401
    assert client.get("/metrics", auth=(api.PROMETHEUS_USER, "wrong")).status_code == 401

    response = client.get("/metrics", auth=(api.PROMETHEUS_USER, api.PROMETHEUS_PASSWORD))

    assert response.status_code == 200
    assert "http_requests_total" in response.text


def test_missing_paths_are_grouped_under_one_metric_label(client):
    before = request_count("GET", "/unmatched_route", 404, "unknown")

    client.get("/no/such/page-1")
    client.get("/no/such/page-2")

    assert request_count("GET", "/unmatched_route", 404, "unknown") == before + 2


def test_session_ids_do_not_become_metric_labels(client, start, guess):
    session_id, _ = start()
    path = "/api/game/{session_id}/play"
    before = request_count("POST", path, 200, "unknown")

    guess(session_id, "matchone")

    assert request_count("POST", path, 200, "unknown") == before + 1


@pytest.mark.parametrize(
    ("user_agent", "client_type"),
    [
        ("TelegramBot (like TwitterBot)", "telegram"),
        ("Mozilla/5.0 (iPhone; CPU iPhone OS 18_0) Mobile/15E148", "mobile_browser"),
        ("Mozilla/5.0 (X11; Linux x86_64) Firefox/130.0", "desktop_browser"),
    ],
)
def test_requests_are_labelled_with_the_client_type(client, user_agent, client_type):
    before = request_count("GET", "/api/health", 200, client_type)

    client.get("/api/health", headers={"User-Agent": user_agent})

    assert request_count("GET", "/api/health", 200, client_type) == before + 1


@pytest.mark.parametrize("path", ["/", "/index.html"])
def test_html_is_always_revalidated(client, path):
    response = client.get(path)

    assert response.status_code == 200
    assert response.headers["Cache-Control"] == "no-cache, no-store, must-revalidate"
    assert response.headers["Pragma"] == "no-cache"


@pytest.mark.parametrize(
    "path",
    [
        "/css/theme.css",
        "/css/style.css",
        "/js/theme.js",
        "/js/app.js",
        "/js/duel.js",
        "/js/translations.js",
    ],
)
def test_hashed_assets_are_cached_for_a_year(client, path):
    response = client.get(f"{path}?h=0123abcd")

    assert response.status_code == 200
    assert response.headers["Cache-Control"] == "public, max-age=31536000, immutable"


@pytest.mark.parametrize(
    "path",
    [
        "/workbench",
        "/workbench/",
        "/workbench/workbench.js",
        "/tools/theme_workbench/index.html",
        "/theme_workbench/index.html",
    ],
)
def test_the_theme_workbench_is_not_served(client, path):
    assert client.get(path).status_code == 404
