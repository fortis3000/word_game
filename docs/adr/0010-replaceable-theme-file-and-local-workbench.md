# ADR-0010: One Replaceable Theme File and a Local Theme Workbench

## Status

Accepted

## Date

2026-12-28

## Context

The Web UI had one dark look. Its colors were spread over the stylesheet, the scripts, and the translations, and several combinations were hard to read. The owner wants to compare colors and fonts on the real game, in light and dark, and to change the look later without searching through code. The frontend stays buildless ([ADR-0003](0003-vanilla-js-web-app-and-cache-stamping.md)).

## Decision

- **One file holds the Theme**: `theme.css` contains the font import, the fonts, the base text size, and 12 color tokens for light and dark. No other static file contains a color or a font name. Changing the look means replacing this file.
- **A script picks the variant**: `theme.js` sets `data-theme` before the page is drawn. It follows Telegram inside Telegram and the device elsewhere.
- **The Theme Workbench stays outside the served app**: it lives in `tools/theme_workbench/`, wraps the real game in a local server, and shows it in two frames. It exports by copy or download and never writes to the repository.
- **Contrast is a tested rule**: the allowed color pairs and their minimums are data, shared by the workbench and the required tests.

## Consequences

### Positive

- The preview cannot drift from the game, because it is the game.
- A **Theme** change is a reviewable diff of one file, and an unreadable one fails the tests.
- The workbench cannot be reached in production: the **Game API** does not serve it, and the Docker images do not contain it.

### Negative and Trade-Offs

- The workbench calls functions of `app.js` and `duel.js`. Renaming them breaks it, which a browser test reports.
- Replacing the file is one manual step.
- The fonts load one request later than with a `<link>` in `index.html`.
- Fonts still come from Google Fonts, so Google sees the players' IP addresses.
- The WCAG formula exists in Python and in JavaScript. A browser test compares the results.

## Alternatives Considered

- **A sample page with mock components**: rejected because it drifts from the game and hides problems such as long Russian labels.
- **A workbench under `src/game/static/`**: rejected because everything there is public.
- **Saving from the workbench into the repository**: rejected because it needs a write endpoint and skips the review.
- **CSS `light-dark()` or a media query only**: rejected because CSS cannot see Telegram's theme, and older phone WebViews do not support `light-dark()`.
- **`axe-core` for contrast**: rejected for now because the token check needs no browser and no new dependency.

## References

- [Theme Guide](../theme.md)
- [`src/game/static/css/theme.css`](../../src/game/static/css/theme.css)
- [`src/game/static/js/theme.js`](../../src/game/static/js/theme.js)
- [`tools/theme_workbench/`](../../tools/theme_workbench)
