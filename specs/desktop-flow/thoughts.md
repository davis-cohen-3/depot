# thoughts — desktop flow

Planning thread for `specs/desktop-flow/`. One chronological number line; the spec is the
resolved conclusion of these entries and is not restated here. Not read by the build.

## Brainstorm thread (2026-09-08, Davis + Claude, session after shell-rebuild 02 shipped)

1. CONSTRAINT — Davis, immediately after the phone shell shipped and deployed: the phone "is
   working pretty well", but "the desktop app needs to be a better experience … I want to go
   for how conductor/claude-code/codex desktop apps feel when navigating worktrees and chats."
   Asked for the problem to be seen first-hand rather than reasoned about from source.
2. RESEARCH — drove the live prod shell (127.0.0.1:33768) at 1440×900 against the real tree:
   27 worktrees across 4 projects, **3 live sessions**. 12 of 27 worktree names truncated and
   12 branches truncated in the 300px rail — `san-antonio` and `san-antonio-v1` are
   indistinguishable as `san-ant…` / `san-antoni…`. Rail must scroll (1271px of content in
   846px) while the 1140px stage renders "Select a worktree". No filter, no search, no
   collapse, no command palette; 35 tab stops to cross the rail.
3. RESEARCH — git staleness scan of all 27 worktrees: **15 are merged into origin/main,
   sessionless and clean** (safely trashable); 3 more are merged but *dirty* (`abuja`,
   `asuncion`, `lisbon`) and would lose uncommitted work to a naive bulk trash; only 2 have
   been touched in the last month (`Browser-use`, `status-check-aug13`). The rest are 5 weeks
   to 5 months old. Steady-state list is ≈5 rows, not 27.
4. INSIGHT — the rail is not mis-designed for 27 rows; it faithfully renders 27 rows that
   should not exist. ~89% of the navigation pain is stale data, not missing chrome. The pair
   Davis cannot tell apart is a pair of dead worktrees.
5. CONSTRAINT — the daemon never reads pane content: no `capture-pane`, no `pipe-pane`, no
   transcript sink (stated as a design property in `agent_docs/deployment.md`). A session is
   only `live | exited | missing`. So "which agent needs me" — the signal that most makes those
   other apps feel calm — is a **backend capability that does not exist**, not a shell gap. Out
   of scope for this epic; parked.
6. FINDING — WITHDRAWN. Claude reported that the repo profile still advertised
   `monitor/classify/notify` and `daemon/notify.py`. It does not: `afe2125` (merged as #33 while
   the phone work was in flight) split `CLAUDE.md` into `AGENTS.md` and rewrote the profile. The
   stale copy was in the shell-rebuild-02 worktree, branched off `b29e376` before that landed.
   An independent audit of `origin/main`'s `AGENTS.md` — daemon module list, the terminal WS
   hotspot (`PtyBridge.write` + the `viewable` tag guard, no `send_keys`), and the trash
   ordering — matches the code exactly. Nothing to fix.
7. CONSTRAINT — the requested side-by-side against Claude's desktop app is impossible: Claude
   is categorically barred from controlling its own window (it would let the agent alter its
   own permissions). Conductor is installed (`com.conductor.app`) but was not launched. The
   comparison therefore rests on Depot's own measurements, not on an observed reference app.
8. QUESTION — is this a navigation problem, or a lifecycle problem wearing navigation's coat?
9. DECISION (Davis, 2026-09-08) — **lifecycle first, then navigation, grafting the empty-stage
   idea from the re-layout option.** Closes 8.
   - **A · lifecycle (chosen)** — merged/stale detection, archive-as-hide, guarded bulk trash.
     Attacks the measured cause; improves the phone for free (same tree); cheapest.
   - **B · navigation chrome (second, not dropped)** — ⌘K palette, keyboard traversal, rail
     filter, collapsible projects. Lost the first slot because a palette over 15 dead worktrees
     is a fast way to search a graveyard, and the `san-antonio` ambiguity survives fuzzy match.
   - **C · re-layout (rejected for now)** — content-first home on the full stage, rail demoted
     to an open-session switcher, session tabs instead of the 3-pane grid. Lost because it
     reopens decisions the shell-rebuild epic settled and shipped the same day, and because the
     rail has only ever been observed in its polluted state. Revisit once the list reaches
     steady state and the layout can be judged on its merits.
   - **Grafted from C** — the empty stage must show active work (live sessions, recent
     worktrees) instead of "Select a worktree". One component, not a re-layout.

10. CONSTRAINT (Davis, the actual daily complaint) — "when I click on another worktree I don't
    navigate visibly to that worktree's terminals … have to click them for that to happen."
11. RESEARCH — reproduced on the live prod shell at 1440×900. `handleSelectWorktree`
    (`App.tsx:230`) sets `selected` and clears the menu; it never touches `panes`. Measured
    sequence: select `Browser-use` → open its `claude` session → click `abu-dhabi` in the rail.
    Result: context bar reads `SMOKE-SCREEN / ABU-DHABI` while the stage still shows
    `claude · Browser-use`. `abu-dhabi`'s own live `codex` session is not shown.
12. INSIGHT — this is not only navigation friction, it is a **safety hazard**: every control in
    the context bar (Launch, Start dev, Diff, File, and Trash under ⋯) acts on the selected
    worktree while the screen shows a different worktree's live agent. Trash is the repo's one
    destructive path. Selection and stage must not be able to disagree.
13. RESEARCH — external survey of Conductor, the Claude Code desktop app and Codex desktop
    (sources dated 2025–2026, cited in the agent's report). The universal pattern in all three:
    **a left sidebar row is a unit of work, and clicking it immediately shows that work in the
    main area** — single-click activation, no second click. Depot is the only one of the four
    where selecting does not navigate. Two secondary confirmations: Claude Code and Conductor
    both auto-archive or filter finished work out of the sidebar, and **Codex, which does not,
    is reported by its own users as unusable at scale** — which is the failure mode Depot's
    27-row rail is already in. Conductor's ⌘K includes "jump to the next session needing
    attention", which Depot cannot offer without the signal parked at entry 5.
14. DECISION (Davis, 2026-09-08) — supersedes the ordering in 9. **The selection→stage
    disconnect is sub-spec 01**; lifecycle and navigation follow. Rationale: it is the measured
    daily complaint, it is the one item with a safety argument, it is the smallest of the three,
    and it is the pattern every comparable app already has.

## Grilling thread (2026-09-08)

15. RESEARCH — pane model constraints for 01. A terminal `Pane` carries only `session`, not
    project/worktree (`usePanes.ts`), so attributing a terminal to a worktree means resolving it
    through the tree, as `sessionIndex` already does for titles; a pane whose session has
    vanished cannot be attributed at all. Each `/ws/term` connection spawns a fresh
    `view-<uuid>` tmux session and kills it on disconnect (`app.py:561–591`), so closing a pane
    never touches the user's agent — but it does discard the xterm buffer, and reattaching
    repaints only tmux's current screen.
16. DECISION — **the stage belongs to the selected worktree**, not to a global deck. Selecting a
    worktree replaces what is on the stage, so the context bar and the stage can never describe
    different worktrees. Closes the safety hazard in 12.
17. DECISION — **panes are closed on switch, not kept warm.** Davis: "should just close them …
    easier." Chosen over a per-worktree warm set after the trade-off was stated: closing loses
    scroll position (tmux repaints the current screen on reattach) and churns a viewer session
    per pane per switch, but it removes the warm-pane cap, the eviction policy and the viewer
    accumulation entirely. Revisit only if the lost scroll position proves annoying in daily
    use; "keep the last worktree warm" is then a contained follow-up, not a redesign.
18. DECISION — **selecting a worktree opens all of its sessions, up to the existing 3-pane cap**
    (most recent first when it has more than three). The dev app stays a badge, not a pane:
    it would burn a slot on output that is rarely read.
19. DECISION — **a worktree with no sessions clears the stage to its launch buttons.** No
    exceptions and no modes: the alternative (keep the old panes until the new worktree has
    something to show) is precisely the bug being fixed. Accepted cost: with 24 of 27 worktrees
    dormant and 12 of 27 names truncated, a mis-click discards open terminals and their scroll
    position. Mitigated at the source by 02 (fewer rows) and 03 (readable names), not by a
    confirm dialog — `window.confirm` stays reserved for destructive actions.

20. DECISION — **diff/file panes are not restored on selection.** Selecting a worktree opens its
    sessions and nothing else, so selection is deterministic rather than history-dependent. A
    diff is one click to reopen and refetches anyway. Rejected: remembering a pane-id set per
    worktree — cheaper than the warm-pane idea, but it makes the result depend on history and
    needs persisting and validating against the tree.
21. DECISION — **opening an unassigned session clears the selection.** Its pane belongs to no
    worktree, so showing a context bar would offer Trash for something not on screen. Falls out
    of 16; `contextBar` already renders only when a worktree is selected.
22. RESEARCH — the "merged" signal was tested against the real tree and **fails both ways**.
    False positive: a fresh worktree is trivially an ancestor of the base, clean and
    sessionless, so it would be hidden the moment it is created — 4 worktrees currently sit at
    exactly `origin/main`. False negative: squash-merged branches are not ancestors, so
    `davis`, `nycc` and `shanghai` — the three actually finished ones, identifiable by their
    upstream being gone — would never hide.
23. RESEARCH — CORRECTION to entry 3. The "15 merged, safely trashable" characterisation was
    wrong in its reasoning. 21 of 27 branches were never pushed and have **zero commits ahead
    of the base**; the ones counted as "merged with real work" merely point at an older commit
    of `main`. Nothing was merged — these are worktrees that were created, worked in without
    ever committing, and abandoned. The conclusion (they are dead) held; the reason did not.
24. RESEARCH — filesystem staleness is the signal that actually separates them, and it is free,
    local and offline-safe. Two worktrees touched within 26 days; everything else 37–78 days,
    with an empty gap between. 21 of 27 are untouched >30d with no session and clean.
25. DECISION (Davis) — **no auto-archive.** "I don't think we should auto archive worktrees for
    the user." Supersedes the auto-hide half of 9 and the answer to question 5. Every heuristic
    tested had a case where it hides something the user still wants, and a worktree silently
    disappearing is worse than a long list. Also removes `gh`, the network dependence, the
    per-worktree git call, the cache and the `contract-sync` from 02.
26. DECISION — **02 surfaces staleness and makes acting on it cheap; it never decides.** Show
    what is known (age on the row, sort/filter so stale ones can be grouped) and add a guarded
    multi-select trash through the existing destructive path, so clearing 20 worktrees is one
    action rather than 20 menu trips. The user stays the decider; the app stops being tedious.

27. DECISION — **bulk trash is the client looping the existing per-worktree route**, not a new
    bulk endpoint. No new destructive surface in the daemon, no `/api` change, and every guard
    (confirmation, dirty, dev-app, archive-hook-first, kill-before-remove, both locks) applies
    per worktree exactly as reviewed. Implementation note for write-plan: N sequential trashes
    publish N `tree_changed` events — refresh once at the end rather than per item.
28. DECISION — **bulk trash skips dirty worktrees and names them.** One confirmation for the
    batch; anything with uncommitted changes survives and is reported ("3 skipped: …"), to be
    trashed individually where the existing dirty confirm applies. Bulk only ever removes what
    has nothing to lose. Rejected: a single "include uncommitted changes" checkbox — one click
    force-discarding work across many worktrees is the highest-blast-radius control in the app.
29. DECISION — **the ⌘K palette and keyboard traversal are deferred, not dropped.** After 01
    (selection navigates) and 02 (prune to a working set), a fuzzy search over ~4 rows is
    ceremony. Same discipline that parked the re-layout: judge the rail once it is not full of
    dead work. Revisit as its own spec if moving around still feels slow.
30. RESEARCH — the rail truncates names because the row puts name and branch on **one line**
    competing for 300px. The longest name is 24 chars and fits; branches run to 33. The name is
    being truncated to make room for a branch that the context bar already shows.
31. DECISION — **CSS-only: the name never shrinks, the branch absorbs the truncation.** Fixes
    the reported `san-antonio` / `san-antonio-v1` ambiguity at the current width with no change
    to row height, layout or scroll length. Rejected: two-line rows (taller rail), dropping the
    branch (loses at-a-glance scanning), resizable rail (real work for a set-once control that
    does not fix the default).

32. DECISION (Davis) — **01 ships on its own**, before 02 is written. It is the safety fix, it
    is small, and it is independently mergeable; holding it behind the lifecycle work would
    delay the one change with a correctness argument.
33. DECISION (Davis) — **the staleness cut is 30 days.** Matches the empty gap in the measured
    data (two worktrees at 0.1d and 25.9d, then nothing until 37.1d), so the boundary falls in
    open space rather than splitting a cluster. 21 of 27 worktrees fall outside it today.

## Build thread (2026-09-08, sub-spec 01)

34. DECISION (Davis) — **a Start dev that lands after the rail moved on follows its worktree**,
    exactly like a launch. Found in review: `openDev`'s `.then` opened the dev pane on whatever
    deck was current, so Start dev on A followed by a click on B landed A's dev pane on B's stage
    under a bar reading B — the disagreement 16 closes. Rejected: dropping the late pane and
    staying on B (keeps the selection-changer list literal, but hides what the user asked for).
    The window is one HTTP round trip; the daemon returns right after `tmux new-session`.
35. DECISION (Davis) — **a restored deck is trimmed to the stored selection's panes.** Storage
    written by the pre-01 build after the repro sequence in 11 pairs selection A with B's panes;
    restored as-is it re-created the bug on the first load after deploy, and re-selecting A was
    a no-op by rule. Chosen over clearing the selection instead (keeps every terminal, but needs
    a second writer of selection outside the helper) and over leaving restore untouched (accepts
    the mismatch once). With no stored selection there is no bar to disagree with, so the deck
    is kept.
36. DECISION (build, not grilled) — **the rule applies on the phone too.** Every phone flow
    shares the desktop handlers, and only the active pane mounts there, so replacing the deck
    changes nothing visible or connected; what changes is the persisted deck, plus one edge: a
    worktree creation that resolves while a session is full-screen drops the phone to the list,
    because the created worktree has no sessions yet. Exempting the phone was rejected because
    `useIsPhone` is a live 720px media query: a phone rotated to landscape renders the desktop
    stage from the same deck, and an exempt deck would bring the bar/stage mismatch back there.
    Revisit if the create edge proves annoying in use.

## Planning thread for 02 (2026-09-08, after 01 shipped)

37. DECISION (Davis) — **stale groups start collapsed.** Per project, stale rows sink under a
    `N stale` divider that starts closed; the count is always on screen, so nothing disappears
    silently (25 holds). The toggle is component state, not persisted: a reload returns the rail
    to its steady state, which is the point. Rejected: expanded by default (the long rail 2
    measured, every load).
38. DECISION (Davis) — **bulk trash is a select mode with checkboxes**, plus a per-project
    "select all stale" shortcut and a footer `Trash N…`. Rejected: a single "Trash all stale…"
    on the divider — simpler, but keeping one stale worktree out of the batch would mean touching
    it or trashing the rest by hand.
39. DECISION (Davis) — **the age label is on every row**, compact (`now`, `3h`, `5d`, `3w`,
    `2mo`), at the row's right end beside the dirty dot and ↑N; stale rows are additionally
    muted. Rejected: age only past the cut (quieter, but the rows actually in use are the ones
    whose freshness matters).
40. RESEARCH — the staleness signal, measured over all 27 registry worktrees on 2026-09-08. The
    newest tracked-file mtime, the worktree directory mtime and the git `HEAD` file mtime agree
    within a day on every row; the git index mtime does too today but is the daemon's own
    `git status` away from lying. Last-commit time alone misreads a worktree edited without a
    commit. So `touched_at` = newer of HEAD's commit time and the mtime of the paths
    `git status --porcelain` lists: within a day of the measured truth at one extra subprocess
    per worktree, and it reproduces the gap 33 sits in (26.0d → 37.3d). Consequence: the browser
    cannot stat files, so this is a daemon field and 02 needs `contract-sync` after all — 25's
    "removes the contract-sync" was about the merged signal, not this one. Also found: abu-dhabi
    has a *live* codex session in a worktree untouched for 78 days, so "stale" is gated on no
    live session, not on age alone.
41. DECISION (build, not grilled) — **bulk trash also skips worktrees with a live session**,
    client-side, and names them. The daemon kills a trashed worktree's sessions by design and
    single trash keeps doing so after its confirm; bulk "only ever removes what has nothing to
    lose" (28), and a running agent is something to lose. Veto by editing §3 of the sub-spec.

## Goal (agreed)
Sitting down at the desktop shows the handful of worktrees actually being worked on, and gets
into one in a keystroke or two — instead of a scrolling wall of mostly-dead, half-truncated rows.

## Shape (settled by the grilling thread; write-plan fixes the task decomposition)
- `01` — **selection navigates**: selecting a worktree closes the current panes and opens that
  worktree's sessions, up to the 3-pane cap, most recent first. No sessions → the stage clears
  to its launch buttons. Diff/file are not restored. An unassigned session clears the selection.
  The context bar and the stage can never describe different worktrees (entries 16–21).
- `02` — worktree lifecycle, **surface-only**: per-worktree staleness shown on the row,
  sort/filter to group stale ones, and a guarded multi-select trash through the existing path
  (dirty / dev-app / session protections unchanged). No archive concept, no auto-hide, no `gh`.
  Plus the active-work empty stage grafted from option C.
- Folded into 02: the CSS-only readability fix (name wins, branch truncates).
- **Deferred** (own spec if still wanted after living with 01+02): ⌘K palette, keyboard
  traversal, rail filter, collapsible projects.

## Parked (explicitly not this epic)
- The ⌘K palette / keyboard traversal (entry 29) — revisit after 01+02 are in daily use.
- Keeping the previously-selected worktree's panes warm (entry 17) — revisit only if the lost
  scroll position proves annoying.
- Attention/activity signal per session (needs a daemon capability that was removed).
- The re-layout in option C.
- `CLAUDE.md` PROFILE drift on `monitor/classify/notify`.
