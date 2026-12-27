"""Live Duel journeys with two players in separate browser contexts."""

import re

import pytest
from playwright.sync_api import expect

from e2e.game_page import GamePage
from e2e.test_interface import assert_fits_horizontally, assert_fully_visible
from e2e.test_sharing import TELEGRAM_STUB

LINK_STUB = """
window.openedLinks = [];
window.Telegram.WebApp.openTelegramLink = (url) => window.openedLinks.push(url);
"""


def invite(game: GamePage, lang: str = "en") -> str:
    """Create a Live Duel and return the path of its invite link."""
    game.choose_language(lang)
    game.page.locator("#duel-create-btn").click()
    expect(game.page.locator("#duel-waiting-screen")).to_be_visible()
    link = game.page.locator("#duel-link").input_value()
    assert re.search(r"/\?duel=[0-9a-f]{16}$", link)
    return link[link.index("/?duel=") :]


@pytest.fixture
def start_duel(open_game):
    def _start(lang: str = "en") -> tuple[GamePage, GamePage]:
        first = open_game()
        second = open_game(invite(first, lang))
        second.page.locator("#duel-join-btn").click()
        for player in (first, second):
            # The countdown runs on the server, in real time.
            expect(player.game_screen).to_be_visible(timeout=10_000)
        return first, second

    return _start


def submit(game: GamePage, word: str) -> None:
    game.input.fill(word)
    game.input.press("Enter")


@pytest.mark.parametrize("lang", ["en", "de", "ru"])
def test_invited_player_gets_the_same_words_and_the_screens_fit(start_duel, lang):
    first, second = start_duel(lang)

    assert first.words() == second.words()
    for player in (first, second):
        assert_fits_horizontally(player.game_screen)
        assert_fully_visible(player, "#opponent-strip", "#word-input", "#quit-btn")


def test_opponent_progress_does_not_disturb_typing(start_duel):
    first, second = start_duel()
    second.input.click()
    second.input.press_sequentially("half a wo")
    second.page.evaluate("document.querySelector('.word-item').dataset.same = 'yes'")

    submit(first, "matchone")

    expect(second.page.locator("#opponent-score")).to_have_text("90")
    expect(second.input).to_have_value("half a wo")
    expect(second.input).to_be_focused()
    # The marked element would be gone if the board had been drawn again.
    expect(second.page.locator(".word-item[data-same='yes']")).to_have_count(1)


def test_leaving_needs_confirmation_and_gives_the_opponent_the_win(start_duel):
    first, second = start_duel()

    first.page.locator("#quit-btn").click()
    first.page.locator("#duel-leave-stay-btn").click()
    expect(first.game_screen).to_be_visible()
    first.page.locator("#quit-btn").click()
    first.page.locator("#duel-leave-confirm-btn").click()

    expect(first.page.locator("#duel-result-title")).to_have_text("You lost")
    expect(second.page.locator("#duel-result-title")).to_have_text("You won! 🏆")


def test_reloading_returns_to_the_same_seat(start_duel):
    first, second = start_duel()
    submit(first, "matchthree")
    expect(first.score).to_have_text("270")
    board = first.words()

    first.page.reload()

    expect(first.game_screen).to_be_visible()
    expect(first.score).to_have_text("270")
    assert first.words() == board
    submit(second, "matchone")
    expect(first.page.locator("#opponent-score")).to_have_text("90")


def test_help_does_not_stop_the_clock(start_duel):
    first, _ = start_duel()
    first.page.locator("#info-btn").click()
    expect(first.help_screen).to_be_visible()
    before = first.timer.text_content()

    first.advance(10)

    assert first.timer.text_content() != before
    first.page.locator("#close-instructions-btn").click()
    expect(first.game_screen).to_be_visible()


def test_third_player_is_refused(start_duel, open_game):
    first, _ = start_duel()
    link = first.page.locator("#duel-link").input_value()

    third = open_game(link[link.index("/?duel=") :])

    expect(third.page.locator("#duel-notice-text")).to_have_text(
        re.compile("already has two players|bereits zwei Spieler|уже два игрока")
    )


def test_sharing_in_telegram_opens_the_share_dialog_with_the_link(open_game):
    game = open_game(init_script=TELEGRAM_STUB + LINK_STUB)
    path = invite(game)

    game.page.locator("#duel-share-btn").click()

    (opened,) = game.page.evaluate("window.openedLinks")
    assert opened.startswith("https://t.me/share/url?url=")
    assert path.removeprefix("/?duel=") in opened
