# Spec 01 — Session cockpit (supersedes "Agent launcher")

**Status:** rewritten per the brainstorm reframe in `thoughts.md` (2026-07-09/10). This is the
spec to build from; `01-agent-launcher.md` is kept for its config-driven `agents:` idea but its
framing (suspend-into-one-shell-or-background-process) is superseded.

**Goal.** Depot becomes a **replacement for conductor.build**: the single cockpit through which
all of Davis's coding-agent interaction flows, across many projects. Mental model: "Claude
Desktop's Claude Code interface, but as my own app, over my projects and my custom harness."

The core entity model:

```
Project ─▶ Workspace (git worktree) ─▶ Chat 1   ← running / idle / needs-me
                                     ─▶ Chat 2
                                     ─▶ …        (MANY concurrent chats per workspace)
                                     ─▶ dev server (optional)
```

Real usage: **~10 live chats at once, across 5–10 workspaces, across several projects**, several
of which need to be visible **simultaneously** (typically ~3 at a time), not one-at-a-time
suspend/resume like today's shell.

**Non-goals (v1).** No harness config viewer/editor (old spec 02 — deferred, still valid, not
rewritten here). No Life OS / ledger integration (old spec 03 — deferred, still valid, not
rewritten here). No agent SDK integration or structured event streaming. The spec→agent→PR
pipeline from the original roadmap README is **one supported flow through this cockpit, not a
mandate** — most sessions won't be bound to a spec at all.

## Resolved architecture decisions

These were open forks in `thoughts.md`; all are now resolved and drive the design below.

| # | Question | Decision |
|---|----------|----------|
| Q1 | What is a "chat," technically? | **A tmux/pty terminal tab.** Agent-agnostic (Claude Code, Codex, Hermes all just run as the pane's command) — not a Claude-Code-native resumable session. |
| Q2 | Inbound capture in scope? | **Yes**, via **polling adapters** (not push webhooks — Depot is a local app with no public endpoint). GitHub issues ship first; Datadog/Slack are future adapters behind the same interface. |
| Q3 | Is attention-routing the core problem? | **No.** Reliable multiplexing + re-attach across ~10 concurrent chats is the foundational problem; attention state is a badge/filter layered on top, not the headline feature. |
| — | State signal mechanism | **Output-pattern heuristics** over a `pipe-pane`-streamed log per chat (not polled `capture-pane`). No agent-specific hooks required, consistent with the agent-agnostic substrate. |
| — | Multi-view / re-attach UX | **Dynamic join-pane compositing** on an isolated tmux server (see below). |
| — | Detach mechanism | **Root-key-table, no-prefix binding** (`bind-key -n F12 detach-client`) on the depot server. Works identically whether or not Depot itself happens to be launched from inside a personal tmux session — sidesteps prefix-key nesting entirely rather than depending on socket isolation alone. |
| — | Chat identity across restarts | **Stable UUID per chat**, cross-referenced via a tmux window user option (`@depot_chat_id`) against a local Depot-owned manifest. This is what makes "chats survive a Depot restart" actually true, not just a claim. |
| — | Seeding a prompt into an interactive chat | **One rule:** if the agent's CLI supports "start interactive with an initial message" (e.g. a positional prompt arg), use that for both seeded and unseeded launches. If not, launch bare and `send-keys` the prompt once the pane's readiness heuristic (same one used for state badges) says it's ready for input. No separate interactive/background code paths. |
| — | v1 scope | **Cockpit only.** Harness config (02) and Life OS/ledger (03) are explicitly deferred. |

## Design

### Substrate: isolated tmux server

Depot runs its own tmux server on a private socket — `tmux -L depot` — fully separate from any
personal tmux the user runs elsewhere. This solves *namespace* collisions (window/session names),
but not keystroke interception if Depot itself happens to be launched from inside the user's own
tmux — that's a separate problem, solved by the detach binding below, not by socket isolation.

- **One tmux window per chat**, tagged with a stable UUID via a tmux **user option**
  (`set-option -w -t <window> @depot_chat_id <uuid>`), not by window index/name — indices shift
  and, as noted under Multi-view below, `join-pane`/`break-pane` don't preserve window identity.
- **Detach binding:** `bind-key -n F12 detach-client` on the depot server — a root-key-table,
  no-prefix binding. One keystroke exits any attach (single chat or composited focus view),
  regardless of whether an outer personal tmux session is in the way. Overridable if `F12`
  collides with something on a given machine.
- **`remain-on-exit` is set on for every chat window.** When an agent process exits or crashes,
  the window and its final output stay visible and inspectable (badged `done`/`stuck`/`crashed`)
  instead of tmux auto-closing the window out from under Depot. Closing/archiving a finished chat
  is an explicit user action, not automatic.
- Launching a chat = `tmux -L depot new-window -t <session> "<agent command>"` in the workspace's
  directory (or `new-session` if the depot server has no sessions yet), then tag the new window
  with its `@depot_chat_id`.
- A chat's agent is config-driven exactly as in the original spec 01's `agents:` block, collapsed
  to a single `launch_args` template per agent (see "Seeding a prompt" below for how optional
  initial context fits into that one template rather than a separate background mode).

### Chat identity + restart reconciliation

Depot owns a small local manifest (chat id → project, workspace, agent, created_at) as the source
of truth for chat metadata — this is what lets chats span **many workspaces across many projects,
using whichever agent CLI the user prefers**, as one flat set of records rather than siloed
per-project state. tmux's `@depot_chat_id` user option is the cross-reference key back to a live
window, not a duplicate metadata store.

On Depot startup: list windows on the depot server, read `@depot_chat_id` off each, and reconcile
against the manifest — manifest entries with no matching live window are marked closed; any live
window without a manifest match (created outside Depot, or a lost manifest) is adopted as an
untracked chat rather than silently ignored. This reconciliation, not just "the tmux server keeps
running," is what actually delivers cross-restart persistence.

### Multi-view: join-pane compositing

To view ~3 chats at once (from any workspace/project, not just one workspace):

- Depot maintains one scratch **"focus" window** with a tmux layout (even-horizontal /
  even-vertical / tiled, chosen by pane count).
- Focusing a chat calls `tmux join-pane -s <depot:chat_window> -t <depot:focus_window>`, moving
  (not copying) that pane into the focus window's layout.
- **Important wrinkle:** each chat window holds exactly one pane, so `join-pane` removing that
  pane auto-closes the now-empty source window (tmux behavior, not a bug to work around at the
  join step). `break-pane` on exit creates a **new** window for the returned pane — it does not
  restore the original window's identity. This is fine *only* because chats are tracked by
  `@depot_chat_id`, not by window index/name (see above) — Depot re-tags the new window with the
  same chat id after `break-pane` and the manifest is updated, so the chat is "the same chat" to
  the user even though its underlying tmux window number changed.
- Un-focusing (or closing the composite view) calls `break-pane` for each pane in the focus
  window — the chat keeps running throughout, nothing is killed, only its window identity churns.
- Depot attaches to the **focus window** (`tmux -L depot attach -t focus`), suspending itself like
  today's shell suspend; the shared root-key `F12` detach binding (above) returns to the Depot TUI.
- Attaching to a **single** chat (not composited) is the same mechanism with a 1-pane "focus"
  window — no special-casing needed.

### State signal: output-pattern heuristics

- Each chat window's output is streamed via `tmux pipe-pane` to a per-chat log file under Depot's
  state dir, not polled with repeated `capture-pane` calls — push-based, scales fine at ~10
  concurrent chats, and doubles as a persisted transcript. Reuses the same tail/pump pattern
  Depot's dev-server `LogScreen` already implements.
- Classify into `running` / `idle` / `needs-input` / `done` / `stuck` via pattern matching:
  known CLI prompt strings (e.g. Claude Code's `>` prompt at rest), a plain shell prompt after the
  agent process exits (`done`), no output for N seconds while the process is still alive
  (`stuck`/`idle` — heuristic, expect false positives, tune the threshold empirically).
- This is intentionally coarse for v1. It's a heuristic layered on top of the multiplexer, not a
  subsystem the whole cockpit is designed around (per Q3).

### UI

- Existing project → workspace → chat tree, each chat row gets a small state badge from the
  heuristic above (`● running` / `◆ needs-you` / `✓ done` / `? stuck`).
- `o` (or a renamed key) on a chat → attach (single-pane focus window as described above).
- A **focus/multi-select** action lets the user tag ~3 chats (any workspace) and open them
  together as one composited view via join-pane.
- New chat: pick a workspace → pick/confirm an agent (config-driven `agents:` list, reused from
  the original spec) → optional prompt text → `new-window` in the depot tmux server.

### Inbound capture: adapter interface + first adapter

Generic contract, so Datadog/Slack can be added later without redesign:

```
InboundItem(source, external_id, title, context_text, suggested_project, url)
```

An adapter's job: poll its source on an interval, map results to `InboundItem`s, dedupe by
`(source, external_id)`, and surface new ones in Depot's UI as **candidates** — the user picks
"open as new chat," which creates/reuses a workspace and launches a chat seeded with
`context_text` (+ `url`) using the seeding rule above (positional-arg seed if the agent's CLI
supports it, `send-keys` once ready otherwise) — the chat remains interactive after the seed
either way, it is never a one-shot headless run.

**v1 adapter: GitHub issues.** Poll issues (assigned to the user, or matching a configured
label) via the existing GitHub token. Maps to `InboundItem(source="github_issue", external_id=<issue
url>, title=<issue title>, context_text=<issue body>, suggested_project=<matched from repo
config>, url=<issue url>)`.

Datadog (error-log URL → fetched context) and Slack (channel ask → message text) are **specced as
future adapters behind this same interface**, not built in v1.

## Decomposed tasks

### 1.1 — Depot-managed tmux server lifecycle + restart reconciliation *(T2)*
On Depot startup, ensure the `depot` tmux server (`-L depot`) exists (start it if not) and set the
server-wide `F12` root-key detach binding and `remain-on-exit on`; on exit, leave the server
running. On every startup, list windows, read `@depot_chat_id` off each, and reconcile against the
local manifest (mark missing-window entries closed; adopt untracked windows).
**Acceptance:** killing and restarting Depot does not kill any chat; after a restart, every chat
the manifest knew about is correctly matched back to its live tmux window via `@depot_chat_id`,
not by window index.

### 1.2 — Chat model + config-driven agents *(T2)*
Add `Chat` (uuid, project, workspace, agent, tmux window ref) plus the manifest store, and
reuse/adapt the `agents:` config block from the original spec 01 as a single `launch_args`
template per agent, with an optional `seed_via: arg | send_keys` field (arg = positional prompt
support, send_keys = fallback injection once ready).
**Acceptance:** `load_agents()` returns configured agents including `seed_via`; a `Chat` can be
constructed from a workspace + agent choice and persisted to the manifest with a stable uuid.

### 1.3 — Launch a chat *(T2)*
New-chat flow: pick workspace → pick agent → optional prompt → `tmux new-window`/`new-session` on
the depot server running the agent's command in the workspace directory, tagged with
`@depot_chat_id`. If a prompt is given and `seed_via: send_keys`, wait for the readiness heuristic
(1.6) before injecting it.
**Acceptance:** launching Claude Code as a chat starts a real `claude` process in a tagged tmux
window at the correct workspace path; window persists after Depot exits; a seeded launch via
either `seed_via` mode ends in an interactive chat, not a one-shot exit.

### 1.4 — Attach / detach (single chat) *(T2)*
`o` on a chat → build a 1-pane focus window (join-pane if needed) → `suspend()` +
`tmux -L depot attach -t focus` → on detach (`F12`), return to Depot, re-tag the broken-out
window's `@depot_chat_id`, and refresh state.
**Acceptance:** attaching drops into the real running chat; `F12` returns cleanly to the dashboard
whether or not Depot itself was launched from inside a personal tmux session; the chat keeps
running and is still tracked correctly under its stable id afterward.

### 1.5 — Multi-chat focus view (join-pane/break-pane) *(T3)*
Multi-select ~3 chats → join their panes into the focus window with a tiled layout → attach →
on exit, `break-pane` each back into its own new window and re-tag `@depot_chat_id` + update the
manifest's window ref for each.
**Acceptance:** three chats from three different workspaces can be viewed simultaneously in one
tiled attach; after detaching, all three chats are tracked correctly in their own independent
windows (new window identities are fine; stable chat ids are not lost), still running, with no
lost output.

### 1.6 — State heuristic + tree badges *(T2)*
Implement `pipe-pane` log streaming per chat and the output-pattern classifier reading it; wire
badges into the existing tree. This is also the readiness signal 1.3's `send_keys` seeding waits on.
**Acceptance:** a chat sitting at an agent's idle prompt shows `needs-you`/`idle` appropriately; a
chat whose process has exited shows `done` (visible thanks to `remain-on-exit`, not a vanished
window); thresholds are tunable constants, not hardcoded magic numbers buried in logic.

### 1.7 — Inbound capture interface + GitHub adapter *(T3)*
Define `InboundItem` and the adapter registration contract; implement the GitHub issue poller;
surface new items in the UI with an "open as chat" action that creates/reuses a workspace and
seeds the first prompt.
**Acceptance:** a real assigned GitHub issue appears as a candidate in Depot; accepting it creates
a workspace (or reuses an existing one) and launches a chat whose first prompt includes the issue
title/body/URL.

### 1.8 — Real verification *(T1)*
Per the project's "don't claim done on unrun code": one multi-chat focus session (3 real chats,
3 different workspaces) and one real GitHub-issue-to-chat run, observed end to end, documented.
**Acceptance:** documented real run covering 1.4, 1.5, and 1.7.

## Decisions still open (deferred, not blocking v1)

- **D-heuristic-tuning** — idle/stuck thresholds and prompt-pattern list per agent will need
  empirical tuning once real chats are running (1.6/1.8).
- **D-adapter-order** — Datadog vs Slack as the second inbound adapter: revisit after the GitHub
  adapter ships and proves the interface out.
- **D-f12-collision** — if `F12` turns out to already be bound to something on a given machine's
  terminal/OS layer, it's a one-line config override to a different root-key binding, not a
  redesign; not worth pre-emptively solving without a concrete collision.

## Connection to the other specs

- **→ spec 02 (harness config, deferred):** still valid as written. `active-spec` binding (2.5)
  is a natural fit for chat launch (1.3) once built — a chat can default its prompt/context to
  the workspace's bound spec. Not built in v1.
- **→ spec 03 (Life OS, deferred):** still valid as written. The cockpit's chats are the "workspace
  → session" entities Layer B/C would eventually surface in a shared ledger. Not built in v1.
