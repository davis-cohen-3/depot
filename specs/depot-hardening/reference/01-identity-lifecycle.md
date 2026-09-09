---
status: superseded        # resolved design, no open decision
tier: T3
hotspots: [migrations]
---

# 01 · Identity lifecycle & boot reconciliation

> Part of the [workspace lifecycle hardening](./README.md) epic — read its **Shared context** and
> **Epic-level decisions** first; this sub-spec assumes them and does not repeat them.

## Goal
Make the workspace-identity guards fire only on real conflicts, never on ordinary operations. Four
reproduced critical/major defects share the same missing lifecycle; this task adds it. After this
task: trashing then recreating a name works, a daemon boots regardless of orphan tmux sessions, a
setup interrupted by a restart is recoverable, and concurrent `ensure_workspace` never throws a raw
`IntegrityError`.

## Approach (resolved — execute, don't re-decide)

**A. Retire identity on trash.** `store.trash_workspace_chats` (`store.py:569`) currently tombstones
`chats` and clears `archived_workspaces` but never touches `workspaces.retired_at`. Add the
`UPDATE workspaces SET retired_at = ? WHERE id = ?` write (the exact pattern already at
`store.py:359`) so the row leaves the partial unique indexes `live_workspace_pair` /
`live_workspace_path`. This alone unblocks recreate-after-trash, because those indexes are
`WHERE retired_at IS NULL`.

**B. Make recreate-after-trash surface cleanly.** In `app.py::create_workspace`'s `blocking()`, the
`manifest.ensure_workspace(...)` call can raise `ValueError` on a genuine live conflict — today it's
uncaught → opaque 500, *after* the worktree and `.workspace/` are already written. Wrap it and map
to `HTTPException(409, {"code": "workspace_conflict", ...})`. With (A) in place the post-trash case
no longer conflicts at all, but the guard must still fail cleanly for a truly-live duplicate rather
than 500 + a half-written worktree.

**C. Orphan-tolerant boot reconciliation.** `reconcile.py` adopts unknown tagged sessions as
`Chat(project="", workspace="", workspace_id=<tag>)`. `store.add_chat` then does
`INSERT OR IGNORE INTO workspaces (id, project="", name="", ...)` followed by a readback-by-id and
an identity-match check (`store.py:144-156`). The `INSERT OR IGNORE` silently no-ops on the *second*
orphan (the `("","")` pair is taken via `live_workspace_pair`), the readback-by-id returns `None`,
and it raises — crashing `lifespan` and, under launchd `KeepAlive`, respawning every ~10s forever.
Fix: **an orphan carries no meaningful `(project, name)`**, so `add_chat` must not register or
identity-check an empty-pair workspace row at all — record the chat with its tag's `workspace_id`
and skip the `workspaces` upsert/readback when `project`/`workspace` are empty. Non-empty
`add_chat` (the `launch.py` path, whose `workspace_id` is already ensured upstream via
`require_workspace_identity`) keeps a guarded path but must not depend on the
`INSERT-OR-IGNORE→readback→compare` idiom that failed here.

**D. Reconcile stuck setup runs at boot.** Nothing resets `setup_runs` rows; a daemon restart during
a `setup_cmd` leaves `status='running'` forever, which makes both `POST /api/chats` (`app.py:409`)
and `POST .../setup/retry` (`app.py:656`) return 409 permanently. Add a store method that, at boot,
marks every `running` row as a terminal `interrupted` (a new status value; `latest_setup_run`
consumers treat non-`succeeded` as retryable) and call it from `lifespan` alongside `reconcile()`.
No live-process check is possible across a restart — a `running` row at boot is by definition
orphaned.

**E. Atomic `ensure_workspace`.** Its check-then-insert (`store.py:243-316`) lacks the
`BEGIN IMMEDIATE` its siblings `replace_workspace_identity:333` / `relocate_workspace_identity:392`
use. Two writers both pass the conflict `SELECT`, both `INSERT`, and the loser gets a raw
`sqlite3.IntegrityError` (reproduced 23/30 under 8-way concurrency), uncaught by `create_workspace`.
Wrap the check-then-insert in `BEGIN IMMEDIATE`, and catch `IntegrityError` → the same clean
`ValueError` the method already raises, so the (B) handler maps it to 409.

## Task decomposition
1. `trash_workspace_chats` retires the `workspaces` row (`retired_at`) — deps: none
2. `create_workspace` maps `ensure_workspace` `ValueError` → 409; verify recreate-after-trash — deps: #1
3. Orphan adoption skips empty-pair workspace registration; `add_chat` readback no longer bricks — deps: none
4. Boot reconciliation of stuck `running` setup runs → `interrupted` — deps: none
5. `ensure_workspace` under `BEGIN IMMEDIATE` + `IntegrityError`→`ValueError` — deps: none

## Acceptance criteria (objective + testable; each mirrors a review reproduction)
- [ ] #1/#2: create `demo/thing` → trash → create `demo/thing` again → **201**, exactly one live
  `workspaces` row, the trashed one retired. (Today: unhandled `ValueError`/500 then a masking 409.)
- [ ] #3: boot with **two** orphan tagged sessions carrying **distinct** `@depot_workspace_id` → app
  starts, both adopted as chats with `project/workspace=""`. (Today: `ValueError`, startup aborts.)
- [ ] #3: boot with one orphan whose tag equals a real registered `workspace_id` → app starts.
- [ ] #4: a `setup_runs` row left `running`, then a fresh app on the same state dir → `POST /chats`
  and `.../setup/retry` both succeed (not 409). Row reads `interrupted`.
- [ ] #5: 8 concurrent `ensure_workspace` for one new `(project, name)` → exactly one succeeds, the
  rest raise clean `ValueError` (→409), **zero** raw `IntegrityError`.
- [ ] `make check` green; existing reconcile/store/app tests still pass.

## Out of scope
- Trash's git-preflight/warning and memory snapshot (task 04) — this task only adds the *retire*.
- The crash-recovery journal for `.workspace/` multi-file ops (task 07).
- Auth (task 02).

## Risk hotspots touched
- **migrations** → engage `reviewer-security`: the `interrupted` status and any reconcile write are
  additive/idempotent; retire can never hide a still-live tmux session (trash already kills sessions
  before tombstoning — preserve that ordering) nor orphan a worktree; orphan adoption must not
  resurrect a tombstoned chat into a PK conflict (the existing `known`-set guard at `reconcile.py:20`
  stays).

## Context pointers
- `src/depot/daemon/store.py` — `trash_workspace_chats:569`, `add_chat:139`, `ensure_workspace:243`,
  retire pattern `:359`, `setup_runs` methods `:422-472`, `_migrate:104`
- `src/depot/daemon/reconcile.py` — orphan adoption `:27-42`; `lifespan` calls it at `app.py:242`
- `src/depot/daemon/app.py` — `create_workspace:569`, launch 409 `:409`, setup retry 409 `:656`
- Test seams to mirror: `tests/test_daemon_reconcile.py::test_unknown_tagged_session_is_adopted`,
  `tests/test_daemon_store.py`, `tests/test_daemon_app.py::test_lifespan_reconciles_manifest_at_boot`

## Verification
- gate: `make check`
- `verify-before-done`: boot the dev daemon (`DEPOT_ENV=dev`, scratch `DEPOT_STATE_DIR`) against a
  tmux socket seeded with two orphan sessions and confirm it serves `/api/health`; run the
  create→trash→recreate sequence through `TestClient` and confirm 201.
