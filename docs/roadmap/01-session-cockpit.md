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
| — | State signal mechanism | **Output-pattern heuristics** — Depot tails each pane's scrollback and pattern-matches known prompt/idle markers. No agent-specific hooks required, consistent with the agent-agnostic substrate. |
| — | Multi-view / re-attach UX | **Dynamic join-pane compositing** on an isolated tmux server (see below). |
| — | v1 scope | **Cockpit only.** Harness config (02) and Life OS/ledger (03) are explicitly deferred. |

## Design

### Substrate: isolated tmux server

Depot runs its own tmux server on a private socket — `tmux -L depot` — fully separate from any
personal tmux the user runs elsewhere. This sidesteps nested-tmux key collisions entirely rather
than trying to remap prefixes around an existing tmux setup.

- **One tmux window per chat**, named/keyed by `(project, workspace, chat_id)`.
- Launching a chat = `tmux -L depot new-window -t <session> -n <chat_id> "<agent command>"` in
  the workspace's directory (or `new-session` if the depot server has no sessions yet).
- A chat's agent is config-driven exactly as in the original spec 01's `agents:` block
  (`command`, `interactive_args`/`background_args` collapse into one thing now — every chat is
  just "the command running in this pane," there's no separate interactive/background mode).

### Multi-view: join-pane compositing

To view ~3 chats at once (from any workspace/project, not just one workspace):

- Depot maintains one scratch **"focus" window** with a tmux layout (even-horizontal /
  even-vertical / tiled, chosen by pane count).
- Focusing a chat calls `tmux join-pane -s <depot:chat_window> -t <depot:focus_window>`, moving
  (not copying) that pane into the focus window's layout.
- Un-focusing (or closing the composite view) calls `break-pane` to return each pane to its own
  dedicated window, unmodified — the chat keeps running throughout, nothing is killed.
- Depot attaches to the **focus window** (`tmux -L depot attach -t focus`), suspending itself like
  today's shell suspend; a dedicated Depot-set detach key (not the user's personal tmux prefix,
  since this is a separate server/socket) returns to the Depot TUI.
- Attaching to a **single** chat (not composited) is the same mechanism with a 1-pane "focus"
  window — no special-casing needed.

### State signal: output-pattern heuristics

- A background poller (or tmux `pipe-pane` piping to a log file Depot tails, whichever proves
  more reliable in testing) watches each chat's pane output.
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
"open as new chat," which creates/reuses a workspace and seeds the first chat prompt with
`context_text` (+ `url`).

**v1 adapter: GitHub issues.** Poll issues (assigned to the user, or matching a configured
label) via the existing GitHub token. Maps to `InboundItem(source="github_issue", external_id=<issue
url>, title=<issue title>, context_text=<issue body>, suggested_project=<matched from repo
config>, url=<issue url>)`.

Datadog (error-log URL → fetched context) and Slack (channel ask → message text) are **specced as
future adapters behind this same interface**, not built in v1.

## Decomposed tasks

### 1.1 — Depot-managed tmux server lifecycle *(T1)*
On Depot startup, ensure the `depot` tmux server (`-L depot`) exists (start it if not); on exit,
leave it running (chats persist across Depot restarts — this is the whole point of using tmux).
**Acceptance:** killing and restarting Depot does not kill any chat; `tmux -L depot list-windows`
still shows all chats after a Depot restart.

### 1.2 — Chat model + config-driven agents *(T2)*
Add `Chat` (project, workspace, chat_id, agent, tmux window ref) and reuse/adapt the `agents:`
config block from the original spec 01 (single command + args, no interactive/background split).
**Acceptance:** `load_agents()` returns configured agents; a `Chat` can be constructed from a
workspace + agent choice.

### 1.3 — Launch a chat *(T2)*
New-chat flow: pick workspace → pick agent → optional prompt → `tmux new-window`/`new-session` on
the depot server, running the agent's command in the workspace directory.
**Acceptance:** launching Claude Code as a chat starts a real `claude` process in a tmux window at
the correct workspace path; window persists after Depot exits.

### 1.4 — Attach / detach (single chat) *(T2)*
`o` on a chat → build a 1-pane focus window (join-pane if needed) → `suspend()` +
`tmux -L depot attach -t focus` → on detach, return to Depot and refresh state.
**Acceptance:** attaching drops into the real running chat; detaching (via Depot's dedicated
detach key) returns cleanly to the dashboard; the chat keeps running.

### 1.5 — Multi-chat focus view (join-pane/break-pane) *(T3)*
Multi-select ~3 chats → join their panes into the focus window with a tiled layout → attach →
on exit, `break-pane` each back to its own window.
**Acceptance:** three chats from three different workspaces can be viewed simultaneously in one
tiled attach; after detaching, all three chats are back in their own independent windows, still
running, with no lost output.

### 1.6 — State heuristic + tree badges *(T2)*
Implement the output-pattern poller/classifier; wire badges into the existing tree.
**Acceptance:** a chat sitting at an agent's idle prompt shows `needs-you`/`idle` appropriately; a
chat whose process has exited shows `done`; thresholds are tunable constants, not hardcoded magic
numbers buried in logic.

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

- **D-tmux-detach-key** — exact keybinding for Depot's dedicated detach (must not collide with
  anything the agent CLIs themselves use, e.g. Claude Code's own key handling). Pick during 1.4
  implementation, not a design blocker.
- **D-heuristic-tuning** — idle/stuck thresholds and prompt-pattern list per agent will need
  empirical tuning once real chats are running (1.6/1.8).
- **D-adapter-order** — Datadog vs Slack as the second inbound adapter: revisit after the GitHub
  adapter ships and proves the interface out.

## Connection to the other specs

- **→ spec 02 (harness config, deferred):** still valid as written. `active-spec` binding (2.5)
  is a natural fit for chat launch (1.3) once built — a chat can default its prompt/context to
  the workspace's bound spec. Not built in v1.
- **→ spec 03 (Life OS, deferred):** still valid as written. The cockpit's chats are the "workspace
  → session" entities Layer B/C would eventually surface in a shared ledger. Not built in v1.
