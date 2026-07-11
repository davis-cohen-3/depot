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
