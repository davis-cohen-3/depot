# Depot roadmap — brainstorm thread & resume state

**Date:** 2026-07-09, resolved 2026-07-10   **Branch:** `docs/roadmap-specs` →
`claude/depot-spec-planning-prs-1zmk4z`
**Process:** `brainstorm` skill Phase 1 (Discuss) → **CLOSED OUT.** All three live questions
answered, Phase 2 (diverge on substrate) done inline, and the rewritten spec is
[`01-session-cockpit.md`](01-session-cockpit.md). This doc is now historical record of how we got
there — see that spec for the actual design to build from.

> This is the single doc to reopen on the phone. It captures **state + decisions**, not the
> transcript. The four written specs (`README.md`, `01`, `02`, `03` in this folder) are the prior
> draft — **spec 01 now needs a major rewrite** per the reframe below.

---

## The big reframe (most important thing to carry forward)

Depot is **not** primarily a "spec → agent → PR pipeline enforcer" (that's how I first specced it).

**Depot = a replacement for conductor.build: the single cockpit through which *all* of Davis's
coding-agent interaction flows, across many projects.** Mental model = **"Claude Desktop's Claude
Code interface, but as my own app, over my projects and my custom harness."** It will become the
**coding scope** of the future Life OS hub, but it stands on its own as the daily driver.

The spec→agent→PR pipeline is **one supported flow, not the rails.** Don't build it too strict.

❓ **Course correction logged:** old "spec 01 — agent launcher" was the easy 10%. The real product
is a **concurrent agent-session cockpit / multiplexer.** Rewrite spec 01 around that.

---

## Entity model (corrected)

```
Project ─▶ Workspace (git worktree) ─▶ Session/chat 1   ← running / idle / needs-me
                                     ─▶ Session/chat 2
                                     ─▶ …   (MANY concurrent chats per workspace)
                                     ─▶ dev server (optional)
```

- Real usage: **~10 live agents at once, across 5–10 workspaces, across several projects.**
- **Multiple chats per workspace**, concurrent and persistent — they don't all run at once but
  can and should when needed.
- The old data model (one dev handle + one agent handle per worktree) is **wrong** and must go.

---

## Core-problem hypothesis (Davis: please confirm/refute on phone)

With ~10 agents running, **the scarce resource is Davis's attention.** So Depot's beating heart is
an **attention router** over concurrent sessions — surfacing *which chat needs me now*
(needs input / hit the gate / finished / stuck). Launching, worktrees, and harness config are
supporting cast around that. The 20×-a-day action is **triage**, not launch.

---

## Daily workflows (the rough-PRD seeds — what Depot must serve)

Most frequent, in Davis's words:
1. **Diagnose a bug** from a **Datadog error-log URL**.
2. **Take an ask from a Slack channel** (CEO/CTO) — fix / improve / add something.
3. **Take a GitHub issue** and investigate it.
4. **Scope out an enhancement/feature** — planning & brainstorming to a well-scoped solution.
   *This occupies most of the productive work* (true planning, from ideas → scoped solution).

Pattern: **top workflows all start from an external input** (Datadog URL, Slack ask, GitHub issue)
→ suggests an **inbound-capture** capability (seed a workspace + scoped chat from that input). In
scope? = **Live Question 2** below.

---

## Decisions locked so far

- **Depot identity** = conductor replacement; *the* cockpit for all coding-agent interaction across
  many projects; "Claude Desktop's Claude Code interface + app." Feeds Life OS coding scope later,
  but standalone first.
- **Concurrent, persistent, re-attachable sessions are required** — NOT suspend-into-one. This is
  the whole point; I specced it wrong initially.
- **Autonomy: just processes to begin.** Depot launches/supervises OS processes now; watching /
  steering / queueing / auto-retry is later.
- **The spec→PR pipeline is one flow, not a mandate.** Flexible cockpit first.
- **"Scopes" = Life OS "workstreams"** (coding, finance, email, notes, startup-ops,
  self-improvement); autonomy is per-capability by blast radius, not per-scope.
- **Life OS hub does not exist yet** (spec + Phase-0 scaffolding only) — Depot builds toward the
  seam, doesn't integrate with running code.

---

## LIVE QUESTIONS — RESOLVED 2026-07-10

**Q1 — What is a "chat," technically?** → **(b) An ephemeral terminal tab: tmux-over-ptys.**
Agent-agnostic (Claude Code/Codex/Hermes are all just a pane's command), not the Claude Code
session/SDK layer. Depot runs an isolated `tmux -L depot` server; substrate fork resolved without
needing a separate Phase 2 divergence session.

**Q2 — Is inbound capture in scope?** → **Yes**, but as **polling adapters**, not push webhooks
(Depot is a local app, no public endpoint to receive a webhook against). GitHub issues are the
v1 adapter; Datadog/Slack are specced as future adapters behind the same interface, not built yet.

**Q3 — Confirm the attention-router hypothesis?** → **Refuted as the headline feature.** Reliable
multi-chat multiplexing + re-attach is the foundational problem; attention state (via output-
pattern heuristics) is a badge/filter layered on top, not the subsystem the whole cockpit is
designed around. A related, more specific requirement surfaced instead: the ability to view ~3
chats from different workspaces **simultaneously**, which is what actually drove the multi-view
design (join-pane compositing), more than triage did.

---

## What we still needed to go over — now resolved

1. **Multiplexer substrate** → tmux/pty (Q1), isolated `-L depot` server. No separate divergence
   session needed; the options in the original list (custom pty manager, Claude session/SDK,
   hybrid) were superseded once Q1 landed on tmux.
2. **Attention model** → output-pattern heuristics (tail pane scrollback, pattern-match known
   prompt/idle markers). Deliberately coarse for v1; not hook-based, consistent with staying
   agent-agnostic.
3. **Viewer / re-attach UX** → dynamic join-pane/break-pane compositing into a scratch "focus"
   window, so multiple chats can be viewed together without disturbing their underlying sessions.
   Driven by the "3 workspaces at once" requirement, not by the attention-router hypothesis.
4. **Tree/UI density** → existing project→workspace→chat tree with state badges, plus the
   join-pane focus/multi-select action for simultaneous viewing.
5. **Inbound capture design** → generic `InboundItem` adapter interface; GitHub issue polling
   adapter ships in v1; Datadog/Slack specced as future adapters only.
6. **Specs 02 (harness config) & 03 (Life OS)** → confirmed still valid as written, but explicitly
   **deferred past v1** rather than re-fit now — the cockpit ships standalone first.
7. **MVP cut** → **cockpit only**: spec 01 rewritten as `01-session-cockpit.md`. 02 and 03 are
   noted as future work in the roadmap README, not rewritten tonight.

Full design is in **[`01-session-cockpit.md`](01-session-cockpit.md)** — decomposed tasks 1.1–1.8,
acceptance criteria, and the small list of genuinely non-blocking open decisions (exact tmux detach
keybinding, heuristic threshold tuning, second adapter choice).

---

## Reference (don't duplicate — read these)

- `docs/roadmap/01-session-cockpit.md` — **the actual spec to build from.** Resolved architecture,
  design, decomposed tasks 1.1–1.8, acceptance criteria.
- `docs/roadmap/README.md` — roadmap overview, updated to point at the cockpit as v1 and defer 02/03.
- `docs/roadmap/01-agent-launcher.md` — superseded; kept for the config-driven `agents:` idea only.
- `docs/roadmap/02-harness-config.md` — harness config surface, grounded in real files. Still valid,
  deferred past v1.
- `docs/roadmap/03-life-os-integration.md` — scopes/ledger/spoke layers. Still valid, deferred past v1.

---

## Other repo/session state (so nothing is lost)

- **Depot repo published:** github.com/davis-cohen-3/depot (public, default `main`). Initial
  scaffold commit `c83094b` is on `main`. This roadmap work is on branch `docs/roadmap-specs`.
- **Conductor cleanup PRs** (separate from Depot, prior work): smoke-screen
  [#2651](https://github.com/SmokeStudio/smoke-screen/pull/2651) and melting-v1
  [#263](https://github.com/melting-co/melting/pull/263) — both OPEN as of this session (Davis
  believed they were merged; GitHub showed them open — worth re-checking).

---

## Next steps

- [x] Answer **Q1** (chat = terminal tab, tmux/pty substrate).
- [x] Answer **Q2** (inbound capture in scope, polling adapters, GitHub issue first).
- [x] Confirm/refute **Q3** (attention-router refuted as the core; multiplexing is foundational).
- [x] Diverge on multiplexer substrate (resolved directly by Q1 — tmux, isolated server).
- [x] Rewrite `01-agent-launcher.md` → `01-session-cockpit.md` around the chosen approach.
- [ ] **Build task 1.1** (depot-managed tmux server lifecycle) — first implementation step.
- [ ] Tune state-heuristic thresholds once real chats are running (task 1.6/1.8).
- [ ] Pick the second inbound adapter (Datadog vs Slack) after the GitHub adapter ships.
