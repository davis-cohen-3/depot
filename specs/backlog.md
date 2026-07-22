# Backlog — parked product commitments

Commitments Depot intends to keep but that have no active spec yet. Each entry is a seed for
a future `brainstorm → grill-me → write-plan` pass, not a design. The historical Textual-era
write-ups these came from (`docs/roadmap/`, removed 2026-07-22) live in git history.

- **Harness config surface in the cockpit.** View and edit the *config surface* of the Claude
  Code harness from a selected workspace — global `~/.claude` (settings, rules, MCP) and
  per-worktree entries (`CLAUDE.md`, `.claude/settings.json`, rules, `make/gate.mk` knobs) —
  plus spec binding (a `.claude/active-spec` picker). Harness *source* (hooks, skills, FLOOR)
  stays view-only. The old TUI design is dead; re-design for the web cockpit.

- **Scope grouping for projects.** Optional `scope:` on registry projects (with top-level
  `scopes:` metadata) so the cockpit can group the project → workspace tree under scopes —
  "workspaces across scopes". Hub-independent. The Life OS ledger/spoke integration that once
  surrounded this idea was speculation and is dropped, not parked.
