"""Serve the Theme Workbench next to the real Web UI, on the fake Embedding Service."""

import argparse
import threading
import webbrowser
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import RedirectResponse
from fastapi.staticfiles import StaticFiles

from e2e.stack import game_with_fake_embeddings, serve_in_thread
from src.utils.logger import get_logger

logger = get_logger(__name__)

WORKBENCH_DIR = Path(__file__).parent
DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 8090


def workbench_app(game: FastAPI) -> FastAPI:
    """Wrap the game in an outer app that adds the Theme Workbench at /workbench/."""

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        # A mounted app's own lifespan is not run for it.
        async with game.router.lifespan_context(game):
            yield

    app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)

    @app.middleware("http")
    async def never_cache(request: Request, call_next):
        """Show a replaced theme.css at once, although its ?h= hash is not updated here."""
        response = await call_next(request)
        response.headers["Cache-Control"] = "no-store"
        return response

    @app.get("/workbench")
    async def add_trailing_slash() -> RedirectResponse:
        return RedirectResponse("/workbench/")

    app.mount("/workbench", StaticFiles(directory=WORKBENCH_DIR, html=True))
    app.mount("/", game)
    return app


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--host", default=DEFAULT_HOST, help="0.0.0.0 allows phones to connect")
    parser.add_argument("--port", type=int, default=DEFAULT_PORT)
    parser.add_argument("--no-browser", action="store_true", help="do not open the page")
    args = parser.parse_args()

    with (
        game_with_fake_embeddings() as game,
        serve_in_thread(workbench_app(game), args.host, args.port) as port,
    ):
        url = f"http://127.0.0.1:{port}/workbench/"
        logger.info(f"Theme Workbench: {url} (stop with Ctrl-C)")
        if not args.no_browser:
            webbrowser.open(url)
        try:
            threading.Event().wait()
        except KeyboardInterrupt:
            logger.info("Theme Workbench stopped")


if __name__ == "__main__":
    main()
