# Testing

## Levels

| Level | Location | Proves | Real parts | Runs |
| --- | --- | --- | --- | --- |
| Unit | `tests/<component>/` | Rules of one module | One module | Every PR |
| Functional | `tests/functional/` | HTTP journeys through the assembled Game API | Everything except the Embedding Service | Every PR |
| Browser | `e2e/` | Player journeys in the Web UI | The above plus a real browser engine | Every PR |
| Device | [Checklist below](#device-checklist) | What emulation cannot show | Physical phones | Before releasing Web UI changes |

Everything under `tests/` outside `functional/` and `support/` is a unit test. The folders mirror `src/` and `scripts/`.

## Where does my test go

Pick the first level that can prove the behavior.

1. A rule inside one module (scoring, lives, timing, message formatting) is a **unit** test.
2. Behavior that depends on routes, middleware, startup or several modules together is a **functional** test.
3. Behavior that needs JavaScript, CSS or a browser engine is a **browser** test.
4. Behavior that needs a real keyboard, notch, OS or the Telegram app is a **device** checklist item.

Higher levels check the wiring. Do not repeat rule permutations there.

## Commands

| Command | Runs |
| --- | --- |
| `make test` | Unit and functional tests with coverage |
| `make test-embedding` | Embedding Service tests |
| `make test-e2e` | The three default browser profiles |
| `make test-e2e-iphone` | One browser profile |
| `make serve-fake` | The game with the fake Embedding Service on port 8080 |

Install what you need first:

```bash
uv sync --extra lint --extra test --extra telegram --extra game   # unit and functional
uv sync --extra e2e && make install-e2e-browsers                  # browser
uv sync --extra embedding --extra game --extra test               # Embedding Service
```

`uv sync` removes extras you do not list, so running the commands above one after another keeps only the last set. To run every level from one environment:

```bash
uv sync --extra all --extra e2e && make install-e2e-browsers
```

`make test-e2e` stops at the first failing profile. Use `make -k test-e2e` to run all of them anyway.

On Linux, `playwright install --with-deps` also installs the system libraries.

## Test support

- `tests/support/fake_embedding.py` is the only fake Embedding Service. The guess picks the result: `matchone`, `matchthree` and `matchall` match that many target words, a guess equal to a target word scores `1.0`, `servicefail` returns HTTP 500, and anything else misses.
- `tests/support/game_app.py` starts the real Game API with the small dictionaries in `tests/support/dicts/` and without cache stamping.
- `tests/support/clock.py` controls server time. In browser tests, `GamePage.advance()` controls browser time.

No test sleeps for a fixed time or is retried automatically.

## Debugging failures

- Run one test: `uv run --no-sync python -m pytest tests/functional -k shuffle`.
- Watch a browser test: `uv run --no-sync python -m pytest e2e --browser chromium --headed --slowmo 300 -k journey`.
- Failed browser tests leave a screenshot and a trace in `test-results/<profile>/`. Open a trace with `uv run --no-sync playwright show-trace <trace.zip>`. CI uploads the same folder as an artifact.
- If every test of one profile shows `ERROR` with `BrowserType.launch`, the browser did not start and no test ran. Reinstall it with `uv run --no-sync playwright install --force firefox` (or `chromium`, `webkit`). The other profiles can still run: `make -k test-e2e`.
- A test that exposes a product defect is marked `xfail(strict=True)` with the reason, so it starts failing once the defect is fixed.

## What browser emulation does not cover

| Profile | Engine | Represents |
| --- | --- | --- |
| `desktop-chromium` | Chromium | Chrome and Edge on PC |
| `desktop-firefox` (deferred) | Firefox | Firefox on PC |
| `android` | Chromium with the `Pixel 7` descriptor | Chrome on Android |
| `iphone` | WebKit with the `iPhone 15` descriptor | Safari on iPhone |

`desktop-firefox` is not part of `make test-e2e` or CI, so Firefox is currently untested. Firefox failed to launch on the macOS machine used to build this suite (`BrowserType.launch`, `Could not find profile folder`). Run it with `make test-e2e-desktop-firefox`. See the [follow-up ticket](specs/gh-51-design-test-suite-for-the-projec/follow-up-firefox.md).

These profiles set screen size, touch and user agent on desktop builds of the engines. They do **not** run iOS Safari or Android Chrome, and they cannot open a real on-screen keyboard. The reduced-height test only imitates the space a keyboard takes. The device checklist covers the rest.

## Device checklist

Run it on one iPhone (Safari and Telegram) and one Android phone (Chrome and Telegram).

For the browser items you can use `make serve-fake` and open `http://<computer's LAN address>:8080` on a phone on the same network. It listens on all interfaces, so use it only on a trusted network and stop it afterwards. Telegram needs HTTPS, so run the Telegram items against a deployed environment.

- [ ] The keyboard does not cover the input or push the score bar off screen.
- [ ] The page does not scroll or zoom while typing.
- [ ] Safe areas around the notch and home bar are respected.
- [ ] The game stays usable after rotating the phone.
- [ ] The game stays usable after returning from the background.
- [ ] In Telegram, sharing a score opens the chat picker.

Record each run, for example in the pull request or release notes:

| Date | Commit | Device | OS version | App | Result |
| --- | --- | --- | --- | --- | --- |
| | | | | | |
