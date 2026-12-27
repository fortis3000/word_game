# ADR-0003: Buildless Vanilla JS Web UI with MD5 Cache Stamping

## Status

Accepted

## Date

2026-12-27

## Context

The frontend must work cleanly as both a standalone responsive Web site (`verbotinbox.com`) and an embedded Telegram Mini App (including iOS Safari and Telegram mobile WebViews), with multilingual UI strings (`en`, `de`, `ru`) and reliable cache invalidation after deployments. Mobile WebViews aggressively cache static CSS and JavaScript files unless asset URLs change between releases, while adding a Node/npm/Vite/SPA toolchain would complicate builds, Docker images, and CI maintenance for a single-page interface.

## Decision

Serve a buildless vanilla HTML, CSS, and JavaScript frontend directly from the **Game API** (`src/game/static/`) paired with a lightweight Python cache-stamping script and explicit HTTP cache headers:

- Maintain all UI logic and translations in plain `index.html`, `js/app.js`, `js/translations.js`, and `css/style.css` without a JavaScript bundler or Node dependency.
- Run `scripts/stamp_cache.py` during both `docker/game.Dockerfile` image builds and the **Game API** FastAPI `lifespan` startup to replace `?h=<hash>` query parameters in `index.html` with 8-character MD5 content hashes of `style.css`, `app.js`, and `translations.js`.
- Enforce cache headers in `cache_control_middleware` (`src/game/api.py`): `no-cache, no-store, must-revalidate` on HTML responses so clients always fetch current asset hashes, and `public, max-age=31536000, immutable` on `?h=` hashed assets.

## Consequences

### Positive

- **Zero Node/JS build pipeline**: Docker builds and CI checks stay pure Python (`uv`), keeping containers small and eliminating frontend toolchain churn.
- **Instant cache busting with long-lived static caching**: Changing any CSS or JS file automatically produces a new `?h=<hash>` URL on startup while allowing browsers and Telegram WebViews to cache unchanged assets for one year.
- **Direct Telegram WebApp SDK integration**: `app.js` interacts directly with `window.Telegram.WebApp` and `window.visualViewport` to handle mobile keyboard layout without framework abstraction layers.

### Negative and Trade-Offs

- **Runtime mutation of `index.html`**: Because `stamp_cache.main()` rewrites `src/game/static/index.html` on startup and Docker Compose mounts `../src:/app/src`, local static edits can modify the hash strings in `index.html`.
- **Manual DOM state management**: Complex future UI flows require disciplined modularization inside vanilla JavaScript since there is no component compiler or TypeScript typechecker.

## Alternatives Considered

- **React/Vue/Svelte SPA with Vite/Webpack**: Rejected because a single-screen word game does not justify maintaining a dual Python + Node build and CI pipeline.
- **Unhashed static files with `no-cache` everywhere**: Rejected because mobile WebViews still cache aggressively without URL versioning, and disabling caching for all assets wastes bandwidth.

## References

- [`scripts/stamp_cache.py`](../../scripts/stamp_cache.py)
- [`src/game/api.py`](../../src/game/api.py)
- [`src/game/static/index.html`](../../src/game/static/index.html)
- [`src/game/static/js/app.js`](../../src/game/static/js/app.js)
- [Development and Deployment Runbook](../operations/development-and-deployment.md)
