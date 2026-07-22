# Epic: workspace lifecycle hardening

**Why:** the [PR #20 review](https://github.com/davis-cohen-3/depot/pull/20) surfaced a cluster of
confirmed, reproduced defects that share **one root cause**: the workspace-memory work added strict
identity-integrity *checks* to `store.py` (the `expected_updated_at` concurrency, the identity-match
assertions, the partial unique indexes) but never built the identity *lifecycle* those checks imply
— no retire-on-trash, no boot reconciliation of stuck operational state, no crash-recovery, no heal
path for an orphan. So guards written to catch programming bugs fire on **ordinary** operations:
trash-then-recreate, restart-mid-setup, two writers, an agent writing a `##` into a status field.
Each leaves the system in a state with no API-level recovery.

This epic completes the lifecycle and closes the security hole the same review found. It's a T3
because it spans a schema/state migration, an auth change (hotspot), a storage-format change, a
React data-flow fix, and a concurrency fix — too much for one build run, and several pieces must
land in order.

> Every defect below was **reproduced live** during review against isolated scratch state (never
> prod). Where a task cites `file:line`, that line is the confirmed site.

## Provenance — the confirmed findings this epic closes
| Review finding | Severity | Reproduced | Closed by task |
|---|---|---|---|
| `workspace.md` bricked by ordinary Markdown (`##`) in any free-text field | critical | yes | 03 |
| Trash destroys uncommitted work + memory, keeps no snapshot, no warning | critical | yes | 04 |
| `POST /api/projects` → arbitrary shell exec; daemon has no auth | critical | yes | 02 |
| Daemon won't boot when tmux has ≥2 orphan tagged sessions | critical | yes | 01 |
| Trash never retires identity → recreating the same name permanently 500s | critical | yes | 01 |
| Restart mid-`setup_cmd` → workspace stuck `running` forever (launch+retry 409) | critical | yes | 01 |
| `ensure_workspace` check-then-insert not atomic → raw `IntegrityError` | major | yes (23/30) | 01 |
| `_stream_setup` does blocking file/store IO on the event loop | major | read | 06 |
| Frontend: stale form/fetch writes to the wrong workspace; double-submit | major | traced | 05 |
| Minors: `doctor` ignores `DEPOT_CONFIG_PATH`; test fixture leaks 35k tmux sockets; PWA claim | minor | yes | 06 |
| REQ-005 crash-recovery journal specified in design, never implemented | major | read | 07 |

## Shared context (linked ONCE here; sub-specs point back, never restate)
- [`agent_docs/adr/0001-separate-workspace-memory-from-operational-state.md`](../../agent_docs/adr/0001-separate-workspace-memory-from-operational-state.md) — the durable-vs-operational boundary this epic must preserve
- [`specs/workspace-memory-v1/design.md`](../workspace-memory-v1/design.md) — the v1 design; §"Cross-process transaction contract" and §"Archive, Reopen, Restore, Fork, and Trash" are the contracts tasks 07 and 04 must honor
- `src/depot/daemon/store.py` — SQLite manifest; `workspaces` unique indexes (`live_workspace_pair`, `live_workspace_path`), `retired_at` already written by `replace_workspace_identity:359`, `setup_runs` table
- `src/depot/daemon/reconcile.py` — boot reconciliation; `add_chat` orphan-adoption path
- `src/depot/daemon/app.py` — HTTP+WS API; `create_workspace`, `trash_workspace`, `_stream_setup`, `OriginHostGuard` wiring
- `src/depot/daemon/middleware.py` — `OriginHostGuard` (the only network gate today)
- `src/depot/workspace/{codec,service,transactions}.py` — `.workspace/` filesystem contract
- `scripts/serve-setup.sh` — Tailscale Serve exposure (funnel forbidden, asserted off)

## Tasks (ordered; each is ONE build run)
| #  | Sub-spec | Deps | Hotspots | Status |
|----|----------|------|----------|--------|
| 01 | [Identity lifecycle & boot reconciliation](./01-identity-lifecycle.md) | — | migrations | ready |
| 02 | [Secure the network surface](./02-secure-network-surface.md) | — | **auth** | ready |
| 03 | [`workspace.md` durability](./03-workspace-md-durability.md) | — | — | ready |
| 04 | [Trash data-safety](./04-trash-data-safety.md) | 01 | — | ready |
| 05 | [Frontend data-integrity](./05-frontend-data-integrity.md) | — | — | ready |
| 06 | [Async fix & housekeeping](./06-async-and-housekeeping.md) | — | — | ready |
| 07 | [Crash-recovery journal](./07-crash-recovery-journal.md) | 01 | migrations | ready — lowest priority, deferrable |

## Sequencing & integration
Executes as separate build runs, one per sub-spec, each in its own worktree/branch/PR.
**01 first** — it is foundational (retire semantics unblock 04, and its store changes touch the
same file as 02/07). 02, 03, 05, 06 are mutually independent and can run in parallel once 01 lands.
04 needs 01's retire path. 07 is the largest and is **optional for closing the critical
blockers** — it addresses the design-vs-code divergence (REQ-005), not a normal-flow data-loss bug,
so it may be split into its own epic or deferred without leaving a critical open.

## Epic-level decisions (settled; sub-specs inherit, don't re-litigate)
- **Retire ≠ archive.** Trash *retires* the identity (`workspaces.retired_at`, freeing the partial
  unique indexes); the reversible set-aside "archive" is untouched. This is the fix for the
  name-poisoning bug and reuses the exact `UPDATE workspaces SET retired_at` pattern already at
  `store.py:359`.
- **Conventions hold.** `from __future__ import annotations` + full type hints; frozen dataclasses
  for value objects; fallible **sync** ops return `(bool, str)`, async lets exceptions bubble;
  the Textual UI (`src/depot/app.py`, `src/depot/screens/`) stays FROZEN.
- **Migrations are additive + forward-only + idempotent**, matching the existing `Store._migrate`
  pattern; the author's prod DB already carries this branch's schema (verified), so no destructive
  migration is in scope.
- **The daemon binds `127.0.0.1` only.** Nothing in this epic changes the bind or touches Tailscale
  Funnel (which stays forbidden and asserted-off).

## Resolved decisions (settled — sub-specs inherit; the two durable ones are ADRs)
The three forks that gated `ready` are decided:

- **D1 — Phone-access auth** → **Tailscale identity, fail closed**
  ([ADR 0002](../../agent_docs/adr/0002-tailscale-identity-daemon-auth.md)). The daemon allowlists
  only the owner's tailnet login and denies anything without it; localhost stays open on the OS-user
  boundary. Independently of auth, the `setup_cmd`/`dev_cmd`/`archive_cmd` fields come out of the
  `POST /api/projects` body — never network-writable (task 02, Part A).
- **D2 — `workspace.md` storage model** → **parser tolerance, opaque section bodies**
  ([ADR 0003](../../agent_docs/adr/0003-workspace-md-opaque-section-bodies.md)), plus a mandatory
  `parse(render(x))` round-trip self-check before every write (task 03).
- **D3 — snapshot-on-trash** → **warn on dirty git + copy `.workspace/` aside** before `--force`;
  the full SHA-256 archive/restore manifest is deferred (task 04).

## Out of scope
- **Desktop-app packaging** (Tauri/Electron/menubar) — a separate feature; the user wants the fixes
  *first*. This epic keeps the current daemon + web shell and secures them; it does not repackage.
- **Full archive/restore/fork/promotion** machinery from the v1 design beyond the minimal
  snapshot-aside in D3.
- The latent `archived_workspaces`-table vs `workspaces.set_aside_at` duplicate-source-of-truth
  smell — flagged for investigation, not fixed here unless it blocks a task.
- The pre-existing `MarkdownPane` `dangerouslySetInnerHTML` (safe today via `markdown-it`
  `html:false`; untouched by PR #20).

## Risk hotspots
- **02 → auth** (engage `reviewer-security`): fail-closed identity check; the cmd-field removal
  actually closes the RCE; no bypass via header spoofing a non-browser client can perform.
- **01, 07 → migrations** (engage `reviewer-security`): additive/idempotent; no data loss on the
  author's live DB; retire semantics can't hide a live session or orphan a worktree.

## Verification (epic-level)
- gate: `make check` green on every sub-spec's branch.
- Each critical finding gets a **regression test that fails on `main`/PR-20 and passes after** —
  reproductions already exist from the review (create→trash→recreate, restart-mid-setup, two orphan
  sessions, `##`-in-objective, two-writer `ensure_workspace`).
- `verify-before-done` per sub-spec: actually boot the daemon / run the CLI and exercise the fixed
  path, don't just green the gate.

## Binding a build run to a sub-spec
Each run points at its sub-spec, not this index:
`echo specs/workspace-lifecycle-hardening/01-identity-lifecycle.md > .claude/active-spec`.
