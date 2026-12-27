# Follow-Up Ticket: Get the `desktop-firefox` Browser Profile Passing

Status: draft, to be filed as a GitHub issue. Deferred from `gh-51`.

## Problem

Firefox does not launch under Playwright on the macOS machine used for `gh-51`, so no Firefox test ran:

```text
BrowserType.launch: Failed to launch the browser process.
*** You are running in headless mode.
Could not find profile folder.
<process did exit: exitCode=1, signal=null>
```

The browser build was `firefox-1589`, with Python 3.14.2. Visible-window (`--headed`) runs failed too. `desktop-chromium`, `android`, and `iphone` passed. The cause is unknown, and Firefox has not been tried on Linux.

## Done When

- `make test-e2e-desktop-firefox` passes on macOS and on the Linux CI runner.
- `desktop-firefox` is back in `E2E_PROFILES` in the `Makefile`.
- `desktop-firefox` and the `firefox` browser install are back in `.github/workflows/test-extended.yml`.
- The deferral notes in `docs/testing.md` are removed.
