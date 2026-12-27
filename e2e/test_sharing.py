"""PvP Challenge links and score sharing."""

from playwright.sync_api import expect

# A minimal stand-in for the Telegram Web App object; the real script is blocked.
TELEGRAM_STUB = """
window.sharedQueries = [];
window.Telegram = {
    WebApp: {
        initData: 'stub',
        platform: 'ios',
        expand() {},
        onEvent() {},
        isSupported() { return true; },
        switchInlineQuery(query) { window.sharedQueries.push(query); },
    },
};
"""


def test_pvp_link_starts_automatically_with_the_same_target_words(open_game):
    first = open_game("/?seed=duel42&lang=de")
    second = open_game("/?seed=duel42&lang=de")
    first.finish_countdown()
    second.finish_countdown()
    assert first.words() == second.words()

    for player in (first, second):
        player.guess("matchthree")
        expect(player.score).to_have_text("270")
    assert first.words() == second.words()


def test_sharing_in_telegram_sends_the_score_and_seed(open_game):
    game = open_game("/?seed=duel42&lang=en", init_script=TELEGRAM_STUB)
    game.finish_countdown()
    game.guess("matchone")
    expect(game.score).to_have_text("90")
    game.quit()

    game.page.locator("#share-score-btn-summary").click()

    assert game.page.evaluate("window.sharedQueries") == ["score 90 duel42"]


def test_sharing_outside_telegram_shows_a_message(open_game):
    game = open_game()
    game.start()
    game.quit()

    game.page.locator("#share-score-btn-summary").click()

    expect(game.warning_toast).to_have_text("Available only in Telegram")
