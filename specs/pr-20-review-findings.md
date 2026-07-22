# PR #20 review findings — architecture, security, readability

> Read-only review of PR #20 (`feat/workspace-memory-dogfood`, head `7930078`) against `main`,
> run 2026-07-22 with four parallel agents (security, backend-arch, frontend-arch, readability).
> Verdict: **architecturally sound, well-tested, mostly navigable.** One security issue to gate
> remote exposure on; one genuinely new correctness bug; the rest is planned work or polish.
>
> This file is a durable checklist to work from. Items are tagged:
> - **NEW** — surfaced by this review, no owning package in the hardening epic.
> - **PLANNED(pkg NN)** — already owned by `specs/workspace-lifecycle-hardening/NN-*` (or the
>   consolidated `specs/depot-hardening/` on the PR head). Listed for completeness, confirmed
>   still open, not to be re-scoped here.

## Merge decision (settled)

- **Merge PR #20 as-is.** It keeps the daemon loopback-only; nothing below is made worse by
  merging, and the debt is either loopback-contained (single-user machine) or already specced.
- **Hard guardrail:** do NOT stand up the Tailscale Serve gateway until the command-field removal
  (below, PLANNED pkg 02) has landed. Loopback merge = fine; remote exposure = gated on pkg 02.
  This ordering is already baked into the epic (pkg 02 build-now, gateway 02/07 WSS-gated) — it
  only breaks if someone hand-rolls `tailscale serve` in the meantime.

## Blocker before remote exposure

### Network-writable + browser-echoed shell strings (the confirmed RCE path) — PLANNED(pkg 02)
`setup_cmd` / `dev_cmd` / `archive_cmd` are still accepted from the web and echoed back to it.
Loopback-only today (blast radius = any same-OS-user process), so it does not block the merge —
but it MUST be closed before the gateway goes live, or the gateway authenticates the phone and
still serves executable shell strings to the browser.
- `src/depot/project_registry.py:45-47` — `AddProjectInput` accepts all three; `POST /api/projects`
  writes them into `projects.yaml`, later run `shell=True`.
- `src/depot/project_registry.py:241-243` — `project_data()` serializes all three back to every
  API caller.
- `src/depot/daemon/app.py` — `SetupRunProjection.command` returns the raw setup string in the
  tree/setup responses.
- `web/src/api.ts:107-108` — `AddProjectInput` type still carries `dev_cmd`/`archive_cmd`.
- Fix: drop the three fields from the API write model AND the serialized read payloads; keep them
  YAML-only. Acceptance: no browser/API payload contains `setup_cmd`/`dev_cmd`/`archive_cmd` or
  setup command text.

## New — no owning package (candidates for a small "review nits" follow-up PR)

### 1. Silent WebSocket wedge — NEW, real bug, fix regardless of the epic
`src/depot/daemon/app.py:1040` — `_pump_events` wraps its whole send loop in
`with suppress(Exception)`. Any non-disconnect error silently kills the pump with no log; that
client then receives zero further events for the session while the socket still looks alive.
- Fix: narrow to the expected disconnect errors (`WebSocketDisconnect`, `RuntimeError`) and log
  the rest — `_pump_output` (~line 1070) already does this, so it's also a consistency fix.

### 2. Unquoted path in `pipe-pane` — NEW, defense-in-depth
`src/depot/daemon/tmux.py:77` — `f"cat >> {log_path}"` is handed to tmux's `sh -c`. Safe today
because session names are constrained, but the defense is implicit, not structural.
- Fix: `f"cat >> {shlex.quote(log_path)}"`.

### 3. Layering leak in the identity resolver — NEW
`src/depot/workspace/identity.py:32` — `WorkspaceIdentityResolver` takes the concrete `Store`
instead of the `WorkspaceRegistry` protocol it already defines, coupling portable domain logic to
the SQLite adapter and making it untestable without a real DB.
- Fix: depend on the protocol, not the concrete class.

### 4. `DEPOT_TS_HOST` re-persisted unvalidated — NEW, low
`src/depot/install.py:104-109` — value read from the on-disk plist is re-written verbatim and
flows into `allowed_origins`/`allowed_hosts`. A tampered plist injects an allowed origin.
- Fix: validate it's a plausible hostname (`[A-Za-z0-9._-]+(?::\d+)?`) before persisting.

### 5. `useEvents` stale-closure contract — NEW, latent/low
`web/src/useEvents.ts:14-41` — socket lifecycle depends on `onTreeChanged`/`onEvent` identity.
Both callers are stable today, so no live bug; if either becomes non-stable the socket tears down
and reconnects as a spurious disconnect.
- Fix: hold the handlers in a `useRef` inside `useEvents` so the socket lifecycle is decoupled
  from callback identity.

## New — readability / navigability (cheap, high payoff)

### 6. CLAUDE.md stale claims — NEW, do first (~5 min)
- `CLAUDE.md:22` — says `web/` "arrives with agent-dashboard task 04"; it is fully built, tested,
  and shipping.
- `CLAUDE.md:27-28` — describes `servers.py` as retired; it still exists and is imported.

### 7. Frozen TUI is unmarked — NEW
`src/depot/app.py` and `src/depot/screens/` read like live entry points; someone grepping "how
does app.py work" lands in frozen code.
- Fix: `FROZEN` header comment on each (cheap) or a `_frozen_` prefix rename (stronger signal).

### 8. Daemon request models buried in `app.py` — NEW
`CreateWorkspaceRequest` et al. are defined ~500 lines into `src/depot/daemon/app.py`.
- Fix: extract to `src/depot/daemon/models.py` (drops the file ~250 lines; mirrors how
  `web/src/api.ts` separates types).

### 9. Specs precedence not surfaced — NEW
`specs/README.md` has no registry table; a newcomer can't tell `depot-hardening` supersedes
`workspace-lifecycle-hardening`, or that `workspace-memory-v1` is archived planning and
`docs/roadmap/*` is superseded.
- Fix: add a spec-registry table (epic · status · purpose).

## Confirmed still open, already owned by the epic (not re-scoped here)

Frontend — PLANNED(pkg 05):
- Stale workspace-selection response wins after rapid switching — `web/src/App.tsx:282-295`
  (no generation guard / abort). Real correctness bug.
- Multi-submit forms — `web/src/components/AddProjectForm.tsx` (and `LaunchForm.tsx`), no
  in-flight guard.
- Fixed 1.5s terminal reconnect backoff, unbounded — `web/src/components/TerminalPane.tsx:53-58`
  → PLANNED(pkg 07).
- `depot.panes.v1` key collision across environments — `web/src/App.tsx:163-170`.
- `skipWaiting: true` auto-activation + dead `postMessage` SKIP_WAITING path — `web/vite.config.ts`,
  `web/src/pwa.ts:41-43`.
- Unbounded `setupLogs` growth — `web/src/App.tsx`.

Backend — PLANNED(pkg 01/06/10):
- Orphan worktree when `service.initialize` fails after `add_worktree` (later 409) — pkg 01,
  `src/depot/daemon/app.py:589-603`.
- Stuck `running` setup_run on mid-run restart — pkg 01/06.
- `_stream_setup` blocking file + SQLite IO on the event loop — pkg 06.
- Non-atomic, unlocked append to `.git/info/exclude` — pkg 10, `src/depot/workspace/paths.py:36-44`.
- Transaction journal / crash recovery — pkg 07/10.

## Suggested sequencing

1. Merge PR #20.
2. Small "review nits" follow-up PR: items 1, 2, 6 (the three cheapest with real payoff — silent
   bug, one-line quote, stale docs). Optionally 3-5, 7-9 if batching.
3. Hardening epic proceeds package-by-package as specced; do the pkg-02 command-field removal
   before any Tailscale exposure.

## Test-coverage gaps noted (not blocking)
- `_pump_events` wedge (item 1) — inject a non-disconnect exception, assert the client stops but
  neither hangs nor crashes.
- `GET /api/workspaces/{project}/{workspace}/memory` on an uninitialized worktree → 409
  `workspace_not_initialized` (happy path covered, this branch isn't).
- Stale-selection race (pkg 05) — two rapid selects with controlled resolution order.
