> **Superseded (2026-08-03):** This epic describes the earlier Agent OS/provider-workflow
> direction. Use [`specs/control-plane-v1/README.md`](../control-plane-v1/README.md) for the
> active harness-agnostic operational cockpit contract. The historical task files remain for
> decision provenance and are not implementation requirements.

<!-- T3 epic index — shared context + ordered task list. One run builds ONE sub-spec;
     the epic is never built in a single run. Sub-specs link back here, never restate. -->
# Epic: agent dashboard v1 — daemon + web shell over tmux

**Why:** Depot's destination (decided 2026-07-11, `thoughts.md`) is a local web/desktop shell of
embedded xterm.js terminals over a persistent tmux substrate — chrome around live agent sessions,
reachable from the phone — replacing both conductor.build and Depot's own Textual TUI.

**Exit criterion (v1 done):** conductor AND the Textual TUI both retire. Anything short of full
daily-loop parity means running three tools, which is worse than today.

## Prerequisites (before task 01; not build runs)
- `brew install tmux` (not currently installed on the host).
- Adopt the harness into this repo (`adopt-harness` from a depot session): FLOOR,
  branch-protection hook, spec binding, `agent_docs/`. At adoption, promote the epic-level
  decisions below into `agent_docs/adr/` (session-per-chat; everything-in-tmux; FastAPI + owned
  bridge; security posture).
- Tailscale on MacBook + iPhone (on-demand VPN); ntfy iOS app installed.

## Shared context (linked once; sub-specs point back)
- `specs/agent-dashboard/thoughts.md` — full decision record (brainstorm + grilling, all resolved).
- `docs/roadmap/01-session-cockpit.md` *(removed from the working tree 2026-07-22 — read it
  from git history)* — superseded on UI; its **substrate decisions carry forward** (state
  classifier design, seeding rule, manifest reconciliation semantics, 2026-07-10
  field-validation hardenings).
- Surviving modules: `src/depot/config.py` (registry), `src/depot/worktrees.py` (discover/create/
  remove — note: setup runs sync with 600s timeout, must move off the event loop),
  `src/depot/ports.py` (DEPOT_PORT allocation, preserved), `src/depot/pr_status.py`. The
  Textual TUI (`src/depot/app.py`, `src/depot/screens/`) and the subprocess `ServerManager`
  (`src/depot/servers.py`) were removed 2026-07-22.
- Bridge research (2026-07-11): grouped sessions (`new-session -t <base>`, `destroy-unattached on`
  set ONLY on viewer sessions, base created `-d`, never attached directly); resize =
  `window-size latest` + `aggressive-resize on`; pty reference implementation = terminado (BSD);
  frontend = `@xterm/xterm` v6 + fit/webgl addons. Mobile-Safari input has known quirks
  (hardware-kbd Ctrl+C bug #5721, weak touch #5377) — phone terminal is serviceable, not luxurious.

## Epic-level decisions (settled; sub-specs inherit, don't re-litigate)
- **Session-per-chat.** Every long-running thing is a tmux *session* on the isolated socket;
  identity = session user option `@depot_chat_id` (uuid4) cross-referenced against the SQLite
  manifest. No join-pane/window machinery — multi-view is CSS over independent viewer attaches.
- **The daemon holds zero long-running children.** Chats AND dev servers live in tmux; the daemon
  is stateless-restartable (WebSockets drop + reconnect; state rebuilds from tmux + SQLite).
- **Stack:** FastAPI + owned pty↔WS bridge (`os.openpty` + asyncio pump running `tmux attach`);
  React + Vite + TypeScript in `web/`; stdlib `sqlite3`, no ORM.
- **Deployment:** user LaunchAgent, KeepAlive + RunAtLoad; `make deploy` = pull + `launchctl
  kickstart -k`. Binds `127.0.0.1` only; phone via `tailscale serve`; **`tailscale funnel` is
  forbidden.** No app-level auth v1; **Origin + Host validation on every endpoint from day one**
  (any website can attempt `ws://127.0.0.1:<port>`, and our WS types into bypass-permissions
  agents).
- **Push:** hosted ntfy.sh, title-only content policy, topic id is a secret (env, never
  committed). Upgrade path (self-hosted ntfy, upstream APNs relay) is named, not built.
- **Env namespacing (`DEPOT_ENV`):** prod = socket `depot` · port `33768` · state
  `~/.local/state/depot/`; dev = `depot-dev` · `33769` · `~/.local/state/depot-dev/`.
- **tmux conventions:** chat session `chat-<uuid8>`; dev-server session
  `dev-<project>--<worktree>`; viewer session `view-<nonce>`. Server-wide: `window-size latest`,
  `aggressive-resize on`; chat/dev sessions get `remain-on-exit on` (dead panes stay inspectable;
  closing is an explicit user action).
- **Config schema growth (CC-2 still applies):** registry gains top-level `profiles:` —
  `{launch: "<template with {prompt}>", seed_via: arg|send_keys, agent: bool}`. `agent`
  (default true; added in 06) marks whether the classifier/notifier runs on the session —
  agent chats are classified, non-agent sessions (ad-hoc terminals + dev servers, both owned by
  08) are not. Real registry (`~/.config/depot/projects.yaml`) and
  `config/projects.example.yaml` stay byte-in-sync.
- **SQLite is Depot-local operational state** (chats manifest, transitions, notify debounce) —
  never the Life OS ledger (CC-3).
- **API surface (details in sub-specs):** REST `/api/tree`, `/api/chats*`, `/api/workspaces*`,
  `/api/dev-servers*`; `WS /ws/events` (tree deltas + transitions); `WS /ws/term/{session}`
  (binary I/O + JSON `{resize}` control frames; target must validate against known sessions —
  never attach arbitrary names).

## Tasks (ordered; each is ONE build run)
| #  | Sub-spec | Deps | Hotspots | Status |
|----|----------|------|----------|--------|
| 01 | [daemon skeleton: env, tmux lifecycle, security middleware, launchd](./01-daemon-skeleton.md) | — | auth/exposure | ready |
| 02 | [state store + chat manifest + reconciliation](./02-state-store.md) | 01 | — | ready |
| 03 | [terminal bridge vertical slice](./03-terminal-bridge.md) | 01 | keystroke injection | ready |
| 04 | [web shell: scaffold, tree, events WS, pane grid](./04-web-shell.md) | 02, 03 | — | ready |
| 05 | [session profiles + chat lifecycle](./05-chat-launch.md) | 02, 04 | seeding/send-keys | ready |
| 06 | [classifier + badges + ntfy push](./06-classifier-notify.md) | 05 | outbound-send | ready |
| 07 | [worktree lifecycle + PR parity](./07-worktree-pr-parity.md) | 04 | destructive-trash | ready |
| 08 | [dev servers + ad-hoc terminals into tmux](./08-dev-servers.md) | 04 | — | ready |
| 09 | [diff viewer + artifact viewer](./09-diff-artifact.md) | 04 | path traversal | ready |
| 10 | [PWA + responsive + tailscale serve](./10-phone-pwa.md) | 06 | exposure | ready |
| 11 | [end-to-end verification + cutover](./11-verify-cutover.md) | all | deletion | ready |

## Sequencing & integration
One build run per sub-spec, own branch/PR each, dispatched in dependency order. 01→02→03→04 is
the spine; 03 is deliberately early — the bridge is the make-or-break component (ttyd is the
named escape hatch for that one layer if it fights us). After 04, three tracks may run in
parallel: {05→06}, {07→08}, {09} — 08 follows 07 for the shared `dev_session_name`/`DEV_TAG`
convention 07's trash guard defines and 08 imports. 10 needs 06 (deep links). 11 is last and deletes
`app.py` + `screens/` — until then the frozen TUI stays the daily driver.

## Verification (epic level)
Every sub-spec: `make check` green (04 extends the gate to `web/`) + its own verify-before-done.
Task 11 is the epic's verification: the documented parity walkthrough on real projects, from
desktop and from the phone, then cutover.
