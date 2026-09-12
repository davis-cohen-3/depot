---
status: superseded
tier: T3
hotspots: [seeding-send-keys]
---

# 05 · Session profiles + chat lifecycle

> Part of the [agent-dashboard epic](./README.md). **Depends on
> [02](./02-state-store.md) + [04](./04-web-shell.md).**

## Goal
Launch and close chats from the UI, driven by config-defined session profiles. (There is no
chat-archive — "archive" is a workspace operation, owned by task 07; do not overload the verb.)

## Approach (resolved at the epic level)
Registry gains top-level `profiles:` (`config.py` extension + example file kept byte-in-sync,
CC-2): `{launch: "claude {prompt}", seed_via: arg|send_keys}`. Launch =
`tmux new-session -d -s chat-<uuid8> -c <workspace-path> "<rendered launch cmd>"`, then set
`@depot_chat_id`, `remain-on-exit on`, inject `DEPOT_ROOT_PATH`/`DEPOT_WORKSPACE_NAME` into the
session environment, insert the manifest row, emit a tree event. Seeding rule (carried from the
cockpit spec): `seed_via: arg` shell-quotes the prompt into `{prompt}` (template renders cleanly
with empty prompt too); `seed_via: send_keys` launches bare in this task and **defers injection
to 06's readiness signal** — the API accepts the prompt and stores it pending. Close = explicit
`kill-session` + `closed_at` (a dead-but-`remain-on-exit` pane is NOT closed — that's 06's
`done` state, still inspectable).

## Task decomposition
1. `profiles:` config parsing + validation (+ example file update).
2. `POST /api/chats` (launch, arg-mode seeding) + `POST /api/chats/{id}/close` — deps: #1.
3. Launch UI: workspace context → profile picker → optional prompt textarea — deps: #2.
4. Pending-seed storage for `send_keys` profiles (consumed by 06) — deps: #2.

## Acceptance criteria
- [ ] Launching a `claude` profile with a prompt (arg mode) lands in an interactive chat with
      the prompt consumed — visible in the pane; without a prompt, a bare interactive chat.
- [ ] The session survives daemon restart and re-appears correctly bound in the tree.
- [ ] Close kills the session and stamps the manifest; the tree updates live.
- [ ] `make check` green (profile parsing + launch-command rendering unit-tested, including
      shell-quoting of hostile prompt strings — quoting is the hotspot).

## Out of scope
Readiness-gated `send_keys` injection and all state badges (06).

## Context pointers
- Epic README: profiles schema, tmux conventions, CC-2.
- `docs/roadmap/01-session-cockpit.md` (removed from the working tree — in git history) —
  seeding-rule rationale (carried decision).

## Verification
Gate + launch/close/restart walkthrough with a real agent CLI (verify-before-done).
