---
status: done
tier: T1
hotspots: []
---

# Enforce Python type hints with mypy in the quality gate

## Problem / Solution
- **Problem:** `CLAUDE.md` mandates full type hints on every file, and [`make/gate.mk:1-2`](../make/gate.mk)
  documents that nothing enforces it. Verified on this branch: 12 strict-mode violations exist in
  `src/` today, 8 of them functions with no parameter annotations at all. The convention is
  aspirational, not verified — exactly the gap the external review named.
- **Solution:** `mypy --strict` over `src/`, wired into `GATE_STEPS`, with all 12 existing
  violations fixed so it lands green with no suppressions and no baseline.

## Approach & design   (RESOLVED — execute, do not re-decide)
Chosen: **mypy in strict mode, over `src/` only.**

**Why strict rather than default:** on this branch mypy's default mode reports exactly 1 issue
([`daemon/tree.py:97`](../src/depot/daemon/tree.py), a cosmetic loop-variable reuse that is
`None`-guarded at runtime) — a default-mode gate would enforce essentially nothing. Strict reports
12, and 11 are direct violations of the rule `CLAUDE.md` already states (8 × `no-untyped-def`,
3 × bare `dict`). Strict is what makes the gate enforce the convention the repo claims to hold.
The usual objection to strict on a FastAPI codebase — `untyped-decorator` noise from route
decorators — **does not apply here**: this branch produces zero such errors (the count fell 30 → 12
versus `main` after the control-plane restructure). Measured, not assumed.

Key decisions:
- **Tool:** `mypy` + `types-PyYAML` added to `[dependency-groups] dev` in `pyproject.toml`, lower
  bounds only, matching that group's existing style.
- **Config:** `[tool.mypy]` in `pyproject.toml` — `strict = true`, `python_version = "3.12"`,
  `files = ["src"]`.
- **Scope:** `src/` only. `tests/` is deliberately excluded this pass — monkeypatch/fixture idioms
  trip strict heavily, ruff already covers `tests/`, and gating them is separate work.
- **The 12 fixes are annotations, not refactors:** 8 × add parameter types (argparse `Namespace`
  and similar), 3 × parameterize bare `dict`, 1 × rename the reused loop variable in `tree.py:97`.
  If any fix starts to require a signature or control-flow change, stop and flag it — that is a
  design question, not this task.
- **No `# type: ignore` and no baseline file.** The point is to land green; a suppression is a
  silent re-opening of the same hole.
- **Gate:** new `typecheck:` target running `uv run mypy src`; `typecheck` appended to
  `GATE_STEPS`. The "no typechecker is configured yet" comment at `make/gate.mk:1-2` becomes false
  and is deleted.

## Task decomposition   (ordered)
1. Add `mypy` + `types-PyYAML` to the dev group; add `[tool.mypy]` with `strict = true` — deps: none
2. Fix the 12 strict violations — deps: #1
3. Add the `typecheck` gate target + `GATE_STEPS` entry; delete the stale comment — deps: #2

## Acceptance criteria
- [x] #1: `uv run mypy src` runs from a fresh `make setup` with no missing-stub errors
- [x] #2: `uv run mypy --strict src` reports **0 errors**, with zero `# type: ignore` added
- [x] #3: `make check` runs the typecheck step and is green
- [x] **Negative control:** introducing a deliberate annotation error makes `make check` fail
- [x] `make/gate.mk` no longer claims a typechecker is unconfigured

## Out of scope
- Typechecking `tests/` (separate pass)
- Typed API response models — that is [`api-contract-codegen.md`](./api-contract-codegen.md),
  which lands **on top of** this spec
- Re-evaluating pyright / ty — mypy is chosen; do not re-litigate here

## Context pointers
- [`make/gate.mk:1-3`](../make/gate.mk) — the stale comment + `GATE_STEPS`
- [`pyproject.toml:23-29`](../pyproject.toml) — dev dependency group; `:31` — where `[tool.mypy]` goes
- Violation sites (verified 2026-08-09 at `39e97c7`):
  `install.py:17,86` · `doctor.py:58,124,140,169` · `cli.py:54,63` · `config.py:25,47,60` ·
  `daemon/tree.py:97`

## Verification
- gate: `make check` green with the new step
- **negative control (required):** add a bogus annotation, confirm `make check` fails on it, revert.
  A gate step that has never been seen to fail is not evidence that it bites.
