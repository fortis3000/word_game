"""Player journeys through a Game Session."""

import pytest
from playwright.sync_api import expect

from src.game.main import WordManager
from tests.support import fake_embedding


def seconds(clock_text: str) -> int:
    minutes, secs = clock_text.split(":")
    return int(minutes) * 60 + int(secs)


def test_full_journey(open_game):
    game = open_game()
    game.choose_language("en")
    game.page.locator("#start-btn").click()
    for count in ("3", "2", "1"):
        expect(game.countdown).to_have_text(count)
        game.advance(1)
    expect(game.game_screen).to_be_visible()
    before = game.words()

    shown = seconds(game.timer.text_content())
    assert shown in (119, 120)
    game.advance(5)
    assert seconds(game.timer.text_content()) == shown - 5

    game.guess("matchthree")
    expect(game.score).to_have_text("270")
    assert len(before & game.words()) == 2

    game.quit()
    expect(game.page.locator("#summary-score")).to_have_text("270")
    expect(game.page.locator("#summary-words-found")).to_have_text("3")


def test_match_updates_words_and_score(open_game):
    game = open_game()
    game.start()
    before = game.words()

    game.guess("matchone")

    expect(game.score).to_have_text("90")
    expect(game.round_score).to_have_text("+90")
    expect(game.input).to_have_value("")
    assert len(before & game.words()) == 4


def test_miss_costs_a_life(open_game):
    game = open_game()
    game.start()

    game.guess("nothing")

    expect(game.lives).to_have_text("x4")


def test_invalid_input_is_not_sent_to_the_server(open_game):
    game = open_game()
    game.start()
    requests: list[str] = []
    game.page.on("request", lambda request: requests.append(request.url))

    game.input.fill("ab")
    game.input.press("Enter")

    expect(game.input).to_have_class("input-error shake")
    assert not [url for url in requests if url.endswith("/play")]
    expect(game.lives).to_have_text("x5")


def test_losing_the_last_life_ends_the_game_and_play_again_restarts(open_game):
    game = open_game()
    game.start()
    for lives_left in (4, 3, 2, 1, 0):
        game.guess("nothing")
        expect(game.lives).to_have_text(f"x{lives_left}")

    expect(game.game_over_screen).to_be_visible()
    expect(game.page.locator("#game-over-title")).to_have_text("You ran out of lives!")

    game.page.locator("#restart-btn").click()
    game.finish_countdown()
    expect(game.lives).to_have_text("x5")
    expect(game.score).to_have_text("0")
    game.guess("matchone")  # the new session accepts guesses
    expect(game.score).to_have_text("90")


def test_guess_after_time_expired_shows_game_over(open_game, monkeypatch):
    game = open_game()
    game.start()
    # The server runs in this process, so the session expires at once.
    monkeypatch.setattr(WordManager, "GAME_DURATION", 0)

    game.guess("matchone")

    expect(game.game_over_screen).to_be_visible()
    expect(game.page.locator("#final-score")).to_have_text("0")


@pytest.mark.parametrize(
    ("match_scores", "total", "enabled"),
    [((0.66, 0.66, 0.67), 199, False), ((0.66, 0.67, 0.67), 200, True)],
)
def test_shuffle_is_enabled_only_from_200_points(
    open_game, monkeypatch, match_scores, total, enabled
):
    game = open_game()
    game.start()

    for match_score in match_scores:
        # The fake runs in this process, so the test can pick each Similarity Score.
        monkeypatch.setattr(fake_embedding, "MATCH_SCORE", match_score)
        game.guess("matchone")

    expect(game.score).to_have_text(str(total))
    expect(game.shuffle_button).to_be_enabled(enabled=enabled)


def test_shuffle_costs_200_points_and_replaces_the_target_words(open_game):
    game = open_game()
    game.start()
    expect(game.shuffle_button).to_be_disabled()

    game.guess("matchthree")
    expect(game.shuffle_button).to_be_enabled()
    before = game.words()
    game.shuffle_button.click()

    expect(game.score).to_have_text("70")
    expect(game.shuffle_button).to_be_disabled()
    assert before.isdisjoint(game.words())


def test_help_pauses_the_timer_and_closing_it_resumes(open_game):
    game = open_game()
    game.start()
    game.open_help()
    paused_at = game.timer.text_content()

    game.advance(10)
    assert game.timer.text_content() == paused_at

    game.close_help()
    expect(game.timer).to_have_text(paused_at)
    game.advance(1)
    assert seconds(game.timer.text_content()) == seconds(paused_at) - 1
