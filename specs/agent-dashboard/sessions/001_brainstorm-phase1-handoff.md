# Session: Depot repo review + agent-dashboard brainstorm (Phase 1 complete)
**Date:** 2026-07-09   **Branch:** feat/harness-travel-and-base-sync

## Summary
Reviewed the whole Depot codebase (Textual TUI: worktree/dev-server/PR management, ~600
lines, replaces conductor.build). Then ran `brainstorm` Phase 1 (Discuss) for evolving Depot
into a multi-provider agent dashboard. Problem space is agreed and captured; stopped right
before Phase 2 (Diverge — laying out 2-3 approaches). Davis moved to phone mid-session.

## Key decisions
Full thread with rationale: `specs/agent-dashboard/thoughts.md`. Headlines:
- tmux is the session substrate; sessions outlive the UI; always-on MacBook is the host.
- Davis's provider-agnostic harness owns in-session orchestration (dynamic-role
  orchestrators, subagent routing to cheaper models). Depot gets NO run state-machine —
  its agent layer is **session profiles** (CLI + provider/model + harness role, e.g.
  planner→claude Opus/Fable, implementer→codex GPT) launched into tmux on a worktree.
  Cross-session handoff via worktree files (plan/spec artifacts), not Depot plumbing.
- UI: local desktop/web shell, embedded xterm.js terminals attached to the tmux sessions,
  chrome around them (diff viewer, plan-artifact viewer, glanceable session states).
  Rejected: evolving the pure Textual TUI.
- Unattended: push notifications + **two-way phone communication** with sessions — the
  strongest infra constraint (forces an always-running server, off-localhost reachability).

## What did NOT work
- Nothing coded/failed yet — pre-implementation. Rejected framings (don't re-open):
  Depot as active orchestrator that auto-chains plan→implement sessions (harness owns
  that); pure-TUI direction (Davis explicitly picked embedded-terminals + chrome).

## Code changes
- created: `specs/agent-dashboard/thoughts.md` (brainstorm thread),
  `specs/agent-dashboard/sessions/001_brainstorm-phase1-handoff.md` (this doc)
- pre-existing uncommitted on this branch (NOT from this session — earlier harness-travel
  work): `lib/install-harness.sh`, `lib/sync-harness.sh`, setup.sh edits in
  `projects/{melting-v1,melting-v2,smoke-screen}/`

## Open questions / blockers
- Phone-access fork: responsive web UI over Tailscale vs messaging bridge (ntfy/Telegram
  push, replies injected via `tmux send-keys`). Treat as a real fork in Phase 2 options.
- Event detection for finished/blocked agents: per-CLI hooks (Claude Code hooks, codex
  notify — precise, per-provider wiring) vs tmux pane inspection (universal, heuristic)
  vs blend.
- Backend shape: daemon vs server-started-by-UI; how much of the existing Python
  (config.py registry, worktrees.py, servers.py ServerManager) survives vs rewrite.
- Known repo gap: run scripts consume `DEPOT_PORT` but Depot never allocates/exports it.

## Next steps
- [ ] Brainstorm Phase 2 (Diverge): 2-3 genuinely different architectures honoring the
      decisions above — vary on phone-access path, event layer, backend/UI stack.
- [ ] Phase 3 (Converge): recommend one, Davis picks, log DECISION in thoughts.md.
- [ ] Then `grill-me` → `write-plan`.

## Suggested skills
- `brainstorm` (resume at Phase 2), then `grill-me`, then `write-plan`.
