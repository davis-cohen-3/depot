---
status: superseded        # D1 resolved → ADR 0002 (Tailscale identity, fail closed)
tier: T3
hotspots: [auth]
---

# 02 · Secure the network surface

> Part of the [workspace lifecycle hardening](./README.md) epic — read its **Shared context**,
> **Epic-level decisions**, and **D1** first.

## Goal
Close the reproduced RCE and give the daemon an authentication story that matches how it's actually
reached (localhost on the desktop; the tailnet from the phone). Today there is **no auth**, and two
API calls (`POST /api/projects` with a `setup_cmd`, then `POST /api/workspaces`) achieve arbitrary
shell execution as the user — reproduced live.

## Approach

### Part A — remove the shell-command write surface (NOT decision-gated; build now)
`AddProjectInput` (`project_registry.py:36`) accepts `setup_cmd`/`dev_cmd`/`archive_cmd` as free
strings; `POST /api/projects` (`app.py:553`) writes them verbatim into `projects.yaml`, and the
daemon later runs them via `shell=True` / tmux. This converts the repo's *deliberately-accepted*
local-config shell risk into a network-writable one. **Drop these three fields from the API request
model and the write path.** Project registration over the API creates only the repo/worktree-root
wiring; the `*_cmd` fields stay YAML-only (hand-edited), restoring the boundary
[CLAUDE.md](../../CLAUDE.md) already documents. Remove the "setup command" input from
`web/src/components/AddProjectForm.tsx` to match.

### Part B — authentication (resolved → [ADR 0002](../../agent_docs/adr/0002-tailscale-identity-daemon-auth.md))
**Tailscale-identity allowlist, fail closed.** Tailscale Serve injects the caller's identity on the
proxied request; add an ASGI check (compose with, don't replace, the existing `OriginHostGuard`) that
permits a state-changing request only when the identity is present AND matches the configured owner
login, and rejects (401/403) otherwise. Localhost requests (no Tailscale header,
`Host` = `127.0.0.1:<port>`) remain allowed — the OS-user boundary is the auth there. Confirm the
exact header name against the installed Tailscale at build time (a lookup, not a design choice); if
identity headers prove unavailable, the ADR's rejected bearer-token fallback applies before shipping
phone access.

## Task decomposition
1. Remove `setup_cmd`/`dev_cmd`/`archive_cmd` from `AddProjectInput` + registration write path + the
   web form field — deps: none
2. Owner-identity gate as ASGI middleware, fail-closed, localhost-exempt (ADR 0002) — deps: none
3. Config for the owner identity (env/config), surfaced in `depot doctor` — deps: #2

## Acceptance criteria
- [ ] #1: `POST /api/projects` with any `setup_cmd` in the body is **rejected/ignored** — the field
  never reaches `projects.yaml`. Regression test = the review's exact RCE reproduction, now failing
  to execute. The existing `test_project_add_api_registers_local_repository_and_refreshes_tree`
  updates to assert the cmd fields are not accepted.
- [ ] #2: a state-changing request over the tailnet path without a valid owner identity → 401/403;
  with it → allowed; a localhost request → allowed. No non-browser client can spoof its way past by
  setting headers it shouldn't control.
- [ ] `make check` green.

## Out of scope
- Desktop-app packaging (separate feature; see epic Out of scope).
- Per-endpoint authz beyond owner-vs-not (single-user daemon).
- Any change to the `127.0.0.1` bind or to Funnel (stays forbidden/asserted-off).

## Risk hotspots touched
- **auth** → engage `reviewer-security`: verify Part A actually severs every shell-exec path from
  the network (setup/dev/archive), and Part B fails **closed** (absent/mismatched identity denied),
  can't be satisfied by a header a hostile tailnet peer can set, and doesn't lock the owner out of
  localhost.

## Context pointers
- `src/depot/project_registry.py` — `AddProjectInput:36`, write path `:212`
- `src/depot/daemon/app.py` — `POST /api/projects:553`; middleware wiring `:262`
- `src/depot/daemon/middleware.py` — `OriginHostGuard` to compose with
- `src/depot/daemon/env.py` — `DaemonEnv`, `allowed_origins`/`allowed_hosts`, `ts_host`
- `scripts/serve-setup.sh` — how Serve is configured; `web/src/components/AddProjectForm.tsx`

## Verification
- gate: `make check`
- `verify-before-done`: replay the RCE reproduction (register a project with a `setup_cmd`, create a
  workspace) and confirm the command does **not** run; exercise the identity gate against a stubbed
  header both present-valid and absent.
