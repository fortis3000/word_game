# Theme Guide

This document is the Single Source of Truth (SSOT) for the **Theme** of the Web UI: its tokens, how to choose and ship one with the **Theme Workbench**, the contrast rules, and the graphics. The binding rules are in [`CODING_STANDARDS.md`](../CODING_STANDARDS.md), and the reasons for this structure are in [ADR-0010](adr/0010-replaceable-theme-file-and-local-workbench.md).

## How It Works

| File | Role |
| --- | --- |
| [`theme.css`](../src/game/static/css/theme.css) | The **Theme**: font import, fonts, base text size, and 12 colors for light and dark. Replaced as a whole |
| [`style.css`](../src/game/static/css/style.css) | All other styling. Uses the tokens and contains no color or font name |
| [`theme.js`](../src/game/static/js/theme.js) | Sets `data-theme` on `<html>` to `light` or `dark` |

Inside Telegram the game follows the Telegram theme, elsewhere the device setting. A change applies at once. Without JavaScript the light variant is shown.

The base text size is a percentage, so the text size a player has set in the browser still counts.

## Choose and Ship a Theme

1. Install the `game` extra (see the [runbook](operations/development-and-deployment.md#prerequisites-and-dependency-setup)) and run:

   ```bash
   make theme-workbench
   ```

   The page opens at `http://127.0.0.1:8090/workbench/`. It needs no `data/`, model weights, or secrets.
2. Start from the shipped **Theme** or from Sand, Clay, or Olive. Edit colors, fonts, and text size. Both previews change at once.
3. Click through the preview states in `en`, `de`, and `ru`, at phone and desktop width. The previews are the real game, so you can also play in them. The fake **Embedding Service** accepts the special words listed in the [Testing Guide](testing.md#test-support).
4. Check the contrast table. Export stays possible while a pair fails, but the automated tests will reject the file.
5. Copy or download the export and replace `src/game/static/css/theme.css` with it.
6. Reload the workbench and select “Shipped” to see the new file, then run the checks in [`AGENTS.md`](../AGENTS.md).

The workbench keeps an edited draft in the browser. It never writes to the repository.

To check the look on a real phone, run `make theme-workbench WORKBENCH_HOST=0.0.0.0` and open `http://<computer's LAN address>:8090/workbench/`. This is reachable for everyone on the network, so use it only on a trusted one. Use Download there, because browsers block the clipboard without HTTPS.

## Presets and Fonts

Presets and the font list are in [`presets.json`](../tools/theme_workbench/presets.json). To offer another font, add it there. It must include German umlauts, `ß`, and Cyrillic, and the weights 400, 600, and 700 (600 and 700 for heading-only fonts). The workbench shows a sample line for each font with all three alphabets and easily confused characters. A sample that changes its style in the middle shows that the font lacks those letters.

Serif fonts are offered for headings only, because small game text is easier to read without serifs.

## Contrast Rules

The reference is WCAG 2.2 level AA. The allowed combinations and their minimums are in [`contrast_pairs.json`](../tools/theme_workbench/contrast_pairs.json), which the workbench and the tests share:

- Main text: 7:1. All other text: 4.5:1.
- Borders, focus ring, and meaningful graphics: 3:1.
- Disabled controls are exempt, as in WCAG.

`style.css` must not combine tokens in a way that is not listed there. If a design needs a new combination, add the pair first. Do not draw text with gradients or reduced opacity, because its contrast could then not be checked.

## Graphics

Icons come from [Lucide](https://lucide.dev) (ISC license). They are symbols at the top of [`index.html`](../src/game/static/index.html) and are used like this:

```html
<svg class="icon" aria-hidden="true"><use href="#icon-trophy" /></svg>
```

- An icon takes the text color around it and is hidden from screen readers. Put it next to a text label or on a control with an `aria-label`.
- Do not use emoji as icons. They look different on each platform and are read aloud.
- Color and motion are never the only cue:

| Information | Cues besides color |
| --- | --- |
| Selected language | Filled button and check mark |
| New **Target Word** | Thick border and dot |
| Missed **Guess** | Icon in the input for 1.5 seconds |
| **Gold Word** | Star |
| Blocked **Target Word** | Dashed border, lock, and remaining seconds |
| Knocked out | Notice with icon, text, and remaining seconds |
| **Perk** that cannot be used | Dashed border; waiting time instead of the price |
| **Perk Credit** | Star and number instead of the price |
| **Lives** | Heart that empties from the top, outline, and number |
| Kind of toast | Icon. Messages about a **Perk** show the icon of that Perk |

## Known Gaps

The Web UI does not claim full WCAG conformance. Two gaps need their own work items:

- **Pinch zoom** is blocked by the viewport tag. The keyboard workaround for iOS depends on the visible height, which zooming changes, so a fix needs tests on real phones.
- **Screen reader announcements** for **Guess** results, time, and screen changes are missing.

The three PNG tutorial pictures in `static/img/` are unused. If they return, redraw them as SVG with real text and an `alt` description.
