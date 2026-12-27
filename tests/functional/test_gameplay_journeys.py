"""Game Session journeys over HTTP against the started Game API."""

import pytest

from src.game.main import WordManager
from tests.support.game_app import LANGUAGES, fixture_words


@pytest.mark.parametrize("lang", LANGUAGES)
def test_start_deals_five_target_words_from_the_language_dictionary(start, clock, lang):
    _, state = start(lang=lang)

    assert len(set(state["current_words"])) == 5
    assert set(state["current_words"]) <= fixture_words(lang)
    assert state["lives"] == 5
    assert state["total_score"] == 0
    assert state["time_remaining"] == 120
    assert state["game_over"] is False


def test_unknown_language_falls_back_to_the_first_dictionary(start):
    _, state = start(lang="fr")

    assert set(state["current_words"]) <= fixture_words("en")


def test_successful_guess_clears_refills_scores_and_adds_bonus_time(start, guess, clock):
    session_id, before = start()

    state = guess(session_id, "matchone").json()

    assert len(state["removed_words"]) == 1
    assert state["removed_words"][0] in before["current_words"]
    assert state["removed_words"][0] not in state["current_words"]
    assert len(state["current_words"]) == 5
    assert state["total_score"] == state["round_score"] == 90
    assert state["time_remaining"] == 122
    assert state["lives"] == 5


def test_guess_matching_every_target_word_clears_only_three(start, guess, clock):
    session_id, before = start()

    state = guess(session_id, "matchall").json()

    assert len(state["removed_words"]) == 3
    assert len(set(before["current_words"]) & set(state["current_words"])) == 2
    assert state["round_score"] == 270
    assert state["time_remaining"] == 126


def test_each_missed_guess_costs_a_life_and_the_fifth_ends_the_game(start, guess):
    session_id, _ = start()

    states = [guess(session_id, "nothing").json() for _ in range(5)]

    assert [state["lives"] for state in states] == [4, 3, 2, 1, 0]
    assert [state["game_over"] for state in states] == [False, False, False, False, True]


def test_guess_too_similar_to_a_target_word_is_rejected_without_side_effects(start, guess):
    session_id, before = start()

    response = guess(session_id, before["current_words"][0])

    assert response.status_code == 400
    after = guess(session_id, "nothing").json()
    assert after["lives"] == 4  # only the miss that followed
    assert after["total_score"] == 0
    assert set(after["current_words"]) == set(before["current_words"])


@pytest.mark.parametrize("word", ["", "a" * 101])
def test_guess_of_invalid_length_is_refused(start, guess, word):
    session_id, _ = start()

    assert guess(session_id, word).status_code == 422


def test_guess_is_trimmed_and_lowercased(start, guess):
    session_id, _ = start()

    state = guess(session_id, "  MatchOne  ").json()

    assert state["round_score"] == 90


def test_shuffle_needs_200_points_and_replaces_every_target_word(client, start, guess):
    session_id, _ = start()

    assert client.post(f"/api/game/{session_id}/shuffle").status_code == 400

    scored = guess(session_id, "matchthree").json()
    state = client.post(f"/api/game/{session_id}/shuffle").json()

    assert state["total_score"] == 70
    assert len(state["current_words"]) == 5
    assert set(state["current_words"]).isdisjoint(scored["current_words"])


def test_paused_time_does_not_reduce_the_remaining_time(client, start, guess, clock):
    session_id, _ = start()
    clock.advance(10)
    assert client.post(f"/api/game/{session_id}/pause").status_code == 200
    clock.advance(50)
    assert client.post(f"/api/game/{session_id}/resume").status_code == 200
    clock.advance(5)

    assert guess(session_id, "nothing").json()["time_remaining"] == 105


def test_expired_session_reports_game_over_on_the_next_guess(start, guess, monkeypatch):
    session_id, _ = start()
    monkeypatch.setattr(WordManager, "GAME_DURATION", 0)

    state = guess(session_id, "matchone").json()

    assert state["game_over"] is True
    assert state["removed_words"] == []
    assert state["time_remaining"] == 0


def test_stop_returns_the_summary_and_forgets_the_session(client, start, guess):
    session_id, _ = start()
    guess(session_id, "matchthree")

    response = client.post(f"/api/game/{session_id}/stop")

    assert response.json() == {"session_id": session_id, "total_score": 270, "words_found": 3}
    assert client.post(f"/api/game/{session_id}/stop").status_code == 404
    assert guess(session_id, "matchone").status_code == 404


@pytest.mark.parametrize("action", ["shuffle", "pause", "resume", "stop"])
def test_unknown_session_is_not_found(client, action):
    assert client.post(f"/api/game/unknown/{action}").status_code == 404


def test_guess_for_unknown_session_is_not_found(guess):
    assert guess("unknown", "matchone").status_code == 404


def test_pvp_challenge_deals_the_same_target_words_to_both_players(start, guess):
    first, first_state = start(lang="de", seed="duel")
    second, second_state = start(lang="de", seed="duel")
    assert set(first_state["current_words"]) == set(second_state["current_words"])

    for word in ("matchone", "matchthree", "nothing", "matchthree"):
        first_state = guess(first, word).json()
        second_state = guess(second, word).json()
        assert set(first_state["current_words"]) == set(second_state["current_words"])


def test_embedding_service_failure_is_a_server_error_and_costs_no_life(start, guess):
    session_id, _ = start()

    assert guess(session_id, "servicefail").status_code == 500

    assert guess(session_id, "nothing").json()["lives"] == 4
