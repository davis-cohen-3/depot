# Data model

Depot intentionally has one small durable operational model. Git owns repository/worktree state;
tmux owns live process state; SQLite preserves stable session metadata across daemon restarts.

## Git worktree

`Worktree` is discovered from the configured project root and Git. It contains name, path, branch,
dirty, ahead, behind, and missing state. A worktree is usable without `.workspace/` files.

## Session

`Session` is a frozen operational record:

```text
id, project, worktree, tmux_session, launcher, provider, kind,
created_at, closed_at, last_seen_at
```

`kind` is `agent` or `terminal`. Provider and launcher are metadata only. There is no objective,
checkpoint, transcript, workspace identity, readiness state, classifier history, or provider
executable status. Many sessions may share one worktree.

## LaunchPreset

A named opaque command recipe: `name`, `launch`, optional `provider`, and `kind`. Depot stores and
starts the command; it does not parse placeholders, resolve `auto`, or seed input.

## DevApp

A tagged tmux process derived from `Project.dev_cmd`, deterministic `DEPOT_PORT`, and
`single_instance`. It is live truth in tmux, not a semantic session record.

## SQLite migration boundary

Fresh state creates the existing `chats` table as a migration substrate and uses only its
operational projection. A legacy database may still contain old `workspace_id`, `trashed_at`,
workspace registry, transition, notification, pending-seed, archive, or setup tables. The store
opens such a database without destructive migration, but new code does not consult or write those
fields/tables.

## Optional files

`.workspace/` is ordinary untracked Markdown owned by a harness or repository. Depot can render a
requested confined Markdown/plaintext path, including arbitrary `.workspace` files, but does not
recognize a schema, require a filename, validate headings, or write the directory.
