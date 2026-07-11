# Depot roadmap — decomposed specs

Depot today is a single-pane TUI for everyday worktree work (list / create / archive
worktrees, run dev servers, tail logs, create PRs). This roadmap takes it toward its real
purpose: **a conductor.build replacement — the cockpit for all of Davis's coding-agent
interaction across many projects** — that plays well with the user's custom Claude Code harness,
and eventually becomes the coding-workstream surface of the Life OS hub.

> **2026-07-10 reframe:** a brainstorm session (`thoughts.md`) found that spec 01 as originally
> written was too narrow — a one-shot agent launcher, not the daily-driver cockpit Depot is
> actually meant to be. Spec 01 has been rewritten as **[`01-session-cockpit.md`](01-session-cockpit.md)**;
> the original is kept at [`01-agent-launcher.md`](01-agent-launcher.md) for its reusable
> config-driven `agents:` idea. Specs 02 and 03 below are still valid as written but are **deferred
> past v1** — the cockpit ships first, on its own.

Three roadmap items, one through-line — with the cockpit now understood as the foundation the
other two build on, not one segment of equal size.

## The through-line

The single pipeline that connects all three features is the **Life OS "Type-A coding spoke"
seam**, built incrementally inside Depot:

```
pick/write a spec ──▶ bind it to a workspace ──▶ open a chat with an agent ──▶ agent opens a PR ──▶ human reviews & merges
   (spec 02)          (.claude/active-spec)         (spec 01 cockpit)          (existing `p`)        (hub back-gate, spec 03)
    front-gate            front-gate                autonomous middle           back-gate              back-gate
```

- The **front-gate** (approve the spec) and **back-gate** (review the PR) are exactly where
  Life OS puts the human on a HIGH-blast-radius capability. The autonomous middle runs with
  bypass-permissions — which is how the user already works when the agent has enough context.
- This pipeline is **one supported flow through the cockpit, not a mandate** — most chats won't be
  bound to a spec at all. The cockpit (spec 01) is the general-purpose surface; the pipeline is a
  pattern of use, not the architecture.

## The three items

| # | Spec | One-liner | Status |
|---|------|-----------|--------|
| 1 | [Session cockpit](01-session-cockpit.md) | Multi-chat, tmux-backed cockpit: launch/re-attach/view-multiple concurrent agent chats across workspaces, with GitHub-issue inbound capture | **⛔ UI layer superseded 2026-07-11** — substrate stands; **the active v1 spec is the [agent-dashboard epic](../../specs/agent-dashboard/README.md)** (daemon + web shell over tmux; design re-resolved same day, tasks 01–11 ready) |
| 2 | [Harness config viewer/editor](02-harness-config.md) | View & edit the *config surface* of the custom harness from inside Depot; bind a workspace to a spec | Deferred past v1, still valid as written |
| 3 | [Life OS integration](03-life-os-integration.md) | Group workspaces by **scope/workstream**; define the ledger + spoke contract so Depot becomes the hub's coding surface | Deferred past v1, still valid as written |

## Sequencing

1. **Session cockpit (v1), and only this, for now.** Everything else in this roadmap builds on top
   of reliable multi-chat multiplexing existing at all — ship it standalone before layering
   anything else on.
2. **Harness config, later.** Makes Depot harness-aware and delivers spec-binding (the front-gate
   the cockpit's inbound-capture/spec flows can use). Independent of the hub; not blocking v1.
3. **Life OS integration, last, in layers.** The near-term "scopes view" is independent and can
   land whenever. The ledger/spoke contract is forward-looking and should be co-designed with the
   Life OS specs, since **the hub does not exist yet** — Depot builds toward the seam, it does not
   integrate with running code.

## Cross-cutting decisions (resolve once, apply everywhere)

These affect more than one spec; each spec references back here.

- **CC-1 — Process supervision (superseded).** Originally: generalize `ServerManager`'s
  `(project, worktree)` key to `(project, worktree, kind)` for one dev process + one agent process
  per worktree. The session-cockpit rewrite replaces this entirely — chats live in an isolated
  tmux server, not `ServerManager` handles, and a workspace can hold many concurrent chats, not
  one. `ServerManager` remains as-is for dev servers only. *(See `01-session-cockpit.md`.)*
- **CC-2 — Config schema growth.** `projects.yaml` gains top-level `agents:` (spec 1),
  `scopes:` and per-`project` `scope`/`agents` overrides (spec 3). Keep the real registry at
  `~/.config/depot/projects.yaml` and the repo copy `config/projects.example.yaml` byte-in-sync —
  every schema change touches both.
- **CC-3 — The ledger is the hub's, not Depot's.** When the hub exists it owns the SQLite ledger
  (sessions/tasks/approvals/cost). Depot is a **read-first** consumer and later an event emitter.
  Depot must not become the source of truth for cross-domain state. *(See spec 03.)*
- **CC-4 — Blast-radius gating.** Anything autonomous + irreversible (a bypass-perms background
  run; later, hub-dispatched work) gets a confirm step in Depot, mirroring Life OS's per-capability
  gate. Reads/launches are cheap; the human approves at the spec and at the PR.

## Status

Design only. No code written for any item yet. Each spec below decomposes into ordered,
context-sized tasks with acceptance criteria and an explicit "decisions needed" list. Open
decisions are called out rather than guessed — resolve them before building each task.
