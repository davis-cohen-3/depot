# No typecheck step: no typechecker is configured yet (code is fully type-hinted but
# unenforced) — add mypy/pyright + a `typecheck` step as a deliberate decision, not mechanically.
GATE_STEPS  = format lint test web-check
SETUP_STEPS = deps web-deps

deps:
	uv sync

web-deps:
	cd web && npm install

web-check:
	cd web && npm run format && npm run lint && npm run typecheck && npx vitest run && npm run build

format:
	uv run ruff format --check src tests

lint:
	uv run ruff check src tests

test:
	uv run pytest -q

.PHONY: daemon-dev deploy install serve-setup web-build

daemon-dev:
	DEPOT_ENV=dev uv run python -m depot.daemon --reload

# `web/dist/` is gitignored, so the pull never brings a bundle: without this rebuild a deploy
# serves the PREVIOUS frontend against the new API, and every renamed route 404s.
deploy:
	git pull --ff-only
	uv sync
	cd web && npm install
	cd web && npm run build
	launchctl kickstart -k gui/$$(id -u)/com.depot.daemon

web-build:
	cd web && npm run build

install: setup web-build
	uv run depot install --project-root "$(CURDIR)"
	./scripts/serve-setup.sh
	uv run depot doctor

# Expose the prod daemon to the phone over the tailnet (tailscale serve; funnel is forbidden and
# asserted-off by the script). Run `./scripts/serve-setup.sh --check` first for a read-only preflight.
serve-setup:
	./scripts/serve-setup.sh
