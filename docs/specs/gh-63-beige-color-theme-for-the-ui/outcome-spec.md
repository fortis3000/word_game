---
work_item: gh-63
issue_url: https://github.com/fortis3000/word_game/issues/63
artifact: outcome_spec
created_at: "2026-12-28T10:32:33Z"
---

# Outcome Spec: Beige Theme and Theme Workbench (`gh-63`)

## Goal & Context

Give the Web UI a warm beige look with a light and a dark variant, and give the owner a local **Theme Workbench** to try colors and fonts on the real game before choosing the final look. Today the UI has one dark blue theme whose colors are spread over several files, and parts of it are hard to read. The work also replaces weak graphics and applies accessible design practice, using WCAG 2.2 level AA as the reference.

**Theme** and **Theme Workbench** are proposed glossary terms (see [Proposed Constitution Updates](#proposed-constitution-updates)). Color values, font candidates, and file structure are in the [Design Plan](design-plan.md).

### Current State

Contrast ratios were calculated with the WCAG formula from the values in `style.css`.

| Finding | Evidence |
| --- | --- |
| Button text is hard to read | White on `--primary` is 3.68:1 and on `--primary-purple` 4.23:1; AA needs 4.5:1 at the normal button size |
| The "Reconnecting…" notice is hard to read | White on `--accent` is 3.67:1 in 14 px text |
| A simple color swap would break the UI | The rules in `style.css` contain 25 color values outside the variables. The white "NEW" badge would be 1.15:1 on beige |
| Contrast is unpredictable | Text uses gradients and `opacity`. `app.js` fades unselected language buttons to 70% |
| The font probably lacks Cyrillic | `Outfit` is Latin-only as far as known, so Russian text falls back to a system font |
| Bold text is simulated | `index.html` loads weights 300, 400, and 600, but `style.css` uses 500, 700, and 800 |
| Keyboard focus is hard to see | The text input removes its outline and only changes the border color |
| A missed **Guess** is shown only by color and movement | Red border plus shake for half a second |
| Emoji serve as icons | `⚔️`, `🏆`, and `💡` look different on each platform, ignore the theme, and are read aloud by screen readers |
| Some controls have no reliable name | Icon buttons have only a `title`; "Quit" and "Submit" are never translated; `<html lang>` always stays `en` |

## Desired Outcomes & Invariants

### Theme Workbench

1. **Shows the real game**: `make theme-workbench` opens a local page that shows the actual Web UI files in light and dark side by side. It is not a mock-up. It needs no `data/`, model weights, or secrets.
2. **Everything about the look can be edited**: The 12 color tokens are editable separately for light and dark. Heading font, body font, and base text size are shared by both. Changes appear in both previews at once, without a reload.
3. **Good starting points**: The owner can start from the shipped **Theme** or from three beige presets: Sand, Clay, and Olive.
4. **Every screen is one click away**: All screens and the states that carry color (new word, missed **Guess**, lost **Lives**, disabled **Shuffle**, toasts, countdown, and the **Live Duel** strip, dialog, and result) can be shown without playing. They can be viewed in `en`, `de`, and `ru`, at phone and desktop width.
5. **Contrast is checked live**: Every color pair in the Design Plan shows its ratio, the required minimum, and "pass" or "fail" as text, for both variants.
6. **Export is one file**: Copy or download gives a complete `theme.css`, including the font. Replacing `src/game/static/css/theme.css` with it is the only manual edit needed to change the game. Export stays possible while a pair fails, but the failing pairs are named.
7. **Edits are not lost by accident**: A draft survives a page reload and can be reset to a preset.
8. **Never public**: The workbench is outside `src/game/static/`, the **Game API** does not serve it, and Docker images do not contain it. It listens on `127.0.0.1` by default and never writes to the repository.

### Theme in the Game

1. **Light and dark**: The game follows the device setting. Inside Telegram it follows the Telegram theme. A change while the page is open applies at once and does not disturb the running **Game Session** or **Live Duel**. The wrong variant never flashes on load.
2. **One source**: Colors, fonts, and base text size are defined only in `theme.css`. No other static file contains a color value or a font name.
3. **Beige by default**: The Sand preset ships as the starting **Theme**. The owner may replace it with a workbench export before or after merging.
4. **Fonts cover all languages**: Every offered font includes German umlauts, `ß`, and Cyrillic. The page loads exactly the weights it uses.

### Accessibility

1. **Readable contrast**: Main text has at least 7:1 on every surface it appears on. All other text has at least 4.5:1. Input borders, focus rings, and meaningful graphics have at least 3:1. Text is never drawn with gradients or reduced opacity. Disabled controls are exempt, as in WCAG.
2. **Never color alone**: The selected language, a new **Target Word**, a missed **Guess**, and lost **Lives** each have a second cue, such as a shape, icon, border, or number.
3. **Visible focus**: Every control reached by keyboard shows a clear focus ring.
4. **Reduced motion**: When the device asks for reduced motion, the shake, pulse, scale, and slide effects are off, and the same information is still visible.
5. **Named controls**: Every control has an accessible name in the current language, and `<html lang>` follows the chosen language.
6. **Comfortable sizes**: At default settings no text is smaller than 12 px, and icon buttons are at least 44 × 44 px.

### No Regressions

1. **Gameplay is unchanged**: Rules, routes, links, and screen order stay as they are. Existing functional and browser tests pass without loosened assertions. The one expected change is the exact text `You won! 🏆` in `e2e/test_live_duel.py`, because the emoji becomes an icon.

### Recommended Graphics

All icons come from one outline set, [Lucide](https://lucide.dev) (ISC license), which matches the existing icons. They are inline SVG drawn in the current text color, hidden from screen readers, and always next to a text label or on a named control.

| Element | Today | Recommendation |
| --- | --- | --- |
| **Lives** | `♥` character with a gradient fill | SVG heart that empties from the top, with an outline that stays visible, plus the existing `x5` count |
| **Live Duel** button | `⚔️` | `swords` icon next to the label |
| Share score, duel won | `🏆` | `trophy` icon next to the label |
| Zoom tip | `💡` | `lightbulb` icon |
| New **Target Word** | 10 px "NEW" text, English only | Thicker border and a solid dot; no translation needed |
| Missed **Guess** | Red border and shake | Add a `circle-x` icon inside the input, visible for at least one second |
| Toasts | Colored left edge only | Add an `info`, `check`, or `triangle-alert` icon |
| Selected language | Border and faded neighbors | Solid button with a check mark; the others are outlined at full strength |
| Tutorial pictures | Three unused PNG files of about 0.5 MB with text baked in | Leave unused. If they return, redraw them as SVG with real text and an `alt` description |

## Scope & Non-Goals

### In Scope

- The **Theme Workbench**, its presets, and its `make` target.
- Moving all colors and fonts to `theme.css`, light and dark selection, and the Sand **Theme**.
- The graphics above (except the tutorial pictures) and the accessibility invariants.
- Automated tests, a new guide `docs/theme.md`, and the documentation updates in the Design Plan.

### Non-Goals

- A light/dark switch or a theme choice for players.
- Hosting font files in the repository. Fonts keep coming from Google Fonts.
- New layouts, a logo, or illustrations.
- **Telegram Bot** messages, and the colors of Telegram's own header.
- A claim of full WCAG conformance. Two known gaps are recorded in `docs/theme.md` as follow-up candidates:
  - **Pinch zoom** is blocked by the viewport tag. The iOS keyboard workaround also depends on the visible height, which zooming changes, so a fix needs its own tests on real phones.
  - **Screen reader announcements** for **Guess** results, time, and screen changes need their own design.
- Any edit to `.github/workflows/ci.yml`.

## Acceptance & Verification

### Deterministic Checks

```bash
uv run --no-sync ruff format --check .
uv run --no-sync ruff check .
uv run --no-sync pymarkdown scan .
uv run --no-sync python -m coverage run -m pytest -v tests --ignore=tests/embedding_service
uv run --no-sync python -m coverage report -m --fail-under=80
```

With the `e2e` extra and Playwright browsers installed, all default profiles pass:

```bash
make test-e2e
```

### Automated Test Cases

| Level | Test must prove |
| --- | --- |
| Unit | Light and dark in `theme.css` define the same 12 color tokens |
| Unit | The shipped **Theme** and all three presets meet every contrast pair; a deliberately bad color is reported |
| Unit | No other static file contains a color value or font name, and every `var(--…)` in use is defined. Black transparent shadows are allowed |
| Unit | `scripts/stamp_cache.py` also stamps `theme.css` and `theme.js` |
| Functional | The **Game API** returns `404` for the workbench path, and the new hashed assets are cached for a year |
| Browser | The game starts light or dark to match the device, and follows a change during play without altering words, input, or score |
| Browser | Inside Telegram the Telegram theme wins over the device setting. In a normal browser, the default value reported by Telegram's script is ignored |
| Browser | On every screen, in both variants, the contrast of each visible text as actually rendered meets the minimum |
| Browser | Each control has an accessible name in `en`, `de`, and `ru`, and `<html lang>` follows the language |
| Browser | Keyboard focus is visible on the input and buttons. With reduced motion, a missed **Guess** shows its icon and no animation runs |
| Browser | No visible text is under 12 px, and icon buttons are at least 44 × 44 px |
| Browser | Workbench: editing a color changes both the preview and the ratio; every listed state opens in all languages without a JavaScript error |
| Browser | Workbench: exporting the shipped **Theme** without edits reproduces `theme.css` exactly; exporting an edited draft contains the edits |

Browser tests stay hermetic and block Google Fonts, so they check layout with fallback fonts only.

### Manual Checks

1. The owner runs `make theme-workbench`, tries the presets and fonts, exports a **Theme**, replaces `theme.css`, and sees the result in the game.
2. With the real fonts loaded, all screens look right in `en`, `de`, and `ru`, in both variants, at phone and desktop width.
3. The device checklist in `docs/testing.md` passes, with new items for light and dark in the browser and in Telegram, and for the largest system text size.

### Proposed Constitution Updates

`execute` applies these after Spec Sign-Off:

- **`GLOSSARY.md`**: Add **Theme**: "The colors, fonts, and base text size of the Web UI, defined once with a light and a dark variant." _Avoid_: skin, style, color scheme.
- **`GLOSSARY.md`**: Add **Theme Workbench**: "The local developer page for previewing and editing a **Theme** on the real Web UI and exporting it." _Avoid_: playground, theme editor, design tool.
- **`CODING_STANDARDS.md`** (Frontend): Colors and fonts come only from `theme.css` tokens; contrast minimums are enforced by tests; color is never the only cue; icons are inline SVG, not emoji. Add `theme.css` and `theme.js` to the list of frontend files.
- **`AGENTS.md`**: Add the new files, `tools/theme_workbench/`, and `docs/theme.md` to the component map.
- **`docs/adr/`**: Add `ADR-0008` for one replaceable theme file and a workbench outside the served app.

## Open Questions / Assumptions

### Questions for Sign-Off

1. **(Blocking) Should this work item also change the live game, or deliver only the workbench?** The title asks for a beige theme, while the text asks for a tool to choose one.
   - **Proposed default**: Both. The game ships with the Sand preset, and you can replace it with your own export before merging. If you want only the workbench, the colors still move to `theme.css`, but the game keeps its blue look, and the contrast rules cannot be enforced on it yet.
2. **Should players get their own light/dark switch?**
   - **Proposed default**: No. The game follows the device or Telegram. A switch needs a button, a stored setting, and new texts, and can be added later without changing the theme file.
3. **Do "graphics for accessibility" mean icons and visual cues, or also new illustrations?**
   - **Proposed default**: Icons and visual cues, as listed in [Recommended Graphics](#recommended-graphics).
4. **Should fonts be hosted by the game instead of Google?** Loading them from Google sends player IP addresses to a third party, which has caused legal complaints in Germany.
   - **Proposed default**: Keep Google Fonts, as today, and handle self-hosting as a separate work item.

### Assumptions

- Google Fonts could not be reached while drafting. The language coverage of `Outfit` and of the candidate fonts comes from general knowledge. `execute` checks each candidate and drops any without Cyrillic.
- `execute` needs the `e2e` extra and Playwright browsers. If they cannot be installed, it reports the browser checks as unverified.
