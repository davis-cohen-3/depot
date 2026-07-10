# Spec 02 — Harness config viewer/editor

**Goal.** Make Depot harness-aware: from a selected worktree, **view** and **edit** the *config
surface* of the user's custom Claude Code harness — the parts that are meant to be adjusted via
config — without leaving the TUI. This is what makes Depot a real "OS for coding agents" for the
user's own harness rather than a generic worktree tool.

**Scope boundary.** Only the **config surface** is exposed. Harness *source* (hook bash logic, skill
and agent definitions, the base Makefile, FLOOR.md) is **view-only** — editing those is a
harness-authoring task done in the harness repo, not per-worktree.

## The config surface (grounded in the real harness)

Mapped from `~/dev/agentic-engineering` (harness base) and `~/.claude` (= `~/agents/claude`, global).
Two scopes plus the gate:

### Global — `~/.claude/`
| Entry | Path | Edit |
|-------|------|------|
| Settings | `settings.json` (model, effortLevel, theme, plugins, SessionStart hook) | editor |
| Local permissions | `settings.local.json` (`permissions.allow[]`) | editor / structured |
| MCP servers | `mcp.json` (command, args, `${ENV}` refs — never literal secrets) | editor / structured |
| Global rules | `rules/*.md` (preferences, secrets, scratch-work) | editor |
| Global hooks | `hooks/*.sh` (e.g. `inject-global-rules.sh`) | **view-only** |

### Per-project — `<worktree>/.claude/`
| Entry | Path | Edit |
|-------|------|------|
| Project profile | `<wt>/CLAUDE.md` (stack, structure, hotspots) | editor |
| Project settings | `.claude/settings.json` (hooks registry: PreToolUse/PostToolUse/Stop/SessionStart/UserPromptSubmit) | structured toggle / editor |
| FLOOR | `.claude/FLOOR.md` (inherited, byte-identical across repos) | **view-only** |
| Project rules | `.claude/rules/*.md` (path-scoped conventions) | editor |
| Project MCP | `.mcp.json` | editor / structured |
| Hooks | `.claude/hooks/*.sh` (gate, guards, secrets, spec-orient) | **view-only** |
| Skills / agents | `.claude/skills/**`, `.claude/agents/*.md` (vendored) | **view-only** |
| Active spec | `.claude/active-spec` (gitignored pointer set via `make work SPEC=…`) | picker (task 2.5) |

### Gate — repo root
| Entry | Path | Edit |
|-------|------|------|
| Gate overlay | `<wt>/make/gate.mk` (`GATE_STEPS`, `SETUP_STEPS`) | structured / editor |
| Base Makefile | `<wt>/Makefile` (include structure, targets) | **view-only** |

**Key parameters worth surfacing (not just raw files):**
- `make/gate.mk` → `GATE_STEPS`, `SETUP_STEPS` (the check/setup commands — the most-edited knob).
- `.claude/settings.json` → which hooks are registered (enable/disable), matchers.
- `settings.local.json` / `.mcp.json` → permission patterns and MCP servers.
- `.claude/active-spec` → which spec this worktree is bound to (the pipeline front-gate).

## Design

- `h` on a selected worktree → **HarnessScreen**: a two-pane view. Left: a tree of config entries
  grouped by scope (`Global` / `Project` / `Gate`), each marked view-only vs editable. Right: the
  selected file's contents, syntax-highlighted (`TextArea` read-only or `RichLog`).
- `e` on an editable entry → `suspend()` + `$EDITOR` at that path (mirrors `action_open_shell`).
  View-only entries show a one-line note explaining why (inherited / vendored / source).
- Structured editing (toggles, list add/remove) is a **second phase** (task 2.4) layered on top of
  the raw viewer, so the MVP ships fast and safely.

> **Decision D5 (editor).** External `$EDITOR` via suspend (recommended MVP — reuses the proven
> pattern, zero risk of corrupting JSON) vs an inline Textual `TextArea` editor (nicer UX, must
> handle save/validate/format-preservation). Start external; revisit for structured edits.

Depot already has everything it needs to locate these files: a `Worktree` carries `path`, so
`<wt.path>/.claude/…`, `<wt.path>/CLAUDE.md`, `<wt.path>/make/gate.mk` are all directly addressable,
and `~/.claude` is fixed.

## Decomposed tasks

### 2.1 — Harness surface model  *(T2)*
Add `harness.py`: given a worktree path (+ global `~/.claude`), return a typed tree of
`HarnessEntry(label, path, scope, editability)` where `editability ∈ {view, editor, structured}`,
skipping entries whose files don't exist. Encodes the tables above as the single source of truth.
**Acceptance:** for a real harness-adopted worktree the model lists the present config files with
correct scope + editability; for a non-adopted repo it returns just the global entries (+ a hint).

### 2.2 — Harness viewer screen  *(T2)*
`HarnessScreen` bound to `h`: left `Tree` of entries grouped by scope, right pane renders the
selected file (highlighted, read-only). Escape returns to dashboard.
**Acceptance:** `h` on a worktree shows the grouped config tree and renders file contents; view-only
entries are visually marked.

### 2.3 — Open-in-editor  *(T1)*
`e` on an `editor`-editable entry → `suspend()` + `$EDITOR path`; refresh the pane on return.
View-only entries → notify why, no-op.
**Acceptance:** editing `CLAUDE.md`, a rule, and `make/gate.mk` from Depot persists to disk; FLOOR
and a hook script are blocked with an explanation.

### 2.4 — Structured toggles (phase 2)  *(T3)*
Layer safe structured edits over the raw files:
- `.claude/settings.json` — enable/disable a registered hook (comment/uncomment or move
  in/out of an array) with formatting preserved.
- `settings.local.json` `permissions.allow[]` — add/remove a pattern.
- `make/gate.mk` — edit the `GATE_STEPS` list.
Must round-trip without clobbering comments/formatting (settings files may contain comments).
**Acceptance:** toggling a hook and adding a permission survive a re-open with formatting intact;
malformed input is rejected, not written.

### 2.5 — Spec binding  *(T2)*  ← front-gate for spec 01
Surface `.claude/active-spec`: show which spec (if any) the worktree is bound to, and a picker over
`<wt>/specs/*.md` to set it (the UI equivalent of `make work SPEC=…`). Clearing unbinds.
**Acceptance:** binding a spec writes `.claude/active-spec`; spec 01's background launcher then
defaults its `{spec}` to it. This is the pipeline's front-gate.

### 2.6 — Adopt-harness action (optional)  *(T2)*
For a project whose repo lacks `.claude/`, offer to run the harness `adopt-harness` copy step
(`.claude/skills/adopt-harness/copy.sh`) — suspend + run, then re-scan.
**Acceptance:** running it on a non-adopted throwaway repo produces the traveling tree; Depot then
shows the full surface. *(Confirm the harness clone path first.)*

## Decisions needed

- **D5** — external `$EDITOR` vs inline editor. *(blocks 2.3/2.4)*
- **D6** — settings merge display: global and project `settings.json` don't merge (project replaces
  global). Show them as **separate scoped panels** (recommended) vs a merged view with precedence
  markers. *(affects 2.2)*
- **D7** — how prescriptive should permission/MCP editing be (free-form text vs guided forms)?
  Recommend free-form for MVP, guided later. *(affects 2.4)*
- **D8** — MCP `${VAR}` refs: validate against `~/.claude/secrets.env` presence, or defer to
  runtime? Recommend a soft warning only. *(affects 2.2/2.4)*

## Connection to the other specs

- **→ spec 01:** `active-spec` (2.5) is the front-gate that feeds the background agent launcher's
  `{spec}`.
- **→ spec 03:** the gate config and active-spec are exactly the Type-A coding spoke's front-gate
  knobs the hub will care about; keeping them Depot-visible means the hub and Depot show the same
  truth.
