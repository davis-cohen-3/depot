---
status: superseded        # D2 resolved → ADR 0003 (parser tolerance, opaque section bodies)
tier: T3
hotspots: []
---

# 03 · `workspace.md` durability

> Part of the [workspace lifecycle hardening](./README.md) epic — read its **Shared context**,
> **Epic-level decisions**, and **D2** first.

## Goal
An agent can never brick a workspace's durable memory by writing ordinary Markdown into a free-text
field. Today `initialize`/`checkpoint` write `title`/`objective`/`current_position`/`next_milestone`
straight into `workspace.md`, and any value containing a line starting with `## ` desyncs the exact
heading-count parser in `codec.py` — after which `orient`, `checkpoint`, and `validate` all fail
with `invalid_workspace` and there is **no repair path**. Reproduced live with a two-line objective.

## Approach

### The mandatory backstop (NOT decision-gated)
Before committing any write to `workspace.md`, run a **`parse(render(x))` round-trip self-check**; if
it doesn't reproduce the intended structure, the write is rejected *before* it lands (a clean
`WorkspaceError`, existing memory untouched) rather than persisted into an unparseable state. This is
required regardless of D2 and is the safety net that makes "bricked on write" impossible.

### The structural fix (resolved → [ADR 0003](../../agent_docs/adr/0003-workspace-md-opaque-section-bodies.md))
**Parser tolerance** — `codec.parse_workspace` parses by *known* section headings and treats each
section body as opaque text, so a `##` inside a body is content, not a delimiter. This preserves the
ADR-0001 promise that `.workspace/` is human-readable and hand-editable. (Escaping-on-write was
rejected — see ADR 0003.)

## Task decomposition
1. Round-trip self-check in the write path (`service.initialize` + `service.checkpoint`, and any
   other `render_workspace`→disk site) — deps: none
2. Parser tolerance in `codec.py` — parse by known headings, section bodies opaque (ADR 0003) — deps: none

## Acceptance criteria
- [ ] #1: `initialize`/`checkpoint` with a field value containing `\n\n## Heading\n\n...`
  persists and reparses cleanly (parser tolerance); anything the parser still can't represent is
  rejected with a clear `WorkspaceError`, prior `workspace.md` byte-unchanged (backstop) — **never** a
  silently-bricked file. Regression test = the review's `##`-in-objective reproduction.
- [ ] round-trip holds for a representative corpus of agent-style Markdown (lists, `##`/`###`,
  code fences, `---` rules) in every free-text field.
- [ ] `make check` green; existing `test_workspace_codec.py` / `test_workspace_service.py` pass.

## Out of scope
- Retroactively repairing already-bricked files (none in prod; a one-off `depot workspace repair`
  for *content* could be a follow-up, distinct from the existing identity-repair).
- `schema`-version validation and the `artifacts/`-subdir validation gap — fold into task 06.

## Risk hotspots touched
- none (no auth/migration/network/spend). Standard review.

## Context pointers
- `src/depot/workspace/codec.py` — `parse_workspace:90`, `render_workspace`
- `src/depot/workspace/service.py` — `initialize:74`, `checkpoint:243` (the write sites)
- `src/depot/cli.py` — `CheckpointInput` / init input models (min_length only today)
- Test seam: `tests/test_workspace_codec.py` (round-trip), `tests/test_workspace_service.py`

## Verification
- gate: `make check`
- `verify-before-done`: drive `WorkspaceService.initialize` with a `##`-bearing objective, then call
  `orient`/`validate` and confirm the workspace is usable (tolerance) or the write was refused with
  memory intact (backstop) — exactly the review reproduction, now green.
