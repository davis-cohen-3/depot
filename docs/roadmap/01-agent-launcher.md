# Spec 01 — Agent launcher (superseded)

> **Superseded by [`01-session-cockpit.md`](01-session-cockpit.md).** The brainstorm in
> `thoughts.md` reframed Depot from a spec→agent→PR pipeline enforcer into a conductor.build
> replacement: a multi-chat, tmux-backed session cockpit. The config-driven `agents:` idea below
> is still reused there; the interactive/background suspend model is not. Kept for reference only.

**Goal.** Replace `o = bare shell` with `o = launch something at this worktree`, where
"something" is a shell **or** a coding agent (Claude Code / Codex / Hermes), in one of two modes:

- **Interactive** — suspend Depot and attach to the agent in the worktree's TTY, exactly like the
  shell works today. Return to Depot when the agent exits.
- **Background** — start the agent as a supervised subprocess that runs autonomously with
  bypass-permissions against a spec/prompt, tracked like a dev server: running indicator in the
  tree, live log viewer, stop. This is how the user already works when the agent has enough context.

**Non-goals.** No agent SDK integration, no streaming structured events, no multi-step
orchestration inside Depot. Depot launches and supervises OS processes; the agent's own harness
governs what it does. (Structured/event integration is a later concern, likely via spec 03's ledger.)

## Design

### Interaction model

- `o` opens a small **LauncherScreen** picker listing `Shell` first, then each configured agent.
  This honors the roadmap's "`o` becomes launch an agent" while keeping the shell one keystroke away.
- Selecting `Shell` → today's behavior (`suspend()` + `subprocess.run([shell], cwd)`).
- Selecting an agent → a **mode** choice: `Interactive` or `Background`.
  - Interactive → `suspend()` + `subprocess.run(argv, cwd=wt.path, env=…)`.
  - Background → prompt/spec input (task 1.5) → confirm (CC-4) → supervised subprocess (task 1.4).

> **Decision D1 (launcher UX).** `o` → picker with Shell first (recommended, matches roadmap) vs
> keep `o` = shell and add a new `a` = agent picker (preserves muscle memory). Pick before task 1.2.

### Config model

Agents are **config-driven** (matches Depot's design), declared once at the top level of
`projects.yaml`, with an optional per-project override list:

```yaml
agents:
  - name: Claude Code
    command: claude
    interactive_args: []                              # `claude` in the TTY
    background_args: ["-p", "{prompt}", "--dangerously-skip-permissions"]
    needs_prompt: true
  - name: Codex
    command: codex
    interactive_args: []
    background_args: ["exec", "{prompt}"]              # placeholder — confirm Codex CLI
    needs_prompt: true
  - name: Hermes
    command: hermes
    interactive_args: []
    background_args: ["run", "--spec", "{spec}"]       # placeholder — confirm Hermes CLI
    needs_prompt: false
```

- `{prompt}` / `{spec}` are substituted at launch (task 1.5). `{spec}` resolves to the worktree's
  bound spec path (`.claude/active-spec`, from spec 02) when present.
- Env passed to every launch mirrors dev/setup: `DEPOT_ROOT_PATH`, `DEPOT_WORKSPACE_NAME`, plus
  `DEPOT_SPEC` when a spec is bound.

> **Decision D2 (invocations).** The exact `background_args` for each CLI must be confirmed against
> the real tools before task 1.4. Claude Code headless is `claude -p "<prompt>" --dangerously-skip-permissions`;
> Codex and Hermes invocations above are placeholders. This is the one thing that must be right for
> a real background run.

### Reused Depot machinery

- `suspend()` + `subprocess.run` — proven by `action_open_shell` and `action_pr`.
- `ServerManager` / `ServerHandle` / `_pump_output` / `stop` — the exact supervision model a
  background agent needs (see CC-1 for the generalization).
- `LogScreen` — already tails `handle.log` at 0.3s; parameterize its title for agents.
- `ConfirmScreen` — the blast-radius gate before an autonomous run.

## Decomposed tasks

### 1.1 — Config: `Agent` model + loader  *(T1)*
Add `Agent` frozen dataclass to `config.py` (`name`, `command`, `interactive_args`,
`background_args`, `needs_prompt`). Add `load_agents(config_path)` reading top-level `agents:`, and
resolve per-project overrides (a project's `agents:` replaces the global list for that project).
Update `config/projects.example.yaml` **and** `~/.config/depot/projects.yaml` (CC-2) with the block
above. `DepotApp` loads agents alongside projects.
**Acceptance:** `load_agents()` returns the three agents; example/real configs stay byte-in-sync;
existing `load_projects()` untouched.

### 1.2 — Interactive launch via picker  *(T2)*
Add `LauncherScreen(ModalScreen[...])` listing `Shell` + agents (mirror `NewWorktreeScreen`/
`ConfirmScreen` structure). Rewire `action_open_shell` → `action_launch`: `o` pushes the picker;
Shell → current behavior; agent + Interactive → `suspend()` + `subprocess.run([command, *interactive_args], cwd=wt.path, env=…)`.
**Acceptance:** `o` → pick `Claude Code` → Interactive drops into a real `claude` session at the
worktree; exiting returns cleanly to the dashboard. Shell path unchanged.

### 1.3 — Generalize process supervision (CC-1)  *(T2)*
Add `kind: str` to `ServerHandle`; key `_handles` by `(project, worktree, kind)`; update
`running_in_project`, `handle_for`, `stop`, `_pump_output` to carry `kind` (default `"dev"` so
existing calls are unchanged). Parameterize `LogScreen` title from the handle's kind/label.
**Acceptance:** dev server (`r`/`l`/single-instance) behaves exactly as before; a worktree can hold
a `dev` handle and an `agent` handle simultaneously without collision.

### 1.4 — Background agent launch  *(T3)*
From the picker, agent + Background → `ConfirmScreen` (CC-4: "Run <agent> autonomously with
bypass-permissions in <worktree>?") → `ServerManager.start(...)` variant that runs
`[command, *substituted_background_args]` with `kind="agent"`. Tree shows a distinct running marker
(e.g. `◆ agent` vs `● dev`). `l` opens `LogScreen` for whichever handle exists (offer a choice if
both). Stop via `LogScreen`'s kill.
**Acceptance:** a background `claude -p … --dangerously-skip-permissions` run starts in a throwaway
worktree, streams output to the log viewer, is killable, and the tree marker clears on exit.

### 1.5 — Prompt / spec input  *(T2)*
Before a background run, collect the input for `needs_prompt` agents: a modal that either takes a
free-text prompt **or** picks a spec file from `<wt.path>/specs/*.md` (ties to spec 02). Substitute
into `{prompt}`/`{spec}`; set `DEPOT_SPEC`. If the worktree already has `.claude/active-spec`
(spec 02), default to it.
**Acceptance:** launching against a chosen spec passes the right path/prompt to the agent; launching
with a typed prompt works too.

### 1.6 — Status + real verification  *(T1)*
Ensure the tree distinguishes dev vs agent state and clears correctly on exit (reuses `refresh_tree`
via `on_output`). Then verify for real (per user's "don't claim done on unrun code"): one
interactive `claude` session and one background bypass-perms run in a disposable worktree, observed
end to end.
**Acceptance:** documented real run with observed output, both modes.

## Decisions needed (blockers, in order)

- **D1** — `o` → picker vs `o`=shell + `a`=agents. *(blocks 1.2)*
- **D2** — exact `background_args` per CLI (esp. Codex, Hermes). *(blocks 1.4)*
- **D3** — one agent per worktree, or allow several? Recommend **one `agent` handle per worktree**
  for now (simplest; matches CC-1 key). *(blocks 1.4)*
- **D4** — should Depot auto-create a branch/worktree for a background run, or only run in the
  selected existing worktree? Recommend **existing worktree only** (user creates via `n` first).

## Verification strategy

Reuse the proven pattern: exercise against a disposable synthetic repo first (like the
single-instance conflict test), then one real worktree. Never claim the background mode works
without a real observed bypass-perms run.
