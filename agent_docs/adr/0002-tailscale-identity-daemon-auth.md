---
number: 0002
title: Authenticate the daemon by Tailscale identity, fail closed
status: accepted
date: 2026-07-22
supersedes:
---

# 0002. Authenticate the daemon by Tailscale identity, fail closed

## Context

Depot is a local application with authority to inspect repositories and type into native-agent
terminals. `OriginHostGuard` limits browser-origin mistakes but is not authentication, and a
single listener cannot distinguish a machine-local client from traffic forwarded by Tailscale
Serve without trusting request-controlled routing headers. Phone access therefore needs a
separate remote entry point whose trust decision is based on the identity asserted by Tailscale,
while desktop access remains available on loopback without adding a login prompt.

## Decision

Production will expose two distinct loopback listeners. The normal desktop-local Depot daemon is
reachable only through its machine-local loopback address. A dedicated remote gateway, also bound
only to loopback, is the sole target of Tailscale Serve and forwards accepted requests to Depot.

The remote gateway requires the exact configured owner login in `Tailscale-User-Login` on every
remote HTTP and WebSocket request, including shell assets. Missing, malformed, duplicate, or
mismatched identity fails closed before content is served or a WebSocket is accepted. The gateway
does not grant exemptions based on `Host`, `Origin`, path, method, or static-asset classification.
The existing Origin/Host checks remain defense in depth after authentication.

`DEPOT_TS_OWNER_LOGIN` is explicit deployment configuration. `serve-setup` obtains and confirms
the intended owner value, persists it in the production LaunchAgent plist, configures Tailscale
Serve to target only the remote-gateway listener, and restarts the installed service. Loopback is
a trusted machine-local boundary for this single-user tool; it is not an OS-user authentication
mechanism and must not be described as one.

Before work packages 02 or 07 are dispatched, a real phone-originated WSS request through the
installed Tailscale Serve path must verify the exact `Tailscale-User-Login` behavior used by the
gateway: the upgrade reaches a dedicated observation probe with exactly one header whose value is
the expected owner login. Absent, duplicate, malformed, and mismatched cases are then exercised
against the gateway by controlled integration tests. The previous phone terminal round trip proved
transport only; it did not observe this identity header and does not satisfy the gate.

## Consequences

Remote and local trust are structurally separated, so a remote request cannot reach the ordinary
desktop listener or bypass owner authentication by choosing a harmless-looking path. The entire
remote application, including its shell, stays private to the configured owner while local usage
remains frictionless. The cost is a second loopback listener, explicit deployment configuration,
and a hard dependency on verified Tailscale identity-header behavior before remote hardening work
can begin. Tailscale Funnel remains forbidden and asserted off.

A bearer token or device-pairing secret remains a fallback only if the real WSS verification gate
shows that trustworthy identity headers are unavailable. Header-gating a shared listener and
Host-based localhost exemptions were rejected because request routing metadata is not an
authentication boundary. Shell commands remain local YAML configuration and are removed from all
network writes and browser-facing projections independently of this decision; see the
[hardening epic](../../specs/depot-hardening/README.md#02--secure-remote-surface).
