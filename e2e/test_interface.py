"""Languages, input validation and layout."""

import re

import pytest
from playwright.sync_api import Locator, expect

from e2e.game_page import GamePage

# Returns the elements that stick out of the viewport on either side.
OVERFLOWING_ELEMENTS = """
(root) => [root, ...root.querySelectorAll('*')]
    .filter((el) => el.getClientRects().length > 0)
    .filter((el) => {
        const box = el.getBoundingClientRect();
        return box.left < -1 || box.right > document.documentElement.clientWidth + 1;
    })
    .map((el) => `${el.tagName}#${el.id}.${el.getAttribute('class')}`)
"""

REDUCED_HEIGHT = 400


@pytest.mark.parametrize(
    ("lang", "start_label", "lives_label"),
    [
        ("en", "Start Game", "Lives"),
        ("de", "Spiel Starten", "Leben"),
        ("ru", "Начать игру", "Жизни"),
    ],
)
def test_interface_is_shown_in_the_chosen_language(open_game, lang, start_label, lives_label):
    game = open_game()
    game.choose_language("de" if lang == "en" else "en")

    game.choose_language(lang)

    expect(game.page.locator("#start-btn")).to_have_text(start_label)
    game.page.locator("#start-btn").click()
    game.finish_countdown()
    expect(game.page.locator("#lives-label")).to_have_text(lives_label)


def test_all_languages_have_the_same_translation_keys(open_game):
    game = open_game()

    keys = game.page.evaluate(
        "Object.fromEntries(Object.entries(TRANSLATIONS)"
        ".map(([lang, texts]) => [lang, Object.keys(texts).sort()]))"
    )

    assert set(keys) == {"en", "de", "ru"}
    assert keys["de"] == keys["en"]
    assert keys["ru"] == keys["en"]


@pytest.mark.parametrize(
    ("text", "valid"),
    [
        ("", False),
        ("ab", False),
        ("aaa", False),
        ("123", False),
        ("cat", True),
        ("a big dog", True),
        ("Bär", True),
        ("кот", True),
    ],
)
def test_input_validation(open_game, text, valid):
    game = open_game()

    assert game.page.evaluate("(text) => isValidInput(text)", text) is valid


def assert_fits_horizontally(screen: Locator) -> None:
    expect(screen).to_be_visible()
    assert screen.evaluate(OVERFLOWING_ELEMENTS) == []
    assert screen.evaluate("(el) => el.scrollWidth <= el.clientWidth + 1")


def assert_fully_visible(game: GamePage, *selectors: str) -> None:
    for selector in selectors:
        # Slightly below 1 to tolerate sub-pixel rounding.
        expect(game.page.locator(selector)).to_be_in_viewport(ratio=0.99)


@pytest.mark.parametrize("lang", ["en", "de", "ru"])
def test_screens_fit_the_viewport(open_game, lang):
    game = open_game()
    game.choose_language(lang)
    assert_fits_horizontally(game.start_screen)

    game.page.locator("#start-btn").click()
    game.finish_countdown()
    assert_fits_horizontally(game.game_screen)
    assert_fully_visible(
        game, ".score-board", "#word-input", "#info-btn", "#shuffle-btn", "#quit-btn"
    )

    game.open_help()
    assert_fits_horizontally(game.help_screen)


def shrink_viewport(game: GamePage) -> None:
    """A shorter viewport stands in for an open on-screen keyboard."""
    width = game.page.viewport_size["width"]

    # The browser delivers `resize` on its next real frame, which the paused clock does not
    # control. Wait for it, so that the frame callback the app schedules exists before advancing.
    game.page.evaluate(
        "() => window.visualViewport.addEventListener("
        "'resize', () => { window.viewportResized = true; }, { once: true })"
    )
    game.page.set_viewport_size({"width": width, "height": REDUCED_HEIGHT})
    game.page.wait_for_function("window.viewportResized === true", polling=50)
    game.input.focus()
    game.advance(1)  # the app resizes on animation frames and delayed callbacks

    expect(game.page.locator("html")).to_have_attribute(
        "style", re.compile(rf"--app-height:\s*{REDUCED_HEIGHT}px")
    )


def test_input_stays_visible_when_the_viewport_shrinks(open_game):
    game = open_game()
    game.start()

    shrink_viewport(game)

    assert_fully_visible(game, "#word-input")
    assert game.page.evaluate("window.scrollY") == 0
