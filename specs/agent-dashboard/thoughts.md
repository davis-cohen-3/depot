# thoughts — Depot: agent dashboard evolution

## Brainstorm thread

- CONSTRAINT — tmux is the session substrate (Davis's original intent). Sessions must
  outlive any UI process; always-on MacBook is the host.
- CONSTRAINT — Davis's harness is provider-agnostic and owns in-session orchestration
  (dynamic-role orchestrators: planner/ideator/diagnoser, subagent routing to cheaper
  models). Depot must NOT grow a run state-machine — it launches and tracks.
- IDEA — Depot's agent layer = **session profiles**: named combos of CLI + provider/model +
  role/harness entry ("planner → claude w/ Opus/Fable", "implementer → codex w/ GPT",
  "diagnoser → codex"). Launched into tmux on a worktree; context handoff between sessions
  happens via worktree filesystem artifacts (plan/spec files), not via Depot plumbing.
- DECISION (UI direction, Davis) — local desktop/web shell with embedded xterm.js terminals
  attached to the same tmux sessions, richer chrome around them: diff viewer, plan artifact
  viewer, glanceable session states. Terminal stays the primary way to talk to agents.
  (Rejected: pure-TUI evolution of the current Textual app.)
- CONSTRAINT — attended use: brainstorming, checking on agents, reviewing. Unattended:
  dev servers, test suites (backend-e2e + unit; no UI e2e) on the always-on MacBook.
- REQUIREMENT (Davis) — push notifications when unattended agents finish/block, AND
  two-way: able to communicate with a session from the phone.
- QUESTION — event source for "agent finished / waiting on input": CLI hooks (Claude Code
  hooks, codex notify) vs tmux pane inspection vs both. Feeds infra options.
- QUESTION — phone access path: same web UI responsive over Tailscale vs a messaging
  bridge (e.g. ntfy/Telegram reply-to-session). Feeds infra options.
- CONSTRAINT — existing assets to preserve: projects.yaml registry, per-project
  setup/run/archive scripts, harness-travel via .git/info/exclude manifest
  (install-harness.sh / sync-harness.sh), DEPOT_* env contract. Known gap: DEPOT_PORT is
  consumed by run scripts but never allocated/exported by Depot.
