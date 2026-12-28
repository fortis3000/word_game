"""Read the Theme files and compute WCAG contrast, for the unit and browser tests."""

import json
import re
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
STATIC_DIR = REPO_ROOT / "src" / "game" / "static"
THEME_CSS = STATIC_DIR / "css" / "theme.css"
WORKBENCH_DIR = REPO_ROOT / "tools" / "theme_workbench"
VARIANTS = ("light", "dark")

type Palette = dict[str, str]
type Pair = tuple[str, str, float]


def palettes(css: str) -> dict[str, Palette]:
    """Return the color tokens of each variant block in a theme.css."""
    result = {}
    for variant in VARIANTS:
        (block,) = re.findall(rf'\[data-theme="{variant}"\] \{{(.*?)\}}', css, re.DOTALL)
        result[variant] = dict(re.findall(r"(--[\w-]+): ([^;]+);", block))
    return result


def presets() -> dict[str, dict[str, Palette]]:
    return json.loads((WORKBENCH_DIR / "presets.json").read_text(encoding="utf-8"))["presets"]


def contrast_pairs() -> list[Pair]:
    """Return (foreground, background, minimum) for every pair the UI may use."""
    pairs = json.loads((WORKBENCH_DIR / "contrast_pairs.json").read_text(encoding="utf-8"))
    return [(pair["foreground"], pair["background"], pair["minimum"]) for pair in pairs]


def luminance(color: str) -> float:
    """Return the WCAG relative luminance of a #RRGGBB color."""
    if not re.fullmatch(r"#[0-9A-Fa-f]{6}", color):
        raise ValueError(f"Not a #RRGGBB color: {color}")
    channels = [int(color[i : i + 2], 16) / 255 for i in (1, 3, 5)]
    red, green, blue = (
        c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in channels
    )
    return 0.2126 * red + 0.7152 * green + 0.0722 * blue


def contrast_ratio(first: str, second: str) -> float:
    darker, lighter = sorted((luminance(first), luminance(second)))
    return (lighter + 0.05) / (darker + 0.05)


def failing_pairs(palette: Palette) -> list[Pair]:
    """Return the pairs of a palette that miss their minimum."""
    return [
        (foreground, background, minimum)
        for foreground, background, minimum in contrast_pairs()
        if contrast_ratio(palette[foreground], palette[background]) < minimum
    ]
