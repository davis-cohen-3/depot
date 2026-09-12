---
status: ready        # draft → ready → building → done | superseded  (see README.md)
tier: T2             # T0 | T1 | T2 | T3
hotspots: [terminal-ws, trash]
---

# Run `setup_cmd` as a tagged tmux session instead of inside the create request

Origin: D6 of the [2026-09-08 audit](./backend-audit-2026-09-08.md).

## Problem / Solution / User stories

- **Problem:** `POST /api/worktrees` returns only after `setup_cmd` finishes — up to 600 s. A
  phone client times out, and nothing anywhere says setup is still running. The work itself is
  not lost (the `asyncio.to_thread` call survives the disconnect), so this is an observability
  failure, not a corruption one.
- **Solution:** create returns as soon as `git worktree add` succeeds. `setup_cmd` runs in a
  tagged tmux session you can attach to and watch, on the same pattern dev apps already use —
  tagged, no store row, rendered on the worktree.
- **Key user stories:**
  1. As a phone user, I want create to return in seconds, so that a worktree creation is not a
     request I have to hope survives.
  2. As a phone user, I want to watch setup run, so that I can tell a slow `npm install` from a
     wedged one without SSHing to the Mac.
  3. As a phone user, I want a failed setup to keep its output, so that I can read the error and
     fix the cause instead of guessing.
  4. As an operator, I want a finished setup to leave nothing behind, so that the rail does not
     accumulate a dead row per worktree I ever created.
  5. As an operator, I want trashing a worktree mid-setup to work, so that a wedged setup is
     never the thing that blocks me from removing it.

## Approach & design

Setup follows the **dev-app pattern, not the Session pattern**: a tagged tmux session with **no
row in the store**, surfaced on the worktree beside `dev_app`. The general form of this choice is
[ADR 0005](../agent_docs/adr/0005-tagged-tmux-runs-that-are-not-sessions.md) — read it before
changing the shape here. This was chosen over modelling it
as a `Session` because a `Session` that self-reaps on success leaves its store row behind with
the tmux session gone, which `tree.py` renders `state="missing"` and only `reconcile` clears —
and reconcile is boot-only (D7, closed won't-fix). That would have manufactured a permanent
`missing` row on every worktree creation.

Key design decisions:

- **Data model:** none. No table, no column, no `SessionKind` value, no store row. Readiness is
  *derived* from tmux on each tree build:

  | tmux state | meaning |
  | --- | --- |
  | no setup session | ready (also covers a project with no `setup_cmd`) |
  | session live, pane alive | setting up |
  | session live, pane dead, `exit_status != 0` | setup failed |

  A pane dead with `exit_status == 0` is not a state: success kills its own session (below).

- **Interfaces / contracts:**
  - `tmux.SETUP_TAG = "@depot_setup"`, set to `f"{project}--{worktree}"`, mirroring `DEV_TAG`.
  - `tmux.setup_session_name(project, worktree) -> str` returning `setup-<project>--<worktree>`,
    mirroring `dev_session_name`.
  - `tmux.setup_session_live(socket, project, worktree) -> bool`, mirroring `dev_session_live`:
    a session occupying the reserved name counts as live even if untagged (a collision we cannot
    disprove).
  - `WorktreeNode` gains `setup: SetupRun | None`, mirroring `dev_app: DevApp | None`.
    `SetupRun` carries `session: str` and `state: Literal["running", "failed"]`. `None` means
    ready. Generated contract and web types are regenerated with `make contract-sync`.
  - `CreatedWorktree` gains `setup_session: str | None` — the session name to attach to, or
    `None` when the project has no `setup_cmd`. Mirrors `StartedDevApp` returning its session.

- **Integration points:**
  - `worktrees.create_worktree` keeps `add_worktree` and **stops running `setup_cmd`**. A new
    `worktrees.start_setup(socket, project, worktree_name, worktree_path)` launches the session.
    Splitting rather than adding a flag keeps the blocking path from silently surviving.
  - The create route calls `add_worktree` then `start_setup`, both still inside the existing
    `shared_state.worktree_lock(project.name, name)`, then publishes `tree_changed` as today.
  - `build_tree` reads setup state from the `pane_states` call it **already makes** — no extra
    tmux round-trip, and `exit_status` is already on `PaneState`; it is currently discarded.
  - `_viewable` gains a `SETUP_TAG` branch alongside the existing `DEV_TAG` one.
  - The trash route kills the setup session immediately before `force_remove_worktree`, beside
    the existing `sessions_for` loop.

- **Error & edge handling:**
  - The launched command is `timeout 600 <setup_cmd> && tmux kill-session`. `timeout` preserves
    today's `subprocess.run(timeout=600)` cap; a wedged setup exits 124 and lands in `failed`.
    The bare `tmux kill-session` targets its own session via `$TMUX`, so no socket is
    interpolated into the command string.
  - `setup_cmd` is a user-authored shell string from local config — the same trust level as
    `dev_cmd`, which `start_dev_server` already passes to `tmux.new_session` unquoted. This is
    not external input; do not add escaping that would break working scripts.
  - A project with no `setup_cmd` launches no session; create returns `setup_session: None` and
    the worktree is ready at once.
  - If `tmux.new_session` fails, the worktree has already been created. Do **not** roll it back
    (setup failure has never rolled back: `create_worktree` already returns `(False, …)` on a
    nonzero exit while `add_worktree` has succeeded); return the worktree with
    `setup_session: None` and log. A user sees a ready worktree that was not set up, which is
    the pre-existing failure mode, not a new one.
  - A failed setup is fixed by hand from its surviving dead pane. There is no retry endpoint.

- **Test seam & prior art:** test at the existing route and tree seams, not the tmux wrapper.
  Mirror `tests/test_dev_servers.py` throughout — it is the same pattern (tagged session, no
  store row, state derived from tmux) and already has the throwaway-socket fixtures. Route tests
  mirror `tests/test_daemon_app.py`; tree tests mirror `tests/test_daemon_tree.py`;
  the `_viewable` test mirrors `tests/test_daemon_term_ws.py`. Use a fast `setup_cmd` (e.g.
  `sleep 5` for running, `false` for failed, `true` for success) rather than a real install.

## Task decomposition

1. `tmux`: add `SETUP_TAG`, `setup_session_name`, `setup_session_live` — deps: none
2. `worktrees`: remove `setup_cmd` from `create_worktree`; add `start_setup` launching the
   wrapped, self-reaping command with `setup_env` — deps: #1
3. create route: return after `add_worktree` + `start_setup`; `CreatedWorktree.setup_session`;
   `make contract-sync` — deps: #2
4. `tree`: `SetupRun` + `WorktreeNode.setup` derived from the existing `pane_states` call;
   `make contract-sync` — deps: #1
5. `_viewable`: admit `SETUP_TAG` sessions — deps: #1
6. trash: kill the setup session before `force_remove_worktree` — deps: #1

Sequential. #4, #5 and #6 depend only on #1 and are independent of each other. #3 and #4 both
regenerate `web/src/api-schema.json` and `web/src/api-types.ts`; run `make contract-sync` after
whichever lands second rather than reconciling two generated diffs by hand.

## Acceptance criteria

- [ ] #1: `setup_session_name("depot", "feature") == "setup-depot--feature"`;
      `setup_session_live` is true for an untagged session squatting the reserved name
- [ ] #2: `create_worktree` no longer runs `setup_cmd` — assert by side effect, not by clock:
      with `setup_cmd` of `touch ran-setup`, the file does **not** exist when `create_worktree`
      returns. (Do not assert an elapsed-time bound: `add_worktree` fetches origin with a 60 s
      timeout, so any threshold is arbitrary and turns into a load-sensitive flake.)
      `start_setup` creates a session tagged `SETUP_TAG`
- [ ] #2: a `setup_cmd` that exits 0 leaves **no** session (self-reaped); one that exits
      nonzero leaves a session with a dead pane carrying that exit status
- [ ] #3: `POST /api/worktrees` returns 201 with `setup_session` naming the live session; with
      no `setup_cmd` configured it returns `setup_session: null`
- [ ] #4: `/api/tree` reports `setup.state == "running"` while live, `"failed"` after a nonzero
      exit, and `setup == null` once reaped or when never configured
- [ ] #5: `/ws/term/setup-<project>--<worktree>` attaches; an untagged session of another name
      is still refused
- [ ] #6: trashing a worktree with a live setup session succeeds, and the session is gone
      afterwards
- [ ] `make check` passes, including `contract-check` with no drift

## Out of scope

- **A setup re-run endpoint.** Setup remains create-only. The scripts are written idempotently
  (guarded `if [ ! -f ]` branches) so a re-run endpoint was tempting, but it widens D6 into a
  feature and needs its own concurrency rule. A failed setup is fixed by hand.
- **Rolling a worktree back when setup fails.** Today's behaviour — the worktree stays — is
  preserved deliberately. Rejected as alternatives: trash-and-recreate, which routes an
  `npm install` hiccup through the one destructive path; and removing the worktree on failure,
  which discards a checkout you may want.
- **Changing the 409 on create.** Once create returns in seconds there is no timeout and so no
  retry storm; a request for a worktree that genuinely exists should still 409. It deserves a
  message naming the in-flight setup, but that is cosmetic, not the fix.
- **Streaming setup output over HTTP.** The pane *is* the stream; attach to it.
- **Auto-opening the setup pane on worktree selection.** desktop-flow 01 opens
  `WorktreeNode.sessions`, and setup is deliberately not one. Revisit only if watching a create
  proves awkward in use.
- **D7 / periodic reconciliation.** Closed won't-fix; this design is specifically shaped to not
  need it.

## Risk hotspots touched

- **terminal-ws** (`_viewable`, `/ws/term`) → the guard decides what may be attached at all.
  The new branch must admit **only** sessions carrying `SETUP_TAG`, and must not weaken the
  existing `session_id`+`kind` / `legacy_id` / `DEV_TAG` conditions. Engage
  `reviewer-security`: confirm no untagged or foreign-named session becomes attachable.
- **trash** (`daemon/app.py` trash route) → the one destructive path. The setup kill goes
  **before** `force_remove_worktree`, for the reason the existing comment already states:
  nothing may be writing into a directory git is deleting. Do not reorder the existing steps
  (guards → `archive_cmd` → kill sessions → force-remove → delete rows), and do not make the
  setup kill able to abort the trash — only the hook may abort.

## Context pointers

- `src/depot/daemon/dev_servers.py` — `start_dev_server` is the pattern to mirror for #2
- `src/depot/daemon/tmux.py` — `dev_session_name` / `dev_session_live` / `DEV_TAG` for #1;
  `new_session` takes the command as one shell string
- `src/depot/worktrees.py` — `create_worktree` (the `setup_cmd` block to remove) and `setup_env`
- `src/depot/daemon/app.py` — the create route, `_viewable`, the trash route
- `src/depot/daemon/tree.py` — `WorktreeNode`, `DevApp`, and the `pane_states` call that already
  fetches `exit_status`
- `tests/test_dev_servers.py` — the closest prior art; mirror its fixtures

## Verification

- gate: `make check` (all six tasks; `contract-check` must show no drift after the two
  `contract-sync` runs)
- manual (`verify-before-done`, on the dev daemon): with a project whose `setup_cmd` is
  `sleep 30`, create a worktree and confirm the response returns in seconds carrying
  `setup_session`; attach to that session from the phone and watch it; confirm the session
  disappears on success. Repeat with a `setup_cmd` of `false` and confirm the worktree reports
  `setup.state == "failed"` with the dead pane still attachable. Finally, create one with
  `sleep 30` and trash it mid-setup; confirm the trash succeeds and the session is gone.

## Resolved decisions

Settled during planning. Do **not** re-litigate; each records what it beat.

- Setup is **create-only**, never re-runnable. Beat a first-class `POST .../setup` endpoint
  (widens D6 into a feature, needs its own concurrency rule) and "shape it so a re-run is
  additive later".
- A failed setup is **fixed by hand** from its surviving dead pane — no retry, no rollback. Beat
  trash-and-recreate and rolling the worktree back, both above.
- The **600 s cap survives** as `timeout 600` in the launched command. Beat dropping the cap
  (matches the dev-server precedent, but then nothing separates hung from slow) and a
  per-project `setup_timeout` (config surface for a number never tuned).
- The session **self-reaps on exit 0**. Beat reaping during `build_tree`, which would make
  `/api/tree` a write path — the same objection that closed audit D7.
- Setup is **not a `Session`**: no `SessionKind` value, no store row, no glossary amendment.
  This was specced the other way first and it was disqualifying — a `Session` that self-reaps
  leaves its store row with the tmux session gone, which the tree renders `missing` and only
  `reconcile` clears; since D7 is closed won't-fix, that manufactures a stale row on every
  worktree creation. Beat also: closing the row from the launched shell string (a SQLite write
  in a shell string is a worse seam than the reaping), never self-reaping and filtering
  successful sessions out of the tree (tmux sessions and open rows accumulate invisibly), and
  reopening D7 with this as the forcing case. Generalised as
  [ADR 0005](../agent_docs/adr/0005-tagged-tmux-runs-that-are-not-sessions.md).
- Create **returns the setup session name** so a client attaches without refetching the tree.
  Beat leaving the response untouched, and adding a readiness field duplicating what the tree
  owns.
- Trash **kills** the setup session rather than refusing like a live dev app. Beat blocking with
  a `409 setup_running` (a wedged setup would then block the one path you would use to escape
  it) and blocking with a force override (a second destructive entry point into a hotspot).

Two premises corrected during planning, recorded because they are load-bearing:

- **No setup script runs git.** `add_worktree` does the `git fetch origin --prune` and branches
  from `origin/main` *before* `setup_cmd`, so a worktree is git-correct the moment create
  returns and only its runnability is outstanding.
- **The audit's harm was mis-stated.** `create_worktree` runs in `asyncio.to_thread` and a client
  disconnect does not cancel it, so setup completes and the worktree becomes usable. What is
  lost is the response, not the work.
