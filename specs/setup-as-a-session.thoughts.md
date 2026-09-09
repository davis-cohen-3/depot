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

5. DECISION (Davis, 2026-09-09) — **setup runs as a tagged tmux session.** *(Session-kind half
   superseded by 16; the tagged-session core stands.)* `POST /api/worktrees`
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

7. CONSTRAINT — *(withdrawn by 16 — the dev-app pattern needs no `SessionKind` change.)*
   The real cost is schema, not hotspots. `SessionKind` is
   `Literal["agent", "terminal"]`, with `LAUNCH_KINDS`, `coerce_kind`, and a `store.py` validator
   that rejects anything else. A third kind touches store write-validation and the generated API
   contract, so `make contract-sync` and the web types come with it.

8. CONSTRAINT — *(dissolved by 16 — a non-Session tag is never adopted by `reconcile`.)*
   Hard ordering requirement. `reconcile` adopts any tagged session it does not
   know, writing a row with empty `project`/`worktree`. A setup session must therefore be
   written to the store **before** it is tagged and launched, or a daemon restart mid-setup
   adopts it as an orphan. This is a design constraint, not an implementation detail.

## Open questions raised by the brainstorm (all closed in the grilling thread)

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

## Grilling thread (2026-09-09, Davis + Claude)

9. RESEARCH — corrects entry 1's framing twice over. **No setup script runs git at all**
   (`grep "git " projects/*/setup.sh` is empty). The "in sync with remote main" half is done by
   `add_worktree`, which runs `git fetch origin --prune` and branches from `origin/main` *before*
   `setup_cmd` — the fast part we keep synchronous. So a worktree is git-correct the moment
   create returns; only its *runnability* is incomplete. This kills the objection that returning
   early would expose a worktree whose branch state was unsettled.

10. DECISION (Davis) — **create-only; setup does not become re-runnable.** The scripts are
    written idempotently (guarded `if [ ! -f ]` branches), so a re-run endpoint was tempting, but
    it widens D6 into a feature and needs its own concurrency rule. Rejected: a first-class
    `POST .../setup`, and "shape it so a re-run is additive later".

11. DECISION (Davis) — **a failed setup is fixed by hand, not retried.** `remain-on-exit` keeps
    the dead pane, so the error output is attachable from the phone; you read it, fix the cause
    and re-run the script yourself in a terminal. Rejected: trash-and-recreate (routes an
    `npm install` hiccup through the one destructive path), rolling the worktree back (discards a
    checkout you may want, and changes today's behaviour, which already leaves it), and
    reopening 10 to add a narrow retry.
    Note this closes brainstorm question 3 as *already decided*: `create_worktree` returns
    `(False, …)` on a nonzero exit or timeout and the route raises 502, but `add_worktree` has
    already succeeded — setup failure has never rolled back.

12. RESEARCH — readiness needs no new state machine. `PaneState` already carries
    `exit_status: int | None` and `pane_states` returns it for every session in one call;
    `build_tree` simply discards it (`"exited" if pane.dead else "live"`). So live pane →
    setting up, dead + exit 0 → ready, dead + nonzero → failed, all derivable from one existing
    call.

13. DECISION (Davis) — **the 600 s cap survives, as `timeout 600 <setup_cmd>` in the launched
    command.** Exact parity with today's `subprocess.run(timeout=600)`, and a wedged setup exits
    124 into the failure state 11 already handles, so "setting up" stays a bounded claim.
    Rejected: dropping the cap (matches the dev-server precedent, but nothing then separates
    hung from slow) and a per-project `setup_timeout` (config surface for a number never tuned).

14. DECISION (Davis) — **the session self-reaps on success**: kill its own tmux session when
    `setup_cmd` exits 0, leaving the dead pane only on failure. Rejected: reaping during
    `build_tree`, which would make `/api/tree` a write path — the same objection that closed D7.

15. INSIGHT — 14 as first specced was disqualifying. A self-reaped session leaves its **store
    row** behind with the tmux session gone, which `tree.py` renders `state="missing"` and only
    `reconcile` clears — and reconcile is boot-only by the D7 won't-fix. Every single worktree
    creation would have manufactured a permanent `missing` row.

16. DECISION (Davis) — **setup follows the dev-app pattern, not the Session pattern.** A
    `SETUP_TAG`-tagged tmux session with **no store row**, rendered on the worktree beside
    `dev_app`. `reconcile` ignores it (it adopts only `@depot_session_id` + `@depot_kind`), so 15
    dissolves, and with it the `SessionKind` change (7), the store validator, the glossary
    amendment and the write-before-tag ordering (8). Supersedes the session-kind half of 5 and
    the "ordinary session, auto-opened onto the stage" answer that preceded it.
    Rejected: closing the store row from the launched shell string (a shell doing a SQLite write
    is a worse seam than the reaping), not self-reaping and filtering successful sessions out of
    the tree (tmux sessions and open rows accumulate invisibly forever), and reopening D7 with
    this as the forcing case.

17. DECISION (Davis) — **create returns `CreatedWorktree` plus the setup session name**,
    mirroring `StartedDevApp`, which already returns its session so the client can attach at
    once. The phone creates and opens the pane in one step rather than refetching the tree to
    find it. Rejected: leaving the response untouched, and adding a separate readiness field that
    duplicates what the tree owns.

18. RESEARCH — a cost re-derived after 16 changed the model, having been wrongly withdrawn in 6.
    **`_viewable` does need one line.** It admits a non-Session tag *only* through `DEV_TAG`
    (`get_session_option(socket, target, tmux.DEV_TAG) is not None`), so a `SETUP_TAG` session
    would be refused attachment. This is a deliberate touch to the terminal-WS hotspot.

19. RESEARCH — 6's other claim also fails under 16. Trash kills
    `manifest.sessions_for(project, worktree)`, which a non-Session setup run is not in. And the
    dev-app precedent does not kill at all: a live dev app **refuses** the trash with
    `409 dev_app_running`.

20. DECISION (Davis) — **trash kills the setup session, then removes.** It does not adopt the
    dev app's refuse-on-live policy: setup is transient, killing it costs nothing, and a wedged
    setup must never block the one path you would reach for to escape it. The kill goes beside
    the existing sessions loop, before `force_remove_worktree` — same ordering, same reason as
    the comment already there: nothing may be writing into a directory git is deleting.
    Rejected: blocking like dev, and blocking with a force override (a second destructive entry
    point into the tuned hotspot).

21. QUESTION (open, for `write-plan`) — mechanical detail, not design: the tmux session name for
    a setup run. `dev` uses the reserved `dev-<project>--<worktree>` with a fail-safe against a
    session squatting the reserved name; setup wants the same treatment.

## Resolved shape

- `POST /api/worktrees` returns once `add_worktree` succeeds, carrying the worktree and the
  setup session name. With no `setup_cmd` configured there is no session and the worktree is
  ready immediately.
- `setup_cmd` runs as `timeout 600 <cmd>` in a `SETUP_TAG`-tagged tmux session, cwd the worktree,
  env from `setup_env`, killing itself on exit 0.
- The worktree carries a setup field beside `dev_app`: setting up / ready / failed, derived from
  `pane_states` — live, dead+0, dead+nonzero.
- `_viewable` gains a `SETUP_TAG` branch; trash kills the setup session before the force-remove.
- No `SessionKind` change, no store row, no glossary amendment, no `reconcile` involvement.
