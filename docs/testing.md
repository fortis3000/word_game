# Testing

## Levels

| Level | Location | Proves | Real parts | Runs |
| --- | --- | --- | --- | --- |
| Unit | `tests/<component>/` | Rules of one module | One module | Every PR |
| Functional | `tests/functional/` | HTTP journeys through the assembled Game API | Everything except the Embedding Service | Every PR |
| Browser | `e2e/` | Player journeys in the Web UI | The above plus a real browser engine | Every PR |
| Device | [Checklist below](#device-checklist) | What emulation cannot show | Physical phones | Before a **Release** with Web UI changes |

Everything under `tests/` outside `functional/` and `support/` is a unit test. The folders mirror `src/` and `scripts/`. `tests/docker/` checks `docker/`, `uv.lock` and the deployment target without needing Docker. `tests/scripts/test_release.py` checks the release script and its workflow without contacting GitHub.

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
| `make theme-workbench` | The **Theme Workbench** on port 8090 (see the [Theme Guide](theme.md)) |
| `make mutation-test` | Mutation testing of the core game rules |
| `make check-images` | Builds all Docker images, checks their contents and prints their sizes (needs Docker) |

Install what you need first:

```bash
uv sync --extra lint --extra test --extra telegram --extra game   # unit and functional
uv sync --extra e2e && make install-e2e-browsers                  # browser
uv sync --extra embedding --extra game --extra test               # Embedding Service
uv sync --extra mutation                                          # mutation testing
```

`uv sync` removes extras you do not list, so running the commands above one after another keeps only the last set. To run every level from one environment:

```bash
uv sync --extra all --extra e2e --extra mutation && make install-e2e-browsers
```

`make test-e2e` stops at the first failing profile. Use `make -k test-e2e` to run all of them anyway.

On Linux, `playwright install --with-deps` also installs the system libraries.

## Mutation testing

Coverage shows that a line ran. Mutation testing shows whether a test notices when that line is wrong: it makes one small change to the code (a *mutant*) and runs the tests. If they fail, the mutant is *killed*. If they pass, it *survived*.

`make mutation-test` works on a temporary copy of the working tree, including uncommitted edits, so your files are never mutated. It first runs the selected unit and functional tests on unmutated code, then once per mutant. Browser tests are not used. It takes a few minutes and is not a pull request check; the [workflow](../.github/workflows/mutation.yml) runs it weekly and on manual dispatch.

The targets, test command and per-mutant timeout are in [`configs/mutation.toml`](../configs/mutation.toml). Adding a module there needs no code change, but the floor must be measured again.

The score is `100 * killed / (killed + survived)`. A timeout counts as killed. A run with no mutants, a missing result or a tool error is invalid.

| Exit code | Meaning |
| --- | --- |
| `0` | Score at or above the floor |
| `1` | Score below the floor |
| `2` | Baseline failure, invalid or interrupted run |

`make` reports any failure as its own exit code `2`. To see the runner's code, call `uv run --no-sync python scripts/run_mutation_tests.py`.

### Reading survivors

Each survivor is printed with its file, line and diff.

- If the change breaks a behavior that matters, add a test for that behavior.
- If the change cannot alter behavior (an *equivalent mutant*, such as `== 0` for `<= 0` on a value that is never negative), leave it.
- The interactive `main()` loop in `src/game/main.py` has no tests, so its mutants survive.

Do not change or annotate production code only to raise the score.

### The floor

The floor is `FAIL_UNDER` in [`scripts/run_mutation_tests.py`](../scripts/run_mutation_tests.py): a measured score rounded down to a whole percent. Raise it when tests improve. Lowering it needs human approval. `--fail-under` overrides it for a local run.

Compare a score with the floor only on the Python version that the [workflow](../.github/workflows/mutation.yml) uses. Python 3.14 no longer evaluates type annotations when a function is defined, so mutants such as `str % Path` survive there and lower the score. To run on Python 3.13 without changing your `.venv`:

```bash
export UV_PROJECT_ENVIRONMENT=/tmp/word-game-py313
uv sync --frozen --extra mutation --python 3.13
make mutation-test
unset UV_PROJECT_ENVIRONMENT
```

After Ctrl-C, a test process for the current mutant can outlive the command. If that mutant loops forever, stop the process by hand.

## Docker images

`make check-images` builds the three images under temporary tags and removes them afterwards. In each image it imports the service, checks that the version given to the build arrives, and confirms that build tools, development tools and package caches are absent. It needs no `.env`. The [workflow](../.github/workflows/docker-images.yml) runs it on pull requests that change the images or the dependencies, and on manual dispatch.

## Test support

- `tests/support/fake_embedding.py` is the only fake Embedding Service. The guess picks the result: `matchone`, `matchthree` and `matchall` match that many target words, a guess equal to a target word scores `1.0`, `servicefail` returns HTTP 500, and anything else misses.
- `tests/support/game_app.py` starts the real Game API with the small dictionaries in `tests/support/dicts/` and without cache stamping.
- `tests/support/docker.py` replaces the `docker` command with a stub and `deployments.log` with a temporary file. `tests/support/git.py` creates temporary repositories. Tests of `make deploy` and the release script run in such a repository, never in this one.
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
- [ ] **Live Duel** between two devices: the first 5 words match, and the opponent's guesses do not disturb typing or the keyboard.
- [ ] In a **Live Duel** between two phones, use each **Perk** while the opponent is typing. The keyboard stays open on both phones, and the opponent can say what happened without help.
- [ ] With the keyboard open in a **Live Duel**, the words, **Perk** buttons and input are all usable on the smaller phone.
- [ ] Switching to another app on the waiting screen and returning keeps the **Live Duel** open.
- [ ] Reloading during a **Live Duel** resumes it. Losing the network for longer than the grace period gives the opponent the win.
- [ ] In Telegram, sharing a **Live Duel** link leaves the Mini App usable, and the link can be opened from the chat to join.
- [ ] In the browser, the game follows the light or dark setting of the device, also when it changes during play.
- [ ] In Telegram, the game follows the Telegram theme, also when it differs from the device setting.
- [ ] With the largest system text size, all screens stay readable and all buttons can be reached.

Record each run in the release notes:

| Date | Commit | Device | OS version | App | Result |
| --- | --- | --- | --- | --- | --- |
| | | | | | |
