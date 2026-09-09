---
status: superseded
tier: T3
hotspots: [keystroke-injection]
---

# 03 · Terminal bridge vertical slice (the make-or-break task)

> Part of the [agent-dashboard epic](./README.md). **Depends on [01](./01-daemon-skeleton.md).**
> Deliberately early: if this fights us, ttyd is the named escape hatch for this one layer —
> flag it back to plan rather than grinding.

## Goal
`WS /ws/term/{session}` gives a browser xterm.js pane a full-fidelity live terminal on one tmux
session: colors, alt-screen apps, resize, input — good enough to run `claude` interactively.

## Approach (resolved at the epic level)
Per WS connection: create a **viewer session** grouped to the target
(`tmux new-session -d -s view-<nonce> -t <target>`), set `destroy-unattached on` **on the viewer
only**, then `os.openpty()` + spawn `tmux -L <socket> attach -t view-<nonce>` on the slave side;
asyncio pumps master-fd ↔ WS (binary frames out, binary frames in; JSON text frame
`{"type":"resize","cols":C,"rows":R}` → `TIOCSWINSZ` on the pty). On disconnect: kill the child,
close fds; `destroy-unattached` reaps the viewer session. Backpressure: drop to a bounded queue +
coalesce (never buffer unbounded output into memory). Use terminado's source as the reference for
pty edge cases; do not depend on it.
**Target validation (hotspot):** `{session}` must exist AND carry `@depot_chat_id` or
`@depot_dev` — never attach arbitrary session names. WS handshake passes the security middleware
from 01.

## Task decomposition
1. Pty session object: spawn/pump/resize/cleanup, bounded-queue backpressure.
2. WS endpoint + viewer-session creation + target validation — deps: #1.
3. Throwaway harness page (`/dev/term.html`, plain JS + `@xterm/xterm` v6 + fit addon, served
   only in `DEPOT_ENV=dev`) to exercise it before React exists — deps: #2.

## Acceptance criteria
- [ ] From the harness page: run `claude` in a tagged session on `depot-dev`; typing, colors,
      spinner, alt-screen (`less`, `vim`) all render correctly; browser resize reflows.
- [ ] Two simultaneous viewers on one session both live; closing one leaves the other intact;
      the base session is never destroyed by viewer churn.
- [ ] Daemon restart mid-attach: chat keeps running; page reconnects successfully.
- [ ] WS to an untagged/nonexistent session is refused; foreign-Origin WS is refused.
- [ ] `make check` green (pty pump unit-tested with a scripted child process).

## Out of scope
React integration (04), chat creation (05), any rendering of dev servers (08 — mechanism is
already generic via `@depot_dev`).

## Context pointers
- Epic README: bridge research findings (grouped sessions, destroy-unattached placement).
- terminado source (reference only): resize/SIGWINCH + cleanup handling.

## Verification
Gate + the acceptance walkthrough on a real `claude` session, screen-recorded or transcripted
(verify-before-done).
