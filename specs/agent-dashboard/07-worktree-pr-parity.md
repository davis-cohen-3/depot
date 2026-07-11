---
status: ready
tier: T3
hotspots: [destructive-archive]
---

# 07 · Worktree + PR parity (port the TUI's daily loop)

> Part of the [agent-dashboard epic](./README.md). **Depends on [04](./04-web-shell.md).**
> May run in parallel with 05/06 and 08.

## Goal
Everything the Textual dashboard does for worktrees and PRs, from the web shell: create (with
setup script + harness travel), archive, PR create, PR status.

## Approach (resolved at the epic level)
`worktrees.py` survives as the implementation; the daemon wraps it. Two corrections while
porting: `create_worktree`'s synchronous setup run (600s timeout) moves off the event loop
(`asyncio.to_thread`), and its output streams to the UI as text lines over the events WS (long
setups are opaque today; a tmux-window-based setup runner was considered and rejected for v1 —
keep the port simple). Archive stays two-step:
`archive_cmd` then `git worktree remove --force` — UI confirm dialog is mandatory (destructive;
mirror the TUI's ConfirmScreen behavior). PR create becomes non-interactive: a small form
(title/body, prefilled from branch + commits) → `gh pr create -t -b`; PR status ports
`pr_status.py` behind `/api` with the same never-block discipline (thread offload).

## Task decomposition
1. `POST /api/workspaces` (create + streamed setup output) + `POST .../archive` (confirmed).
2. UI: new-workspace flow (project → branch name), archive with confirm — deps: #1.
3. `POST .../pr` (form → `gh pr create`) + `GET .../pr` status in the tree — deps: #1.

## Acceptance criteria
- [ ] Creating a melting-v2 workspace runs `make setup` + `install-harness.sh` (harness travel
      proven — `.claude/` present in the new worktree) with output visible in the UI.
- [ ] Archive requires an explicit confirm; a running dev server in that worktree blocks or is
      stopped first (no orphaned tmux sessions after archive).
- [ ] PR created from the form exists on GitHub with the given title/body; tree shows `#N open`.
- [ ] `make check` green.

## Out of scope
Dev-server lifecycle itself (08); diff review (09); inbound issue → workspace (fast-follow).

## Context pointers
- `src/depot/worktrees.py`, `src/depot/pr_status.py` — ported, not rewritten.
- `lib/install-harness.sh` + `projects/*/setup.sh` — the travel mechanism create must preserve.

## Verification
Gate + a real create→PR→archive cycle on a throwaway branch (verify-before-done).
