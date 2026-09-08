---
paths:
  - "specs/**"
---

# You're touching a spec — the plan→build handoff

A spec **replaces the human in an autonomous build run**: the builder reads it and cannot ask a
question, so the bar is *survives-your-absence*. The lifecycle and Definition of Ready are owned
by `specs/README.md` (the Ready checklist by the `write-plan` skill) — this rule fires the
load-bearing reminders the moment a spec enters context:

- **Which spec this worktree is on** — the `spec:` field in `.workspace/MISSION.md`, a
  repo-relative path edited like any other line. `write-plan` sets it as it writes the spec; in a
  T3 the build worktrees are cut afterwards, so each one's `spec:` is set by the developer or the
  first session. There is no bind command and nothing to run.
- **Keep `status:` honest** — `ready` means **no open decisions remain**; never flip to `ready` over a guess.
- **Conclusion, not journey** — the spec is *what to build*. The planning path (decisions,
  evidence, rejected alternatives) lives in the untracked `.workspace/LOG.md` and graduates INTO
  the spec; repo context is *linked* from `agent_docs/`, never pasted in.
- **Hit an open design point? Hard-stop and flag it back to plan** — don't design through it here.

Retired — if you find one, it is a leftover, not a convention: `specs/<slug>.thoughts.md` and
`.context/<slug>.md` (both → `.workspace/LOG.md`), `specs/<slug>.sessions/`
(→ `.workspace/history/`), `.claude/active-spec` and `make work` (→ the `spec:` field above).
