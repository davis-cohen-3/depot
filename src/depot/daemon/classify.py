"""Layered session-state classifier: pane state is authoritative, patterns classify live panes.

Pure decision logic — no tmux calls, no I/O. The consumer feeds it pane state (from tmux) and
the recent output tail (from the pipe-pane log) and stores the resulting transition.
"""

from __future__ import annotations

import os
import re
import shlex

# Tunable, not buried. Per-profile prompt patterns identify an agent waiting at its input prompt;
# a live pane quiet past the idle threshold with no prompt match reads as `idle`/stuck.
DEFAULT_IDLE_SECONDS = 10.0
PROMPT_PATTERNS: dict[str, list[str]] = {
    # Claude Code's rest footer — present when idle at the prompt, replaced by a spinner/status
    # line while it works. Only checked once a pane has gone quiet, which suppresses redraw noise.
    "claude": [r"\?\s*for shortcuts"],
    "codex": [r"(?m)^› [^\n]+\n(?:[ \t]*\n)*[ \t]{2}\S[^\n]*\s+·\s+[^\n]+$"],
}

# CSI: ESC [ , parameter bytes 0x30-0x3F (incl. private >< =?), intermediates 0x20-0x2F, final
# 0x40-0x7E. OSC: ESC ] ... terminated by BEL or ESC \.
_ANSI = re.compile(r"\x1b\[[0-?]*[ -/]*[@-~]|\x1b\][^\x07\x1b]*(?:\x07|\x1b\\)")


def strip_ansi(text: str) -> str:
    return _ANSI.sub("", text)


def patterns_for(launch: str, *, provider: str | None = None) -> list[str]:
    # Key prompt patterns off the launch binary, NOT the profile name — an arg-mode and a
    # send_keys profile can both run `claude` under different names and must share its patterns.
    # Auto-discovered profiles have no binary in their persisted launch value, so their explicit
    # provider identity is authoritative when it has a known prompt contract.
    if provider in PROMPT_PATTERNS:
        return PROMPT_PATTERNS[provider]
    try:
        tokens = shlex.split(launch)
    except ValueError:
        tokens = launch.split()
    if not tokens:
        return []
    return PROMPT_PATTERNS.get(os.path.basename(tokens[0]), [])


def classify(
    *,
    pane_dead: bool,
    exit_status: int | None,
    tail: str,
    last_output_at: float | None,
    now: float,
    patterns: list[str],
    idle_seconds: float,
) -> str:
    if pane_dead:
        return "crashed" if exit_status not in (0, None) else "done"
    if last_output_at is None or now - last_output_at < idle_seconds:
        return "running"
    clean = strip_ansi(tail)
    if any(re.search(pattern, clean) for pattern in patterns):
        return "needs-input"
    return "idle"
