# Spec 03 — Life OS integration

**Goal.** Grow Depot from "worktrees across projects" into "**workspaces across scopes**," and
define the contract by which Depot becomes the **coding-workstream surface** of the Life OS hub.

**Reality check (must read).** The Life OS hub **does not exist yet** — `~/dev/life-os/` is specs +
Phase-0 scaffolding only; the memory note claiming a running hub is stale/aspirational. So this spec
splits cleanly:

- **Near-term, independent (buildable now):** a *scope/workstream* grouping in Depot's UI. No hub
  required. This is what the user literally asked for — "see my workspaces across different scopes."
- **Forward contract (co-design with Life OS specs):** the shared **ledger** read/write model and
  the **spoke** registration that let Depot and the future hub show the same truth. Build toward the
  seam; do not integrate with running code that isn't there.

## Terminology bridge

The user says **"scopes."** Life OS specs say **"workstreams" / "domains"** (six of them: coding,
finance/spend, email, notes/knowledge, startup-ops, self-improvement). Treat **scope = workstream**.
Depot's existing projects all live in the **coding** scope. Crucially, autonomy in Life OS is set by
**blast radius per-capability**, not per-scope — Depot mirrors that with the CC-4 confirm gate on
irreversible actions, not a blanket per-scope setting.

Life OS "workspaces" for coding = **git worktrees** (the hub's coding workstream spawns
`claude remote-control --spawn=worktree` runs under `.claude/worktrees/`). That is exactly Depot's
data model — which is why Depot is the natural coding-scope surface.

## Design in three layers

### Layer A — Scopes view (near-term, no hub)

- Add optional `scope: <name>` to each `Project` (default `"coding"`), and an optional top-level
  `scopes:` block (label, order) in `projects.yaml` (CC-2).
- The dashboard tree gains an optional top level: **scope → project → worktree**. With one scope it
  collapses to today's project→worktree view (zero visible change). A key toggles grouping on/off.
- A scope carries a `kind`: `git` (worktrees, rendered as today) vs `ledger`/`external`
  (non-coding workstreams whose "workspaces" are hub-tracked rows, not git dirs). Near-term, only
  `git` scopes render real data; non-`git` scopes show a placeholder until Layer B.

**Deliverable:** the user sees coding workspaces grouped under a "coding" scope, with the model
ready to add more scopes. Independent of everything else.

### Layer B — Ledger read model (forward, read-first)

Per CC-3, **the hub owns the SQLite ledger** (sessions, tasks/runs, approvals, cost). Depot becomes
a **read-first consumer**:

- Add `ledger.py`: a read-only reader over the hub's SQLite file (path TBD with Life OS). It surfaces
  hub-managed runs/tasks alongside local worktrees — e.g. a coding run the hub dispatched from the
  phone shows up in Depot with status, cost, and its worktree.
- Non-`git` scopes (finance, notes, …) render their ledger rows read-only, so Depot becomes a
  window on *all* workstreams, not just coding — the "similar to Depot" view the user described.

**Deliverable:** Depot shows hub state without owning it. Requires the ledger schema to be agreed;
see the schema stub the Life OS specs should ratify (below).

### Layer C — Spoke contract (forward, bi-directional)

Depot registers as the coding workstream's **workspace surface / Type-A spoke seam**:

- **Front-gate** = approve a spec. Reuses spec 02's `active-spec` binding + spec 01's background
  launcher. When the human approves, Depot writes a ledger event; the autonomous middle runs
  bypass-perms.
- **Back-gate** = review the PR. Reuses Depot's existing `p`; on PR open, emit `reap.pr_opened`
  into the ledger so the hub's review inbox sees it.
- **Hub-dispatched work** appears in Depot as a pending run the user can launch/attach to (reuses
  spec 01), closing the loop: hub decides *what*, Depot/harness execute *how*, human gates at spec
  and PR.

This matches the Life OS decision that the **hub is a Warren/coding-spoke client**: hub owns policy
(what/whether/when), the coding layer owns mechanism (isolation, branch, PR), and **human gates live
at the seam**. Depot *is* that seam's local UI.

**Deliverable:** Depot and hub coordinate through the ledger; neither embeds the other.

## Proposed ledger schema stub (to ratify with Life OS specs)

Minimal columns Depot needs to read/emit. Final ownership/location is a hub decision.

```
runs(id, scope, project, worktree, branch, spec_path, status,        -- status: queued|running|pr_open|merged|failed
     agent, mode, cost_usd, created_at, updated_at)
events(id, run_id, kind, payload_json, at)                            -- kind: spec.approved | run.started | reap.pr_opened | ...
approvals(id, run_id, capability, blast_radius, decision, at)         -- ties to the 5-mode gate
```

Depot reads `runs`/`events` for display (Layer B) and appends `spec.approved` / `run.started` /
`reap.pr_opened` (Layer C). It never writes cross-domain policy.

## Decomposed tasks

### 3.1 — Scope grouping in config + tree  *(T2)*  — near-term, independent
Add `scope` to `Project` (default `"coding"`) and optional top-level `scopes:` metadata; group the
dashboard tree by scope with a toggle; one-scope case renders exactly as today. Update both configs
(CC-2).
**Acceptance:** projects group under their scope; a single "coding" scope is visually identical to
current behavior; toggle flattens/groups.

### 3.2 — Scope `kind` + non-git placeholder  *(T2)*  — near-term
Give scopes a `kind` (`git` | `ledger` | `external`). `git` scopes render worktrees as today;
non-`git` scopes render a labeled placeholder ("hub-tracked — connect ledger").
**Acceptance:** adding a `finance` scope with `kind: ledger` shows a placeholder row without breaking
git scopes.

### 3.3 — Ledger reader  *(T3)*  — forward, needs schema
Add `ledger.py` read-only over the agreed SQLite file; surface hub `runs` for `git` scopes (attach
run status/cost to the matching worktree row) and for non-`git` scopes (render rows). Absent/locked
DB degrades gracefully to Layer-A behavior.
**Acceptance:** with a fixture ledger, Depot shows hub runs against the right worktrees and renders
non-git scope rows; with no ledger, Depot behaves as Layer A.

### 3.4 — Emit spoke events  *(T2)*  — forward
On spec approval (2.5), background launch (01), and PR create (`p`), append the corresponding ledger
events. Guarded so Depot works standalone when no ledger is configured.
**Acceptance:** these three actions append the right events to a fixture ledger; with no ledger
configured, actions still work and emit nothing.

### 3.5 — Consume hub-dispatched runs  *(T3)*  — future, needs hub
Render `queued` runs the hub created; let the user launch/attach (reuse 01) and gate at CC-4.
**Acceptance:** a `queued` fixture run appears and can be launched into a real agent run.

## Decisions needed (mostly forward)

- **D9 — Depot's role.** Is Depot (a) a standalone tool that reads/writes the shared ledger and acts
  as the coding-scope dashboard, (b) embedded inside the hub UI, or (c) both over time? **Recommend
  (a):** standalone Depot as the coding-workstream surface, coordinating via the ledger — least
  coupling, and each can ship independently. *(Central decision; gates Layer B/C.)*
- **D10 — Ledger ownership/location.** Confirm the hub owns it and fix the file path + schema (the
  stub above is a starting point). *(blocks 3.3/3.4)*
- **D11 — Scope of the near-term view.** Ship Layer A (scopes grouping) now as a standalone
  improvement, independent of the hub? **Recommend yes** — it's the piece the user asked for and has
  no forward dependencies.
- **D12 — Non-coding scopes.** Which non-coding workstreams (if any) should Depot surface first once
  the ledger exists — or does Depot stay coding-only and the hub renders the rest? *(shapes 3.2/3.3)*

## Sequencing within this spec

1. **Layer A now** (3.1, 3.2) — independent, delivers the "workspaces across scopes" ask.
2. **Ratify the ledger schema** with the Life OS specs (D10) — a design conversation, not code.
3. **Layer B** (3.3) then **Layer C** (3.4, 3.5) — as the hub takes shape.

The through-line from the roadmap README lands here: spec 02's `active-spec` (front-gate) + spec
01's bypass-perms background run (autonomous middle) + Depot's `p` (back-gate) **are** the Type-A
coding spoke. Layer C just wires that pipeline's events into the hub's ledger so the hub can see and
schedule it.
