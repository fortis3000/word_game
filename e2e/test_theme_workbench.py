"""The Theme Workbench: previews, editing, contrast and export."""

from collections.abc import Callable, Iterator
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles
from playwright.sync_api import Frame, Page, expect

from e2e.audit import assert_accessible
from e2e.conftest import block_third_parties
from e2e.stack import serve_in_thread
from tests.support.theme import (
    STATIC_DIR,
    THEME_CSS,
    VARIANTS,
    contrast_pairs,
    contrast_ratio,
    palettes,
)
from tools.theme_workbench.serve import workbench_app

SHIPPED = THEME_CSS.read_text(encoding="utf-8")
# Read from the page, so that a new state is covered without a change here.
STATE_NAMES = "[...document.querySelectorAll('[data-state]')].map((el) => el.dataset.state)"


@pytest.fixture(scope="module")
def workbench_url() -> Iterator[str]:
    # The previews never call the Game API, so its static files are enough. Starting the
    # one Game API object a second time would disturb the server of the other tests.
    game = FastAPI()
    game.mount("/", StaticFiles(directory=STATIC_DIR, html=True))
    with serve_in_thread(workbench_app(game)) as port:
        yield f"http://127.0.0.1:{port}"


@pytest.fixture
def open_workbench(new_context, workbench_url: str) -> Iterator[Callable[[], Page]]:
    errors: list[Exception] = []

    def _open() -> Page:
        # Without transitions, colors can be read right after a change.
        context = new_context(reduced_motion="reduce", accept_downloads=True)
        block_third_parties(context, workbench_url)
        page = context.new_page()
        page.on("pageerror", errors.append)
        page.goto(f"{workbench_url}/workbench/")
        expect(page.locator("body")).to_have_attribute("data-ready", "true")
        return page

    yield _open
    assert not errors, f"Uncaught JavaScript exceptions: {errors}"


def preview(page: Page, variant: str) -> Frame:
    frame = page.locator(f"#frame-{variant}").element_handle().content_frame()
    assert frame is not None
    return frame


def token_in_preview(page: Page, variant: str, token: str) -> str:
    return preview(page, variant).evaluate(
        "(token) => getComputedStyle(document.documentElement).getPropertyValue(token)", token
    )


def ratio_cell(page: Page, variant: str, foreground: str, background: str):
    return page.locator(f'[data-pair="{variant} {foreground} {background}"]')


@pytest.mark.parametrize("lang", ["en", "de", "ru"])
def test_every_state_is_accessible_in_both_variants(open_workbench, lang):
    page = open_workbench()
    page.locator(f'input[name="lang"][value="{lang}"]').check()
    states = page.evaluate(STATE_NAMES)
    assert len(states) >= 20

    for state in states:
        page.locator(f'[data-state="{state}"]').click()
        for variant in VARIANTS:
            frame = preview(page, variant)
            assert frame.evaluate("document.documentElement.dataset.theme") == variant
            assert_accessible(frame, lang)


def test_the_states_cover_every_screen(open_workbench):
    page = open_workbench()
    layers = "main, .countdown-overlay, .duel-reconnecting, .perk-bar, .knock-out-notice"
    seen = set()

    for state in page.evaluate(STATE_NAMES):
        page.locator(f'[data-state="{state}"]').click()
        seen |= set(
            preview(page, "light").evaluate(
                "(layers) => [...document.querySelectorAll(layers)]"
                ".filter((el) => el.getClientRects().length > 0).map((el) => el.id)",
                layers,
            )
        )

    screens = preview(page, "light").evaluate(
        "(layers) => [...document.querySelectorAll(layers)].map((el) => el.id)", layers
    )
    assert seen == set(screens)


def test_the_perk_states_show_every_mark(open_workbench):
    page = open_workbench()
    game = preview(page, "dark")

    page.locator('[data-state="Duel: marked words"]').click()
    for mark in (
        ".gold-word .gold-icon",
        ".blocked-word .blocked-icon",
        ".perk-btn[aria-disabled='false'] .perk-credit",
    ):
        expect(game.locator(mark).first).to_be_visible()
    expect(game.locator(".perk-btn[aria-disabled='false']")).not_to_have_count(0)

    page.locator('[data-state="Duel: game"]').click()
    expect(game.locator(".word-item .icon:visible")).to_have_count(0)

    page.locator('[data-state="Game"]').click()
    expect(game.locator("#perk-bar")).to_be_hidden()


def test_editing_a_color_changes_the_preview_and_the_ratio(open_workbench):
    page = open_workbench()
    cell = ratio_cell(page, "light", "--text", "--bg")
    expect(cell).to_contain_text("pass")

    page.locator("#hex-light--text").fill("#aa9988")

    assert token_in_preview(page, "light", "--text") == "#AA9988"
    assert token_in_preview(page, "dark", "--text") == palettes(SHIPPED)["dark"]["--text"]
    expect(cell).to_contain_text("fail")
    expect(page.locator("#export-warning")).to_contain_text("light: --text on --bg")


def test_an_unfinished_color_is_not_used(open_workbench):
    page = open_workbench()
    field = page.locator("#hex-light--text")

    field.fill("#aa9")

    expect(field).to_have_attribute("aria-invalid", "true")
    expect(page.locator("#export-css")).to_have_value(SHIPPED)


def test_ratios_match_the_python_calculation(open_workbench):
    page = open_workbench()

    for variant, palette in palettes(SHIPPED).items():
        for foreground, background, _ in contrast_pairs():
            shown = page.evaluate(
                "([first, second]) => contrastRatio(first, second)",
                [palette[foreground], palette[background]],
            )
            expected = contrast_ratio(palette[foreground], palette[background])
            assert shown == pytest.approx(expected)
            expect(ratio_cell(page, variant, foreground, background)).to_contain_text("pass")


def test_exporting_without_edits_reproduces_the_shipped_file(open_workbench):
    page = open_workbench()

    expect(page.locator("#export-css")).to_have_value(SHIPPED)
    with page.expect_download() as download:
        page.locator("#download-btn").click()

    assert download.value.suggested_filename == "theme.css"
    assert Path(download.value.path()).read_text(encoding="utf-8") == SHIPPED


def test_an_edited_draft_is_exported_and_survives_a_reload(open_workbench):
    page = open_workbench()
    page.locator('[data-start="Clay"]').click()
    page.locator("#hex-dark--primary").fill("#FFCC99")
    page.locator('input[name="heading-font"][value="Rubik"]').check()
    page.locator('input[name="body-font"][value="Rubik"]').check()

    page.reload()
    expect(page.locator("body")).to_have_attribute("data-ready", "true")

    exported = page.locator("#export-css").input_value()
    colors = palettes(exported)
    assert colors["light"]["--primary"] == "#94401F"  # from Clay
    assert colors["dark"]["--primary"] == "#FFCC99"
    assert "--font-heading: 'Rubik', sans-serif;" in exported
    assert "css2?family=Rubik:wght@400;600;700&display=swap" in exported
    assert token_in_preview(page, "dark", "--primary") == "#FFCC99"
    assert "Rubik" in token_in_preview(page, "light", "--font-heading")


def test_edits_are_discarded_only_after_confirmation(open_workbench):
    page = open_workbench()
    page.locator("#hex-light--bg").fill("#FFFFFF")
    answers = [False, True]
    page.on("dialog", lambda dialog: dialog.accept() if answers.pop(0) else dialog.dismiss())

    page.locator('[data-start="Shipped"]').click()
    assert palettes(page.locator("#export-css").input_value())["light"]["--bg"] == "#FFFFFF"

    page.locator('[data-start="Shipped"]').click()
    expect(page.locator("#export-css")).to_have_value(SHIPPED)
    assert answers == []
