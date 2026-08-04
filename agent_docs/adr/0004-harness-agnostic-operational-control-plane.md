---
number: 0004
title: Keep Depot as a harness-agnostic operational control plane
status: accepted
date: 2026-08-03
supersedes: 0001, 0003
---

# 0004. Keep Depot as a harness-agnostic operational control plane

## Context

Depot's earlier workspace-memory and Agent OS framing made the control plane responsible for
semantic context, checkpoints, provider behavior, and harness lifecycle. That boundary conflicts
with Melting v2 and with the requirement that any native provider harness remain independently
usable.

## Decision

Depot will be a harness-agnostic operational cockpit for repositories, Git worktrees, files, Git
state, dev applications, and persistent provider-neutral agent sessions. Git and tagged tmux
sessions are live truth; SQLite stores only operational metadata that cannot be reconstructed
cleanly. `.workspace/` is optional harness-owned Markdown that Depot may render read-only, but Depot
will not initialize, validate, repair, checkpoint, interpret, or require it. A configured launcher
only starts an opaque process in a worktree and attaches it to a persistent terminal.

## Consequences

The V1 surface stays small and works across Claude, Codex, and future providers without adapters,
workflow semantics, transcript storage, or a second harness. Multiple sessions and concurrent
writers in one worktree are ordinary supported state; Depot exposes them without imposing a
single-writer policy. The cost is that provider-specific classifier states, notifications,
workflow buttons, PR automation, and semantic workspace operations are deferred until repeated
dogfooding justifies them. Existing workspace-memory and parser decisions are superseded; ADR 0002
continues to govern authenticated phone access.
