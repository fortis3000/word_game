"""Live Duel journeys with two players in separate browser contexts."""

import asyncio
import re
import threading
from collections.abc import Callable
from dataclasses import replace

import pytest
from playwright.sync_api import Locator, expect

from e2e.game_page import GamePage
from e2e.test_interface import (
    assert_fits_horizontally,
    assert_fully_visible,
    shrink_viewport,
)
from e2e.test_sharing import TELEGRAM_STUB
from src.game.api import app
from src.game.main import WordGame
from src.game.perks import PerkConfig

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


@pytest.fixture
def set_perks(base_url, monkeypatch) -> Callable[..., None]:
    """Change Perk settings for duels created afterwards. The server runs in this process."""

    def _set(**values: float) -> None:
        manager = app.state.duel_manager
        config = replace(manager.config, perks=PerkConfig(**values))
        monkeypatch.setattr(manager, "config", config)

    return _set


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
        for perk in ("block_word", "knock_out", "extra_time"):
            assert_fully_visible(player, f"[data-perk='{perk}']")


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
    expect(second.page.locator("#duel-result-title")).to_have_text("You won!")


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


# --- Perks ---


def perk_button(game: GamePage, perk: str) -> Locator:
    return game.page.locator(f"[data-perk='{perk}']")


def toast(game: GamePage, text: str) -> Locator:
    return game.page.locator(".toast", has_text=text)


def mark_board(game: GamePage) -> None:
    """Mark every word element. The marks are gone if the board is drawn again."""
    game.page.evaluate(
        "document.querySelectorAll('.word-item').forEach((el) => { el.dataset.same = 'yes'; })"
    )


def marked_words(game: GamePage) -> Locator:
    return game.page.locator(".word-item[data-same='yes']")


def test_knock_out_is_announced_and_does_not_disturb_typing(start_duel):
    first, second = start_duel()
    submit(first, "matchthree")
    expect(first.score).to_have_text("270")
    second.input.click()
    second.input.press_sequentially("match")
    mark_board(second)

    perk_button(first, "knock_out").click()

    expect(toast(first, "Knock-Out: you knocked out your opponent for 5 s.")).to_be_visible()
    expect(toast(second, "Knock-Out: your opponent knocked you out for 5 s.")).to_be_visible()
    expect(first.score).to_have_text("70")
    notice = second.page.locator("#knock-out-notice")
    expect(notice).to_be_visible()
    expect(second.word_items.first).to_be_hidden()
    expect(second.input).to_be_focused()
    second.input.press_sequentially("one")
    second.input.press("Enter")
    expect(toast(second, "You are knocked out.")).to_be_visible()
    expect(second.input).to_have_value("matchone")
    expect(second.input).to_be_focused()

    # The server ends the effect in real time, while the browser clock stands still.
    expect(notice).to_be_hidden(timeout=15_000)
    expect(marked_words(second)).to_have_count(5)
    second.input.press("Enter")
    expect(second.score).to_have_text("90")
    expect(second.lives).to_have_text("x5")


def test_blocked_and_gold_words_are_marked_without_redrawing(start_duel, set_perks, monkeypatch):
    # Every refill is gold, and the block always hits the first word.
    set_perks(gold_word_every=1, block_word_seconds=30)
    monkeypatch.setattr("src.game.perks.random.choice", lambda cards: cards[0])
    first, second = start_duel()
    submit(second, "matchthree")
    expect(second.score).to_have_text("270")
    new_words = second.page.locator(".word-item.new-word").all_text_contents()
    gold = second.page.locator(".word-item.gold-word")
    expect(gold).to_have_text(new_words)
    expect(gold.locator(".gold-icon:visible")).to_have_count(len(new_words))
    expect(second.page.locator(".word-item .icon:visible")).to_have_count(len(new_words))
    expect(first.page.locator(".word-item.gold-word")).to_have_count(0)
    submit(first, "matchthree")
    expect(first.score).to_have_text("270")
    mark_board(second)

    perk_button(first, "block_word").click()

    blocked = second.page.locator(".word-item.blocked-word")
    expect(blocked).to_have_count(1)
    expect(blocked).to_have_attribute("data-blocked", "30")
    expect(blocked).to_have_text(second.word_items.first.text_content())
    expect(blocked.locator(".blocked-icon")).to_be_visible()
    shown = blocked.evaluate("(el) => getComputedStyle(el, '::after').content")
    assert "30" in shown
    second.advance(2)
    expect(blocked).to_have_attribute("data-blocked", "28")
    expect(marked_words(second)).to_have_count(5)
    submit(second, "matchone")
    expect(toast(second, "This word is blocked.")).to_be_visible()
    expect(second.input).to_have_value("matchone")
    expect(second.lives).to_have_text("x5")

    second.page.reload()

    expect(second.game_screen).to_be_visible()
    expect(blocked).to_have_count(1)
    expect(blocked).to_have_text(second.word_items.first.text_content())
    expect(gold).to_have_text(new_words)


def test_a_perk_pressed_during_a_slow_guess_is_not_lost(start_duel, monkeypatch):
    first, second = start_duel()
    submit(first, "matchthree")
    expect(first.score).to_have_text("270")
    released = threading.Event()
    score_guess = WordGame.calculate_similarities

    async def held(self, user_word, target_words):
        while not released.is_set():
            await asyncio.sleep(0.01)
        return await score_guess(self, user_word, target_words)

    monkeypatch.setattr(WordGame, "calculate_similarities", held)
    try:
        submit(first, "matchone")
        perk_button(first, "extra_time").click()
        expect(perk_button(first, "extra_time")).to_have_class(re.compile("pending"))
        # Playwright would wait until a button marked as disabled is enabled again.
        perk_button(first, "extra_time").click(force=True)
        expect(toast(first, "still being sent")).to_be_visible()
    finally:
        released.set()

    expect(toast(first, "Extra Time: you gained 10 s.")).to_be_visible()
    expect(toast(second, "Extra Time: your opponent gained 10 s.")).to_be_visible()
    expect(first.score).to_have_text("160")  # 270 + 90 - 200, so it was paid once


def test_an_unavailable_perk_looks_unavailable_and_explains_itself(start_duel):
    first, _ = start_duel()
    button = perk_button(first, "knock_out")
    expect(button).to_have_attribute("aria-disabled", "true")
    first.input.click()

    button.click(force=True)

    expect(toast(first, "Not enough points for this Perk.")).to_be_visible()
    expect(first.input).to_be_focused()


def test_input_stays_visible_in_a_duel_when_the_viewport_shrinks(start_duel):
    first, _ = start_duel()

    shrink_viewport(first)

    assert_fully_visible(first, "#word-input", "#perk-bar")
    assert_fits_horizontally(first.game_screen)


def test_perks_do_not_appear_in_solo_play(open_game):
    game = open_game()

    game.start()

    expect(game.page.locator("#perk-bar")).to_be_hidden()
