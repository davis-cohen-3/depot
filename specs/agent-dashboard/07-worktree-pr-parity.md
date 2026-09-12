---
status: superseded
tier: T3
hotspots: [destructive-trash]
---

# 07 · Worktree lifecycle + PR parity (create · archive/unarchive · trash · PR)

> Part of the [agent-dashboard epic](./README.md). **Depends on [04](./04-web-shell.md).**
> May run in parallel with 05/06 and 08. Vocabulary note: **workspace** is the API/UI noun for a
> git **worktree**; they name the same thing. tmux/git identity always binds to the worktree.

## Goal
Everything the Textual dashboard does for worktrees and PRs, from the web shell: create (with setup
script + harness travel), **archive/unarchive** (non-destructive set-aside), **trash** (destructive
delete), PR create, PR status.

## Model — archive vs trash (correction, 2026-07-12)
The original spec conflated "archive" with worktree removal. Decision: **archive ≠ delete.**
- **Archive** is a non-destructive *set-aside*: mark a workspace archived; the worktree stays on
  disk and its chats stay in the manifest. **Reversible** via unarchive. It runs **no script** and
  touches **no tmux session** — a pure status. Archived workspaces render dimmed + sorted to the
  bottom of the tree with an unarchive affordance (not hidden — unarchive must stay discoverable).
  Archive/unarchive are **idempotent** (archive an already-archived = no-op; unarchive a
  non-archived = no-op).
- **Trash** is the destructive delete (what the old spec called "archive"). Ordered, off-loop,
  fail-safe (details in Approach). Mandatory confirm dialog (mirror the TUI's ConfirmScreen).

`archive_cmd` keeps its name and its existing meaning — the pre-**trash** save hook that runs
immediately before `git worktree remove --force` — and therefore fires at **trash** time, not at
archive time. Do not rename it (churns the machine-local registry).

## Persistence
Workspaces are git-discovered and unpersisted, so archived-state needs storage: a new SQLite table
`archived_workspaces(project TEXT, workspace TEXT, archived_at TEXT, UNIQUE(project, workspace))`.
Archive = `INSERT OR IGNORE`; unarchive = `DELETE`. Trash is a **tombstone, not a purge**: the
`chats` table gains a `trashed_at TEXT` column (additive migration — guard with `PRAGMA table_info`
+ `ALTER TABLE ADD COLUMN`, since the store uses bare `CREATE TABLE IF NOT EXISTS` and prod state
already exists); trash stamps it and the child tables (`transitions`/`notified`/`pending_seeds`)
are **retained** as the audit trail. Every chat read that feeds the shell (`open_chats`, `/api/tree`,
`reconcile`) filters `trashed_at IS NULL`, so tombstoned chats vanish from the UI without losing
history.

## Approach (resolved at the epic level)
`worktrees.py`/`pr_status.py` survive as the implementation; the daemon wraps them. All new POSTs
ride the existing `OriginHostGuard`. Corrections while porting:

**Create** — the worktree exists *before* setup runs, so the request need not block on setup:
- `git worktree add` runs synchronously via `asyncio.to_thread` (fast). On success the worktree is
  real on disk and the handler returns **201** with the created workspace immediately.
- The `setup_cmd` run then streams to the UI via `asyncio.create_subprocess_shell` driven on the
  loop (the repo's `servers.py` idiom), emitting `{"type":"setup_output", project, worktree, line}`
  frames per line, then a terminal `{"type":"setup_done"|"setup_failed", …}` frame + `tree_changed`.
  These frames ride the **lossy** events bus (256-slot, drops on full) — **acceptable**: setup logs
  are best-effort, and the *authoritative* signal that the workspace exists is that it is
  git-discovered in `/api/tree` after the 201 (never carried on the bus). Setup status is advisory.
- The harness-travel env contract (`DEPOT_ROOT_PATH=project.repo`, `DEPOT_WORKSPACE_NAME`,
  `cwd=target`) is preserved verbatim — that is what puts `.claude/` in the new worktree.
- **Branch-name validator (allowlist, not denylist — security):** accept only if
  `git check-ref-format --branch <name>` passes AND the derived dir segment `name.split('/')[-1]`
  matches `^[A-Za-z0-9._-]+$`, is neither `.` nor `..`, and `worktree_root/<segment>` resolves to a
  direct child of `worktree_root`; reject leading `-`, empty, control/unicode. Tests must cover
  `foo/..`, `x/.`, newline, unicode, `--flag`, and the `feat/x` vs `fix/x` dir-collision (guarded by
  `target.exists()` today — the validator contract states it).

**Archive / unarchive** — pure status writes to `archived_workspaces` + `tree_changed`. `/api/tree`
workspace dicts (both the live and `missing:true` branches, `app.py:113-138`) gain `archived: bool`;
an archived row that matches **neither** a live worktree nor an open chat still renders as a stub row
*within a running session* so unarchive stays reachable. The temporal split resolves the apparent
render-vs-prune tension: **create clears any pre-existing archived row for the reused name**, and
**boot reconcile** (`reconcile.py`) is the startup GC that prunes archived rows whose worktree is
absent *and* which have no open chats (genuinely-gone — can't be unarchived, must not haunt a
re-created same name). So: render the stub live, GC it at next boot.

**Trash** — destructive; runs entirely in one `asyncio.to_thread`, under a per-`(project,worktree)`
in-process lock (below), in this fail-safe order:
1. Resolve the target **only** via `worktrees.discover(project)` exact-`.name` match — never build a
   path from raw request input; 404 if not found (except the `missing:true` path, below).
2. **Dev-server guard (fail-safe):** if a live dev session for this worktree exists → **409** +
   the session name (stop it first). Detect via the `@depot_dev` **tag** on the session named by a
   **shared** `tmux.dev_session_name(project, worktree)` helper + `DEV_TAG` constant that 07 defines
   in `daemon/tmux.py`; task 08 **must import** them when it *creates* dev sessions (08 builds after
   07 for this symbol — see 08's note). The guard is the shared constant **plus fail-safe**: if
   detection is uncertain, **block**. Re-check liveness immediately before step 5 (TOCTOU).
3. Run `archive_cmd` (shell=True, timeout). **Both** a nonzero exit **and** `TimeoutExpired` count
   as failure → **abort before removal**, return the error (today `remove_worktree` discards this rc
   — the hotspot).
4. `git worktree remove --force`. If it fails → **abort**; do NOT kill sessions or tombstone chats.
5. Guarded-kill the worktree's chat sessions (read `@depot_chat_id`, kill only if it matches — mirror
   the `close` handler), **then** tombstone: `store.trash_workspace_chats(project, worktree)` stamps
   `trashed_at` on every chat for the pair (child rows retained for audit) and clears any
   `archived_workspaces` row, in one transaction. Kill-before-mark so a crash leaves a dead session
   (reconcile heals) rather than an untracked orphan; the DB write is the last step.
- `remove_worktree` gains the abort-on-`archive_cmd`-failure guard; new store methods:
  `chats_for(project, worktree)` and `trash_workspace_chats(project, worktree)` (the task-02 `chats`
  table already carries `project` + `workspace` columns to filter on — no schema change beyond
  `trashed_at`).
- **`missing:true` workspace** (worktree gone, chats linger): trash does chat-only cleanup
  (kill sessions + `trash_workspace_chats`, no worktree remove); archive/unarchive allowed (status
  only); PR ops rejected (404 — no cwd).

**Concurrency** — a per-`(project,worktree)` `asyncio.Lock` serializes create/archive/unarchive/trash
**and 05's `POST /api/chats` launch** for the same target (07 extends the launch handler to take it).
This is what makes "a chat launched mid-trash is still killed" actually hold: a launch cannot commit
a new session/row while trash holds the lock, so it can't slip a session past the guarded-kill and
then be hidden from `reconcile` by its own `trashed_at` stamp. Trash still re-scans the worktree's
sessions *after* acquiring the lock and *before* `--force` (TOCTOU + belt-and-suspenders). The
**create** lock releases at the 201 (before the best-effort setup stream); a trash racing an
in-flight setup at worst makes that setup fail harmlessly — the worktree was created under the lock,
and trash re-resolves via `discover()` under its own lock.

**PR** — non-interactive. `pr_status.create_pr(worktree_path, title, body) -> (bool, str)`:
`GH_PROMPT_DISABLED=1`, explicit timeout, push the branch to origin if it has no upstream, then
`gh pr create --title=<t> --body-file -` (body on stdin — no leading-`-`/argv-length issue), argv
(no shell). Failure (no commits, PR already exists, no remote, detached HEAD) → `(False, stderr)`
mapped to a 4xx/502 with the gh message surfaced. **PR status** ports `pr_status.pr_status` behind a
**separate lazy `GET .../pr`** endpoint (thread-offload, best-effort `—`) — never inlined into the
sync `tree()` handler. PR ops on a `missing:true` workspace → 404.

## Task decomposition
1. `POST /api/workspaces` (git-add sync → 201 → streamed setup) + allowlist branch-name validator.
2. `POST .../archive` + `POST .../unarchive` — `archived_workspaces` table, tree `archived` field
   (live + missing + orphan-stub join), create-clears-stale-row, boot-reconcile prune. Deps: #1.
3. `POST .../trash` (confirmed): lock → discover-resolve → dev-guard 409 → archive-abort-on-fail →
   `--force`-abort-on-fail → guarded-kill → `trash_workspace_chats` (tombstone); `missing` =
   chat-only. Deps: #1.
4. `POST .../pr` (form → `create_pr`) + `GET .../pr` status; both 404 on missing. Deps: #1.
5. UI: new-workspace flow (project → branch name); archive/unarchive toggle (dimmed + bottom-sorted);
   trash with confirm; PR-create form + `#N open` badge; **on trash and on a chat's session death,
   close that session's pane via `usePanes.close`**. Deps: #1–#4.

## Acceptance criteria
- [ ] Creating a melting-v2 workspace runs `make setup` + `scripts/harness/install.sh` (harness travel
      proven — `.claude/` present in the new worktree) with output streamed to the UI; the POST
      returns as soon as the worktree exists on disk (not after setup).
- [ ] Archive marks a workspace archived (dimmed + bottom-sorted, retained on disk, chats retained
      in the manifest); unarchive restores it; both are idempotent. No worktree removed, no chats
      closed by either.
- [ ] Trash requires an explicit confirm; runs `archive_cmd` (aborts the removal on nonzero exit OR
      timeout) then force-removes; the worktree's chat sessions are killed and its chats tombstoned
      (`trashed_at` set, rows + child history retained, filtered from the tree); a live dev server
      blocks trash with 409. No orphaned tmux sessions after trash — including a chat launched during
      the trash.
- [ ] Trash of a `missing:true` workspace kills its chat sessions + tombstones its chats with **no**
      worktree remove; archive/unarchive of it is status-only; PR ops on it return 404.
- [ ] Branch-name validator rejects empty / leading-`-` / `foo/..` / `x/.` / control-char / non-git
      -ref names — tests prove it.
- [ ] PR: `create_pr` argv construction + `(ok,msg)` mapping is unit-tested with `gh` stubbed (runs
      in the gate); a live PR created from the form on a throwaway branch exists on GitHub and the
      tree shows `#N open` (verify-before-done, env permitting — see Verification).
- [ ] `make check` green.

## Out of scope
Dev-server lifecycle itself (08) — trash only **detects + blocks** on a live dev session, never
stops it (but 07 owns the shared `dev_session_name`/`DEV_TAG` convention 08 will import). Diff
review (09); inbound issue → workspace (fast-follow). Purging tombstoned chats (a retention/GC policy
for `trashed_at` rows) is a named fast-follow — v1 keeps them for the audit trail.

## Context pointers
- `src/depot/worktrees.py`, `src/depot/pr_status.py` — ported, not rewritten (`remove_worktree`
  gains abort-on-archive-failure; `pr_status` gains `create_pr`).
- `src/depot/daemon/{app,store,tmux,events,reconcile}.py` — route/table/tag/stream/prune points.
- `scripts/harness/install.sh` + `projects/*/setup.sh` — the travel mechanism create must preserve.

## Verification
Gate + a real **create → archive → unarchive → PR → trash** cycle on a throwaway branch
(verify-before-done): harness `.claude/` present after create; traversal-attempt curls
(`foo/..`, `x/.`, control chars) rejected; a stand-in `@depot_dev`-tagged `dev_session_name(...)`
session proves trash-blocks-on-dev (409); a chat launched mid-trash is still killed (no orphan). The
**live** PR create needs authenticated `gh` + a pushable remote on the throwaway project — if the
verify environment lacks them, the PR-construction unit test (gate) stands and the live PR check is
documented as manually-gated. `reviewer-security` on the trash path (branch validator ·
archive-fail-abort · `--force` · guarded-kill · tombstone · dev-guard/TOCTOU · launch-lock) before
ship.
