.PHONY: precommit test test-embedding test-e2e install-e2e-browsers serve-fake theme-workbench clean precompute-embeddings evaluate-embeddings mutation-test deploy check-images

# Local precommit
precommit:
	bash ./precommit.sh

# Precompute dictionary embeddings offline
precompute-embeddings:
	uv run --extra embedding python scripts/precompute_embeddings.py

# Compare embedding models on the Embedding Benchmark (needs local model weights)
evaluate-embeddings:
	uv run --extra embedding python scripts/evaluate_embeddings.py

# Unit and functional tests with coverage, the same checks as ci.yml
test:
	uv run --no-sync python -m coverage run -m pytest -v tests --ignore=tests/embedding_service
	uv run --no-sync python -m coverage report -m --fail-under=80

# Embedding Service tests (needs the embedding extra)
test-embedding:
	uv run --no-sync python -m pytest -v tests/embedding_service

# Mutation testing of the core game rules (needs the mutation extra)
mutation-test:
	uv run --no-sync python scripts/run_mutation_tests.py

# Browser profiles: the only place that maps a profile to pytest-playwright options
# desktop-firefox is deferred (docs/testing.md); run it with make test-e2e-desktop-firefox
E2E_PROFILES = desktop-chromium android iphone
E2E_ARGS_desktop-chromium = --browser chromium
E2E_ARGS_desktop-firefox = --browser firefox
E2E_ARGS_android = --browser chromium --device "Pixel 7"
E2E_ARGS_iphone = --browser webkit --device "iPhone 15"

install-e2e-browsers:
	uv run --no-sync playwright install chromium firefox webkit

# All browser profiles; one profile: make test-e2e-iphone
test-e2e: $(addprefix test-e2e-,$(E2E_PROFILES))

test-e2e-%:
	uv run --no-sync python -m pytest -v e2e $(E2E_ARGS_$*) \
		--tracing retain-on-failure --screenshot only-on-failure --output test-results/$*

# Game with the fake Embedding Service on 0.0.0.0:8080, for a phone on the same network
serve-fake:
	uv run --no-sync python -m e2e.serve

# Theme Workbench: try colors and fonts on the real Web UI (docs/theme.md)
# From a phone on the same network: make theme-workbench WORKBENCH_HOST=0.0.0.0
WORKBENCH_HOST ?= 127.0.0.1

theme-workbench:
	uv run --no-sync python -m tools.theme_workbench.serve --host $(WORKBENCH_HOST)

# Build and start the stack, then remove what the new build replaced. A failed step stops make,
# so the cleanup only runs when every service is up. Volumes and tagged images are never removed.
# The version comes from Git and is read inside the recipe, so that no Make variable can replace it.
# Each finished or failed start adds one line to DEPLOY_LOG, which only tests should change.
COMPOSE = docker compose -f docker/docker-compose.yaml
DEPLOY_LOG ?= deployments.log

deploy:
	@version=$$(git describe --tags --match 'v*' --always --dirty) && [ -n "$$version" ] \
		&& commit=$$(git rev-parse HEAD) \
		|| { echo "Git cannot provide a version, so nothing was built or started" >&2; exit 1; }; \
	echo "Deploying $$version"; \
	$(COMPOSE) build --build-arg APP_VERSION="$$version" || exit 1; \
	if $(COMPOSE) up -d --wait; then result=ok; else result=failed; fi; \
	echo "$$(date -u +%Y-%m-%dT%H:%M:%SZ) $$version $$commit $$result" >> "$(DEPLOY_LOG)" \
		&& [ "$$result" = ok ]
	docker image prune -f
	docker builder prune -f --filter until=24h
	docker system df

# Build all images and check their contents (needs Docker, no .env)
check-images:
	./docker/check_images.sh

# Clean cache and build artifacts
clean:
	find . -type d -name __pycache__ -exec rm -rf {} + 2>/dev/null || true
	find . -type d -name .pytest_cache -exec rm -rf {} + 2>/dev/null || true
	find . -type d -name .ruff_cache -exec rm -rf {} + 2>/dev/null || true
	find . -type f -name "*.pyc" -delete
	@echo "Cache and build artifacts cleaned"

# rm -rf build/ dist/ *.egg-info/
