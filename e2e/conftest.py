"""Server, page and request-blocking fixtures for the browser tests."""

from collections.abc import Callable, Iterator
from datetime import datetime, timedelta

import pytest
from playwright.sync_api import BrowserContext, Route

from e2e.game_page import GamePage
from e2e.stack import running_stack

CLOCK_START = datetime(2030, 1, 1, 8, 0)


def block_third_parties(context: BrowserContext, base_url: str) -> None:
    def handle(route: Route) -> None:
        if route.request.url.startswith((f"{base_url}/", "blob:")):
            route.continue_()
        else:
            route.abort()

    context.route("**/*", handle)


@pytest.fixture(scope="session")
def base_url() -> Iterator[str]:
    with running_stack() as url:
        yield url


@pytest.fixture
def open_game(new_context, base_url: str) -> Iterator[Callable[..., GamePage]]:
    """Open the Web UI as a new player, in a separate browser context.

    Third-party requests are blocked, the browser clock is under test control,
    and any uncaught JavaScript exception fails the test.
    """
    errors: list[Exception] = []

    def _open(path: str = "/", init_script: str | None = None, **context_options) -> GamePage:
        context = new_context(**context_options)
        block_third_parties(context, base_url)
        if init_script:
            context.add_init_script(init_script)
        page = context.new_page()
        page.on("pageerror", errors.append)
        page.clock.install(time=CLOCK_START)
        page.goto(path)
        # From here on, timers fire only when the test advances the clock.
        page.clock.pause_at(CLOCK_START + timedelta(hours=1))
        return GamePage(page)

    yield _open
    assert not errors, f"Uncaught JavaScript exceptions: {errors}"
