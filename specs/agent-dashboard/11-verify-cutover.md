---
status: superseded
tier: T3
hotspots: [deletion]
---

# 11 · End-to-end verification + cutover (retire the TUI and conductor)

> Part of the [agent-dashboard epic](./README.md). **Depends on all prior tasks.** This task IS
> the epic's Definition of Done.
>
> **2026-07-22 — the deletion half shipped early, by explicit approval,** in the repo cleanup:
> `src/depot/app.py`, `src/depot/screens/`, and `src/depot/servers.py` are gone, the `depot`
> console script routes entirely through the CLI (bare `depot` prints help), and `textual` is
> out of pyproject + uv.lock (`grep -ri textual src/` is clean). Remaining scope here: the
> parity walkthrough, conductor retirement, and epic close-out.

## Goal
Prove daily-loop parity on real work, then delete the Textual TUI. After this task, Depot's web
shell is the only cockpit.

## Approach
Run and document the parity walkthrough (below) over at least one real working day. Only then
the cutover commit: delete `src/depot/app.py` + `src/depot/screens/`, remove the `depot` console
script's TUI entry (repoint or drop), update `README.md`, and mark the epic done in this folder
+ the roadmap. Git history is the archive — no dead code kept "just in case".

## The parity walkthrough (each item observed on real projects, not test fixtures)
1. Create a worktree (setup + harness travel verified) → launch a chat with a profile + seeded
   prompt → work in it from the desktop PWA.
2. Three chats across ≥2 projects visible simultaneously; badges move; an ntfy push arrives on
   the phone for a `needs-input`, tap lands in that chat, reply from bed.
3. Dev server: start, hit it in a browser via its DEPOT_PORT, daemon restart mid-run, server
   survives, pane re-attaches, crash it, see `crashed` + inspectable output.
4. Diff pane while an agent edits; open the workspace's spec markdown beside it.
5. PR from the form; status appears. Archive a workspace (dimmed, retained) then unarchive it.
   Trash a worktree (confirm flow) cleanly — a live dev server blocks it (409) until stopped; after
   trash its chat sessions are gone and no tmux orphans remain.
6. Daemon `make deploy` mid-day: nothing user-visible dies except a WS blip.

## Task decomposition
1. Execute + document the walkthrough (fix-forward small gaps found; anything structural →
   hard-stop back to plan).
2. Cutover deletion + README/roadmap updates — deps: #1 signed off by Davis explicitly.

## Acceptance criteria
- [ ] The documented walkthrough exists in `specs/agent-dashboard/sessions/` with evidence
      (what was run, what was seen) — every numbered item covered.
- [ ] **Davis has explicitly approved cutover** (deletion is not a build-run judgment call).
- [ ] Post-deletion: `make check` green; `grep -r "textual"` finds nothing in `src/`;
      `pyproject.toml` drops the textual dependency.

## Out of scope
Any new feature. Fast-follows (inbound capture, inline diff comments, quick-reply, hook
enrichment, Tauri) start their own planning after this lands.

## Context pointers
- Epic README exit criterion; Q9/Q10 decisions in `thoughts.md`.

## Verification
This task is verification. The gate still runs on the deletion commit.
