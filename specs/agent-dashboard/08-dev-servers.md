---
status: superseded
tier: T3
hotspots: []
---

# 08 · Dev servers + ad-hoc terminals into tmux (retire ServerManager's subprocess model)

> Part of the [agent-dashboard epic](./README.md). **Depends on [04](./04-web-shell.md).**
> May run in parallel with 05/06 and 07.
>
> **2026-07-22:** the subprocess `ServerManager` (`src/depot/servers.py`) and its tests were
> deleted in the repo cleanup (this spec's step 3); `DEPOT_PORT` allocation lives on in
> `src/depot/ports.py`. Read "delete the subprocess ServerManager" below as already done.

## Goal
Dev servers **and ad-hoc terminals** run as tmux sessions on the depot socket — surviving daemon
restarts — and appear in the shell as terminal panes like everything else. Both are
**non-agent** sessions (`agent: false` profiles, decided 2026-07-12): the classifier (06) never
runs on them and they never push phone notifications — a shell sitting at its prompt is not
`needs-input`.

**Ad-hoc terminal** = "open a plain shell in this workspace" (run a dev command by hand, a test
suite, a REPL). It reuses 05's launch machinery unchanged — a `shell` profile
(`{launch: zsh, agent: false}`) already works today; this task makes it first-class: a distinct
"Terminal" affordance (not buried in the agent profile picker) and, if useful, a session kind
tag so terminals read as terminals, not chats. Configured dev servers are the same primitive
with `dev_cmd` + `DEPOT_PORT` + `single_instance` on top.

## Approach (resolved at the epic level; supersedes roadmap CC-1 fully)
Start = `tmux new-session -d -s <dev_session_name(project, worktree)> -c <path> "<dev_cmd>"` with
the `@depot_dev` tag (`DEV_TAG`), `remain-on-exit on`, and the existing env contract injected.
**Import `dev_session_name()` + `DEV_TAG` from `daemon/tmux.py` — task 07 defines them for its trash
dev-server guard; do not re-literal the `dev-<project>--<worktree>` string, so dev-session creation
here and 07's guard stay on one convention (08 builds after 07 for this symbol).**
**Preserve PR #5's DEPOT_PORT allocation logic verbatim** (deterministic per (project,
worktree)), relocated into the session environment. `single_instance` enforcement moves from
the dashboard UI into the daemon (server-side rule: starting a second instance in a
single-instance project returns 409 + the running worktree; UI offers stop-and-start). Stop =
`kill-session`. Logs/interaction = the ordinary terminal pane over `@depot_dev`-tagged sessions
(bridge already validates that tag, per 03). `ServerManager`'s asyncio-subprocess machinery is
deleted; its port-allocation function and tests move to the new module.

## Task decomposition
1. Dev-session start/stop in the daemon (tag, env, DEPOT_PORT, single_instance rule) +
   `/api/dev-servers/...` endpoints.
2. UI: run/stop actions on workspace rows; dev-server rows open as panes — deps: #1.
3. Delete the subprocess ServerManager; migrate its DEPOT_PORT tests — deps: #1, #2.
4. First-class ad-hoc terminal: a "Terminal" launch affordance (a non-agent `shell` profile,
   `agent: false`) distinct from the agent profile picker; ships an example `shell` profile.
   The `agent` flag already exists (added in 06 for classifier gating) — this just surfaces it.

## Acceptance criteria
- [ ] A dev server started from the UI keeps running across a daemon restart and its pane
      re-attaches; `DEPOT_PORT` visible in the server's env matches the allocation scheme.
- [ ] Second start in a `single_instance` project → 409 surfaced as the stop-and-start prompt;
      non-single-instance projects run concurrently (melting-v1 case).
- [ ] Crashed dev server shows `crashed` badge with output inspectable (`remain-on-exit`).
- [ ] An ad-hoc terminal opens in a chosen workspace, runs shell commands, and is NOT classified
      or notified on by 06 (verified: no badge churn / no ntfy push for a shell at its prompt).
- [ ] `make check` green; no references to the old ServerManager remain.

## Out of scope
Classifier internals (06 owns badge semantics); the Textual TUI keeps its own old path until 11
(freeze means don't touch it, even for this).

## Context pointers
- `src/depot/servers.py` — DEPOT_PORT allocation (PR #5) to preserve; subprocess model to delete.
- `tests/test_servers.py` — port tests to migrate.
- Epic README: tmux conventions, everything-in-tmux decision.

## Verification
Gate + restart-survival walkthrough on a real melting-v1 dev server (verify-before-done).
