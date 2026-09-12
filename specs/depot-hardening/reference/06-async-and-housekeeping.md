---
status: superseded        # resolved; no open decision
tier: T3
hotspots: []
---

# 06 · Async fix & housekeeping

> Part of the [workspace lifecycle hardening](./README.md) epic — read its **Shared context** first.

## Goal
Fix the one real event-loop-blocking regression and sweep the confirmed minors into a single tidy
build run. Individually small; grouped because they're mechanical and touch adjacent code.

## Approach (resolved — execute, don't re-decide)
- **`_stream_setup` off the event loop.** New in PR #20, it does blocking IO inline in the async task:
  `mkdir`/`open`/`store.start_setup_run` before the `try` (`app.py:1118-1130`) and a
  `log_stream.write()+flush()` **per output line** inside `async for raw in proc.stdout`
  (`app.py:1142`). A chatty `setup_cmd` stalls every concurrent terminal WS. Move the file/store IO
  off-loop (`asyncio.to_thread`, or an async file handle / buffered offloaded writes), and bring the
  pre-`try` setup inside error handling so a failure there still records a `setup_failed` run instead
  of dying as an un-retrieved task exception.
- **`depot doctor` honors `DEPOT_CONFIG_PATH`.** `doctor` resolves state-dir/port via `resolve_env`
  but reads config from a hardcoded `DEFAULT_CONFIG_PATH` (`cli.py:64`), so a dev invocation reports
  the prod registry. Default `--config` from the resolved env's `config_path`.
- **Test fixture stops leaking tmux sockets.** The `socket` fixture kills the server but never removes
  the socket file; `/private/tmp/tmux-<uid>/` held **35,519** `depot-test-*` entries. Have the
  fixture unlink the socket path on teardown, and de-duplicate the fixture into `tests/conftest.py`
  (currently copied across seven test files).
- **Two small `validate`/`codec` gaps** (adjacent to task 03, folded here): `validate._allowed`
  accepts a plain directory under `artifacts/` (should be file-only, matching `service.history_list`);
  `codec.parse_workspace` never validates `schema`'s type/value. Add both checks + tests.
- **Length bounds on `WorkspaceCheckpointRequest`** (`app.py:89`) — the one request model without
  `max_length`/item caps, an unbounded per-call immutable-file writer. Match the sibling models.
- **Case-fold worktree-path comparisons** on APFS: `identity.py:77,194` and `store.py:266,274` do
  `Path(a).resolve() != Path(b).resolve()`, which reports a false conflict across casing drift on a
  case-insensitive filesystem. Normalize before comparing (`os.path.normcase`/`samefile` when both
  exist).

## Task decomposition
1. `_stream_setup` IO off-loop + pre-`try` failures recorded — deps: none
2. `doctor` honors `DEPOT_CONFIG_PATH` — deps: none
3. tmux socket-file cleanup + `conftest.py` fixture de-dup — deps: none
4. `validate` file-only under `artifacts/` + `codec` `schema` validation (+ tests) — deps: none
5. `WorkspaceCheckpointRequest` length/item bounds — deps: none
6. Case-fold worktree-path comparisons (identity + store) — deps: none

## Acceptance criteria
- [ ] #1: a `setup_cmd` emitting many lines does not block a concurrent request; a failure in the
  pre-`try` setup produces a `setup_failed` run, not a swallowed task exception.
- [ ] #2: `DEPOT_CONFIG_PATH=/tmp/x depot doctor` reports `/tmp/x`, not the home default.
- [ ] #3: running the daemon test suite leaves **no** new `depot-test-*` socket files.
- [ ] #4: a directory under `artifacts/` fails validation; a non-int/bad `schema` is rejected.
- [ ] #5: an over-long checkpoint field is rejected like its siblings.
- [ ] #6: registering, then resolving the same worktree with different casing does not report a
  spurious identity conflict on a case-insensitive FS.
- [ ] `make check` green.

## Out of scope
- The structural `workspace.md` fix (task 03) and the crash-recovery journal (task 07).

## Risk hotspots touched
- none. Standard review. (`_stream_setup` env-inheritance / world-readable setup logs are a separate
  concern noted in the review; not in this task's scope unless folded into task 02.)

## Context pointers
- `src/depot/daemon/app.py` — `_stream_setup:1102`, `WorkspaceCheckpointRequest:89`
- `src/depot/cli.py` — `doctor` arg defaults `:63`
- `src/depot/workspace/{validate.py:26, codec.py:90, identity.py:77}`; `src/depot/daemon/store.py:266`
- `tests/` — the duplicated `socket` fixture (e.g. `tests/test_daemon_tmux.py:13`); `tests/conftest.py`

## Verification
- gate: `make check`
- `verify-before-done`: run the suite and confirm the socket dir doesn't grow; run `depot doctor`
  with `DEPOT_CONFIG_PATH` set and read back the reported path.
