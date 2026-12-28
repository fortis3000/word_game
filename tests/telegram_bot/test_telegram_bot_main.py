import logging
from unittest.mock import AsyncMock, MagicMock, patch
import pytest
from telegram import InlineKeyboardMarkup, WebAppInfo
from telegram.constants import ParseMode
from src.telegram_bot.__main__ import start, help_command, inline_query, main, GAME_URL

# Constants for testing
TEST_USER_ID = 123


@pytest.mark.asyncio
async def test_start_command():
    """Test that the start command sends the Web App button."""
    update = MagicMock()
    update.effective_user.id = TEST_USER_ID
    update.message.reply_text = AsyncMock()

    context = MagicMock()
    context.args = []

    await start(update, context)

    update.message.reply_text.assert_called_once()
    call_args = update.message.reply_text.call_args

    # Check text
    assert "Welcome to the Word Similarity Game!" in call_args[0][0]

    # Check reply_markup
    reply_markup = call_args[1]["reply_markup"]
    assert isinstance(reply_markup, InlineKeyboardMarkup)

    # Check button details
    button = reply_markup.inline_keyboard[0][0]
    assert button.text == "Play Word Game 🎮"
    assert isinstance(button.web_app, WebAppInfo)
    assert button.web_app.url == GAME_URL


@pytest.mark.asyncio
async def test_start_command_with_seed():
    """Test start command with seed argument (PvP mode)."""
    update = MagicMock()
    update.effective_user.id = TEST_USER_ID
    update.message.reply_text = AsyncMock()

    context = MagicMock()
    seed = "test-seed-123"
    context.args = [seed]

    await start(update, context)

    update.message.reply_text.assert_called_once()
    call_args = update.message.reply_text.call_args

    # Check PvP text
    assert "Welcome to the PvP Challenge!" in call_args[0][0]

    # Check WebApp URL has seed
    reply_markup = call_args[1]["reply_markup"]
    button = reply_markup.inline_keyboard[0][0]
    separator = "&" if "?" in GAME_URL else "?"
    expected_url = f"{GAME_URL}{separator}seed={seed}"
    assert button.web_app.url == expected_url


@pytest.mark.asyncio
async def test_start_command_with_seed_and_lang():
    """Test start command with seed and language argument (PvP mode)."""
    update = MagicMock()
    update.effective_user.id = TEST_USER_ID
    update.message.reply_text = AsyncMock()

    context = MagicMock()
    seed = "test-seed-123"
    lang = "de"
    arg = f"{seed}_{lang}"
    context.args = [arg]

    await start(update, context)

    update.message.reply_text.assert_called_once()
    call_args = update.message.reply_text.call_args

    # Check PvP text
    assert "Welcome to the PvP Challenge!" in call_args[0][0]

    # Check WebApp URL has seed and lang
    reply_markup = call_args[1]["reply_markup"]
    button = reply_markup.inline_keyboard[0][0]
    separator = "&" if "?" in GAME_URL else "?"
    expected_url = f"{GAME_URL}{separator}seed={seed}&lang={lang}"
    assert button.web_app.url == expected_url


@pytest.mark.asyncio
async def test_help_command():
    """Test the help_command sends the correct help text."""
    update = MagicMock()
    update.effective_user.id = TEST_USER_ID
    update.message.reply_text = AsyncMock()

    context = MagicMock()

    await help_command(update, context)

    update.message.reply_text.assert_called_once()
    call_args = update.message.reply_text.call_args

    expected_text = "Click 'Play Word Game' to open the app and start playing! You can search for words related to a hidden context."
    assert expected_text in call_args[0][0]
    assert call_args[1]["parse_mode"] == ParseMode.MARKDOWN


def make_inline_query(query: str, cached_username: str | None = "word_bot"):
    update = MagicMock()
    update.inline_query.query = query
    update.inline_query.answer = AsyncMock()
    context = MagicMock()
    context.bot.username = cached_username
    context.bot.get_me = AsyncMock(return_value=MagicMock(username="fetched_bot"))
    return update, context


def answered_results(update):
    update.inline_query.answer.assert_called_once()
    assert update.inline_query.answer.call_args.kwargs == {"cache_time": 0}
    return update.inline_query.answer.call_args.args[0]


def button_url(result) -> str:
    return result.reply_markup.inline_keyboard[0][0].url


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("cached_username", "expected_username"), [("word_bot", "word_bot"), (None, "fetched_bot")]
)
async def test_inline_query_offers_a_challenge_in_each_language(cached_username, expected_username):
    update, context = make_inline_query("", cached_username)

    await inline_query(update, context)

    results = answered_results(update)
    assert [result.title for result in results] == [
        "Challenge in English",
        "Challenge in German",
        "Challenge in Russian",
    ]
    links = [button_url(result) for result in results]
    seed = links[0].removeprefix(f"https://t.me/{expected_username}?start=").removesuffix("_en")
    assert len(seed) == 8
    assert links == [
        f"https://t.me/{expected_username}?start={seed}_{lang}" for lang in ("en", "de", "ru")
    ]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("cached_username", "expected_username"), [("word_bot", "word_bot"), (None, "fetched_bot")]
)
async def test_inline_query_shares_a_score_card(cached_username, expected_username):
    update, context = make_inline_query("score 270 abc123", cached_username)

    await inline_query(update, context)

    [result] = answered_results(update)
    assert result.title == "I scored 270!"
    assert "*270*" in result.input_message_content.message_text
    assert button_url(result) == f"https://t.me/{expected_username}?start=abc123"


@pytest.mark.asyncio
async def test_inline_query_with_an_incomplete_score_offers_nothing():
    update, context = make_inline_query("score 270")

    await inline_query(update, context)

    assert answered_results(update) == []


def test_startup_log_contains_the_running_version(monkeypatch, caplog):
    monkeypatch.setenv("APP_VERSION", "v2026.12.28")
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "test-token")
    # The JSON logger does not propagate, so caplog has to listen to it directly
    monkeypatch.setattr(logging.getLogger("src.telegram_bot.__main__"), "propagate", True)

    with patch("src.telegram_bot.__main__.Application"):
        main()

    assert any("v2026.12.28" in message for message in caplog.messages)
