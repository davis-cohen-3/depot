---
status: superseded
tier: T3
hotspots: [auth, migrations, destructive-lifecycle, process-lifecycle]
---

> **Re-scoped (2026-08-03):** This hardening epic was written for the superseded workspace-memory
> model. Preserve it as historical review evidence; active security and lifecycle work follows
> [`specs/control-plane-v1/06-hardening-and-cutover.md`](../control-plane-v1/06-hardening-and-cutover.md).

# Epic: Depot operational and workspace lifecycle hardening

## Intent

Make Depot safe to dogfood as a persistent, phone-accessible local application. A successful
implementation has three properties at once:

1. Workspace identity and durable memory survive normal lifecycle operations, daemon restarts,
   concurrent writers, and interrupted creation without becoming ambiguous or unrecoverable.
2. A phone can operate the same production runtime as the desktop, but every byte served through
   the remote entry point is authenticated as the configured Tailscale owner.
3. Tests, terminal retries, logs, installation, and deployment have bounded lifecycles: a normal
   run neither leaks processes nor leaves an older frontend or an unbounded log behind.

This is a hardening epic, not a UI-polish epic. It is the prerequisite for using Depot as the daily
cockpit for native Claude, Codex, and future provider CLIs.

## Evidence and provenance

The workspace-lifecycle review reproduced identity, trash, setup-recovery, workspace-memory, and
network-surface defects. This plan adopts those findings and adds runtime evidence observed during
dogfooding on 2026-07-20 through 2026-07-22:

The original review bundle is preserved byte-for-byte under
[`reference/`](./reference/README.md) so its reproduced file/line pointers survive cleanup of the
agent worktree. It is evidence for future child specs, not a competing implementation plan; this
README and the accepted ADRs are authoritative where wording differs.

- A full test run left roughly 290 live `tmux -L depot-test-*` server processes behind. This is
  evidence of inadequate containment; it is not yet proof of one specific fixture or root cause.
- `~/.local/state/depot/daemon.err.log` grew to about 8 MiB, including 67,033 rejected terminal
  WebSocket upgrades from four stale panes.
- `TerminalPane` retries every closed socket after 1.5 seconds forever. A production daemon is
  correct to reject a missing or unowned session, but the client never learns to stop.
- A temporary production tmux session completed a terminal round trip over the real HTTPS/WSS
  tailnet URL. That proved transport only; it did **not** verify the forwarded
  `Tailscale-User-Login` identity behavior required by ADR 0002.
- `make deploy` updates Python dependencies and restarts launchd but does not build `web/dist`.
- The installed LaunchAgent currently points to a transient `.codex/worktrees/...` checkout.
- `depot doctor` currently reports one aligned workspace, one `memory-unregistered` workspace,
  and twenty-two `unregistered` workspaces.

## Decision authority and closed inputs

This epic inherits the following accepted decisions. Builders implement them; they do not reopen
the filesystem schema, Markdown templates, or provider-neutral memory boundary.

- [ADR 0001](../../agent_docs/adr/0001-separate-workspace-memory-from-operational-state.md):
  `.workspace/` is portable semantic memory; SQLite/tmux is rebuildable operational state.
- [ADR 0002](../../agent_docs/adr/0002-tailscale-identity-daemon-auth.md): production uses a
  desktop-local listener and a separate owner-authenticated remote gateway; every remote HTTP and
  WebSocket request, including shell assets, is gated fail closed.
- [ADR 0003](../../agent_docs/adr/0003-workspace-md-opaque-section-bodies.md): parse
  `workspace.md` by known headings with opaque section bodies and require a write-time
  `parse(render(x))` backstop.
- Trash warns on dirty Git state, always snapshots `.workspace/` before forced removal, and retires
  the workspace identity. The full content-addressed archive/restore system is outside this epic.
- Opening, restoring, or updating Depot never launches a terminal or reloads an active page
  automatically. Those actions always require an explicit developer gesture.

The normal workspace-memory filesystem schema and all settled Markdown templates remain closed.
No work package may add paths, record types, or alternate templates.

## Non-negotiable invariants

- Both production listeners bind only to loopback. The desktop listener is never a Tailscale Serve
  target; the dedicated remote gateway is the only Serve target; Funnel remains forbidden.
- The remote gateway authenticates every HTTP and WebSocket request before routing. It has no
  `Host`, `Origin`, method, path, or static-shell exemption.
- Loopback is a trusted machine-local boundary for this personal tool, not an OS-user
  authentication mechanism.
- `DEPOT_TS_OWNER_LOGIN` is explicit deployment configuration persisted in the production
  LaunchAgent by `serve-setup`; it is never inferred independently on every request.
- Opening/restoring Depot never launches an agent. Discovering a PWA update never reloads Depot.
- A rejected or missing terminal session cannot produce an unbounded reconnect loop.
- Tests clean only resources created after their suite baseline. Production sockets `depot` and
  `depot-dev`, and pre-existing developer resources, are never glob-killed.
- A deploy cannot restart the daemon until the intended web build exists and the LaunchAgent
  points to a stable clone.
- A failed snapshot, archive hook, identity operation, setup transition, or creation compensation
  aborts destructive work or leaves one explicit, retryable recovery state.
- Durable workspace memory is never bulk-generated, silently overwritten, or made unparseable by
  ordinary agent Markdown.

## Mandatory WSS identity verification gate

Packages 02 and 07 are **not dispatchable** until a real phone-originated WSS request traverses the
installed Tailscale Serve path and records the exact `Tailscale-User-Login` behavior the remote
gateway will consume. The verification must prove:

1. an owner-phone WSS upgrade reaches a dedicated observation probe through the installed Serve
   route;
2. the probe receives exactly one `Tailscale-User-Login` header; and
3. its value exactly matches the owner login that will become `DEPOT_TS_OWNER_LOGIN`.

Absent, duplicate, malformed, mismatch, and request-controlled-routing cases remain mandatory
controlled gateway integration tests in package 02; they do not require manufacturing another
real tailnet user for this pre-dispatch observation.

The evidence must be recorded without logging reusable credentials. If this behavior cannot be
proven, stop and amend ADR 0002 to use the fallback authentication design before dispatch. The
earlier successful WSS terminal round trip does not satisfy this gate.

## Target runtime topology

```text
desktop browser ── loopback ── desktop listener ─┐
                                                 ├─ Depot application ─ tmux `depot`
phone ─ Tailscale Serve ─ loopback remote gateway┘          │
       Tailscale-User-Login ─ exact owner gate               ├─ SQLite operational state
       (all HTTP + WS, including shell assets)               └─ .workspace/ semantic memory
```

The desktop and phone enter through distinct loopback listener ports but share **production**
application state, tmux socket `depot`, and `~/.local/state/depot`. Development remains visibly
separate at port 33769, socket `depot-dev`, and `~/.local/state/depot-dev`. Pane persistence is
scoped to the daemon-reported environment and socket, not merely the browser origin.

## Work packages

Each numbered package is one isolated build run and one reviewable change. Child sub-specs are not
part of this consolidation task and must not be created until this draft is accepted for dispatch.

| # | Package | Depends on | Risk hotspot |
|---|---|---|---|
| 01 | Identity, creation, and boot reconciliation | — | migrations |
| 02 | Secure remote surface | WSS gate | auth |
| 03 | `workspace.md` durability | — | durable memory |
| 04 | Safe trash and identity retirement | 01 | destructive lifecycle |
| 05 | Frontend workspace and PWA integrity | — | frontend state |
| 06 | Async setup and test-resource lifecycle | — | process lifecycle |
| 07 | Terminal lifecycle and runtime isolation | 02, 06, WSS gate | terminal I/O |
| 08 | Stable installation, deployment, and bounded logs | 02, 07 | production runtime |
| 09 | Explicit workspace discovery/onboarding and cleanup | 01, 05 | migration UX |
| 10 | Cross-process crash-recovery transactions | 01, 03, 04 | durable state |

### 01 · Identity, creation, and boot reconciliation

Complete the operational identity lifecycle:

- retire `workspaces` rows on Trash so partial unique indexes permit recreate-after-trash;
- map genuine identity conflicts to structured HTTP 409 before a half-created workspace becomes
  user-visible;
- adopt tagged orphan chats without inventing the meaningless `("", "")` workspace pair;
- change setup runs left `running` at boot to a terminal `interrupted` state;
- serialize `ensure_workspace` with `BEGIN IMMEDIATE` and normalize contention to domain errors;
- persist a workspace-creation intent before `git worktree add`, advancing through
  `reserved`, `worktree_created`, `memory_initialized`, `registered`, and `complete` phases;
- if Git succeeds before memory/registry initialization fails, compensate only while the recorded
  path, Git identity, and clean newly-created worktree still match. Otherwise preserve it as
  `creation_interrupted` with explicit resume/remove actions; boot reconciliation handles either
  terminal state without advertising a ready workspace; and
- reserve project additions durably by normalized remote identity and destination before a GitHub
  clone. A unique active reservation prevents concurrent requests from cloning the same project
  twice and survives a daemon crash for explicit resume/cleanup.

Acceptance is objective:

- create `demo/thing`, trash it, then recreate it: the second create returns 201, exactly one row is
  live, and the earlier row is retired;
- boot with two distinct orphan-tagged sessions and with one orphan matching a real workspace ID:
  health returns 200 and every session remains inspectable;
- a `running` setup row becomes `interrupted` on boot and its retry returns success rather than 409;
- eight concurrent `ensure_workspace` calls yield one creation and seven identical domain
  conflicts, with zero raw `sqlite3.IntegrityError`;
- inject failure after every creation phase: recovery produces either a completely absent clean
  worktree or one named `creation_interrupted` record—never a normal tree row with missing memory or
  registration; and
- eight concurrent identical GitHub additions execute exactly one clone and one YAML registration;
  every loser returns the same stable conflict code, and a crash after clone is recoverable without
  a second destination or duplicate registry entry.

### 02 · Secure remote surface

Implement ADR 0002's two-listener topology. The ordinary desktop listener remains loopback-local.
Tailscale Serve targets only a dedicated loopback remote gateway, which authenticates the exact
configured owner before serving **any** HTTP response or accepting **any** WebSocket. The gateway
does not use `Host` or a static-asset exemption to distinguish local from remote traffic.

`serve-setup` explicitly configures `DEPOT_TS_OWNER_LOGIN`, persists it in the production
LaunchAgent, targets the gateway listener, keeps Funnel off, and reports whether owner auth is
configured without printing secret material.

Remove `setup_cmd`, `dev_cmd`, and `archive_cmd` from every network write model and from every
browser-facing projection. This includes project-registration input, browser forms, project/tree
projections, setup retry payloads, and `SetupRunProjection.command`. Executable commands remain
hand-edited local YAML and must never be returned to remote JavaScript.

Acceptance is objective:

- replay the exact RCE regression: submit project registration with a `setup_cmd` that would create
  a marker, then attempt workspace creation. Registration rejects the unknown executable field,
  the marker never exists, and `projects.yaml` is byte-identical to its pre-request bytes;
- static shell, hashed assets, `/api/*`, `/ws/events`, and `/ws/term/*` all reject absent,
  duplicate, malformed, and mismatched remote identity before route handling;
- the exact owner identity succeeds through the gateway, while the desktop listener still works
  over loopback without consulting a Tailscale header;
- changing `Host`, `Origin`, method, or path never creates an authentication exemption;
- serialized browser/API payloads contain none of `setup_cmd`, `dev_cmd`, `archive_cmd`, or setup
  command text; and
- the real-phone WSS gate evidence is linked from the package verification report. Stubbed headers
  alone are insufficient completion evidence.

### 03 · `workspace.md` durability

Implement ADR 0003 unchanged:

- parse only the known section headings while treating each section body as opaque Markdown;
- allow heading-like lines, fenced code, rules, lists, and arbitrary prose inside those bodies;
- require `parse(render(x))` before every write; and
- retain the prior bytes if parsing, rendering, round-tripping, or validation fails.

Acceptance is objective: every free-text field round-trips fixtures containing `##`, `###`, nested
lists, horizontal rules, and fenced code byte-for-byte in meaning; injected round-trip failure
returns one stable domain error and leaves the existing `workspace.md` byte-identical; `orient` and
`validate` both succeed after every accepted fixture.

### 04 · Safe trash and identity retirement

After package 01 establishes retirement, make Trash explicit and recoverable:

- report tracked, staged, non-ignored untracked dirtiness and pushed-HEAD state before confirm;
- warn rather than block on dirty Git, naming exactly what will be discarded;
- always copy `.workspace/` into a state-dir snapshot before `git worktree remove --force`;
- preserve the order: verified chat kill → archive hook → dev-session TOCTOU recheck → snapshot →
  force removal → tombstone/retire; and
- abort before force removal on snapshot, hook, ownership, or TOCTOU failure.

Acceptance is objective: a dirty fixture displays staged/modified/untracked counts and requires a
second explicit confirmation; cancelling changes no bytes; a clean pushed fixture uses the normal
confirmation; forced removal is never called when snapshot or hook injection fails; successful
Trash leaves a complete `.workspace/` copy, no owned session, a retired row, and a reusable name.

### 05 · Frontend workspace and PWA integrity

Keep selected-workspace state and the PWA lifecycle truthful:

- reset/remount `WorkspaceOverview` when `(project, workspace)` changes and generation-guard or
  abort every selection-scoped request;
- make every slow creation form single-submit;
- configure Workbox itself with `skipWaiting` and `clientsClaim`; do not rely only on dead or
  timing-sensitive `postMessage({type: "SKIP_WAITING"})` code;
- background update discovery may activate a new worker, but the page reloads only after the
  developer presses the visible reload control;
- handle a stale lazy-chunk failure after automatic worker activation: if a new deployment has
  removed a hashed chunk still referenced by the open page, catch the failed dynamic import and
  surface the existing update/reload prompt instead of leaving a broken view. Never auto-reload;
- offline support is cached-shell-only. `/api` and `/ws` are never precached, runtime-cached,
  queued, replayed, or made to appear successful. The cached shell shows a persistent offline,
  read-only/unavailable state and disables terminal and mutation controls; and
- bound setup output delivered to the browser to the most recent 200,000 UTF-8 bytes and render at
  most 2,000 logical lines, with a visible truncation marker when either bound applies.

Acceptance is objective:

- switching A → B cannot submit A's draft or paint a delayed A response into B; abort/generation
  tests control response order deterministically;
- two rapid project/workspace submissions issue exactly one mutation request;
- the production build test inspects generated `sw.js` and finds both `self.skipWaiting()` and
  `clientsClaim()`;
- a real build A → B browser test shows one update prompt, zero automatic `reload()` calls, and zero
  chat-launch requests until the corresponding buttons are explicitly clicked;
- a build A page requesting a lazy chunk removed by build B reaches the existing reload prompt,
  records zero automatic reloads, and does not replace the page with an unhandled chunk error;
- an offline browser test serves the cached shell, labels it offline, disables mutations and
  terminals, and proves no `/api` or `/ws` response is returned from service-worker storage; and
- a setup stream exceeding both bounds renders only the specified tail/line limit and one
  truncation marker without unbounded React state growth.

### 06 · Async setup and test-resource lifecycle

Move setup file and SQLite work off the event loop, including pre-stream initialization and
buffered/offloaded writes. A failure before stream creation records a terminal setup failure rather
than an unretrieved task exception.

Create one test-owned resource helper and a suite-baseline safety net. At suite start it records
the existing `depot-test-*` server PIDs, sessions, socket paths, child PIDs, and state directories.
Every test registers resources at creation and kills/waits for its exact resources at teardown. At
suite end, compare against the baseline, report and remove only newly-created survivors, and fail
with their exact names. This is containment and a diagnostic that will identify the leak source; do
not encode the unproven claim that stale socket files are the root cause.

Also complete doctor environment resolution, workspace codec/validation gaps, checkpoint input
bounds, and APFS case-normalized worktree comparisons.

Acceptance is objective:

- a setup process emitting 10,000 lines does not delay a concurrent health or terminal request
  beyond the test's event-loop latency budget;
- injected failure before log creation produces one failed setup row and no unretrieved task;
- an intentional fixture leak makes the suite report its exact PID/socket/session, remove it, and
  fail; rerunning without the leak produces a post-suite snapshot equal to the baseline;
- pre-existing baseline resources and sockets `depot`/`depot-dev` remain byte-for-byte/pid-for-pid
  untouched; and
- `DEPOT_CONFIG_PATH=/tmp/x depot doctor --json` reports `/tmp/x`, while invalid artifact/schema,
  overlong checkpoint, and case-variant path fixtures produce their specified results.

### 07 · Terminal lifecycle and runtime isolation

This package owns the stale-pane and retry lifecycle end to end:

- fetch daemon health at shell startup and show an accessible, persistent `PROD`/`DEV` badge plus
  connection state;
- persist panes under `depot.panes.v2:<environment>:<socket>`. Read v1 once during migration, retain
  only sessions present in the current live tree, then delete v1;
- wait for the first live-tree projection before mounting restored terminals, and revalidate open
  panes on every tree refresh;
- remove missing sessions from UI and persistence with one visible explanation;
- for a session that is still live while the daemon is unavailable, allow at most six connection
  attempts per outage: the initial attempt plus retries at 1, 2, 4, 8, and 16 seconds. Then stop in a
  visible disconnected state until an explicit Reconnect action or a new live-tree event resets the
  budget. Maintain at most one timer per pane;
- preserve reattachment to a still-live tmux session after an intentional daemon restart, without
  launching a new terminal process;
- replace broad event-pump suppression with explicit expected-disconnect handling. Unexpected send
  or queue failures log once, cancel the paired task, unsubscribe the client, and leave no
  unretrieved exception; and
- use a named `ForcedRejectWebSocketHarness`: a local browser-test server that deterministically
  rejects `/ws/term/*`, records every handshake time/path, and exposes the count to assertions.

Automated acceptance is objective:

- seed four stale DEV panes into PROD persistence: after the first tree projection, zero terminal
  components mount, zero rejected handshakes are recorded, v1 is gone, and the PROD v2 layout is
  empty;
- against `ForcedRejectWebSocketHarness`, one live pane produces exactly six attempts on the stated
  schedule and no seventh attempt after five simulated minutes;
- restart the daemon while a tagged tmux session survives: the pane reconnects within its retry
  budget, and chat-launch/reload spies remain at zero;
- force an event-pump send error: exactly one unexpected-error record is emitted, its subscriber and
  task are gone, and the test runner reports no unhandled task; and
- opening/restoring/navigating/updating the shell produces zero automatic terminal launches and
  zero automatic page reloads.

Real phone backgrounding, network changes, Tailscale reconnection, sleep/wake, and mobile keyboard
behavior are manual verification, recorded separately. They are not replaced by browser mocks.

### 08 · Stable installation, deployment, and bounded logs

A **stable clone** is an explicitly selected absolute checkout whose Git top-level is the install
root, whose `.git` is a directory rather than a linked-worktree file, and whose path is outside
`.codex/worktrees`, `.claude/worktrees`, temporary directories, caches, and other agent-owned
ephemeral roots. It has an intended branch with an upstream, survives agent-worktree cleanup, and
is the exact path persisted in the LaunchAgent. Installation rejects anything else.

`make deploy` requires that stable clone to be clean, fast-forwards the intended upstream, runs
locked Python sync plus `npm ci`, builds `web/dist`, atomically refreshes the LaunchAgent definition,
restarts production, and verifies health and the expected built-asset digest. It never reconfigures
Serve; `serve-setup` is the explicit fail-closed networking operation.

Logging is owned by bounded application sinks, not unbounded LaunchAgent redirection or
`tmux pipe-pane ... cat >>`:

- daemon access and error sinks each rotate at 5 MiB with five backups (30 MiB maximum per sink,
  including the active file);
- each session sink rotates at 10 MiB with two backups (30 MiB maximum per session) and deletes
  closed-session logs after 30 days;
- each setup-run sink rotates at 5 MiB with two backups (15 MiB maximum per run); a daily/startup
  retention pass removes terminal run logs older than 30 days while always retaining the newest
  five runs per workspace;
- rotation/retention uses a state-dir lock, atomic rename, and directory fsync; active files are
  never removed; and
- a rejection key `(listener, reason, normalized remote identity)` logs its first event
  immediately, counts repeats, then emits at most one aggregate summary per 60-second window. The
  key table is LRU-bounded to 1,000 entries.

Acceptance is objective:

- install from each forbidden transient path fails before writing the plist; install from a fixture
  stable clone writes that exact root;
- deploy changes a known frontend asset digest, serves that digest after restart, and refuses to
  restart when `npm ci`, build, plist refresh, or health/digest verification fails;
- writing one byte beyond every configured rotation boundary produces exactly the documented file
  count/maximum size, and a fake-clock retention test preserves active/newest-five logs while
  removing eligible old logs;
- drive `ForcedRejectWebSocketHarness` continuously for 130 seconds with one rejection key: logs
  contain one immediate event plus one aggregate at 60 and 120 seconds, not one line per handshake;
  and
- Serve still targets only the remote gateway, owner configuration remains in the plist, and
  Funnel is reported off after deployment.

### 09 · Explicit workspace discovery, onboarding, and final cleanup

Workspace discovery is the union of:

1. `git worktree list --porcelain -z` for each configured repository; and
2. active operational registry rows, including rows whose recorded worktree is no longer present.

Depot never performs a broad filesystem scan for `.workspace/`, never walks arbitrary worktree-root
directories, and never bulk-initializes or bulk-registers historical worktrees.

The states are distinct:

- `unregistered`: a listed Git worktree has neither an active row nor `.workspace/`;
- `registry-only`: a listed Git worktree has an active row but no portable memory;
- `memory-unregistered`: a listed Git worktree has valid memory but no active row;
- `aligned`: listed worktree, active row, and memory identity agree;
- `missing-worktree`: an active row's recorded path is absent from the configured repository's Git
  worktree list; and
- conflict/invalid states name both identities/paths and block unsafe shortcuts.

Each state receives one explicit CLI/UI next action; none performs a bulk mutation. The
`# Depot terminal-first cockpit/` mock and the Textual app were removed in the 2026-07-22 repo
cleanup (cutover explicitly approved); the unrelated package-lock metadata change still awaits
resolution in its own commit.

Acceptance is objective:

- fixtures with two configured repositories, all five states, and decoy `.workspace/` directories
  elsewhere produce exact expected counts; filesystem-walk spies remain at zero;
- a registry row whose path exists on disk but is absent from `git worktree list` is
  `missing-worktree`, not `registry-only`;
- registration of valid existing memory preserves every semantic file byte-for-byte;
- no command/action creates `.workspace/` for more than the explicitly selected worktree; and
- reference search proves the mock is unused before removal, the lockfile is either intentionally
  regenerated or clean, and no Textual source is changed.

### 10 · Cross-process crash-recovery transactions

Restore the complete workspace-memory-v1 transaction contract for every multi-file semantic
operation:

1. discover and validate identity, then acquire the root/workspace `fcntl.flock`;
2. recover or reject an existing operation for the same workspace;
3. validate semantic input and optimistic `updated_at` under the lock;
4. render all after-images into global staging and fsync every staged file and containing directory;
5. write and fsync a journal containing operation ID, before/after SHA-256 hashes, target paths,
   and an explicit phase;
6. install immutable outputs and advance/fsync the journal after each boundary;
7. atomically replace `workspace.md` as the semantic commit point;
8. roll back pre-commit installed outputs only when their hashes still match the journal;
9. roll forward post-commit cleanup; and
10. on any unexpected target hash, return `recovery_conflict` and preserve journal, staging, and all
    conflicting material for inspection.

Recovery runs on startup and before the next mutation, is idempotent, and never deletes bytes it
cannot prove belong to the operation. Archive inventory holds the same workspace lock.

This package also:

- adds parent-directory fsync to `exclusive_write`;
- replaces project-registry's duplicate atomic writer with the one shared atomic-write primitive;
  and
- updates the Git common-directory `info/exclude` marker through the same atomic, locked,
  parent-fsynced discipline so concurrent worktrees preserve unrelated entries and create exactly
  one managed `.workspace/` marker.

Acceptance is objective:

- hard-fault injection at every staged-file, journal-phase, immutable-install, map-commit, and
  cleanup boundary recovers on a fresh process to byte-identical before-state or complete
  after-state—never an orphan record or half map;
- mutate a target externally before recovery: `recovery_conflict` is returned and journal, staging,
  prior, after, and external bytes all remain inspectable;
- two processes racing a stale checkpoint yield one commit and one `workspace_changed` with no
  partial files;
- an fsync spy observes the parent-directory fsync for `exclusive_write`, registry replacement,
  journal transitions, and `info/exclude` replacement; and
- concurrent exclude updates preserve all pre-existing lines and contain one managed marker, while
  concurrent registry writes use one helper and never produce truncated or duplicate YAML.

## Delivery order

1. Record the real-phone WSS identity-header evidence. Packages 02 and 07 remain blocked until it
   passes or ADR 0002 is amended.
2. Land 01 first; it establishes identity, creation compensation, and reservations.
3. Land 02 and 06 after their gates. Remote phone dogfooding remains disabled until 02 is verified.
4. Land 07 before judging phone UX; it closes stale-pane, retry, and event-pump behavior.
5. Land 08 before merging/deploying for daily use; it fixes the transient install, stale frontend,
   and unbounded log contract.
6. Land 03, 04, and 05 when their stated dependencies are present.
7. Land 09 only after its displayed recovery actions exist.
8. Land 10 as the final resilience layer. It is lower priority than the known security/runtime
   blockers but is not optional for claiming the workspace-memory transaction contract complete.

## Production acceptance walkthrough

Before cutover or native-app packaging, record evidence for all of the following on production:

1. Install from a stable clone; restart/reboot launchd; open the production URL from desktop and
   phone; prove the two-listener routing and configured-owner gate.
2. Create a fresh worktree from freshly fetched `origin/main`, initialize memory, run setup, and
   explicitly launch Claude and Codex sessions.
3. Open existing chats across at least two projects on desktop and phone without creating agents.
4. Put the phone to sleep, change networks, restart the daemon, and verify live sessions reattach
   while stale sessions disappear within the bounded retry contract.
5. Verify a non-owner cannot fetch the shell/API, open events, or attach/type to a terminal; verify
   the configured owner and desktop loopback paths separately.
6. Create a checkpoint, open a later chat, and recover orientation from `.workspace/`.
7. Exercise dirty Trash, confirm the warning, recover the state-dir memory snapshot, and recreate
   the workspace name.
8. Deploy a changed shell while a terminal is open; observe one intentional update prompt, zero
   automatic reloads, and zero automatic terminal launches.
9. Run `make check`; compare the suite's before/after process/resource snapshots and exercise every
   log rotation/retention bound.

Phone sleep/wake, network switching, mobile keyboard behavior, and the real Tailscale identity
header are manual evidence. Automated browser tests cover deterministic UI/retry contracts but do
not replace these observations.

## Out of scope

- Native desktop packaging, App Store distribution, or a cloud-hosted Depot daemon.
- Agent-to-agent inbox/messaging, automated handoffs, or provider harness replacement.
- Full content-addressed archive/restore/fork/promotion machinery.
- Textual deletion or broad UI redesign.
- Bulk conversion of historical worktrees into workspace memory.
- Any change to the settled workspace filesystem schema or Markdown templates.

## Status and next document action

This remains `draft`. All hardening-review resolutions are encoded, but packages 02 and 07 retain
one external dispatch gate: real phone-originated WSS evidence for the exact
`Tailscale-User-Login` behavior. No child sub-spec should be created and no implementation should
start from this document until that evidence is recorded and the draft is explicitly approved for
dispatch.
