# No typecheck step: no typechecker is configured yet (code is fully type-hinted but
# unenforced) — add mypy/pyright + a `typecheck` step as a deliberate decision, not mechanically.
GATE_STEPS  = format lint test
SETUP_STEPS = deps

deps:
	uv sync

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
