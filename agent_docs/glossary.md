# Glossary

**Project** — a machine-local registry entry containing a canonical repository path, worktree root,
optional dev command, and `single_instance` policy.

**Worktree** — a Git-discovered checkout with branch and status. Use `worktree`, not semantic
workspace, for the primary control-room object.

**Session** — a provider-neutral operational record attached to a tagged tmux process. It may be an
agent or terminal session; many sessions per worktree are normal.

**Launch preset** — a named opaque process command with optional provider label and `agent` or
`terminal` kind. Depot does not own provider behavior.

**Dev app** — a `dev_cmd` running in a `dev-<project>--<worktree>` tmux session with `@depot_dev`
and `DEPOT_PORT`.

**Trash** — the one destructive V1 Git operation. It requires explicit confirmation, reports dirty
state, refuses uncertain ownership or a live dev app, kills only matching Depot sessions, and then
force-removes the selected worktree. Archive, restore, snapshot, and fork are deferred.

**Operational state** — the small machine-local SQLite session registry plus live tmux/Git
projections. It is not project memory and does not contain transcripts or workflow history.

**`.workspace/`** — optional ordinary Markdown owned by a harness or repository. Depot may render a
requested file but never initializes, checkpoints, validates, repairs, synchronizes, or requires it.

**Private phone boundary** — loopback daemon plus owner-authenticated, tailnet-only Tailscale Serve;
Funnel is forbidden. Origin/Host checks remain defense in depth.

**Deferred** — provider adapters, classifier states, ntfy notifications, PR operations,
archive/restore/fork, workflow buttons, skill discovery, completion protocols, and harness
integration.
