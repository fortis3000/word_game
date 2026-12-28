---
work_item: gh-63
issue_url: https://github.com/fortis3000/word_game/issues/63
artifact: design_plan
created_at: "2026-12-28T10:32:33Z"
---

# Design Plan: Beige Theme and Theme Workbench (`gh-63`)

This plan covers structure, color values, and fonts. Required behavior is defined in the [Outcome Spec](outcome-spec.md) and is not repeated here.

## Deliverable & Structural Map

### Component Flow

```mermaid
flowchart LR
    subgraph Tool["Theme Workbench (local only)"]
        Presets["presets.json"] --> WB["workbench.js"]
        Rules["contrast_pairs.json"] --> WB
        WB -->|"sets tokens"| L["Preview frame: light"]
        WB -->|"sets tokens"| D["Preview frame: dark"]
    end
    subgraph Game["Served Web UI (src/game/static/)"]
        ThemeCss["theme.css (tokens)"] --> Style["style.css (rules)"]
        ThemeJs["theme.js (light or dark)"] --> ThemeCss
    end
    Style --> L
    Style --> D
    WB -->|"export, copied by the owner"| ThemeCss
    Rules --> Test["tests/game/test_theme.py"]
    Presets --> Test
    ThemeCss --> Test
```

### Theme File

`theme.css` holds only the font import and tokens, so that an export replaces the whole file:

```css
@import url("https://fonts.googleapis.com/css2?family=...&display=swap");

:root {
    --font-heading: 'Lora', serif;
    --font-body: 'Nunito', sans-serif;
    --text-size: 100%;
}

:root, :root[data-theme="light"] { color-scheme: light; --bg: #F5EEE1; /* ... */ }
:root[data-theme="dark"] { color-scheme: dark; --bg: #1E1914; /* ... */ }
```

`html` uses `font-size: var(--text-size)`. A percentage keeps the player's own browser text size in effect.

### Color Tokens and Presets

Each cell shows light / dark. Sand is the recommended default: neutral beige with a brown accent. Clay is warmer with a terracotta accent, and Olive is cooler with a green accent.

| Token | Used for | Replaces | Sand | Clay | Olive |
| --- | --- | --- | --- | --- | --- |
| `--bg` | Page | `--bg-color`, gradients | `#F5EEE1` / `#1E1914` | `#F6ECE4` / `#201815` | `#F1EEE2` / `#1A1A14` |
| `--surface` | Cards, score bar, input, toasts | `--card-bg` | `#FFFAF0` / `#2A231C` | `#FFF8F3` / `#2C211D` | `#FBF9F0` / `#25251D` |
| `--word-bg` | **Target Words** | same name | `#E8DBC5` / `#3B3127` | `#EBD8CA` / `#3F2F28` | `#E0DCC6` / `#343429` |
| `--text` | Main text, **Target Words** | `--text-main`, `--text-secondary` | `#2E261E` / `#F4EADA` | `#31241F` / `#F6E9E1` | `#28281E` / `#F0EDDF` |
| `--text-muted` | Labels, hints, icons | same name | `#66584A` / `#BDAC96` | `#6B564C` / `#C3AA9D` | `#5C5A48` / `#B5B19B` |
| `--border` | Input and outlined buttons | `--secondary` | `#8C7963` / `#8F7D68` | `#92786A` / `#967C6E` | `#817D66` / `#868270` |
| `--primary` | Buttons, headings, new-word cue | `--primary`, `--primary-purple` | `#7A4A21` / `#E3B982` | `#94401F` / `#F0AC8A` | `#4F5B22` / `#C6CF8C` |
| `--on-primary` | Text on `--primary` | `white` | `#FFFFFF` / `#2B1D0F` | `#FFFFFF` / `#30170B` | `#FFFFFF` / `#1F2409` |
| `--danger` | **Lives**, missed **Guess**, warnings | `--accent`, `--accent-light` | `#A8261C` / `#FF9E91` | `#9C1C3C` / `#FF9DB0` | `#A8261C` / `#FF9E91` |
| `--on-danger` | Text on `--danger` | `white` | `#FFFFFF` / `#2B0F0B` | `#FFFFFF` / `#300A14` | `#FFFFFF` / `#2B0F0B` |
| `--success` | Points gained, final score | same name | `#1C655D` / `#84D1C3` | `#1C655D` / `#84D1C3` | `#1C655D` / `#84D1C3` |
| `--focus` | Focus ring | new | `#1D5A9E` / `#9CC8F7` | `#1D5A9E` / `#9CC8F7` | `#1D5A9E` / `#9CC8F7` |

### Contrast Pairs

These 18 pairs are stored in `contrast_pairs.json` and used by both the workbench and the tests. All six variants above were calculated and pass. The last column shows the lowest ratio found in any of them.

| Foreground | Background | Minimum | Lowest |
| --- | --- | --- | --- |
| `--text` | `--bg`, `--surface`, `--word-bg` | 7 | 10.65 |
| `--text-muted` | `--bg`, `--surface` | 4.5 | 5.89 |
| `--primary` | `--bg`, `--surface` | 4.5 | 5.99 |
| `--danger` | `--bg`, `--surface` | 4.5 | 6.11 |
| `--success` | `--bg`, `--surface` | 4.5 | 5.88 |
| `--on-primary` | `--primary` | 4.5 | 6.97 |
| `--on-danger` | `--danger` | 4.5 | 7.10 |
| `--border` | `--bg`, `--surface` | 3 | 3.52 |
| `--focus` | `--bg`, `--surface` | 3 | 6.00 |
| `--primary` | `--word-bg` | 3 | 5.05 |

`style.css` must not combine tokens outside this list. The focus ring has a 2 px offset, so it always sits on `--bg` or `--surface` and not on a button color.

### Font Candidates

| Font | Offered for | Character |
| --- | --- | --- |
| Nunito (default body) | Heading, body | Rounded and friendly |
| Rubik | Heading, body | Slightly rounded, compact |
| Golos Text | Heading, body | Neutral, designed with Cyrillic in mind |
| Noto Sans | Heading, body | Neutral, very wide language coverage |
| Inter | Heading, body | Neutral, made for screens |
| Lora (default heading) | Heading | Bookish serif, suits beige |
| Literata | Heading | Calm serif, made for reading |

- Serif fonts are offered for headings only. Small game text stays sans-serif.
- Body text uses weights 400, 600, and 700. Headings use 600 and 700.
- Lexend and Atkinson Hyperlegible are designed for readability but are left out, because they are not known to include Cyrillic.
- The workbench shows a sample line for each font with easily confused characters and all three alphabets: `Il1 O0 rn m · ÄÖÜß · Жж Щщ Ыы Ёё`.

### File-by-File Deliverable Map

| Path | Action | Responsibility |
| --- | --- | --- |
| `src/game/static/css/theme.css` | Create | Font import and tokens |
| `src/game/static/js/theme.js` | Create | `applyTheme()`; picks the variant and listens for device and Telegram changes. Takes over `isInTelegram()` from `duel.js` |
| `src/game/static/css/style.css` | Modify | Use tokens only; remove text gradients and text opacity; focus ring, reduced motion, sizes, and new-word, miss, and selected-language cues |
| `src/game/static/index.html` | Modify | Load the theme files in `<head>`, SVG icons, icon and label as separate elements, `ul` for **Target Words** |
| `src/game/static/js/app.js`, `js/duel.js` | Modify | `aria-pressed` instead of inline button styles, accessible names, `<html lang>`, icons in toasts and labels |
| `src/game/static/js/translations.js` | Modify | Remove emoji and inline colors; add missing control names in three languages |
| `scripts/stamp_cache.py` | Modify | Register `theme.css` and `theme.js` |
| `tools/theme_workbench/` | Create | `serve.py`, `index.html`, `workbench.js`, `workbench.css`, `presets.json` (colors and font list), `contrast_pairs.json` |
| `Makefile` | Modify | `theme-workbench` target |
| `tests/game/test_theme.py` | Create | Token, contrast, and stray-color checks |
| `tests/scripts/test_stamp_cache.py`, `tests/functional/test_http_surface.py` | Modify | New assets; workbench path returns `404` |
| `e2e/test_theme.py`, `e2e/test_theme_workbench.py` | Create | Browser cases from the Outcome Spec |
| `e2e/test_live_duel.py` | Modify | Winner title without the emoji |

### Documentation Updates

| Path | Update |
| --- | --- |
| `docs/theme.md` | New guide and owner of theme knowledge: tokens, how to choose and ship a **Theme**, contrast rules, graphics, known gaps |
| `docs/architecture/c4.md` | L2: **Theme Workbench** as a local developer tool. L3: `theme.css` and `theme.js` in the static UI component |
| `docs/architecture/call-diagrams.md` | Startup sequence: two more stamped files |
| `docs/operations/development-and-deployment.md` | Stamped file list and a link to `docs/theme.md` |
| `docs/testing.md` | Command table and new device checklist items |
| `docs/adr/0008-*.md`, `docs/adr/README.md` | New decision and index row |
| `docs/README.md`, `docs/specs/README.md` | Navigation, ownership row for themes, ADR range, spec index row |
| `GLOSSARY.md`, `AGENTS.md`, `CODING_STANDARDS.md` | Updates proposed in the Outcome Spec |

`docs/architecture/business-process.md` and `api-and-data.md` need no change, because no gameplay flow, route, or constant changes.

## Key Trade-Offs & Decisions

1. **Preview the real game in frames, not a sample page**:
   - *Rationale*: A sample page drifts from the game and hides problems such as long Russian labels. The fake **Embedding Service** stack in `e2e/stack.py` already runs the game without data or weights.
   - *Trade-off*: The workbench calls game functions such as `showScreen()` and `updateUI()`, so renaming them breaks it. The browser test that opens every state catches this.
2. **Workbench in `tools/`, not in `src/game/static/`**:
   - *Rationale*: Everything under `static/` is public. The Docker images copy only `src/`, `configs/`, and `scripts/`.
   - *Trade-off*: One new top-level directory.
3. **Export by copy or download, not by saving into the repository**:
   - *Rationale*: No write endpoint is needed, and the change stays a reviewable diff.
   - *Trade-off*: One manual file replacement.
4. **Font import inside `theme.css`**:
   - *Rationale*: One file then holds the whole **Theme**. With a `<link>` in `index.html`, changing a font would need a second edit.
   - *Trade-off*: One extra request step before the font loads. `preconnect` links in `index.html` reduce it.
5. **`theme.js` sets `data-theme`, instead of CSS `light-dark()` or a media query**:
   - *Rationale*: Telegram's theme can differ from the device setting, which CSS alone cannot see. `light-dark()` would also leave older phone WebViews without any colors.
   - *Trade-off*: Needs JavaScript, which the game needs anyway. Without it, light is shown.
6. **Own contrast checks instead of `axe-core`**:
   - *Rationale*: The rules are few, and the token check runs in the required CI job without a browser or a new dependency.
   - *Trade-off*: The WCAG formula exists in Python and in JavaScript. A browser test compares both results for the shipped **Theme**. Adding `axe-core` to the `e2e` extra remains a sensible later step.

## Dependencies & Risk Notes

### Theme Selection

- **Telegram's script runs everywhere**: Outside Telegram, `telegram-web-app.js` still creates `Telegram.WebApp` and reports `colorScheme: "light"`. Use it only when `initData` is not empty; otherwise desktop players with a dark setting get the light variant.
- **No flash**: Load `theme.js` in `<head>` after the Telegram script, not at the end of `<body>`.
- **Overlay**: Draw the countdown and dialog backdrop as a pseudo-element with `--bg` and opacity. The text above it then stays fully opaque, and no extra token is needed.

### Workbench

- **Stale assets**: The **Game API** lets browsers cache `?h=` files for a year, and the test stack does not restamp hashes. The workbench server must send `Cache-Control: no-store` for everything, or a replaced `theme.css` will not show up.
- **Mounting**: The game mounts its static files at `/`, so a route added afterwards is never reached. Wrap the game in an outer app instead. An outer app does not run the lifespan of a mounted app by itself, so pass it on explicitly.
- **Imports**: `serve.py` may use `e2e.stack`, which needs only the `game` extra and not Playwright.
- **Preview states**: Top-level functions of the game are reachable from the outer page, but `let` and `const` variables such as `duel` are not. `renderOpponent()` fails without a running duel, so fill the opponent strip directly. Call `stopTimer()` after `updateUI()` to freeze the clock.
- **Injecting tokens**: Set each property on the frame's root element. Overwriting the whole `style` attribute would remove `--app-height`.
- **Phone preview**: To view the workbench on a phone, it can be started on all interfaces, like `make serve-fake`. Clipboard access is blocked there because the page is not on HTTPS, so the download button must also work.

### Game UI

- **Miss feedback timing**: `showError()` uses one timer per call. If the icon stays longer than today's half second, clear the previous timer, or an earlier miss will hide a later one. The classes `input-error` and `shake` stay, because existing tests check them.
- **Labels with icons**: `updateStaticText()` replaces the text of whole buttons and would delete an icon inside them. Give each label its own element.
- **Small phones**: Larger icon buttons and labels need space. The existing layout tests in three languages must still pass.
- **Hashes**: Run `scripts/stamp_cache.py` once after the last asset change, so that the committed `index.html` matches the files.

### Verification

- `make test-e2e` is required, because `src/game/` changes. `make mutation-test` is not, because the core rules do not change.
- `execute` checks the font candidates against Google Fonts. If it has no network access, it lists them as unverified in its summary instead of assuming coverage.
