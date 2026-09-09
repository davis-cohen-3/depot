---
status: superseded
tier: T3
hotspots: [exposure]
---

# 10 · PWA + responsive layout + tailscale serve (the phone)

> Part of the [agent-dashboard epic](./README.md). **Depends on [06](./06-classifier-notify.md)**
> (deep links need badges/notifications live); benefits from 08/09 being in.

## Goal
Depot reachable and usable from the iPhone: installed-PWA on desktop, responsive single-pane
layout on the phone, ntfy tap → the right chat.

## Approach (resolved at the epic level)
PWA basics (`manifest.json`, icons, no service-worker offline cleverness in v1 — the daemon is
the network). Responsive: phone gets tree-OR-single-pane navigation (no grid), desktop keeps the
grid. Exposure: document + script the `tailscale serve` setup (`make serve-setup` or a
documented one-liner) mapping tailnet HTTPS → `127.0.0.1:33768`; the `ts.net` hostname joins the
Origin allowlist via config. **`tailscale funnel` is forbidden — assert in the setup script that
funnel is off.** Verify ntfy `Click` deep links land on `/chat/<uuid>` through the tailnet
(Tailscale iOS on-demand VPN). Known and accepted: mobile-Safari xterm.js quirks (epic README);
the quick-reply composer remains a named fast-follow if raw-terminal friction demands it.

## Task decomposition
1. PWA manifest + install flow; desktop installed-PWA sanity pass.
2. Responsive layout (phone navigation pattern) — deps: #1.
3. `tailscale serve` setup script + Origin-allowlist config + funnel-off assertion — deps: #1.
4. On-device verification: ntfy tap → correct chat over tailnet — deps: #2, #3.

## Acceptance criteria
- [ ] Desktop: installed PWA runs in its own window/dock icon.
- [ ] iPhone Safari over tailnet: browse tree, open a chat, read output, send a reply.
- [ ] ntfy notification tap opens that chat on the phone.
- [ ] `tailscale funnel status` shows nothing serving; daemon still refuses foreign Origins.
- [ ] `make check` green.

## Out of scope
Quick-reply composer; self-hosted ntfy; any public exposure, ever.

## Context pointers
- Epic README: security posture, push-channel decision, mobile-Safari caveats.

## Verification
Gate + the on-device walkthrough, documented with what was actually seen (verify-before-done).
