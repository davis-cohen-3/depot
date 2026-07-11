# Quality gate — `make check` defines "done". Each step must stay runnable on its own.
.PHONY: setup check format lint test

setup:
	uv sync

check: format lint test

format:
	uv run ruff format --check src tests

lint:
	uv run ruff check src tests

test:
	uv run pytest -q
