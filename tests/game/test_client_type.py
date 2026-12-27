"""Coarse client type buckets used as metric labels."""

import pytest

from src.game.api import get_client_type


@pytest.mark.parametrize(
    ("user_agent", "client_type"),
    [
        ("TelegramBot (like TwitterBot)", "telegram"),
        ("Mozilla/5.0 (Linux; Android 14) Telegram-Android/11", "telegram"),
        ("Mozilla/5.0 (iPhone; CPU iPhone OS 18_0)", "mobile_browser"),
        ("Mozilla/5.0 (Linux; Android 14; Pixel 7)", "mobile_browser"),
        ("Mozilla/5.0 (Windows NT 10.0) Chrome/130.0", "desktop_browser"),
        ("Safari/605.1", "desktop_browser"),
        ("curl/8.0", "unknown"),
        ("", "unknown"),
    ],
)
def test_client_type(user_agent, client_type):
    assert get_client_type(user_agent) == client_type
