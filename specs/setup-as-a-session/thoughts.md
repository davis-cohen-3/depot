# setup-as-a-session — thinking log

Append-only. Numbered entries; newest at the bottom of each thread.

## Brainstorm thread (2026-09-09, Davis + Claude, from audit D6)

1. CONSTRAINT — the audit's D6: `POST /api/worktrees` returns only after `setup_cmd` finishes
   (up to 600 s, buffered on purpose per the comment in `app.py`). A phone client times out; the
   worktree exists half set-up with nothing in the tree saying so.

2. RESEARCH — the stated harm is narrower than it reads. `create_worktree` runs inside
   `asyncio.to_thread`, and a client disconnect does not cancel that thread. Setup therefore
   runs to completion and the worktree becomes fully usable minutes later. What is lost is the
   *response*, not the work. D6 is an observability problem, not a corruption one.

3. CONSTRAINT (Davis, the actual daily pain) — the second-order effect the audit did not name.
   After the phone gives up, the natural move is to retry, and retry hits
   `if (project.worktree_root / name).exists(): raise HTTPException(409, "already exists")`. So
   the retry is rejected outright while setup is still in flight, with no way to tell whether it
   is progressing or wedged. That is worse than the timeout it follows.

4. INSIGHT — Depot already has the right substrate and does not use it here. Every other
   long-running command in the system runs in a tagged tmux session with an attachable pane,
   whose liveness the tree already renders. `setup_cmd` is the one long-running command that
   does not. That asymmetry is the design smell, more than the timeout is.

5. DECISION (Davis, 2026-09-09) — **setup runs as a tagged tmux session.** `POST /api/worktrees`
   returns as soon as `git worktree add` succeeds; `setup_cmd` is launched into a session the
   same way agents and dev servers are. Progress becomes real and attachable from the phone,
   and the existing pane-state, liveness, bridge, viewer and trash machinery carry it.
   - Rejected: **a persisted job row plus a `setting_up` worktree state.** Typed and precise with
     no rail noise, but the most new machinery, it needs its own crash-recovery story for a setup
     interrupted by a daemon restart, and setup output stays invisible unless separately captured.
     Its best idea — that the *worktree*, not just the session, should say it is not ready — is
     worth grafting in.
   - Rejected as the whole answer: **fix only the 409.** It addresses the retry (3) and nothing
     else; the phone still cannot create a worktree and watch it through.

6. RESEARCH — the costs, checked rather than assumed. Two that were quoted during the brainstorm
   turned out not to be real:
   - `_viewable` admits any session carrying `@depot_session_id` **and** `@depot_kind`, so a
     normally-tagged setup session is attachable with **no change to the terminal WS guard**.
   - Trash kills `manifest.sessions_for(project, worktree)` through `kill_owned_session`, so a
     setup session stored against that worktree is killed by the existing path — which is the
     wanted behaviour, since trashing mid-setup should stop setup.

7. CONSTRAINT — the real cost is schema, not hotspots. `SessionKind` is
   `Literal["agent", "terminal"]`, with `LAUNCH_KINDS`, `coerce_kind`, and a `store.py` validator
   that rejects anything else. A third kind touches store write-validation and the generated API
   contract, so `make contract-sync` and the web types come with it.

8. CONSTRAINT — hard ordering requirement. `reconcile` adopts any tagged session it does not
   know, writing a row with empty `project`/`worktree`. A setup session must therefore be
   written to the store **before** it is tagged and launched, or a daemon restart mid-setup
   adopts it as an orphan. This is a design constraint, not an implementation detail.

## Open questions for `grill-me`

- Does a setup session appear in the rail as a session, or is it hidden and surfaced only as a
  worktree-level "setting up" affordance? (5 and the grafted idea from the rejected option pull
  in different directions.)
- What replaces the 409 in (3) while setup is in flight — a typed conflict body naming the
  in-flight session, or does create become idempotent and return the existing one?
- What is a worktree whose setup **failed**? The session exits non-zero and the pane goes dead;
  does the worktree stay, get marked, or get rolled back?
- Does `setup_cmd` still get its 600 s cap once it is no longer holding a request open, or does
  the session simply live as long as it lives?
- Does the create response still carry the worktree, and if so with what readiness signal?
