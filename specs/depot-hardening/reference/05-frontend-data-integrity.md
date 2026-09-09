---
status: superseded        # resolved; no open decision
tier: T3
hotspots: []
---

# 05 · Frontend data-integrity

> Part of the [workspace lifecycle hardening](./README.md) epic — read its **Shared context** first.

## Goal
The web shell can't silently write one workspace's data into another, and can't double-fire the
slowest mutation. Three traced defects, all in code new to PR #20.

## Approach (resolved — execute, don't re-decide)
- **Remount `WorkspaceOverview` per workspace.** It's rendered without a `key` (`App.tsx:612`) and
  holds seven `useState` values (draft checkpoint text, launch/init form state) with no reset on prop
  change. Switching workspaces via the always-mounted sidebar tree re-renders it in place, so a draft
  started on A submits against B. Fix: `key={`${project}/${workspace}`}` on the element (or a
  `useEffect` keyed on `[project, workspace]` that resets local state).
- **Guard stale fetches.** `handleSelectWorkspace` (`App.tsx:274`) and its siblings
  (`handleInitializeMemory:297`, `handleCheckpoint:319`, `handleRetrySetup:332`) apply whatever
  resolves last with no identity check — a slow A resolving after a fast B overwrites B's rendered
  memory/setup. Fix: capture a per-selection generation token (or compare the closed-over
  `project`/`workspace` against the current `selectedWorkspace`) inside each `.then` before applying
  state; or an `AbortController` per selection.
- **Single-submit `AddProjectForm`.** It's the one create-form without an in-flight guard
  (`AddProjectForm.tsx:113`; siblings unmount-on-click), guarding the slowest op (a server-side
  `gh repo clone`). Fix: disable/hide on submit; mirror the sibling forms' pattern.
- **Correct the PWA claim.** `vite.config.ts` sets `skipWaiting:true`/`clientsClaim:true`, so the new
  service worker self-activates; the `postMessage({type:'SKIP_WAITING'})` in `pwa.ts:41` is dead code
  against the real build. Either gate activation on the user's "Reload Depot" click
  (`skipWaiting:false` + send the message only then) or correct the wording to "the reload is
  user-controlled" and drop the dead handler. Terminal WS and `/api`,`/ws` are `NetworkOnly`, so no
  in-progress session is disrupted either way — this is a truth-in-labeling fix, pick the cheaper.

## Task decomposition
1. `WorkspaceOverview` remount/reset per workspace — deps: none
2. Stale-fetch generation guard across the four handlers — deps: none
3. `AddProjectForm` in-flight submit guard — deps: none
4. PWA update: gate activation OR correct the claim + remove dead code — deps: none

## Acceptance criteria
- [ ] #1: open A, start a checkpoint draft, switch to B, save → the checkpoint targets **B** with B's
  (empty) draft, not A's text. Test switches workspaces with a form open.
- [ ] #2: A selected (slow) then B (fast); A resolving late does **not** overwrite B's rendered
  memory/setup. Test resolves fetches out of order.
- [ ] #3: double-clicking Add Project fires **one** registration.
- [ ] #4: either activation waits for the reload click, or the claim/comment matches actual behavior
  and the dead `SKIP_WAITING` path is gone.
- [ ] `make check` green (vitest + tsc + eslint + build).

## Out of scope
- Reworking the terminal WS reconnect (lives in `useEvents.ts`/`TerminalPane.tsx`, untouched by
  PR #20 — not a regression here).
- Archived-workspace pane-restore edge (diff pane restores for an archived workspace) — low-severity;
  note as follow-up, fix only if trivial in #2's vicinity.

## Risk hotspots touched
- none. Standard review.

## Context pointers
- `web/src/App.tsx` — render site `:612`, handlers `:274`,`:297`,`:319`,`:332`
- `web/src/components/{WorkspaceOverview,AddProjectForm}.tsx`
- `web/src/pwa.ts`, `web/vite.config.ts`
- Test seams: `web/src/App.test.tsx`, `web/src/pwa.test.ts` (add out-of-order + form-switch cases)

## Verification
- gate: `make check`
- `verify-before-done`: in the browser preview, reproduce the workspace-switch-with-open-form and the
  out-of-order-select scenarios and confirm data lands on the right workspace.
