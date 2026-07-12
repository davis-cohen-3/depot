# Session: Built epic tasks 01-04 (daemon spine + web shell) — landed on main, stacking lesson

**Date:** 2026-07-12   **Branch:** main (was feat/web-shell + three stacked task branches)

## Summary

Built and PR'd tasks 01–04 of the agent-dashboard epic back to back, each via TDD + a
security/general review pass + a real (not just gated) verify-before-done: daemon skeleton
(01, PR #8), state store + reconciliation + `/api/tree` (02, PR #9), terminal bridge / `/ws/term`
(03, PR #10), React web shell / `/ws/events` (04, PR #11). PRs #9-#11 were stacked against each
other's branches instead of `main`, so merging them only folded each into the *previous*
branch — `main` briefly had only task 01 even though all four PRs showed `MERGED`. Caught this
before task 05 started, opened a consolidation PR (#12, `feat/terminal-bridge` → `main`) with a
fresh `make check` run against the exact commit in a scratch worktree, and it's merged.
**As of commit `057f4f5`, `main` has tasks 01–04, confirmed by tree inspection, not assumption.**
The four now-redundant feature branches were deleted (local and remote).

## Key decisions

Each task's own PR description has the implementation decisions; not duplicated here. Two
things worth surfacing because they're not written down anywhere else:
- `DEPOT_TS_HOST` (task 01) is sourced as a daemon env var, not from `projects.yaml` — a
  deliberate call since task 10 owns the actual `tailscale serve` config mechanism.
- The Origin/Host guard (01) requires `Origin` on WebSocket upgrades and all unsafe HTTP
  methods, but tolerates its absence on safe methods (GET/HEAD/OPTIONS) — stricter than the
  original code, less strict than "require Origin always," because curl health checks and
  ntfy deep-links (task 10) never send Origin. This is a deliberate middle ground, not the
  security reviewer's original recommendation — worth a second look if the threat model
  changes.

## What did NOT work

**Stacking PRs against each other's branches, instead of `main`, silently kept `main` behind.**

Each task's PR was opened against the *previous task's branch* (PR #9: `feat/state-store` →
`feat/daemon-skeleton`; #10: `feat/terminal-bridge` → `feat/state-store`; #11: `feat/web-shell`
→ `feat/terminal-bridge`), to keep each review scoped to just that task's increment. GitHub
does **not** auto-retarget a stacked PR's base onto `main` when an earlier PR in the chain
merges — merging PR #9 only folded `feat/state-store` into `feat/daemon-skeleton`, not into
`main`. So after "merging everything" via the GitHub UI, `main` had only task 01 for about ten
minutes, until this was caught (via `git ls-tree`/GitHub API cross-checks, not by trusting
`gh pr list`'s `MERGED` status, which looked identical whether or not `main` had actually moved)
and PR #12 landed the rest.

**Lesson for the remaining epic tasks (05-11):** either open each task's PR base against `main`
directly (simplest, avoids this entirely), or if stacking for review-scoping reasons, land a
consolidation PR onto `main` immediately after each merge instead of assuming the chain reaches
it on its own. `gh pr list` showing `MERGED` is not evidence a PR's content reached `main` —
check the PR's actual `base` field, or just check `main`'s tree directly.

## Code changes

Per-task diffs are the original PRs (now closed, branches deleted — GitHub retains the diffs):
- PR #8: `src/depot/daemon/{__init__,__main__,app,env,middleware,tmux}.py`,
  `ops/launchd/`, `make/gate.mk` daemon targets.
- PR #9: `src/depot/daemon/{store,reconcile}.py`, `tmux.py` (+session_chat_ids), `/api/tree`.
- PR #10: `src/depot/daemon/bridge.py`, `/ws/term/{target}`, `tmux.py`
  (+viewer/option helpers), `src/depot/daemon/dev_term.html`, `.claude/launch.json`.
- PR #11: `web/` (full React+Vite+TS scaffold), `src/depot/daemon/events.py`, `/ws/events`,
  `/api/refresh`, static-mount serving, `make/gate.mk` web-check target.
- PR #12: no new code — consolidation merge of #9-#11's content onto `main`.

## Open questions / blockers

None. `main` is confirmed current; the four stale branches are deleted (local + remote).

- `.claude/active-spec` still points at `specs/agent-dashboard/04-web-shell.md`. Fine as a
  "last completed" marker; will move when a build run binds to 05 via `make work SPEC=...`.

## Next steps

- [ ] Resume the epic from a clean `main`. Per `specs/agent-dashboard/README.md`'s sequencing
      note, after 04 three tracks can run in parallel: {05→06}, {07, 08}, {09}. Task 05
      (session profiles + chat launch) is next on the critical path if working serially.
- [ ] For every future task in this epic, open each PR's base against `main` directly, per the
      lesson above.

## Suggested skills

- `tdd` + `verify-before-done` — continuing task 05, same as the last four builds.
