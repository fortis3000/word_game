"""Accessibility checks that run inside a page and return the problems they find."""

from playwright.sync_api import Frame

# Shared by all audits. A text is visible if a sighted player can read it.
VISIBLE_TEXTS = """
const isShown = (el) => el.getClientRects().length > 0
    && getComputedStyle(el).visibility === 'visible'
    && !el.closest('.visually-hidden, :disabled');
const visibleTexts = () => {
    const found = [];
    const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
    while (walker.nextNode()) {
        const text = walker.currentNode.textContent.trim();
        const el = walker.currentNode.parentElement;
        if (text && isShown(el)) found.push({ el, text, style: getComputedStyle(el) });
    }
    for (const el of document.querySelectorAll('input')) {
        if (!isShown(el)) continue;
        const style = getComputedStyle(el, el.value ? null : '::placeholder');
        found.push({ el, text: el.value || el.placeholder, style });
    }
    return found;
};
"""

CONTRAST_AUDIT = (
    "() => {"
    + VISIBLE_TEXTS
    + """
const parse = (color) => {
    const [r, g, b, a = 1] = color.match(/[\\d.]+/g).map(Number);
    return { rgb: [r, g, b], a };
};
const blend = (top, alpha, below) => top.map((c, i) => c * alpha + below[i] * (1 - alpha));
const luminance = (rgb) => {
    const [r, g, b] = rgb.map((value) => {
        const c = value / 255;
        return c <= 0.04045 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4;
    });
    return 0.2126 * r + 0.7152 * g + 0.0722 * b;
};
const ratio = (one, two) => {
    const [dark, light] = [luminance(one), luminance(two)].sort((x, y) => x - y);
    return (light + 0.05) / (dark + 0.05);
};
const mainText = parse(getComputedStyle(document.body).color).rgb;
const problems = [];

const backgroundOf = (el) => {
    for (let node = el; node; node = node.parentElement) {
        const style = getComputedStyle(node);
        if (style.backgroundImage !== 'none') return null;
        const { rgb, a } = parse(style.backgroundColor);
        if (a === 1) return rgb;
        if (a > 0) return null;
        const backdrop = getComputedStyle(node, '::before');
        if (backdrop.position === 'absolute' && parse(backdrop.backgroundColor).a === 1) {
            // Whatever lies behind the overlay, nothing is further from it than the text color.
            return blend(parse(backdrop.backgroundColor).rgb, Number(backdrop.opacity), mainText);
        }
    }
    return null;
};
const opacityOf = (el) => {
    let opacity = 1;
    for (let node = el; node; node = node.parentElement) {
        opacity *= Number(getComputedStyle(node).opacity);
    }
    return opacity;
};

const texts = visibleTexts();
for (const { el, text, style } of texts) {
    const { rgb, a } = parse(style.color);
    const background = backgroundOf(el);
    if (a !== 1 || opacityOf(el) !== 1 || style.webkitTextFillColor !== style.color) {
        problems.push(`${text}: not drawn in one solid color`);
    } else if (!background) {
        problems.push(`${text}: background is not one solid color`);
    } else {
        const minimum = rgb.join() === mainText.join() ? 7 : 4.5;
        const actual = ratio(rgb, background);
        if (actual < minimum) problems.push(`${text}: ${actual.toFixed(2)} < ${minimum}`);
    }
}
return { checked: texts.length, problems };
}"""
)

SIZE_AUDIT = (
    "() => {"
    + VISIBLE_TEXTS
    + """
const texts = visibleTexts();
const problems = texts
    .filter(({ style }) => parseFloat(style.fontSize) < 12)
    .map(({ text, style }) => `${text}: ${style.fontSize}`);
for (const btn of document.querySelectorAll('.icon-btn')) {
    if (btn.getClientRects().length === 0) continue;
    // Not getBoundingClientRect(), which includes the hover effect.
    if (btn.offsetWidth < 44 || btn.offsetHeight < 44) {
        problems.push(`${btn.id}: ${btn.offsetWidth} x ${btn.offsetHeight}`);
    }
}
return { checked: texts.length, problems };
}"""
)

# The names of the languages are written in their own language on purpose.
NAME_AUDIT = """(lang) => {
const texts = [...Object.values(TRANSLATIONS[lang]), 'English', 'Deutsch', 'Русский'];
// Numbers replace the {placeholders}. A Perk button is named "name: effect. price".
const text = `(?:${texts
    .map((t) => t.replace(/[.*+?^$()|[\\]\\\\]/g, '\\\\$&').replace(/\\{\\w+\\}/g, '\\\\d+'))
    .join('|')})`;
const known = new RegExp(`^${text}(?:: ${text}\\\\. ${text})?$`);
const controls = [...document.querySelectorAll('button, input')]
    .filter((el) => el.getClientRects().length > 0 && getComputedStyle(el).visibility === 'visible');
const problems = controls
    .map((el) => ({ el, name: el.getAttribute('aria-label') || el.textContent.trim() }))
    .filter(({ name }) => !known.test(name))
    .map(({ el, name }) => `${el.id || el.className}: "${name}"`);
if (document.documentElement.lang !== lang) problems.push(`lang="${document.documentElement.lang}"`);
return { checked: controls.length, problems };
}"""


def assert_accessible(page: Frame, lang: str) -> None:
    """Check contrast, sizes and names of everything visible in a page or frame."""
    results = [
        page.evaluate(CONTRAST_AUDIT),
        page.evaluate(SIZE_AUDIT),
        page.evaluate(NAME_AUDIT, lang),
    ]
    problems = [problem for result in results for problem in result["problems"]]
    assert not problems, f"Accessibility problems: {problems}"
    assert results[0]["checked"] > 0, "No visible text was found"
