# Testing

## The gate

`make check` is the single definition of "done": `format` (ruff format --check) → `lint`
(ruff check) → `test` (pytest, `tests/`) → `web-check` (`cd web && npm run format && lint &&
typecheck && vitest run && build`). `make setup` (uv sync + npm install) bootstraps a fresh
worktree. Steps live in `make/gate.mk`; never hand-roll them.

## Backend suite (`tests/`)

Plain pytest + pytest-asyncio. Fixtures are per-file and local to what they test; the only
shared piece (`tests/conftest.py`) is a session-level guard that fails the run when a test
leaves a live `depot-test-*` tmux server behind. FastAPI routes are exercised through the app factory
(`create_app(env, …)`) with `httpx`/Starlette test transports; the CLI through `cli.run`
with `io.StringIO` streams and an `environ` dict (see `tests/test_cli_dispatch.py`).

## tmux isolation

Tests never touch the real `depot` / `depot-dev` sockets. Every test that needs tmux creates
a throwaway server on its own socket — `tmux -L depot-test-<uuid8>` — and the fixture's
teardown kills it (`tmux -L <name> kill-server` after `yield`). State isolation follows the
same pattern: `DEPOT_ENV=dev` plus `DEPOT_STATE_DIR=<tmp_path>` so SQLite and logs land in
pytest temp dirs. If a run is interrupted hard, stray test servers are identifiable by the
`depot-test-` socket prefix — never kill non-`depot-test` sockets, those are the live
daemons' substrates.

## Frontend suite (`web/`)

Vitest component/unit tests plus `tsc` typecheck, prettier and eslint, and a production
build — all folded into the gate's `web-check` step.

## Real acceptance testing

The gate proves validity, not behavior — finishing work still requires running it
(`verify-before-done`): start `make daemon-dev`, exercise the actual flow in the cockpit
(launch two sessions, create/trash a throwaway worktree, watch `/ws/events`), and check
`uv run depot doctor`. The V1 walkthrough is create → inspect diff/file → dev app → guarded
trash; archive, PR, and notification workflows are deferred. Run it at both widths: the desktop
rail-and-stage above 720px, and the phone list → pane below it, where the walkthrough also
covers the terminal key bar (esc, tab, sticky ctrl, arrows) — the key bar is client-only, so
its evidence is the pty's own reaction, not the DOM.
