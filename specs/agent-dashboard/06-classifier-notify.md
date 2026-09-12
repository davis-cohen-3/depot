---
status: superseded
tier: T3
hotspots: [outbound-send]
---

# 06 · State classifier + tree badges + ntfy push

> Part of the [agent-dashboard epic](./README.md). **Depends on [05](./05-chat-launch.md).**

## Goal
Every chat and dev-server row carries a live state badge (`running · idle · needs-input · done ·
crashed`), and transitions into `needs-input`/`done` push to the phone.

## Approach (carried from the cockpit spec's field-validated 1.6, relocated into the daemon)
**Agent-only (decided 2026-07-12):** classification and notification run ONLY on agent
sessions. Profiles gain an `agent: bool` flag (default `true`; `config.py` + example sync, CC-2);
non-agent profiles — the ad-hoc terminals and dev servers that [08](./08-dev-servers.md)
formalizes — are never classified and never notified on (a shell at its prompt is not
`needs-input`). Chats with an unknown/empty profile (adopted sessions) are skipped too. This
flag is added here because the classifier is the first consumer; 08 surfaces it in the UI.

**Pattern source (revised 2026-07-12, verified):** the `pipe-pane` byte stream does NOT reliably
carry a full-screen TUI's current prompt — claude draws `? for shortcuts`, then later bytes
(its own tmux-detection hints) overwrite that screen line in the stream, so whether the footer is
in the recent log is timing-dependent. The **rendered pane** (`capture-pane -p`) always reflects
the current screen. So classification reads `capture-pane` (content-diff across ticks = activity
for the idle timer; content-match = the prompt pattern); `pipe-pane -o` still runs as the
persisted transcript sink. This is NOT the "repeated capture-pane polling" the cockpit warned
against (that was about the transcript mechanism) — it's one cheap point-in-time read per tick.

Per tracked session: `pipe-pane -o` streams output to `<state-dir>/logs/<session>.log` (transcript
sink); the classifier is **layered**: tmux process state (`pane_dead`,
`#{pane_current_command}`) is authoritative for `done`/`crashed`; output patterns classify live
panes only (per-profile prompt-idle patterns, e.g. Claude Code's rest prompt; no output for N
seconds while alive → `idle`/`stuck`). Thresholds and pattern lists are named constants /
per-profile config — tunable, not buried. Transitions: write `transitions`, emit events-WS
delta (badge), and on entry to `needs-input`/`done` POST to ntfy (topic from env; **title-only**
per the epic content policy, `Click` header = `https://<ts-host>/chat/<uuid>`), debounced via the
`notified` table (once per transition, not per matching line). This task also delivers the
**readiness signal** that completes 05's `send_keys` seeding: pending seed + first `needs-input`
classification → inject via `send-keys`, clear pending.

## Task decomposition
0. Profile `agent: bool` flag (default true) + example sync; classifier/notify gate on it.
1. pipe-pane wiring + log streaming consumer (asyncio, per-session task) — agent sessions only.
2. Layered classifier + transitions + events-WS badges — deps: #1.
3. ntfy sender (env-config topic, title-only, debounce) — deps: #2.
4. `send_keys` seed injection on first readiness — deps: #2.

## Acceptance criteria
- [ ] A non-agent profile (`agent: false`, e.g. a `shell` terminal) is never classified and
      never triggers a notification — no badge transitions, no ntfy POST.
- [ ] A chat at Claude Code's idle prompt shows `needs-input`; a chat whose process exited shows
      `done` **via pane state even if no pattern matched** (visible thanks to `remain-on-exit`).
- [ ] One ntfy notification per transition, none on repeated matching output; notification body
      contains no session output (title-only policy proven by inspection of the sent payload).
- [ ] A `send_keys`-profile chat launched with a prompt receives it exactly once, after readiness.
- [ ] Thresholds/patterns are constants or config — a test exercises the classifier on recorded
      log fixtures.
- [ ] `make check` green.

## Out of scope
Per-CLI hook enrichment (named fast-follow); phone deep-link verification end-to-end (10).

## Context pointers
- Epic README: push-channel decision + content policy; ntfy topic = secret (env only).
- `docs/roadmap/01-session-cockpit.md` §State signal (removed from the working tree — in git
  history) — the carried, field-validated design.

## Verification
Gate + live walkthrough: watch badges move through a real chat's lifecycle; kill the agent
process and see `done`; confirm the ntfy payload on-device (verify-before-done).
