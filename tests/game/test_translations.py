"""Every UI string exists in every language."""

import re
from pathlib import Path

JS_DIR = Path(__file__).resolve().parents[2] / "src" / "game" / "static" / "js"
LANGUAGE_BLOCK = re.compile(r"^    '(\w+)': \{\n(.*?)^    \}", re.MULTILINE | re.DOTALL)
KEY = re.compile(r"^        (\w+):", re.MULTILINE)


def translation_keys() -> dict[str, list[str]]:
    source = (JS_DIR / "translations.js").read_text(encoding="utf-8")
    return {lang: KEY.findall(block) for lang, block in LANGUAGE_BLOCK.findall(source)}


def test_all_languages_have_the_same_keys():
    keys = translation_keys()

    assert set(keys) == {"en", "de", "ru"}
    assert len(keys["en"]) > 40  # the patterns above still match the file
    for lang in ("de", "ru"):
        assert sorted(keys[lang]) == sorted(keys["en"])


def test_every_string_used_by_the_ui_exists():
    # getText() falls back silently, so a typo would show "undefined" to players.
    known = set(translation_keys()["en"])

    for script in ("app.js", "duel.js"):
        source = (JS_DIR / script).read_text(encoding="utf-8")
        assert set(re.findall(r"(?:getText|duelText)\('(\w+)'", source)) <= known
