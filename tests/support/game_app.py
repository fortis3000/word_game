"""Patches needed to start the Game API without repository data or file writes."""

from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from unittest.mock import patch

from fastapi import FastAPI

from src.data.loader import load_words
from src.game.api import app

LANGUAGES = ("en", "de", "ru")
DICTS_DIR = Path(__file__).parent / "dicts"


def fixture_words(lang: str) -> set[str]:
    """Return the words of one fixture Dictionary."""
    return set(load_words(DICTS_DIR / f"{lang}.csv").values())


@contextmanager
def hermetic_game_app() -> Iterator[FastAPI]:
    """Yield the real Game API, set to use the fixture Dictionaries.

    Cache stamping is disabled because it rewrites the tracked ``index.html``.
    Start the app inside this context so that its lifespan sees the patches.
    """
    languages = {lang: str(DICTS_DIR / f"{lang}.csv") for lang in LANGUAGES}
    with (
        patch("src.game.api.load_config", return_value={"data": {"languages": languages}}),
        patch("src.game.api.stamp_cache.main"),
    ):
        yield app
