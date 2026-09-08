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

## Phase 2/3 — Diverge + Converge (2026-07-11, resumed after the cockpit-spec supersession)

- CONSTRAINT — backend shape is forced, not a fork: sessions outlive the UI and the phone
  must reach them with no desktop UI open ⇒ an always-on daemon on the MacBook
  (launchd-managed), never a server-started-by-the-UI.
- CONSTRAINT — substrate carries forward unchanged from `docs/roadmap/01-session-cockpit.md`
  (incl. its 2026-07-10 field-validation hardenings): isolated `tmux -L depot` server,
  one window per chat + `remain-on-exit`, stable chat UUIDs (`@depot_chat_id`) + manifest
  reconciliation, prompt-seeding rule, inbound-capture adapters (GitHub issues first).
- Options laid out: **A** — one Python daemon absorbing the existing guts (config registry,
  worktrees, ServerManager, pr_status) + browser SPA, xterm.js↔tmux over WebSockets
  (server-side pty running `tmux attach`), chrome = tree/badges/diff/artifact viewers,
  phone = same responsive UI over Tailscale, push via ntfy deep links. **B** — thin daemon +
  Telegram/ntfy bot as the phone surface (replies via `send-keys`), web shell second.
  **C** — buy the terminal layer: ttyd per pane, thin chrome page embedding them.
- DECISION (architecture, Davis, 2026-07-11) — **Option A: one always-on Python daemon,
  web-first.**
  - Why B lost: permanently maintains a second, lossy interaction surface; phone replies are
    half-blind against ANSI-heavy agent TUIs; session content transits a third party.
  - Why C lost: iframe-shallow — chrome and terminals can't touch each other, which guts the
    richer-chrome ambition (inline diff→agent, click-to-inject) that motivated rejecting the
    pure TUI. Its lesson survives as risk-ordering: the FIRST vertical slice is one xterm.js
    pane ↔ one tmux window over the daemon's WebSocket; ttyd remains the escape hatch for
    that one layer if Python-side bridging fights us.
  - Grafted from B: push notifications from day one via ntfy deep-linking into the PWA,
    title-only content so nothing sensitive leaves the tailnet.
- DECISION (desktop rendering, Davis, 2026-07-11) — **web-only build; desktop runs the
  installed PWA.** A Tauri wrap of the same URL is a pre-designed escape hatch (~a day, no
  architecture change) taken only if daily keyboard/window friction proves real (`⌘W` cannot
  be intercepted in a browser/PWA). Explicitly rejected: Electron/Tauri-first, which
  front-loads packaging pain before terminal fidelity is validated.
- DECISION (event layer, 2026-07-11) — the fork converged identically across all options:
  layered classifier carried from the cockpit spec (tmux process-state authoritative for
  done/crashed; output patterns classify live panes), running in the daemon. Optional
  per-CLI hook enrichment (e.g. Claude Code hooks POSTing to a daemon endpoint) is a later
  additive layer, not v1.
- DECISION (phone-access path, 2026-07-11) — responsive web UI over **Tailscale**
  (tailnet-only; Tailscale provides identity + TLS), resolving the Phase-1 open fork.
  The messaging-bridge path is rejected as the interaction surface, kept only as the dumb
  push channel (ntfy).
- DECISION (provider extensibility, Davis, 2026-07-19) — installation, diagnostics, and chat
  launch consume an **internal provider registry** with built-in native adapters and a configurable
  generic-terminal adapter. Agent profiles compose adapter, runtime command/environment, and model
  endpoint so Gemini, Kimi, future CLIs, and local-model harnesses do not add provider branches to
  Depot core. Hardcoded Claude/Codex installation lost because it repeats the current portability
  failure; a public plugin ABI lost because packaging/versioning would delay dogfooding. Preserve
  capability manifests as the seam for external plugins later. A local inference server alone is
  not a Depot agent: an explicit native coding-agent CLI remains the tmux process, and opening Depot
  never starts either an agent CLI or model server.
- DECISION (workspace identity reconciliation, Davis, 2026-07-19) — use **safe automatic
  registration with explicit destructive repair**. Identity is minted once: when valid
  the v1 `workspace.md` manifest exists, its durable ID is authoritative; a registry-only legacy
  workspace reuses its operational ID when memory is initialized; new creation writes one ID to
  both layers. A valid unregistered map may be registered automatically at a workspace boundary,
  but any map/registry mismatch or duplicate live filesystem ID fails closed and blocks chat
  launch, setup, checkpoint, and mutation. `depot doctor` reports the conflict and a previewable
  `depot workspace repair` command owns any retirement/reset. For the current pre-dogfood state,
  stale operational records may be discarded once and rebuilt from valid workspace maps. Full
  startup reconciliation lost because daemon startup should not hide filesystem mutation or let
  one malformed worktree stop the whole service; fully explicit reconciliation lost because it
  preserves avoidable first-run burden and permits routine state drift.
- DECISION (dogfood UI integration, Davis, 2026-07-19) — use **vertical-slice convergence**:
  keep the shell and API as the acceptance oracle while porting the Claude Design cockpit onto
  proven Depot behavior one workflow at a time. Project onboarding, workspace creation/setup,
  explicit native chat launch, intentional one-to-three-pane composition, workspace memory, and
  mobile usability land in that order. The fully mocked cockpit is a design reference rather than
  a replacement application; deferred handoff, messaging, parent/child, promotion, and archive
  behavior must not masquerade as functional UI. Shell-only completion lost because it delays
  daily usability feedback; a wholesale mockup transplant lost because it couples visual rewrite
  risk to unfinished backend contracts.

## Grilling thread (2026-07-11)

- DECISION (chat primitive, Davis) — **one tmux *session* per chat**, not one window in a
  shared session (revises the cockpit spec's substrate). `@depot_chat_id` becomes a session
  user option. Rationale: each browser pane needs an independent attach; grouped sessions
  (`new-session -t <chat>`, `destroy-unattached on` set ONLY on viewer sessions, base
  created `-d` and never attached directly) give per-viewer focus/size independence — and
  the old spec's entire join-pane/break-pane identity-churn mechanism becomes unnecessary
  rather than ported. Research confirmed: grouped sessions are standard and safe at ~10
  bases + a few viewers each; `window-size latest` + `aggressive-resize on` is the
  multi-viewer resize policy; terminado (maintained, Jupyter) is the pty↔WebSocket bridge
  candidate; xterm.js = `@xterm/xterm` v6 scoped packages (+fit/webgl addons). Known rough
  edge: mobile-Safari input quirks (hardware-kbd Ctrl+C bug, weak touch) — phone terminal
  will be serviceable, not luxurious.
- DECISION (process supervision, Davis) — **everything long-running lives in tmux; the
  daemon holds zero long-running children.** Dev servers move out of ServerManager's
  asyncio-subprocess model into their own tmux sessions (`dev/<project>/<worktree>`) on the
  depot server: they survive daemon restarts (which happen on every Depot deploy),
  `pipe-pane` replaces the custom log pump, the UI gets them for free as terminal panes,
  and one classifier covers chats and dev servers alike. PR #5's DEPOT_PORT allocation
  survives, relocated into the tmux session environment. Daemon is stateless-restartable
  by construction. Fully supersedes roadmap CC-1.
- DECISION (daemon lifecycle, Davis) — **user LaunchAgent** (needs user context: tmux
  socket, gh auth, keychain), KeepAlive + RunAtLoad; deploy = `git pull && launchctl
  kickstart -k` via `make deploy`. Binds 127.0.0.1 on one fixed port; tailnet exposure via
  `tailscale serve`. Daemon boot = ensure `-L depot` server exists + manifest
  reconciliation (old task 1.1 semantics relocated). Restart contract: WebSockets drop and
  reconnect; all state rebuilds from tmux + manifest.
- DECISION (dogfooding isolation, Davis) — **namespaced dev mode from day one**:
  `DEPOT_ENV=dev` shifts tmux socket (`-L depot-dev`), port, and state dir, so a
  foreground/reload dev daemon never collides with the production LaunchAgent instance
  that is managing real worktrees (including Depot's own).
- DECISION (web stack, Davis) — **FastAPI + an owned pty↔WebSocket bridge** (os.openpty +
  asyncio pump running `tmux -L depot attach` per viewer; terminado's BSD source as the
  reference for resize/backpressure/cleanup edge cases). Rejected: Tornado-because-terminado
  (whole API in a dated framework for one component) and mixing Tornado handlers into
  Starlette. Rationale: the bridge IS the product's make-or-break component — own it; ttyd
  remains the escape hatch. **Frontend: React + Vite + TypeScript** (melting-v2 apps/web
  idiom), `@xterm/xterm` v6 + fit/webgl addons, in `web/`; daemon serves built assets; Vite
  dev server proxies to the `DEPOT_ENV=dev` daemon.
- DECISION (state store, Davis) — **SQLite via stdlib sqlite3**, one file per env in the
  state dir; single-writer (daemon only); tiny schema, no ORM. Holds: chat manifest,
  inbound-capture dedupe set (must survive restarts or every GitHub issue re-surfaces),
  notification debounce, small status-transition history. CC-3 boundary restated: this is
  Depot-local operational state, never the Life OS ledger, never cross-domain truth.
- DECISION (security posture, Davis) — daemon binds **127.0.0.1 only**; tailnet exposure
  via `tailscale serve` (tailnet-only HTTPS); `tailscale funnel` (public) is FORBIDDEN in
  the spec text. No app-level auth v1 (solo tailnet; Tailscale device identity is the
  auth). **Non-negotiable from day one: strict Origin + Host validation on every WebSocket
  and API endpoint** — any website in the user's browser can attempt
  ws://127.0.0.1:<port>, and our WS injects keystrokes into bypass-permissions agents;
  Origin allowlist (localhost + ts.net host) + Host check (DNS-rebinding defense) closes
  it. ntfy topic ID treated as a secret (env/config, never committed).
- DECISION (push channel, Davis) — **hosted ntfy.sh, strict title-only content policy**:
  title like `◆ <profile> · <project>/<worktree> needs input`, no body, no output
  excerpts — only repo/worktree names ever transit ntfy.sh. Tap deep-links to
  `https://<host>.ts.net/chat/<uuid>` (Tailscale iOS on-demand VPN). Upgrade path named in
  the spec, not built: self-hosted ntfy with upstream APNs relay (content stays local) if
  the policy ever feels tight. Debounce per classifier transition, per chat.
- DECISION (multi-viewer semantics, Davis) — **accept the tmux shared-content model**:
  `window-size latest` + `aggressive-resize on` server-wide on `-L depot`; latest-active
  viewer wins wrap width, passive same-chat viewers see cosmetic reflow (rare, solo user).
  Rejected: per-viewer virtual-terminal re-rendering (owning a terminal-state machine to
  fix a cosmetic case). Multi-chat layout is pure CSS grid over independent panes — no
  tmux involvement (the web dividend: old join-pane machinery stays dead).
- DECISION (v1 scope, Davis) — exit criterion: **conductor AND the Textual TUI both
  retire at v1**. IN: daemon core (tmux lifecycle, SQLite manifest + reconciliation,
  DEPOT_ENV namespacing); bridge + web shell (tree/badges, N-pane terminal grid,
  launch/attach); session profiles + seeding; daily-loop parity (worktree create/archive
  incl. setup scripts + harness travel, dev servers in tmux, PR creation); classifier +
  badges + ntfy push; read-only diff viewer; markdown artifact viewer. OUT (named
  fast-follows): inbound capture/GitHub adapter; inline diff-comments→agent; phone
  quick-reply composer; per-CLI hook enrichment; Tauri wrap; second adapter. Acknowledged:
  this v1 is bigger than the old TUI spec — parity requirement grew it; mitigated by
  build order (bridge-first vertical slice), owned by write-plan.
- DECISION (transition, Davis) — (1) **Textual TUI frozen** (bugfix-only) and daily-driven
  alongside conductor until the Q9 parity checklist passes; at cutover, `app.py` +
  `screens/` are DELETED (git history is the archive; config/worktrees/pr_status survive
  as daemon modules). (2) Buildable spec lives at **`specs/agent-dashboard/spec.md`**
  (harness spec-folder shape, next to this thoughts.md); roadmap docs remain
  vision/context with pointers. (3) **Adopt the harness into depot before task 1**
  (adopt-harness from a depot session) — gate exists but no .claude/: FLOOR,
  branch-protection hook, spec binding, verify-before-done are prerequisites for the
  build sessions.
- DECISION (2026-07-12, Davis) — **archive ≠ trash** (supersedes the "worktree create/archive"
  framing above, which used "archive" for removal). *Archive* is a reversible, non-destructive
  set-aside (mark a workspace archived; worktree + chats retained; new `archived_workspaces` table).
  *Trash* is the destructive delete: `archive_cmd` (pre-trash save hook) → `git worktree remove
  --force` → guarded-kill the worktree's chat sessions → tombstone their chats (`trashed_at`;
  history retained, filtered from the shell); blocks (409) on a live dev server; hardened to abort
  the removal if `archive_cmd` fails. Both land in
  task 07 (spec rewritten + reviewed; siblings 05/11/README + example config realigned).

## Requirements reset — control plane, not harness (2026-07-22 to 2026-08-03)

- DECISION (product boundary, Davis) — **Depot is not an agent harness.** It does not install,
  translate, synchronize, interpret, or enforce harness instructions, skills, hooks, commands,
  subagents, or provider configuration. Harnesses remain independently usable by native Codex,
  Claude Code, and future provider applications.
- REQUIREMENT — Depot is a simple control plane for one human managing many repositories, Git
  worktrees, and persistent agent chats. It makes workspaces, files, git state, diffs, dev apps,
  and agent-session state easy to see and control from desktop and phone.
- REQUIREMENT — a worktree may have many simultaneous agent sessions, including concurrent
  writers sharing the same files. Depot exposes that concurrency but does not impose a single-writer
  workflow or pretend to prevent file-level conflicts.
- DECISION (provider model, Davis) — the primary object is an **agent session**, not a Codex chat
  or Claude chat. Provider/profile is persisted metadata and a launch detail; the top-level UI and
  lifecycle model remain provider-neutral.
- DECISION (interaction, Davis) — a worktree opens to a small control-room overview rather than
  directly into a chat. Full phone conversation is required, but v1 may provide it by attaching a
  touch-usable xterm terminal to the provider's persistent tmux session; Depot does not need a
  provider-neutral transcript or chat renderer.
- IDEA (future workflow buttons) — actions such as **Create PR** may prompt an agent attached to
  the worktree to invoke an already-installed skill against the worktree diff. Depot initiates and
  observes the session; the provider and harness own the workflow's meaning and execution.
- CONSTRAINT — operational state needed to launch, attach, observe, and stop processes belongs to
  Depot. Objectives, plans, checkpoints, handoffs, engineering policy, and agent workflow semantics
  do not become mandatory Depot concepts merely because they are useful to agents.
- QUESTION — how much durable Depot-local state is actually required beyond Git, worktree paths,
  tagged tmux sessions, provider metadata, and minimal UI preferences?
- DECISION (architecture reset, Davis, 2026-08-03) — choose **Option A: operational cockpit**.
  Preserve the always-on daemon, tmux-backed sessions, terminal bridge, worktree operations,
  provider-neutral launch/attach controls, file and diff viewing, and phone web surface. Keep only
  operational metadata that Git and tmux cannot reconstruct cleanly. The live-projection option
  lost because ended-session identity and useful organization need some durable metadata; the
  workspace-OS option lost because it makes Depot a semantic workflow authority and second harness.
- DECISION (`.workspace/` boundary, Davis, 2026-08-03) — the current Melting v2 contract is the
  reference shape: untracked, harness-owned ordinary Markdown (`mission.md`, `thoughts.md`,
  `plan.md`, and append-only `history/*.md`) written directly by humans and agents. Depot may render
  these files as an optional convenience, but their absence never gates a worktree or chat. Depot
  must not initialize, checkpoint, repair, enforce exact headings, reject unknown sections, or
  otherwise own the `.workspace/` schema or lifecycle.
- DECISION (harness compatibility, Davis, 2026-08-03) — **any harness can work with Depot.** Depot
  treats harness files, conventions, skills, hooks, agents, and lifecycle as opaque. Its compatibility
  boundary is only that a configured launcher can start a process in the worktree and attach it to a
  persistent terminal session. Optional file rendering must degrade gracefully when a harness does
  not provide a familiar file. Future workflow buttons only send an instruction to an agent session;
  Depot does not discover, validate, select, or invoke skills. The provider decides how to interpret
  the instruction using whatever harness and capabilities it has, and surfaces any failure itself.
- DECISION (workflow buttons, Davis, 2026-08-03) — workflow buttons are **not v1**. Build and
  dogfood the reliable workspace/session cockpit first. Add a button later only when repeated real
  usage proves the action valuable; do not prebuild a skill registry, workflow engine, completion
  protocol, or button-to-skill abstraction now.
