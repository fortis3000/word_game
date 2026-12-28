"""The Theme is complete, readable, and the only source of colors and fonts."""

import json
import re
from pathlib import Path

import pytest

from tests.support.theme import (
    STATIC_DIR,
    THEME_CSS,
    VARIANTS,
    WORKBENCH_DIR,
    contrast_pairs,
    contrast_ratio,
    failing_pairs,
    palettes,
    presets,
)

COLOR_TOKENS = {
    "--bg",
    "--surface",
    "--word-bg",
    "--text",
    "--text-muted",
    "--border",
    "--primary",
    "--on-primary",
    "--danger",
    "--on-danger",
    "--success",
    "--focus",
}
# Set by app.js at runtime, not part of the Theme.
RUNTIME_PROPERTIES = {"--app-height", "--fill-percent"}

HEX_COLOR = re.compile(r"#(?:[0-9a-f]{8}|[0-9a-f]{6}|[0-9a-f]{3,4})\b", re.IGNORECASE)
COLOR_FUNCTION = re.compile(
    r"\b(?:rgba?|hsla?|hwb|lab|lch|oklab|oklch|color|color-mix)\([^)]*\)", re.IGNORECASE
)
BLACK_TRANSPARENT = re.compile(r"rgba?\(0[ ,]+0[ ,]+0 ?[/,] ?0?\.\d+\)")
NAMED_COLOR = re.compile(
    r"(?<![\w-])(?:white|black|silver|maroon|red|purple|fuchsia|magenta|lime|olive|yellow|navy"
    r"|teal|aqua|cyan|orange|brown|beige|tan|gold|ivory|wheat|linen|pink|violet|indigo|coral"
    r"|crimson|salmon|khaki|tomato|\w*(?:gray|grey|green|blue)"
    r"|(?:dark|deep|hot|light|medium|pale|antique|floral|ghost|navajo)\w+)(?![\w-])",
    re.IGNORECASE,
)
# Where a color can stand: CSS declarations, style attributes and SVG paint attributes.
CSS_VALUE = re.compile(r"[\w-]+\s*:\s*([^;{}]+);")
MARKUP_VALUE = re.compile(r"""\b(?:style|fill|stroke|stop-color)=(["'])(.*?)\1""")
SCRIPT_VALUE = re.compile(r"""\.style(?:\.\w+ = |\.setProperty\([^,]+, )(["'`].*?["'`])""")

THEMES = {"shipped": palettes(THEME_CSS.read_text(encoding="utf-8")), **presets()}


# Pictographs, including the older symbols that some platforms draw as emoji.
EMOJI = re.compile("[\u23e9-\u23fa\u2600-\u27bf\u2b00-\u2bff\ufe0f\U0001f000-\U0001faff]")


def text_files() -> list[Path]:
    files = [path for path in STATIC_DIR.rglob("*") if path.suffix in {".css", ".html", ".js"}]
    return [path for path in files if path != THEME_CSS]


def stray_colors(source: str) -> list[str]:
    """Return every color written directly into a static file."""
    found = HEX_COLOR.findall(source)
    found += [c for c in COLOR_FUNCTION.findall(source) if not BLACK_TRANSPARENT.fullmatch(c)]
    values = CSS_VALUE.findall(source) + SCRIPT_VALUE.findall(source)
    values += [value for _, value in MARKUP_VALUE.findall(source)]
    for value in values:
        found += NAMED_COLOR.findall(re.sub(r"--[\w-]+", "", value))
    return found


@pytest.mark.parametrize("name", THEMES)
def test_light_and_dark_define_the_same_color_tokens(name):
    for variant in VARIANTS:
        assert set(THEMES[name][variant]) == COLOR_TOKENS


@pytest.mark.parametrize("variant", VARIANTS)
@pytest.mark.parametrize("name", THEMES)
def test_every_contrast_pair_meets_its_minimum(name, variant):
    assert failing_pairs(THEMES[name][variant]) == []


def test_a_bad_color_is_reported():
    palette = {**THEMES["shipped"]["light"], "--text-muted": "#BBAA99"}

    assert failing_pairs(palette) == [
        ("--text-muted", "--bg", 4.5),
        ("--text-muted", "--surface", 4.5),
    ]


@pytest.mark.parametrize(
    ("first", "second", "ratio"),
    [
        ("#000000", "#FFFFFF", 21),
        ("#FFFFFF", "#FFFFFF", 1),
        ("#767676", "#FFFFFF", 4.54),  # the well-known lightest AA gray on white
        ("#FFFFFF", "#3B82F6", 3.68),
    ],
)
def test_contrast_ratio_follows_wcag(first, second, ratio):
    assert contrast_ratio(first, second) == pytest.approx(ratio, abs=0.005)


def test_contrast_pairs_cover_every_token():
    pairs = contrast_pairs()

    assert len(pairs) == len(set(pairs)) == 18
    assert {token for pair in pairs for token in pair[:2]} == COLOR_TOKENS


@pytest.mark.parametrize("path", text_files(), ids=lambda path: path.name)
def test_no_other_static_file_contains_a_color(path):
    assert stray_colors(path.read_text(encoding="utf-8")) == []


@pytest.mark.parametrize(
    "source",
    [
        "a { color: #fff; }",
        "a { color: white; }",
        "a { border: 1px solid rgba(255, 255, 255, 0.1); }",
        "a { background: linear-gradient(to right, var(--bg), hsl(20 10% 50%)); }",
        '<svg fill="lightgray">',
        "<p style='color: darkred'>",
        "el.style.color = 'red';",
    ],
)
def test_stray_colors_are_found(source):
    assert stray_colors(source)


@pytest.mark.parametrize(
    "source",
    [
        "a { box-shadow: 0 4px 6px -1px rgb(0 0 0 / 0.1); }",
        "a { color: var(--text); background: transparent; fill: currentColor; }",
        '<svg fill="none" stroke="currentColor"><use href="#icon-heart"/></svg>',
    ],
)
def test_allowed_values_are_not_reported(source):
    assert stray_colors(source) == []


@pytest.mark.parametrize("path", text_files(), ids=lambda path: path.name)
def test_no_static_file_uses_emoji_as_icons(path):
    assert EMOJI.findall(path.read_text(encoding="utf-8")) == []


def test_every_used_icon_is_defined():
    markup = (STATIC_DIR / "index.html").read_text(encoding="utf-8")
    defined = set(re.findall(r'<symbol id="icon-([\w-]+)"', markup))
    used = {
        name
        for path in text_files()
        for name in re.findall(r"""href=["']#icon-([\w-]+)["']""", path.read_text(encoding="utf-8"))
    }
    # Icons that scripts choose by name.
    app = (STATIC_DIR / "js" / "app.js").read_text(encoding="utf-8")
    duel = (STATIC_DIR / "js" / "duel.js").read_text(encoding="utf-8")
    toast_icons = re.search(r"TOAST_ICONS = \{(.*?)\}", app, re.DOTALL)[1]
    used |= set(re.findall(r": '([\w-]+)'", toast_icons))
    used |= set(re.findall(r"icon: '([^']+)'", duel))

    assert used <= defined


def test_no_other_static_file_names_a_font():
    data = json.loads((WORKBENCH_DIR / "presets.json").read_text(encoding="utf-8"))
    fonts = re.compile("|".join(rf"\b{font['name']}\b" for font in data["fonts"]))
    for path in text_files():
        source = path.read_text(encoding="utf-8")
        assert not fonts.findall(source), path.name
        assert "family=" not in source, path.name
        for value in re.findall(r"font(?:-family)?:\s*([^;]+);", source):
            assert value in {"var(--font-body)", "var(--font-heading)", "inherit"}, path.name


def test_every_used_custom_property_is_defined():
    defined = set(re.findall(r"^\s*(--[\w-]+):", THEME_CSS.read_text(encoding="utf-8"), re.M))
    used = {
        name
        for path in text_files()
        for name in re.findall(r"var\((--[\w-]+)", path.read_text(encoding="utf-8"))
    }

    assert used - RUNTIME_PROPERTIES == defined


def test_the_font_import_loads_exactly_the_weights_in_use():
    theme = THEME_CSS.read_text(encoding="utf-8")
    style = (STATIC_DIR / "css" / "style.css").read_text(encoding="utf-8")
    loaded = dict(re.findall(r"family=([\w+]+):wght@([\d;]+)", theme))
    names = {
        role: re.search(rf"--font-{role}: '([^']+)'", theme)[1].replace(" ", "+")
        for role in ("heading", "body")
    }

    assert set(loaded) == set(names.values())
    # Normal text is 400 and <strong> is 700 without a declaration in style.css.
    used = {"400", "700"} | set(re.findall(r"font-weight:\s*([^;]+);", style))
    assert used == set(loaded[names["body"]].split(";")) == {"400", "600", "700"}
    assert {"600", "700"} <= set(loaded[names["heading"]].split(";"))
