# Provider-neutral install dogfood — 2026-07-19

## Scope

This is evidence for the first-run installation and native-provider slice. It is not the full
task-11 parity walkthrough and does not authorize the Textual cutover.

## Installation

- Ran `make install` against the feature worktree. It installed the generated LaunchAgent, built
  the production web app, configured private Tailscale Serve, waited for daemon health, and ran
  `depot doctor` successfully.
- Re-ran `make install`. The generated plist was unchanged, launchd used the stable
  `/opt/homebrew/bin/uv` path, and Tailscale setup recognized the existing host without rewriting
  the plist or performing a second launchd reload.
- Reproduced the original launchd bootstrap failure (`Bootstrap failed: 5`) after bootout. A
  delayed manual bootstrap succeeded, identifying a launchd release race. Both installer paths now
  use a bounded retry, covered by regression tests; setup also waits for production health before
  diagnostics run.

## Provider and native-chat behavior

- `depot doctor --json` resolved Claude from
  `/Users/daviscohen/.local/bin/claude`, Codex from ChatGPT's bundled
  `/Applications/ChatGPT.app/Contents/Resources/codex`, and the explicit shell profile from
  `/bin/zsh`.
- Explicitly launched a production Codex chat in tmux. The pane's current command was `codex`, its
  current directory was the selected worktree, and Codex reached its native input UI.
- The live run exposed that `launch: auto` initially lost Codex's prompt-classification identity.
  A provider-aware classifier regression test was added. After the fix and daemon restart, Depot
  injected the concise workspace orientation; Codex ran `depot workspace --root . --json orient`
  and returned to its native prompt waiting for developer input.
- The verification chat was explicitly closed after the walkthrough. Opening Depot itself did not
  start Claude, Codex, or another agent process.

## Connectivity and persistence

- `launchctl print gui/502/com.depot.daemon` showed the production daemon running from the generated
  plist on port 33768 with tmux socket `depot`.
- Local and tailnet `GET /api/health` both returned production `ok` with tmux alive.
- A real `wss://union-27s-macbook-pro.taild5dcd7.ts.net/ws/events` connection opened successfully.
- `tailscale serve status --json` showed HTTPS 443 proxying to `127.0.0.1:33768`; `depot doctor`
  reported Funnel off. The developer had already confirmed the same Depot URL opened from the
  phone on the shared tailnet.

## Gate

- `make check` passed: Ruff format and lint, 403 Python tests, 54 web tests, TypeScript typecheck,
  and the production PWA build.

## Remaining limits

- The complete task-11 real-day parity walkthrough is still open, including multi-project panes,
  notifications, dev-server recovery, diff/spec work, PR/archive/trash, and deploy continuity.
- Textual deletion remains blocked on explicit developer approval.
- This run verified a generic explicit terminal profile in diagnostics, but did not run a real
  Gemini, Kimi, or local-model coding harness.
- A `.workspace/` initialized under the dev daemon was not registered in the fresh production
  database before this walkthrough. Its semantic workspace ID and the production legacy
  operational ID therefore differed. The provider test remained valid, but this dev-to-prod
  registration path needs a deliberate repair/migration behavior before claiming hardened
  workspace-memory v1.
