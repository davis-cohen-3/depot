---
number: 0005
title: Model short-lived tmux work as tagged runs, not Sessions
status: accepted
date: 2026-09-09
supersedes:
---

# 0005. Model short-lived tmux work as tagged runs, not Sessions

## Context

ADR 0004 made tagged tmux sessions live truth and confined SQLite to operational metadata that
cannot be reconstructed. That leaves a boundary question ADR 0004 did not settle: which tmux
work earns a store row. A `Session` row is durable and reconciled — `reconcile` adopts any
session tagged `@depot_session_id` + `@depot_kind`, and closes rows whose tmux session has gone.
That machinery is right for an agent you converse with across days, and wrong for a command that
runs once and ends, because reconciliation runs only at daemon boot: a short-lived run that ends
by itself leaves a row the tree renders `missing` until the daemon restarts. Dev apps already sit
on the other side of this line — tagged `@depot_dev`, no store row, state derived from tmux — but
the reason was never written down, so the next such feature had no precedent to follow.

## Decision

We will model tmux work whose lifetime is bounded and self-terminating as a **tagged run**: a
tmux session carrying its own `@depot_*` tag, with **no row in the store**, whose state is
derived from `tmux.pane_states` on each tree build and surfaced as a field on the entity it
belongs to. `Session` rows are reserved for work a user returns to — agents and terminals.
Dev apps are a tagged run; `setup_cmd` becomes one (`specs/setup-as-a-session.md`). A tagged run
must be admitted explicitly by the `_viewable` guard, and killed by any destructive path that
removes the thing it belongs to.

## Consequences

This buys a lifecycle with no bookkeeping: a run that self-terminates leaves nothing to close, so
it cannot go stale, cannot be adopted as an orphan by `reconcile`, and needs no reaping pass. It
keeps `/api/tree` a pure read — the alternative designs all wanted a write on the read path, or a
periodic reconciler, which we rejected for the same reason in audit D7. It also keeps
`SessionKind` closed at `agent | terminal`, matching the glossary, so adding a run costs no
schema and no contract churn for the store.

The costs are real. State lives only in tmux, so a tagged run does not survive the tmux server
dying, and there is no history of past runs — you can see the current one or nothing. Each new
tag needs a deliberate line in `_viewable`, which is a tuned hotspot, and a deliberate kill in
every destructive path; forget either and the run is invisible or gets its directory deleted from
under it. And the derived state is only as expressive as the pane: live, dead-with-status, gone.

Rejected: giving short-lived work a `SessionKind` and a store row, which is what we specced
first. It reads naturally and reuses more code, but a run that ends by itself then strands its
row until the next daemon restart — on every worktree creation, in the `setup_cmd` case. The
fixes each made things worse: reaping during a tree build turns a read into a write, having the
launched shell command close the row puts a SQLite write in a shell string, and leaving the row
open forever accumulates invisible state. Also rejected: a per-entity table like `dev_ports` for
run state, which duplicates liveness tmux already knows and needs its own reconciliation story —
two sources of truth for one fact.
