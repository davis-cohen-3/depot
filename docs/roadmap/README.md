# Depot roadmap — decomposed specs

Depot today is a single-pane TUI for everyday worktree work (list / create / archive
worktrees, run dev servers, tail logs, create PRs). This roadmap takes it toward its real
purpose: **an operating system for coding agents** that plays well with the user's custom
Claude Code harness, and eventually becomes the coding-workstream surface of the Life OS hub.

Three roadmap items, one through-line.

## The through-line

The single pipeline that connects all three features is the **Life OS "Type-A coding spoke"
seam**, built incrementally inside Depot:

```
pick/write a spec ──▶ bind it to a worktree ──▶ launch a background agent ──▶ agent opens a PR ──▶ human reviews & merges
   (spec 02)          (.claude/active-spec)      (bypass-perms, spec 01)      (existing `p`)        (hub back-gate, spec 03)
    front-gate            front-gate                autonomous middle           back-gate              back-gate
```

- The **front-gate** (approve the spec) and **back-gate** (review the PR) are exactly where
  Life OS puts the human on a HIGH-blast-radius capability. The autonomous middle runs with
  bypass-permissions — which is how the user already works when the agent has enough context.
- Every roadmap feature is one segment of this pipeline. Build them in order and each is
  independently useful; together they are the coding spoke.

## The three items

| # | Spec | One-liner | Depends on |
|---|------|-----------|-----------|
| 1 | [Agent launcher](01-agent-launcher.md) | `o` → launch an agent (interactive *or* supervised background run) instead of a bare shell | existing `ServerManager` + `suspend()` patterns |
| 2 | [Harness config viewer/editor](02-harness-config.md) | View & edit the *config surface* of the custom harness from inside Depot; bind a worktree to a spec | nothing hard; connects to 1 via `active-spec` |
| 3 | [Life OS integration](03-life-os-integration.md) | Group workspaces by **scope/workstream**; define the ledger + spoke contract so Depot becomes the hub's coding surface | the hub (not built yet) — near-term parts are independent |

## Sequencing

1. **Agent launcher first.** Highest value, self-contained, reuses everything Depot already has
   (process supervision, log viewer, suspend/attach). Delivers the interactive + background modes
   the user asked for.
2. **Harness config second.** Makes Depot harness-aware and delivers spec-binding, which is the
   front-gate the background launcher needs. Independent of the hub.
3. **Life OS integration last, in layers.** The near-term "scopes view" (grouping workspaces by
   workstream) is independent and can land any time. The ledger/spoke contract is forward-looking
   and should be co-designed with the Life OS specs, since **the hub does not exist yet** — Depot
   builds toward the seam, it does not integrate with running code.

## Cross-cutting decisions (resolve once, apply everywhere)

These affect more than one spec; each spec references back here.

- **CC-1 — Process supervision.** `ServerManager` is keyed by `(project, worktree)` and assumes
  one process per worktree. Background agents are also long-running per-worktree processes, and a
  worktree may run a dev server *and* an agent at once. Generalize the key to
  `(project, worktree, kind)` where `kind ∈ {dev, agent}`, add a `kind` field to the handle, and
  parameterize `LogScreen`'s title. This is a small change that specs 1 and 3 both rely on.
  *(See spec 01, task 1.3.)*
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
