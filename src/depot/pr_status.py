"""Best-effort PR status lookup via `gh`. Never blocks the UI — call through asyncio.to_thread."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path


def pr_status(worktree_path: Path) -> str:
    result = subprocess.run(
        ["gh", "pr", "view", "--json", "number,state,isDraft"],
        cwd=worktree_path,
        capture_output=True,
        text=True,
        timeout=8,
    )
    if result.returncode != 0:
        return "—"
    try:
        data = json.loads(result.stdout)
    except json.JSONDecodeError:
        return "—"
    number = data.get("number")
    state = data.get("state", "").lower()
    if data.get("isDraft"):
        return f"#{number} draft"
    return f"#{number} {state}"
