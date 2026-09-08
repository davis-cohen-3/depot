# Depot backend audit — 2026-09-08

Point-in-time audit of the backend against the user-facing requirements agreed at the start of
the session. Read-only: nothing in `src/` was changed. The prod daemon was probed with GET
requests only; every mutating call ran against an isolated `DEPOT_ENV=dev` daemon with a scratch
registry, scratch repo, and scratch state dir, all torn down afterwards.

## Requirements (agreed)

| # | Requirement |
|---|---|
| R1 | Sessions outlive every UI and every daemon restart; tagged tmux sessions are rediscovered, never killed for being unknown. |
| R2 | Launch is explicit and opaque: pick project + worktree + launcher; the command runs verbatim in tmux; no seeding, no probing, nothing on page load. |
| R3 | A live terminal to any session from desktop **and phone**; multiple viewers; attach targets validated against Depot-owned sessions only. |
| R4 | Worktree lifecycle with hooks: create runs `setup_cmd`; trash is confirmed, dirty-aware, blocked by a live dev app, and `archive_cmd` must succeed before `git worktree remove --force`. |
| R5 | Dev apps as persistent tmux processes with a deterministic `DEPOT_PORT` and server-side `single_instance`. |
| R6 | One live tree of projects → worktrees → sessions/dev apps with git status; read-only diff and confined file view. |
| R7 | Loopback bind, tailnet-only via Tailscale Serve, Funnel forbidden, exact Origin/Host checks everywhere. |
| R8 | Git and tmux are truth; SQLite holds only session identity/timestamps; Depot never writes into a worktree. |
| R9 | One human-owned YAML registry drives everything; Depot only appends projects to it atomically. |

## Verdict

The backend meets R1–R9 on an isolated dev daemon, and the prod daemon on this machine is
healthy, reachable through the Tailscale gateway with the configured owner identity, and has
survived at least one restart with its tmux substrate intact. "Depot is not functional" is not
true of the backend. It is true that the backend has barely been used: the prod database holds
four session rows total, one live session (a `codex` launched 2026-08-13), and no dev apps.

Two defects would bite on the first real day of use (D1, D2), one makes `depot doctor` and the
end of `make install` report a false fault (D3), and the tree endpoint is slow enough on the real
registry to make the cockpit feel broken (D4).

## Logic units and their dependencies

```
~/.config/depot/projects.yaml  (human-owned; R9)
   │
   ├─ config.py           Project, LaunchPreset, load_projects/load_launchers, registry_lint
   ├─ project_registry.py atomic `projects:` append (+ `gh repo clone`)      ← cli.py, POST /api/projects
   └─ worktrees.py        discover · validate_branch_name · add_worktree(+setup_cmd)
        │                 run_archive_hook · force_remove_worktree
        └─ ports.py       seed_port (archive DEPOT_PORT fallback) · allocate_port (dev start)

daemon/env.py             DaemonEnv: socket, port, state_dir, allowed_origins/hosts  (only env reader)
daemon/tmux.py            the only tmux caller: new_session, tags, pane_state, viewer sessions, kill
   ├─ daemon/launch.py    tagged `session-<id12>` + Session row                     → store.py
   ├─ daemon/dev_servers.py  `dev-<project>--<worktree>` + DEPOT_PORT (pure tmux)  ← ports.py
   ├─ daemon/reconcile.py boot-only: tmux tags ↔ store rows (close/reopen/adopt)  → store.py
   └─ daemon/tree.py      projection = worktrees.discover + tags + pane_state + dev status + store
daemon/store.py           SQLite `chats` (session rows, legacy column names) + `dev_ports`
daemon/bridge.py          PtyBridge: pty ↔ WS pump around `tmux attach -t view-<nonce>`
daemon/confine.py → daemon/artifacts.py   confined file read;  daemon/diff.py  git diff → JSON
daemon/events.py          EventBus: `tree_changed` fan-out to /ws/events
daemon/middleware.py      OriginHostGuard (every listener) · TailscaleIdentityGuard (gateway only)
daemon/app.py             routes, per-worktree/per-project asyncio locks, trash guards, WS handlers
daemon/__main__.py        uvicorn; prod + DEPOT_TS_OWNER_LOGIN ⇒ TWO app instances (33768, 33767)
install.py · doctor.py · cli.py   launchd plist, diagnostics, `project add`
pr_status.py              orphan — nothing imports it (backlog already notes this)
```

Request flow for the three hot paths:

- **Launch:** `POST /api/sessions` → `project_or_404` → `worktree_or_404` (runs `discover`, i.e.
  4 git subprocesses per worktree) → `launch_session` → `tmux new-session -d -c <path> -e … <cmd>`
  → `set-option @depot_session_id/@depot_kind/remain-on-exit` → `store.add_session` (kills the
  tmux session if the insert fails) → `tree_changed`.
- **Terminal:** `WS /ws/term/{target}` → `_viewable` (tagged session or `@depot_dev`) → grouped
  viewer session `view-<nonce>` → `PtyBridge` spawns `tmux attach -t view-…` → poll until attached,
  then `destroy-unattached on` → binary frames both ways, JSON `{type:resize}` control frames →
  on disconnect kill the viewer session.
- **Trash:** `POST …/trash` → `confirmed` → dirty check → `dev_session_live` → kill each owned
  session (tag-checked) → `archive_cmd` (abort on nonzero/120 s) → `git worktree remove --force`
  → delete rows + recorded dev port. Holds the worktree lock and the project dev lock.

## Requirement matrix

| Req | Code path | Automated coverage | Live result |
|---|---|---|---|
| R1 | `ensure_server` (`exit-empty off`), `remain-on-exit`, `reconcile` at boot | `test_daemon_reconcile` (5), `test_daemon_tmux` | **Pass.** SIGTERM'd the dev daemon: both tmux sessions survived; after restart the tree showed them live under the same ids and the phantom row from D1 was closed. Prod: tmux server started Aug 6, daemon Aug 13. |
| R2 | `launch` → `launch_session` → `tmux.new_session` | `test_daemon_launch` (4) | **Pass** for `zsh` and `sleep 300`. **Fail** for a command that exits immediately — see D1. Unknown worktree/launcher → 404. |
| R3 | `/ws/term` → `_viewable` → viewer session → `PtyBridge`; phone: Serve → gateway 33767 → `TailscaleIdentityGuard` | `test_daemon_term_ws` (10), `test_daemon_bridge` (6), `test_daemon_gateway` | **Pass on loopback:** keystrokes round-trip via raw WS and via the built web shell at a 375 px viewport; two concurrent viewers independent; untagged target refused (403); viewer sessions reaped. **Phone hop configured but not verified from a phone:** `tailscale serve` proxies `/` to 33767, Funnel off, gateway returns 200 with the owner login header and 403 without it. |
| R4 | `validate_branch_name` → `add_worktree` → `setup_cmd`; trash guards → kill → `archive_cmd` → force remove | `test_worktrees` (15), trash tests in `test_control_plane_app` | **Pass** with hooks in: setup ran in the new worktree with `DEPOT_ROOT_PATH`/`DEPOT_WORKSPACE_NAME`; `../escape` → 400; duplicate → 409; unconfirmed / dev live / dirty → the three 409 shapes; failing archive → 502 and the worktree survived; successful archive received the port the dev app actually bound (43360, not the seed 43359); branch retained after removal. Ordering defect — see D2. |
| R5 | `dev_servers` + `allocate_port` + `dev_locks` | `test_dev_servers`, `test_ports`, concurrency tests | **Pass.** Seed port pre-bound → next port allocated and recorded; `http.server` served the worktree; second start → `already_running`; other worktree → `single_instance`; stop cleared the tree. |
| R6 | `build_tree`, `/ws/events`, `diff.py`, `artifacts.py` | `test_daemon_tree`, `test_daemon_events`, `test_daemon_diff`, `test_daemon_artifacts`, `test_daemon_confine` | **Pass functionally.** Prod `GET /api/tree` takes 2.9 s for 26 worktrees — see D4. Dev tree ≈ 50 ms. |
| R7 | `OriginHostGuard`, `TailscaleIdentityGuard`, `serve-setup.sh` | origin/host tests in `test_control_plane_app`, `test_daemon_gateway`, `test_serve_setup` | **Pass.** 403 on POST without Origin, foreign Origin, foreign Host (even on GET), WS upgrade with foreign Origin. Both listeners bind 127.0.0.1 only. Funnel off. |
| R8 | store schema; `add_worktree` git-only | `test_add_worktree_is_git_only…`, `test_daemon_store` | **Pass.** New worktree contained only `.git` + `README.md`. Prod DB still carries legacy tables (`transitions`, `notified`, `pending_seeds`, `archived_workspaces`, `workspaces`, `setup_runs`) that no code reads. |
| R9 | `config.py`, `project_registry.py` | `test_config`, `test_project_registry`, `test_cli_dispatch` | **Pass** (registry parsed, lint/migration warnings present). Project-add was not exercised live. |

Gate: `make check` is green on `main` (236 pytest, 50 vitest, ruff, mypy strict, contract check)
**after** `make setup`; in a fresh worktree it fails at `contract-check` with an opaque
"openapi-typescript: No such file" because `web/node_modules` is absent (D10).

## Defects, ranked

**D1 — A launcher whose command exits immediately produces a phantom session (High).**
`launch_session` runs `tmux new-session … <cmd>` and only afterwards sets `remain-on-exit on`.
A command that fails in under ~10 ms (`command not found`, wrong PATH under launchd, a CLI that
refuses to start) exits before the option lands; tmux destroys the session; the `set-option`
calls fail silently; the store row is still inserted; the API returns `201 {"state":"live"}`.
The tree then shows the session as `missing` with no message, and the row lingers until the
next daemon restart or a manual close. Reproduced with `launch: definitely-not-a-command-xyz`.
This is exactly what a user sees as "I clicked launch and nothing happened".
Direction: set `remain-on-exit` as part of the same tmux invocation (`new-session … \; set-option
…`) or as a server default at boot next to `window-size`, then re-check `has_session` and return
502 with the dead pane's last lines when it is already gone.

**D2 — Trash kills the worktree's sessions before the archive hook runs (Medium).**
`trash_worktree` order is: guards → `kill_owned_session` for every row → `remove_worktree`
(archive hook, then force remove). The recorded decision (`thoughts.md`, 2026-07-12) is hook →
remove → kill → tombstone. When the hook fails the worktree survives but its agents are dead and
their rows show `missing`. Reproduced: with the hook returning 7, the response was 502, the
directory survived, and the `sleeper` session launched in it was gone.

**D3 — `depot doctor` always faults the gateway when it is correctly locked (Medium).**
`inspect_daemon(port=33767)` sends no `tailscale-user-login` header, so the identity guard answers
403 and doctor reports "remote gateway unreachable". `make install` ends with `depot doctor`, so a
correct install exits 1. Direction: send the configured owner login, or treat 403-with-the-guard's
body as "reachable, locked".

**D4 — `GET /api/tree` costs ~110 ms per worktree and the client refetches it constantly (Medium).**
`discover` runs four git subprocesses per worktree (`rev-parse`, `status --porcelain`, upstream,
`rev-list`) plus tmux calls per session and dev app, serially, on every tree request. Prod: 2.9 s
for 26 worktrees. `useEvents` refetches the whole tree on every `tree_changed` and on every
reconnect, per open tab. Every mutating route also re-runs `discover` inside `worktree_or_404`.

**D5 — Prod runs two independent app instances (Low for one user, but real).**
With `DEPOT_TS_OWNER_LOGIN` set, `__main__` builds `create_app` twice (loopback 33768 and gateway
33767). Each has its own `EventBus` and its own lock dicts, so a change made from the phone never
pushes `tree_changed` to a desktop tab (and vice versa), and the trash-vs-dev-start mutual
exclusion documented as a TOCTOU guard does not hold across listeners. Both also run `reconcile`.

**D6 — `setup_cmd` runs inside the create request for up to 600 s with no progress (Low).**
Acknowledged in a comment in `app.py`. A mobile client will time out; the worktree exists half
set-up; nothing in the tree says so.

**D7 — Reconciliation is boot-only (Low).** A session ended outside Depot (`tmux kill-session`,
server reboot) stays `missing` in the tree until a restart or a manual close.

**D8 — Docs and spec bindings mislead (Medium for agent-driven work).** `CLAUDE.md` lists
`monitor/classify/notify` and a `src/depot/workspace/` package that no longer exist; the
SessionStart hook bound this worktree to the superseded `agent-dashboard/07` spec; every
`control-plane-v1` sub-spec is still `status: ready` although the code is built and merged;
`pr_status.py` is orphaned (already in the backlog).

**D9 — `discover` adopts any git checkout under `worktree_root` (Low).** No check that the
directory is a worktree of `repo`; an unrelated clone dropped there becomes a "worktree" with
sessions keyed to it.

**D10 — Fresh-worktree gate failure is opaque (Low).** `make check` before `make setup` dies in
`contract-check` with a missing-binary error rather than "run make setup".

**D11 — The viewer's tmux status bar leaks `view-<nonce>` into the terminal (Cosmetic).**
Setting `status off` on viewer sessions would remove it.

## Not verified

- The phone hop end to end (Tailscale Serve → gateway → terminal) from an actual phone. Everything
  on the Mac side of it was checked: Serve config, Funnel off, owner login matches `Self` in
  `tailscale status`, gateway 200 with the header.
- The `claude` launcher on prod. Only `codex` has ever been launched there; both resolve on the
  LaunchAgent's PATH.
- `POST /api/projects` (project add) was not run live; it is unit-tested.
- One `close` request during the restart test got no HTTP response and never appeared in the
  daemon log; 45 immediate retries all answered. Unexplained, not reproduced.

## Machine state observed

- Prod: LaunchAgent `com.depot.daemon` running from `~/opt/depot` at `1d4b861` (one harness-only
  merge behind `main`), listeners on 127.0.0.1:33768 and :33767, `DEPOT_TS_HOST` and
  `DEPOT_TS_OWNER_LOGIN` present in the plist, tmux socket `depot` with one live `codex` session.
- Prod DB: `chats` has 4 rows (1 open) plus the legacy tables listed under R8.
