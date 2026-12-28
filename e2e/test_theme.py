"""Light and dark selection, and the accessibility cues of the Web UI."""

import pytest
from playwright.sync_api import expect

from e2e.audit import assert_accessible
from tests.support.theme import THEME_CSS, palettes

PALETTES = palettes(THEME_CSS.read_text(encoding="utf-8"))

# Like the real script, which exists in every browser and reports "light" outside Telegram.
TELEGRAM_THEME_STUB = """
window.telegramHandlers = {};
window.Telegram = {
    WebApp: {
        initData: '%(init_data)s',
        colorScheme: '%(scheme)s',
        expand() {},
        onEvent(name, handler) { window.telegramHandlers[name] = handler; },
    },
};
"""

# Records the variant in effect when the body appears, before anything can be drawn.
RECORD_FIRST_VARIANT = """
new MutationObserver((_, observer) => {
    if (!document.body) return;
    window.firstVariant = document.documentElement.dataset.theme;
    observer.disconnect();
}).observe(document, { childList: true, subtree: true });
"""


def css_rgb(color: str) -> str:
    return f"rgb({', '.join(str(int(color[i : i + 2], 16)) for i in (1, 3, 5))})"


def expect_variant(game, variant: str) -> None:
    expect(game.page.locator("html")).to_have_attribute("data-theme", variant)
    expect(game.page.locator("body")).to_have_css(
        "background-color", css_rgb(PALETTES[variant]["--bg"])
    )


@pytest.mark.parametrize("variant", ["light", "dark"])
def test_the_game_starts_in_the_variant_of_the_device(open_game, variant):
    game = open_game(init_script=RECORD_FIRST_VARIANT, color_scheme=variant)

    expect_variant(game, variant)
    assert game.page.evaluate("window.firstVariant") == variant


def test_a_device_change_during_play_disturbs_nothing(open_game):
    game = open_game(color_scheme="light")
    game.start()
    game.guess("matchone")
    expect(game.score).to_have_text("90")
    game.input.fill("half a wo")
    before = game.words()

    game.page.emulate_media(color_scheme="dark")

    expect_variant(game, "dark")
    assert game.words() == before
    expect(game.score).to_have_text("90")
    expect(game.input).to_have_value("half a wo")
    expect(game.input).to_be_focused()


def test_inside_telegram_its_theme_wins(open_game):
    stub = TELEGRAM_THEME_STUB % {"init_data": "stub", "scheme": "dark"}
    game = open_game(init_script=stub, color_scheme="light")
    expect_variant(game, "dark")

    game.page.evaluate(
        "window.Telegram.WebApp.colorScheme = 'light'; window.telegramHandlers.themeChanged()"
    )

    expect_variant(game, "light")


def test_outside_telegram_the_default_of_its_script_is_ignored(open_game):
    stub = TELEGRAM_THEME_STUB % {"init_data": "", "scheme": "light"}
    game = open_game(init_script=stub, color_scheme="dark")

    expect_variant(game, "dark")


@pytest.mark.parametrize("lang", ["en", "de", "ru"])
def test_controls_are_named_in_the_chosen_language(open_game, lang):
    game = open_game(reduced_motion="reduce")
    game.choose_language(lang)
    assert_accessible(game.page.main_frame, lang)

    game.page.locator("#start-btn").click()
    game.finish_countdown()
    game.input.fill("matchone")  # shows the Submit button

    assert_accessible(game.page.main_frame, lang)


def test_only_the_selected_language_is_marked(open_game):
    game = open_game()
    marks = game.page.locator(".lang-check")
    for index in range(3):
        expect(marks.nth(index)).to_be_hidden()

    game.choose_language("de")

    expect(game.page.locator('.lang-btn[aria-pressed="true"]')).to_have_text("DE")
    for index, visible in enumerate([False, True, False]):
        expect(marks.nth(index)).to_be_visible(visible=visible)


def test_new_words_have_a_dot(open_game):
    game = open_game()
    game.start()
    new_words = game.page.locator(".word-item.new-word")
    expect(new_words).to_have_count(0)

    game.guess("matchone")

    expect(new_words).to_have_count(1)
    dot = new_words.evaluate("(el) => getComputedStyle(el, '::before').borderTopWidth")
    assert dot != "0px"


def test_a_miss_is_shown_without_motion(open_game):
    game = open_game(reduced_motion="reduce")
    game.start()
    expect(game.miss_icon).to_be_hidden()

    game.guess("nothing")

    expect(game.miss_icon).to_be_visible()
    expect(game.lives).to_have_text("x4")
    assert game.page.evaluate("document.getAnimations().length") == 0


def test_an_earlier_miss_does_not_hide_a_later_one(open_game):
    game = open_game()
    game.start()
    game.guess("nothing")
    game.advance(1)
    expect(game.miss_icon).to_be_visible()

    game.guess("nothing")
    game.advance(1)

    expect(game.miss_icon).to_be_visible()
    game.advance(1)
    expect(game.miss_icon).to_be_hidden()


def test_keyboard_focus_is_visible(open_game):
    game = open_game(color_scheme="light")
    game.start()
    game.input.fill("matchone")
    ring = css_rgb(PALETTES["light"]["--focus"])

    # A key press tells the browser that the player uses the keyboard. Where Tab goes
    # differs between browsers, so each control is then focused directly.
    game.input.press("Tab")
    for selector in ("#word-input", "#submit-btn", "#info-btn", "#quit-btn"):
        control = game.page.locator(selector)
        control.focus()
        expect(control).to_have_css("outline-style", "solid")
        expect(control).to_have_css("outline-width", "3px")
        expect(control).to_have_css("outline-color", ring)


def test_an_invisible_submit_button_cannot_be_focused(open_game):
    game = open_game()
    game.start()

    game.page.locator("#submit-btn").evaluate("(el) => el.focus()")

    expect(game.input).to_be_focused()
