GATE_STEPS  = format lint test contract-check web-check typecheck
SETUP_STEPS = deps web-deps

deps:
	uv sync

web-deps:
	cd web && npm install

web-check:
	cd web && npm run format && npm run lint && npm run typecheck && npx vitest run && npm run build

# The load-bearing half of the generated API contract: regenerate the schema + payload types into
# a temp dir and fail on any difference from the committed pair. Without this, a route can change
# while the stale committed types keep compiling — which is exactly today's silent drift.
contract-check:
	./scripts/contract-sync.sh --check

format:
	uv run ruff format --check src tests

lint:
	uv run ruff check src tests

test:
	uv run pytest -q

typecheck:
	uv run mypy src

.PHONY: contract-sync daemon-dev deploy install serve-setup web-build

contract-sync:
	./scripts/contract-sync.sh

daemon-dev:
	DEPOT_ENV=dev uv run python -m depot.daemon --reload

# `web/dist/` is gitignored, so the pull brings no bundle — without the rebuild this serves the
# previous frontend against the new API. `ci` not `install`: install rewrites the lockfile, and a
# dirty tree makes the next deploy's `--ff-only` refuse.
deploy:
	git pull --ff-only
	uv sync
	cd web && npm ci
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
