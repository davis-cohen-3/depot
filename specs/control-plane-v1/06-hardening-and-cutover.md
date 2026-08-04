<!-- Sub-spec of ./README.md. One build run; depends on 01–05. -->
---
status: ready
tier: T3
hotspots: [auth, exposure, process-lifecycle, deployment]
---

# 06 · Harden the operational cockpit and prove the cutover

> Part of the [Depot control-plane V1](./README.md) epic. **Depends on [01](./01-session-state-and-tree.md)**
> through **[05](./05-remove-semantic-subsystems.md)**.

## Goal

Verify that the simplified cockpit remains safe and usable from desktop and phone, then update the
repository's architecture documentation so future agents do not reconstruct the retired Agent OS
boundary.

## Approach

1. Preserve ADR 0002's private phone boundary: loopback listeners, dedicated owner-authenticated
   remote gateway for Tailscale Serve, fail-closed handling for every HTTP and WebSocket request,
   and Origin/Host defense in depth. Funnel remains forbidden. If the current runtime lacks a
   gateway behavior required by ADR 0002, implement that behavior here rather than weakening ADR
   0002.
2. Preserve terminal safety: target ownership checks, literal keystrokes, bounded WebSocket
   reconnects, no automatic terminal launch on shell open/tree refresh/PWA update, and no page reload
   without explicit user action.
3. Preserve PWA responsive behavior and cached-shell-only offline semantics. The phone walkthrough
   must browse the live tree, open a worktree, attach to a session, type, view a diff/file, and
   inspect a dev app without notifications.
4. Make deployment and logs bounded enough for daily dogfooding: stable installation path, built
   frontend before restart, health verification, bounded daemon/session logs, and no unbounded
   `tmux pipe-pane` transcript sink.
5. Rewrite durable documentation: update architecture, data model, glossary, configuration,
   deployment, source README, and the control-plane epic references. Mark old workspace ADRs
   superseded and point builders to ADR 0004. Do not edit user-owned harness files or project-local
   `.workspace` documents.
6. Record the final verification evidence in the implementation PR/session handoff. This task does
   not add new features that were deferred by the epic.

## Task decomposition

1. Verify and harden remote HTTP/WebSocket authentication and Origin/Host behavior — depends on 05.
2. Verify terminal/PWA lifecycle and bounded reconnect/update behavior — depends on #1.
3. Verify stable deployment and bounded logs/resource cleanup — depends on #2.
4. Rewrite architecture/configuration/glossary/spec references and record the real walkthrough —
   depends on #3.

## Acceptance criteria

- [ ] A non-owner cannot fetch the shell/API, open events, or attach/type to a terminal through the
      remote path; malformed, duplicate, missing, and mismatched owner identity fail closed.
- [ ] Loopback desktop access remains usable, remote traffic cannot reach the desktop listener, and
      Funnel is reported off.
- [ ] A live session survives daemon restart and reconnects within the bounded retry policy; a
      missing session stops retrying visibly and never causes an unbounded reconnect loop.
- [ ] Opening/restoring/navigating/updating the PWA performs zero automatic agent launches and zero
      automatic page reloads.
- [ ] Desktop and phone can browse the tree, attach to a native session, type, view a Git diff, view
      an optional Markdown file, and inspect a dev application.
- [ ] Deployment refuses to restart without the intended built frontend and stable install root;
      daemon and runtime logs remain within their documented bounds.
- [ ] Documentation no longer describes Depot as the owner of `.workspace/`, provider adapters,
      classifier states, checkpoints, harness travel, or mandatory setup.
- [ ] `make check` is green and the final report includes the real walkthrough evidence.

## Out of scope

- Notifications, workflow buttons, PR operations, archive/restore/fork, provider transcripts, and
  harness integration.
- Native desktop packaging, App Store distribution, public exposure, or cloud hosting.

## Risk hotspots touched

- **auth/exposure:** security must be tested on HTTP and WebSocket shell, API, events, and terminal
  paths, not only one endpoint.
- **process-lifecycle:** restart and retry tests must clean only resources created by the test.
- **deployment:** never restart an installed daemon against a transient agent worktree or stale
  frontend build.

## Context pointers

- `agent_docs/adr/0002-tailscale-identity-daemon-auth.md` — binding remote security decision.
- `src/depot/daemon/env.py`, `middleware.py`, `app.py`, `bridge.py`, `tmux.py` — runtime security
  and terminal seams.
- `web/src/App.tsx`, `TerminalPane.tsx`, `pwa.ts`, `usePanes.ts` — PWA and reconnect behavior.
- `scripts/serve-setup.sh`, `src/depot/install.py`, `Makefile`, and `make/` — deployment/gate seams.
- `specs/depot-hardening/README.md` packages 02, 05–08 — retained runtime hardening evidence,
  re-scoped to the control-plane boundary.

## Verification

Run `make check`, then perform and record this production-like sequence: stable install → desktop
open → phone open through Tailscale → create a clean worktree → launch two sessions → restart
daemon → reattach → view diff/file → start dev app → exercise dirty-trash guard → remove a disposable
worktree. Include controlled unauthorized HTTP/WS cases, resource snapshots, and the final docs
search proving the retired concepts are not active.
