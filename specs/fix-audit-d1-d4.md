---
status: done        # draft → ready → building → done | superseded  (see README.md)
tier: T2             # T0 | T1 | T2 | T3
hotspots: [terminal-ws, trash, prod-deploy]
---

# Fix backend audit defects D1–D4

## Problem / Solution / User stories   (user-POV intent)
- **Problem:** the 2026-09-08 backend audit (`specs/backend-audit-2026-09-08.md` on
  `claude/depot-backend-audit-f15065`) exercised every user-facing requirement against an
  isolated dev daemon and found four defects that bite in daily use: a launcher whose command
  dies instantly leaves a phantom session, trash kills agents before the archive hook is allowed
  to abort, `depot doctor` faults on a *correctly* configured gateway, and `GET /api/tree` costs
  ~110 ms per worktree so a 26-worktree cockpit spends seconds per refetch.
- **Solution:** four surgical backend fixes, one commit each, in order D1 → D2 → D3 → D4.
- **Key user stories:**
  1. As an operator, when I click launch and the configured command is broken, I want the
     cockpit to show me the dead pane and its error, so that "nothing happened" becomes a
     readable failure I can fix.
  2. As an operator, when my `archive_cmd` refuses to let a worktree go, I want my agents still
     running, so that an aborted trash costs me nothing.
  3. As an operator, I want `depot doctor` to exit 0 on a correct install, so that `make install`
     ending in a fault does not train me to ignore the diagnostic.
  4. As an operator, I want the tree to load in well under a second, so that every
     `tree_changed` event and every reconnect is not a multi-second stall per open tab.

## Approach & design   (HOW — RESOLVED here; the builder EXECUTES this, never re-decides it)

### D1 — a launcher whose command exits immediately produces a phantom session
`POST /api/sessions` with a launcher whose command dies within ~10 ms returns `201` with
`"state": "live"`, yet the tmux session is already gone: `launch.py` starts the command, then
issues three separate `set-option` calls with `remain-on-exit on` **last**. tmux destroys a
session whose only pane has exited before that option lands, `tmux._run` ignores the failing
`set-option` return codes, and `store.add_session` runs anyway. The row then lingers as
`missing` with no message until the next daemon restart. `dev_servers.start_dev_server` has the
same shape.

- Make `remain-on-exit on` a **server-wide window default** so every pane inherits it at
  creation: set it in `tmux.ensure_server` in the same tmux invocation that already sets
  `exit-empty off` — `tmux start-server \; set-option -s exit-empty off \; set-option -g
  remain-on-exit on`. Every session on a Depot socket is Depot's, and viewer sessions share the
  base windows, so a global default is safe. Keep the existing per-session `set-option` calls;
  they are now redundant but harmless.
- In `launch_session`, after `new_session`, check `tmux.has_session`; if the session is gone
  anyway, return `(None, "<launcher> exited before it could be tagged")` and insert no row.
- In the `launch` route (`daemon/app.py`) return the real state: `"exited"` when
  `tmux.pane_state(...)` reports a dead pane, else `"live"`. `SessionState` already includes
  `exited` and `tree.py` already projects it, so the wire shape does not change.
- Leave `StartedDevApp` (`Literal["live"]`) alone; dev apps inherit the retained-dead-pane
  behavior from the global option and the tree corrects their state on the next refresh.

### D2 — trash kills the worktree's sessions before the archive hook runs
`daemon/app.py`'s `kill_owned_session` loop precedes `worktrees.remove_worktree`, which runs the
hook and only then force-removes. When the hook fails the route correctly answers `502` and
leaves the directory in place — but the agents are already dead and their rows read `missing`.
The recorded decision (`specs/agent-dashboard/thoughts.md`, 2026-07-12, "archive ≠ trash") is
hook first; the hook is the only step allowed to abort.

- Order becomes: guards (confirmed → dirty → live dev app) → `archive_cmd` → kill owned
  sessions → `git worktree remove --force` → delete rows and the recorded dev port.
- Call `worktrees.run_archive_hook` and `worktrees.force_remove_worktree` **directly** from the
  route (both exist and return `(bool, str)`). A hook failure returns `502` with nothing else
  touched.
- **Kill before removal** — a deliberate deviation from the recorded decision's
  remove-then-kill. Rationale: agents must not be writing into a directory that is being
  deleted; a live pane with its cwd unlinked also leaves `git worktree remove --force` racing
  open file handles. The decision's load-bearing half (the hook is the only abort point, and it
  runs while the worktree is intact) is preserved exactly.
- `worktrees.remove_worktree` is now unused by the route but still covered by
  `tests/test_worktrees.py`; keep it.
- Both locks (`worktree_locks[project, worktree]` and `dev_locks[project]`) stay as they are.

### D3 — `depot doctor` always faults a correctly locked remote gateway
`doctor.inspect_daemon` sends a bare GET at `http://127.0.0.1:33767/api/health`. The gateway app
is wrapped in `TailscaleIdentityGuard` (exactly one `tailscale-user-login` header equal to
`DEPOT_TS_OWNER_LOGIN`) and in `OriginHostGuard`, whose allowed hosts are `localhost:33768`,
`127.0.0.1:33768`, and `DEPOT_TS_HOST` — the **main** port, not 33767. So a correct install
reports `remote gateway unreachable … HTTP Error 403` and `make install` ends in exit 1.
Verified during the audit: identity header alone → 403 "forbidden origin or host"; identity
header plus `Host: <DEPOT_TS_HOST>` → 200.

- Doctor discovers `DEPOT_TS_HOST` and `DEPOT_TS_OWNER_LOGIN` from the process environment
  first, else from the installed LaunchAgent plist
  (`~/Library/LaunchAgents/com.depot.daemon.plist`, `EnvironmentVariables`). Add one reader —
  `install.py::read_launch_agent_environment(home: Path) -> dict[str, str]` — and reuse it
  inside `install_launch_agent`, which parses the same plist today.
- `inspect_daemon` gains an optional `headers: Mapping[str, str]`; the gateway probe sends
  `Host: <ts_host>` and `tailscale-user-login: <owner>` (`urllib.request.Request` honors an
  explicit `Host` header).
- Report semantics in prod: gateway answers 200 → reachable. Gateway configured but answers 403
  → a fault naming the mismatch, e.g. "remote gateway rejected the configured owner identity
  (DEPOT_TS_OWNER_LOGIN=…)". Host or owner not configured anywhere → `gateway: null` plus the
  warning "remote gateway not configured — run make serve-setup", **not** a fault. In dev
  nothing changes (no gateway probe).
- `cli.py` passes the discovered values through, or `inspect_installation` does the discovery
  given `home`; `DoctorReport` and `DaemonDiagnostic` stay frozen.

### D4 — `GET /api/tree` costs ~110 ms per worktree
`worktrees._status` runs up to four git subprocesses per worktree, serially
(`rev-parse --abbrev-ref HEAD` ~11 ms, `status --porcelain` ~45 ms on a real worktree,
`rev-parse --abbrev-ref @{u}`, `rev-list --left-right --count`), and `discover` loops serially.
`tree.build_tree` calls `discover` per project, then one `pane_state` tmux call per session and
up to three tmux calls per dev app. `app.worktree_or_404` runs the whole `discover` to find one
worktree.

- **One git call per worktree:** `git status --porcelain=v1 --branch`. First-line forms:
  `## <branch>`, `## <branch>...<upstream>`,
  `## <branch>...<upstream> [ahead N, behind M]` (either count may be absent),
  `## HEAD (no branch)` (detached — keep today's branch value `HEAD`), and
  `## No commits yet on <branch>`. Any further line means dirty. Parsing goes in a pure
  `parse_status_branch(text) -> tuple[str, bool, int, int]` tested directly. Keep the 10 s
  subprocess timeout and the "not a git checkout → None" behavior.
- **Concurrency:** run per-worktree status in `discover` with a bounded `ThreadPoolExecutor`
  (8 workers); results stay sorted by name.
- **`worktree_or_404`:** status only `project.worktree_root / name` instead of discovering
  everything. Guard: `name` contains no path separator, and the target `is_dir()` and is not a
  symlink — matching what `discover` would have admitted.
- **Batch tmux:** add `tmux.pane_states(socket) -> dict[str, PaneState]` built from one
  `list-panes -a -F` call and use it in `build_tree` for sessions and dev apps; keep
  `pane_state` for single lookups. Add `@depot_dev` to the `session_tags` format string so dev
  status no longer needs a `show-options` call per dev app (the `show-environment` call for
  `DEPOT_PORT` remains).
- No caching layer and no client changes in this task.

## Task decomposition   (ordered; note dependencies)
1. **D1** — global `remain-on-exit`, post-`new_session` liveness check, real launch state — deps: none
2. **D2** — trash reorders to hook → kill → remove → rows — deps: none
3. **D3** — doctor probes the gateway with the identity it requires — deps: none
4. **D4** — one git call per worktree, concurrent discovery, batched tmux — deps: none

## Acceptance criteria   (per task; objective + testable)
- [ ] #1: `POST /api/sessions` with a launcher whose command does not exist returns `201` with
      `state == "exited"`; `GET /api/tree` shows it `exited` (not `missing`); `/ws/term` attaches
      to it; `tmux show-options -g remain-on-exit` is `on` right after `ensure_server`.
- [ ] #2: with a failing `archive_cmd`, trash returns `502`, the directory survives, **and** a
      session launched in that worktree is still alive and still `live` in the tree. An ordering
      test proves the hook ran while the session was alive.
- [ ] #3: the gateway probe carries both `Host` and `tailscale-user-login`; a 403 produces an
      identity fault, not "unreachable"; an unconfigured gateway produces `gateway is None` plus
      a warning. `uv run depot doctor` exits 0 on this machine and prints `Gateway: ready`.
- [ ] #4: `parse_status_branch` handles upstream-with-both-counts, upstream-with-one-count, no
      upstream, detached, no-commits-yet, dirty-via-untracked, dirty-via-modified; `discover`
      still sorts and still skips non-git directories; `pane_states` includes dead panes;
      `GET /api/tree` on the real 26-worktree registry is under 0.5 s.
- [ ] `make check` green; each fix exercised on a live `DEPOT_ENV=dev` daemon.

## Out of scope          (explicit non-goals)
Everything else the audit listed, named but deliberately untouched: two app instances in prod,
buffered `setup_cmd`, boot-only reconcile, docs drift, `pr_status.py`, the viewer status bar.
Also out: any `web/` change, any caching layer, any `/api/*` response-shape change (if one turns
out to be forced, run `make contract-sync` and commit the regenerated pair).

## Risk hotspots touched (per CLAUDE.md's tuned set)
- **terminal WS path** (D1: `daemon/launch.py`, `daemon/tmux.py`) → `reviewer-security`: the
  `-l --` literal send-keys, seed sanitization, the `@depot_chat_id`/`@depot_dev` viewable guard
  and the unquoted-`{prompt}` rejection must all survive untouched.
- **Trash** (D2: `daemon/app.py` trash route) → `reviewer-security`: `archive_cmd` must still
  succeed before `git worktree remove --force`; kills stay tag-guarded; the dev-session TOCTOU
  recheck and kill-before-tombstone ordering must survive.
- **Prod deploy** (D3: `install.py`, `doctor.py`) → `DEPOT_TS_HOST` must still survive
  reinstalls; the new plist reader is read-only.

## Context pointers      (the files the builder reads/edits to EXECUTE)
- `src/depot/daemon/launch.py`, `src/depot/daemon/tmux.py`, `src/depot/daemon/dev_servers.py` — D1
- `src/depot/daemon/app.py` (trash route, `worktree_or_404`) — D2, D4
- `src/depot/doctor.py`, `src/depot/install.py`, `src/depot/cli.py` — D3
- `src/depot/worktrees.py`, `src/depot/daemon/tree.py` — D4
- `tests/test_daemon_launch.py`, `tests/test_daemon_tmux.py`, `tests/test_daemon_app.py`
  (the trash and session-lifecycle tests live here, not in `test_control_plane_app.py`),
  `tests/test_worktrees.py`, `tests/test_doctor.py`, `tests/test_install.py`

## Verification          (how "done" is PROVEN)
- gate: `make check`
- live: a scratch `DEPOT_ENV=dev` daemon (`DEPOT_STATE_DIR` + `DEPOT_CONFIG_PATH` on scratch
  paths, socket `depot-dev`, port 33769) with a `bogus` launcher, a `sleeper` launcher, a
  `dev_cmd`, and an `archive.sh` that exits 7 while a flag file exists. D1: launch `bogus` →
  `exited` in the response and the tree, attach shows "command not found". D2: trash with the
  flag → `502`, directory present, session still live; without the flag → `200`, everything
  gone, hook log carries the last dev run's `DEPOT_PORT`. D4: a second dev daemon pointed
  read-only at `$HOME/.config/depot/projects.yaml`, `GET /api/tree` only, before/after timings.
- **The production daemon is never touched**: no `make install`, no `make deploy`, no
  `scripts/serve-setup.sh`; LaunchAgent `com.depot.daemon`, ports 33768/33767, tmux socket
  `depot` and `~/.local/state/depot/` are off limits.

## Resolved decisions    (settled scope/behavior — do NOT re-litigate)
- D1's global `remain-on-exit on` replaces the per-session race; the per-session calls stay.
- D1 returns the true state rather than inventing a new error path for a command that dies —
  a dead pane the operator can read beats a 502 with no pane.
- D2 kills before removal, not after, and the spec records that as a conscious deviation.
- D3 treats "gateway not configured" as a warning, "gateway configured but rejecting" as a
  fault — the fault must name the identity mismatch, not say "unreachable".
- D4 ships no cache: one git call per worktree plus bounded concurrency is enough for the
  0.5 s target, and a cache would need an invalidation story this task does not have.
- Detached HEAD keeps reporting the branch string `HEAD`, matching today's behavior.
