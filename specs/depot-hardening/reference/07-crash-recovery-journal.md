---
status: superseded        # design specified in v1 design.md; larger + lowest priority (deferrable)
tier: T3
hotspots: [migrations]
---

# 07 · Crash-recovery journal for `.workspace/` multi-file ops

> Part of the [workspace lifecycle hardening](./README.md) epic — read its **Shared context** and
> **Epic-level decisions** first. Depends on **task 01**. **Larger and deferrable:** this closes a
> design-vs-code divergence (REQ-005), not a normal-flow data-loss bug — it can ship after the
> critical blockers or become its own epic.

## Goal
A hard crash (SIGKILL/power loss) between the staged writes of a multi-file workspace operation is
recoverable and never leaves a half-committed semantic state. Today `service.checkpoint` only has an
in-process `try/except` that unlinks the record on a Python exception (`service.py:298`); a crash
between the record write and the `workspace.md` commit leaves an orphaned immutable record with
nothing to reconcile it. `grep` for `journal|recover|rollback` across `workspace/` returns nothing —
the entire "Cross-process transaction contract" in the v1 design is unimplemented.

## Approach (design already specified — implement it)
Implement the transaction contract from
[`specs/workspace-memory-v1/design.md`](../workspace-memory-v1/design.md) §"Cross-process transaction
contract": stage after-images under `<state-dir>/workspace-operations/`, fsync files+dirs, write a
journal (op id, before/after hashes, target paths, phase), install immutable records, then atomically
replace `workspace.md` as the commit point; on next command/boot, roll back pre-commit outputs whose
hashes still match, roll forward post-commit cleanup, and surface `recovery_conflict` on unexpected
external edits. Single-file exclusive creates keep `O_EXCL`/atomic-rename under the lock. Also close
the smaller durability gaps in the same pass: `transactions.exclusive_write` never fsyncs the parent
directory (unlike `atomic_write`), and `project_registry._atomic_write` duplicates `atomic_write`
minus the dir-fsync.

## Task decomposition
1. Journal + staging scaffolding under the state dir (write/read/fsync) — deps: 01
2. Route `checkpoint` (and other multi-file ops) through stage→journal→commit — deps: #1
3. Recovery on startup/next-command: roll-back / roll-forward / `recovery_conflict` — deps: #2
4. Parent-dir fsync in `exclusive_write`; de-dup `project_registry._atomic_write` — deps: none

## Acceptance criteria
- [ ] a fault injected **between** the record write and the map commit, then a fresh
  service/boot, leaves a consistent workspace: either the checkpoint fully applied or fully rolled
  back — never an orphaned record. This is the REQ-005 test that has no coverage today.
- [ ] `exclusive_write` fsyncs the parent dir; one atomic-YAML-write helper, not two.
- [ ] existing same-process rollback tests still pass; `make check` green.

## Out of scope
- Archive/restore/fork/promotion (separate; see epic Out of scope).
- Reworking the SQLite-side transactions (task 01 handles `BEGIN IMMEDIATE` there).

## Risk hotspots touched
- **migrations / durable-state** → engage `reviewer-security`: recovery must be idempotent and must
  never delete material it didn't stage; `recovery_conflict` must preserve everything for manual
  inspection (per the design).

## Context pointers
- `src/depot/workspace/{transactions.py, service.py}` — the write path to wrap
- `specs/workspace-memory-v1/design.md` §"Cross-process transaction contract" — the spec to implement
- Test seam: `tests/test_workspace_service.py` (extend beyond same-process injected exceptions to a
  real fault-then-recover)

## Verification
- gate: `make check`
- `verify-before-done`: kill a process (or inject a hard fault) between staged writes and confirm the
  next command recovers to a consistent state.
