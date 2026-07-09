# Depot roadmap — brainstorm thread & resume state

**Date:** 2026-07-09   **Branch:** `docs/roadmap-specs`
**Process:** `brainstorm` skill, **Phase 1 (Discuss)** — mid-phase, paused so Davis can continue
from the Claude App (phone / train). Resume by answering the two **live questions** below, then
move to Phase 2 (Diverge on core architecture).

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

## LIVE QUESTIONS — answer these first to resume (Phase 1 → Phase 2)

**Q1 — What is a "chat," technically?** (the central fork; decides the whole architecture)
- (a) A **resumable Claude Code session** — has a session id, you leave and `--resume` back into
  the same conversation with full history. → Depot's job is to persist/resume/multiplex real
  sessions. Substrate likely the Claude Code **session/SDK** layer.
- (b) An **ephemeral terminal tab** you keep open. → Substrate is **tmux-over-ptys**; Depot is a
  controller/dashboard over persistent terminal sessions.
- (c) Some mix / something else.
- Note: a *re-attachable interactive* session in a terminal is genuinely harder than a background
  process with a scrollback log — it's pty/tmux territory, must be *designed*, not `subprocess.run`.

**Q2 — Is inbound capture in scope?** Datadog URL / Slack ask / GitHub issue → Depot spins up a
workspace + seeds a scoped chat with that context. Or does Davis handle intake and Depot only
manages sessions once they exist?

**Q3 — Confirm the attention-router hypothesis** above is the core (or correct it).

---

## What we still need to go over (after the live questions)

1. **Phase 2 — Diverge on the multiplexer substrate** (the real design fork):
   - tmux-orchestration (Depot drives tmux; robust, battle-tested persistence, but shells out)
   - custom pty manager in Python (full control, more to build/maintain)
   - Claude Code session/SDK layer (native session resume; but Codex/Hermes differ — heterogeneous)
   - hybrid (SDK for Claude, pty/tmux for others)
   - → each: what it's good at · main cost · what it forecloses. Then recommend + Davis picks.
2. **Attention model:** how a session reports state (needs-input / gate-blocked / done / stuck) —
   polling output? hook callbacks? exit codes? This is what makes triage work.
3. **The viewer / re-attach UX:** how you jump into a chat and back out without killing it.
4. **How sessions map to the tree/UI** with 10+ concurrent across 5–10 workspaces (density,
   filtering to "who needs me").
5. **Inbound capture design** (if Q2 = yes): the intake adapters (Datadog/GitHub/Slack) and how
   context seeds a chat.
6. **Then revisit specs 02 (harness config) & 03 (Life OS)** — largely still valid, but 03's
   near-term "scopes view" and 02's spec-binding should be re-fit to the cockpit model.
7. **MVP cut:** smallest version that replaces conductor for the daily loop.

---

## Reference (don't duplicate — read these)

- `docs/roadmap/README.md` — roadmap overview + cross-cutting decisions (CC-1..4) + the
  through-line pipeline. **Note:** the pipeline is now "one flow, not the rails."
- `docs/roadmap/01-agent-launcher.md` — **superseded in spirit**; keep for the config-driven
  `agents:` idea and the interactive/background mechanics, but the framing must become the
  multiplexer/cockpit. Rewrite after Q1.
- `docs/roadmap/02-harness-config.md` — harness config surface, grounded in real files. Still valid.
- `docs/roadmap/03-life-os-integration.md` — scopes/ledger/spoke layers. Still valid; re-fit later.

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

- [ ] Answer **Q1** (chat = resumable session vs terminal tab) — unblocks the whole architecture.
- [ ] Answer **Q2** (inbound capture in/out of scope).
- [ ] Confirm **Q3** (attention-router is the core).
- [ ] Then: `brainstorm` **Phase 2** — diverge on multiplexer substrate; recommend + pick.
- [ ] Rewrite `01-agent-launcher.md` → `01-session-cockpit.md` around the chosen approach.

## Suggested skills to continue
- `brainstorm` (resume Phase 1 → 2), then `grill-me` to nail details, then `write-plan` to
  decompose the cockpit spec.
