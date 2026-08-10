---
status: done
tier: T2
hotspots: [destructive-trash]
---

# Bring the 409 conflict `detail` payloads under the generated contract

## Problem / Solution
- **Problem:** [`api-contract-codegen.md`](./api-contract-codegen.md) put every route's *success*
  payload under a generated type, but error bodies escaped. FastAPI's
  `HTTPException(detail={...})` is not a route return value, so it never enters the OpenAPI
  schema — and [`web/src/api.ts:26,32`](../web/src/api.ts) still hand-mirrors `DevConflict` and
  `ConflictDetail` as loose all-optional bags. The source comment at `api.ts:24` names this gap.
  It matters more than a normal payload: these are the bodies the cockpit **branches on**.
  `App.tsx:255` gates a `window.confirm()` stop-and-restart flow on `detail.running_worktree`, and
  `:295`/`:303` gate the trash-conflict paths on `detail.code`. Rename a key backend-side today and
  `make check` stays green while those flows silently break.
- **Solution:** model every conflict `detail` shape, declare it on the route so it lands in the
  OpenAPI schema, and let the existing `contract-check` drift gate cover it like everything else.

## Approach & design   (RESOLVED — execute, do not re-decide)

**The six sites** (all in `src/depot/daemon/app.py`), in two discriminator families:

| family | site | shape |
|---|---|---|
| `code` | `:256` project add | `{code, message}` — status from `PROJECT_ERROR_STATUS` (400/409/502/503) |
| `code` | `:302` trash | `{code: "confirmation_required", project, worktree}` |
| `code` | `:311` trash | `{code: "dirty_worktree", dirty, message}` |
| `code` | `:320` trash | `{code: "dev_app_running", session}` |
| `reason` | `:382` dev-app start | `{reason: "already_running", worktree}` |
| `reason` | `:393` dev-app start | `{reason: "single_instance", running_worktree}` |

Key decisions:

- **Preserve both wire shapes byte-for-byte. This is a typing change, not an API redesign.** The
  `code`-vs-`reason` split is a genuine inconsistency, but unifying it would break the wire format
  *and* the UI. Out of scope — record it in `backlog.md` instead. Do **not** rename a key, add one,
  drop one, or change a status code.
- **The models must be load-bearing at runtime, not decorative.** Declaring
  `responses={409: {"model": X}}` affects only the *schema*; `HTTPException(detail=...)` still
  serializes whatever dict it is handed. So each site must **construct the model and dump it**
  (`detail=asdict(DirtyWorktree(...))`), never hand-write a dict beside a declared model. A
  declared-but-unused model would reproduce the exact drift this spec exists to remove, while
  looking fixed.
- **HTTPException wraps.** The body is `{"detail": <shape>}`, so the declared response model is a
  wrapper with a single `detail` field — mirror what `api.ts:60,135` already parse.
- **Discriminated unions where a status carries multiple shapes.** The trash route emits three
  distinct 409s; model them as a union discriminated on `code`. Dev-app start emits two, on
  `reason`. Project add reuses one `{code, message}` shape across four statuses.
- **Frontend:** delete the hand-written `DevConflict` and `ConflictDetail` and the `api.ts:24-25`
  comment; import the generated equivalents. The union types give the UI's existing
  `detail?.code === '…'` / `detail?.reason === '…'` branches real narrowing — expect TypeScript to
  start proving those branches, and expect it to reject any branch testing a value the union does
  not contain. Such a rejection is a **latent bug surfacing**; report it, do not widen the type to
  silence it.

## Task decomposition   (ordered)
1. Model the four `code`-family shapes + wrapper; wire `:256`, `:302`, `:311`, `:320` to construct
   and dump them; declare `responses=` on the project-add and trash routes — deps: none
2. Model the two `reason`-family shapes + wrapper; wire `:382`, `:393`; declare `responses=` on the
   dev-app start route — deps: none
3. `make contract-sync`; rewire `api.ts` to the generated types; delete the hand-written interfaces
   and the stale comment — deps: #1, #2
4. Tests: assert each conflict's **status and exact body** still match, and that the body validates
   against the declared schema — deps: #1, #2

## Acceptance criteria
- [x] All six sites construct a typed model; `grep` finds no hand-written `detail={` dict left in
      `app.py`
- [x] Every conflict shape appears in `web/src/api-schema.json`
- [x] `web/src/api.ts` declares no conflict interfaces of its own; the `:24-25` comment is gone
- [x] **Wire compatibility proven:** for each of the six, a test asserts the exact status code and
      the exact JSON body, unchanged from before this spec
- [x] **Trash behavior unchanged (hotspot):** trash still refuses without `confirmed`, still
      refuses a dirty worktree without `allow_dirty`, and still refuses while a dev app is live —
      each proven by a test. This spec must not make the destructive path *easier* to reach.
- [x] **Negative control:** renaming a conflict key backend-side makes `make check` fail on
      `contract-check`
- [x] `make check` green

## Out of scope
- Unifying `code` vs `reason` (breaking; → `backlog.md`)
- Any change to which conditions raise a conflict, or to status codes
- The `/ws/events` frame contract — still deferred

## Risk hotspots touched
- **destructive-trash** → engage `reviewer-security`. The failure mode that matters is not a wrong
  type: it is a refactor that drops or weakens one of trash's three guards, letting a destructive
  `git worktree remove --force` proceed where it previously blocked. Review the guard conditions
  before and after, not just the payload shapes.

## Context pointers
- `src/depot/daemon/app.py:256,302,311,320,382,393` — the six sites
- `web/src/api.ts:24-45,55-70,130-145` — hand-written types + both parse paths
- `web/src/App.tsx:250-310` — the branching this protects
- `tests/test_daemon_app.py` — existing conflict coverage (6 assertions) is the seam to extend
- `scripts/contract-sync.sh` — regeneration + the drift gate that will now cover error bodies

## Verification
- gate: `make check` green
- **negative control (required):** rename a conflict key, confirm `make check` fails on
  `contract-check`, revert
- **manual (verify-before-done):** against `make daemon-dev`, provoke a real conflict —
  POST trash without `confirmed` and confirm the exact 409 body; start a dev app twice and confirm
  the `already_running` body. Compare against the pre-change bodies recorded in task #4.
