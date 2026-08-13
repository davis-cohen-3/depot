---
status: done
tier: T2
hotspots: []
---

# Make the daemon↔PWA API contract machine-checked

## Problem / Solution / User stories
- **Problem:** the HTTP contract is written twice with nothing tying the halves together. Nine
  `/api/*` routes return bare `dict[str, object]` / `dict[str, str]`, so FastAPI generates no
  usable response schema; [`web/src/api.ts`](../web/src/api.ts) hand-mirrors 15 interfaces and
  casts every response with `as T`, which is erased at runtime. Rename or retype a backend field
  and `make check` stays green on **both** sides while the cockpit silently breaks — no test, no
  type, and no schema fails.
- **Solution:** give every API route a typed response model, generate the TypeScript payload types
  from the resulting OpenAPI schema, and fail the gate when the committed generated types drift
  from the schema.
- **Key user stories:**
  1. As the operator, I want a backend field rename to fail the build rather than the cockpit, so
     drift is caught at `make check` and not on my phone over the tailnet.
  2. As a builder, I want one definition of each payload, so a change doesn't depend on my
     remembering to edit a second file in another language.

## Approach & design   (RESOLVED — execute, do not re-decide)
Chosen: **typed response models → OpenAPI → generated TS**, with a drift check in the gate.

Beats **contract tests** (leaves the duplication in place; only covers payloads someone thought to
test) and **runtime validation via zod** (catches drift in the browser at runtime rather than at
build time, and ships a validation dep to the client). Generation deletes the second definition
outright, which is the actual defect.

Key decisions:
- **Backend models:** each API route declares a response model. Reuse the existing frozen
  dataclasses where a payload already mirrors one; add pydantic models where the route composes a
  projection. [`daemon/tree.py:14-74`](../src/depot/daemon/tree.py)'s four `dict[str, object]`
  builders are what actually shape the `/api/tree` payload — they get typed first and become the
  model's source, so the projection is defined once rather than restated in a model.
- **Codegen:** `openapi-typescript` (7.13.0 at time of writing) as a **web devDependency**. It
  emits types only — no runtime code, no generated client, nothing reaching the browser bundle.
- **Schema source:** a small script dumps `create_default_app().openapi()` to
  `web/src/api-schema.json`. This is a pure call — **no running daemon, no tmux, no SQLite**.
  Generated types land in `web/src/api-types.ts`, **committed**, with a `DO NOT EDIT` header.
- **The drift check is the load-bearing part.** A `contract-check` gate step regenerates schema +
  types into a temp dir and diffs against the committed files, failing on any difference. Codegen
  *without* this check prevents nothing: someone edits a route, never reruns generation, and the
  stale committed types keep compiling exactly as they do today. If only one thing from this spec
  ships, it is this step.
- **`api.ts` keeps its hand-written function signatures** (`fetchTree`, `launchSession`, …) and
  imports payload types from `api-types.ts` instead of declaring them. The `as T` casts remain
  syntactically, but now assert a *generated* type — the guarantee comes from the schema, not the
  cast.
- **Edge case:** `openapi-typescript` emits optional/nullable-heavy types wherever FastAPI marks a
  field nullable. Where today's hand-written interfaces are stricter than the real schema, the
  **generated type wins** and the call sites adapt — the hand-written stricter type was an unverified
  claim, and any resulting error is a real latent bug surfacing. Expect a handful in
  `Tree`/`WorktreeNode`.

## Task decomposition   (ordered; note dependencies)
1. Type `daemon/tree.py`'s four projection builders + add the `/api/tree` response model — deps: none
2. Add response models to the remaining `/api/*` routes — deps: #1
3. Add the schema-dump script + `openapi-typescript` devDep; generate and commit
   `api-schema.json` + `api-types.ts` — deps: #2
4. Rewire `api.ts` to import from `api-types.ts`; delete the hand-written interfaces — deps: #3
5. Add the `contract-check` gate step (regenerate → diff → fail on drift) — deps: #3

## Acceptance criteria   (per task; objective + testable)
- [x] #1–#2: every `/api/*` route declares a response model; no API route returns bare
      `dict[str, object]` or `dict[str, str]`
- [x] #3: the schema dump runs without starting a daemon (no tmux/SQLite side effects); generated
      files are committed and carry a `DO NOT EDIT` header
- [x] #4: `web/src/api.ts` declares **no** payload interfaces of its own; `npm run typecheck` passes
- [x] #5: **negative control** — renaming a backend response field and running `make check` FAILS
      on the drift check
- [x] the cockpit still loads the tree, opens a session, renders a diff, and starts/stops a dev app
      against a real `make daemon-dev`
- [x] `make check` green

## Out of scope   (explicit non-goals)
- **The `/ws/events` frame contract.** WebSocket frames don't appear in the OpenAPI schema; typing
  them is a named fast-follow, not this pass. Say so rather than half-doing it.
- Runtime response validation (zod/valibot) — the schema is the guarantee here
- Restoring PR create/status — parked, see `backlog.md`
- Typechecking `tests/` — belongs to [`typecheck-gate.md`](./typecheck-gate.md)'s out-of-scope list

## Context pointers   (files the builder reads/edits)
- [`src/depot/daemon/app.py:154-402`](../src/depot/daemon/app.py) — the routes returning bare dicts
- [`src/depot/daemon/tree.py:14-74`](../src/depot/daemon/tree.py) — the four projection builders
  that actually shape `/api/tree`
- [`web/src/api.ts`](../web/src/api.ts) — 15 interfaces + ~10 casts to replace (246 lines)
- [`make/gate.mk:12-13`](../make/gate.mk) — `web-check`, where `contract-check` sits alongside
- Existing request-side prior art: `LaunchRequest` / `CreateWorktreeRequest` / `TrashRequest` in
  `app.py:54-70` — request bodies are already modelled; this spec does the same for responses

## Verification   (how "done" is PROVEN)
- gate: `make check` green
- **negative control (required):** rename a response field backend-side, confirm `make check` fails
  on the drift check, revert. An unfired drift check is not evidence.
- manual (verify-before-done): `make daemon-dev`, load the cockpit, exercise tree → session →
  diff → dev-app start/stop. Typed models are the highest-risk-of-silent-breakage change in this
  spec; compiling is not working.

## Resolved decisions   (do NOT re-litigate)
- Generated types are **committed**, not built on the fly — the drift check needs a baseline to
  diff against, and a fresh clone must be able to typecheck the frontend without a Python env.
- The drift check is **mandatory**, not a nice-to-have. Codegen alone does not prevent drift.
- Where a generated type is looser than today's hand-written one, the generated type wins.
- WS frame typing and `tests/` typechecking are deferred, deliberately.
