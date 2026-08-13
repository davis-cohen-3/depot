# Session: control-plane reset — audit ready

**Date:** 2026-08-03   **Branch:** main

## Summary

Re-reviewed Depot's requirements against the attached Agent OS blueprint, the current
agent-dashboard implementation, and Melting v2's new `.workspace/` contract. The product direction
is now settled: Depot is a harness-agnostic operational cockpit for repositories, worktrees, files,
git state, dev apps, and many persistent agent sessions across providers. The next session should
audit the existing code and specs into keep / simplify / remove / defer; it should not implement yet.

## Key decisions

- The authoritative reset is recorded in
  [`../thoughts.md`](../thoughts.md#requirements-reset--control-plane-not-harness-2026-07-22-to-2026-08-03).
- Chosen architecture: **Option A, operational cockpit**. Git and tmux are live truth; Depot keeps
  only operational metadata that cannot be reconstructed cleanly.
- Depot treats every harness as opaque. It does not install, translate, synchronize, inspect,
  validate, or invoke harness files, skills, hooks, commands, subagents, or workflows.
- `.workspace/` is optional, untracked, harness-owned ordinary Markdown. Depot may render it but
  never initializes, checkpoints, repairs, rigidly validates, or requires it.
- The primary UI object is a provider-neutral agent session attached to a worktree. Provider is
  persisted metadata. Multiple sessions and multiple concurrent writers in one worktree are valid.
- V1 conversations use terminal attachment to native provider processes in tmux, including on the
  phone. No provider-neutral transcript or chat database is required.
- Workflow buttons are deferred until dogfooding proves repeated actions. Do not build a skill
  registry, workflow engine, completion protocol, or button-to-skill abstraction now.

## What did NOT work

- Framing Depot as an Agent OS or harness made it responsible for context policy, semantic memory,
  checkpoints, handoffs, and provider workflow. That boundary was rejected.
- The current workspace screen gates ordinary worktrees on “initialize workspace memory” and leads
  with checkpoints, objectives, position, and milestones. This makes the control plane feel like a
  workflow system and is the clearest known UI mismatch.
- Depot's current exact-schema validation and workspace write paths conflict with Melting v2's new
  file-owned contract. A tolerant reader must not reject headings or files it does not recognize.
- Calling configured launch recipes “provider launch profiles” suggests Depot owns provider or
  harness behavior. They are only process-launch recipes; “session launchers” or “launch presets”
  is a clearer candidate name.
- The path initially checked from the conversation did not exist. The current reference workspace
  was found in Melting's `depot-workspace-boundary-803b1f` worktree, not its registered root checkout.

## Code changes

- modified: `specs/agent-dashboard/thoughts.md` — appended the requirements reset and decisions.
- created: `specs/agent-dashboard/sessions/004_control-plane-audit-ready.md` — this handoff.
- No application code was changed.
- Existing unrelated/user-owned dirty state was preserved: `web/package-lock.json`, `.agents/`,
  `.codex/`, `AGENTS.md`, and `specs/depot-workspace-agent-harness-scoping.md`.

## Open questions / blockers

- Which current features and modules belong in keep / simplify / remove / defer?
- What is the minimum durable SQLite state after Git and tagged tmux sessions are treated as truth?
- Which current launch-profile fields survive the stripped session-launcher contract?
- Do classifier/notifications, dev-server control, artifact views, PR operations, and archive/trash
  remain v1, become later work, or need simplification?
- No blocker to the read-only audit. Do not mutate application code until the audit is discussed.

## Next steps

- [ ] Read the current epic specs and trace their implemented modules and UI surfaces.
- [ ] Produce an evidence-backed keep / simplify / remove / defer matrix at feature and file level.
- [ ] Identify requirements and specs superseded by the control-plane reset.
- [ ] Highlight dependencies and deletion order; do not implement changes in the audit session.
- [ ] Review the matrix with Davis before using `grill-me` and `write-plan` for the replacement v1.

## Suggested skills

- `docs-drift` for report-only contradictions between the old agent-dashboard documentation and the
  implemented application.
- `grill-me` only after the audit, to resolve the remaining scope decisions.
- `write-plan` only after the audit and grilling have produced an agreed replacement v1.
