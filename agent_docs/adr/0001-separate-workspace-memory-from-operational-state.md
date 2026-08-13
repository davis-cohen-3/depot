---
number: 0001
title: Separate portable workspace memory from Depot operational state
status: superseded-by 0004
date: 2026-07-18
supersedes:
---

# 0001. Separate portable workspace memory from Depot operational state

> Superseded by [ADR 0004](./0004-harness-agnostic-operational-control-plane.md). This document
> records the retired Agent OS boundary and is historical context, not an implementation
> requirement. Depot no longer owns or requires `.workspace/` memory.

## Context

Depot must preserve meaningful work across many native Claude Code, Codex, and future-provider
chats without replacing their harnesses or making one provider's transcript the project memory.
The same worktree also has high-volume mutable runtime concerns—tmux sessions, setup, action
delivery, archive indexes, and UI state—that are poor human-facing sources of truth.

## Decision

We will keep durable semantic workspace memory in a closed, untracked, provider-neutral
`.workspace/` filesystem contract and keep rebuildable operational coordination in Depot's global
SQLite/tmux state. Agents will cross the boundary through semantic `depot workspace` commands and
explicit checkpoints rather than continuous transcript scraping.

## Consequences

Workspace context stays readable, portable, progressively disclosed, and usable by native CLIs;
Depot can rebuild UI/search indexes without owning the meaning. Operational churn does not pollute
the durable work record, and provider adapters remain thin. The cost is a carefully engineered
cross-process lock/recovery boundary for operations that touch files and SQLite, plus intentional
archive/promotion behavior because `.workspace/` is not committed. A SQLite-only ledger was
rejected because it hides context from ordinary tools and makes Depot availability mandatory; a
provider-transcript or SDK-owned model was rejected because it changes native behavior and cannot
serve mixed providers consistently.
