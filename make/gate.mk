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

.PHONY: daemon-dev deploy

daemon-dev:
	DEPOT_ENV=dev uv run python -m depot.daemon --reload

deploy:
	git pull --ff-only
	uv sync
	launchctl kickstart -k gui/$$(id -u)/com.depot.daemon
