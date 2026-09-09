---
status: superseded
tier: T3
hotspots: [auth-exposure]
---

# 01 · Daemon skeleton: env namespacing, tmux lifecycle, security middleware, launchd

> Part of the [agent-dashboard epic](./README.md). No deps. Epic conventions (ports, sockets,
> state dirs, tmux options) are defined there — do not invent others.

## Goal
A FastAPI daemon that boots, owns the isolated tmux server, enforces the security posture, and
runs under launchd — restart-safe by construction.

## Approach (resolved at the epic level)
New package `src/depot/daemon/`. `DEPOT_ENV` (`prod` default / `dev`) resolves socket, port,
state dir once, in one config module — nothing else reads the env var. Boot: ensure the tmux
server exists (`tmux -L <socket> start-server`), apply server-wide options (`window-size latest`,
`aggressive-resize on`). Uvicorn binds `127.0.0.1:<port>` only. All tmux invocations go through
one `src/depot/daemon/tmux.py` wrapper module (subprocess, no libtmux dependency).

## Task decomposition
1. Env/config module + tmux wrapper (start-server, has-session, set-option, list-sessions).
2. FastAPI app factory + `/api/health` (reports env, socket, tmux server alive).
3. Security middleware: Origin allowlist (`localhost:<port>`, the `ts.net` host from config)
   + Host validation, applied to HTTP and WebSocket alike; reject with 403 — deps: #2.
4. LaunchAgent plist (`ops/launchd/`) + `make daemon-dev` (foreground, `DEPOT_ENV=dev`, reload)
   + `make deploy` (pull, `launchctl kickstart -k`).

## Acceptance criteria
- [ ] `make daemon-dev` serves `/api/health` on 33769 against socket `depot-dev`; prod plist
      loads and serves on 33768 against `depot`; the two never touch each other's tmux servers.
- [ ] Requests with a foreign `Origin` or unexpected `Host` are rejected (403) — test proves it.
- [ ] Killing the daemon leaves the tmux server and its sessions running; restart reconnects.
- [ ] `make check` green.

## Out of scope
State store (02), any WS terminal traffic (03), serving web assets (04).

## Context pointers
- Epic README: env table, tmux server options, security-posture decision.
- `src/depot/config.py` — the existing registry loader the daemon reuses as-is.

## Verification
Gate + manual: run dev daemon, `curl` health, kill/restart daemon, `tmux -L depot-dev
list-sessions` still alive; curl with spoofed Origin → 403 (verify-before-done).
