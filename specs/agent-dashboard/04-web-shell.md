---
status: superseded
tier: T3
hotspots: []
---

# 04 · Web shell: React scaffold, tree, events WS, terminal pane grid

> Part of the [agent-dashboard epic](./README.md). **Depends on
> [02](./02-state-store.md) + [03](./03-terminal-bridge.md).**

## Goal
The shell users live in: project → workspace → chat/dev-server tree on the left, an N-pane
terminal grid on the right, updating live over an events WebSocket.

## Approach (resolved at the epic level)
`web/` — React + Vite + TypeScript (melting-v2 `apps/web` idiom). Terminal pane component wraps
`@xterm/xterm` v6 + fit/webgl addons over `/ws/term/{session}`. `WS /ws/events` pushes JSON
deltas (tree refresh triggers, state transitions); client refetches `/api/tree` on delta — no
client-side state reconciliation cleverness in v1. Grid layout is pure CSS grid; panes are
added/removed by clicking tree rows (multi-select = the old "~3 chats at once" requirement,
now trivial). Daemon serves `web/dist/` statics in prod; `vite dev` proxies `/api` + `/ws` to
the dev daemon. Extend the quality gate: `make check` gains web steps (prettier check, eslint,
tsc, vite build, vitest) behind one `make web-check` target.

## Task decomposition
1. Scaffold `web/` + gate extension (Makefile + CI-less local discipline).
2. `/ws/events` endpoint (daemon side): broadcast channel, tree-changed + transition events.
3. Tree component fed by `/api/tree` + events WS.
4. Terminal pane component + grid; open/close panes from the tree — deps: #1–3.

## Acceptance criteria
- [ ] Three panes from three different projects render live terminals simultaneously; closing a
      pane leaves the underlying session running.
- [ ] Creating/removing a worktree out-of-band then triggering refresh updates the tree without
      a page reload (events WS proven).
- [ ] `make check` green including the new web steps; `vite dev` against `make daemon-dev` works.

## Out of scope
Launch-chat UI (05), badges (06 — tree renders a state field but it's static "unknown" until
06), diff/artifact viewers (09), responsive/phone layout (10).

## Context pointers
- Epic README: API surface, events-WS contract.
- melting-v2 `apps/web` — the idiom to match (React 19, Vite, TS strict).

## Verification
Gate + the three-pane walkthrough on real sessions (verify-before-done).
