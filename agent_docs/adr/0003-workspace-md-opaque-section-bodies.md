---
number: 0003
title: Parse workspace.md by known headings with opaque section bodies
status: superseded-by 0004
date: 2026-07-22
supersedes:
---

# 0003. Parse workspace.md by known headings with opaque section bodies

> Superseded by [ADR 0004](./0004-harness-agnostic-operational-control-plane.md). The tolerant
> parser/write contract described here is historical; Depot no longer parses or writes
> `.workspace/` files.

## Context

`workspace.md` uses Markdown headings as both the storage format's structural delimiters and as
free-form content that agents write into fields like Objective and Current position. The v1 parser
requires an exact ordered heading set, so any field value containing a line that begins with `## `
desyncs it and permanently bricks the file — with no repair path. Agents routinely write `##`
subheadings in status prose, so this is a mainline failure, not an edge case, and it destroys the
durable memory the feature exists to protect.

## Decision

We will make the parser tolerant: parse `workspace.md` by its known section headings and treat each
section body as opaque text, so heading-like lines inside a body are content, not delimiters. In
addition, every write path performs a `parse(render(x))` round-trip self-check before committing, so
a workspace can never be persisted into an unparseable state regardless of input.

## Consequences

Free-form agent Markdown can no longer corrupt the store, and `.workspace/` stays human-readable and
hand-editable by native CLIs — the core promise of [ADR 0001](./0001-separate-workspace-memory-from-operational-state.md).
The cost is a more permissive parser that recognizes sections structurally rather than by exact
whole-file shape, and the round-trip check on every write. Escaping structural characters on write was
rejected: it fights the hand-editable promise (any manual edit re-breaks the escaping contract) and
needs symmetric unescape on read. The round-trip self-check is kept as a backstop under either model.
Implemented by [specs/workspace-lifecycle-hardening/03-workspace-md-durability.md](../../specs/workspace-lifecycle-hardening/03-workspace-md-durability.md).
