"""Best-effort PR status lookup via `gh`. Never blocks the UI — call through asyncio.to_thread."""

from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path


def create_pr(worktree_path: Path, title: str, body: str) -> tuple[bool, str]:
    """Non-interactive `gh pr create`. Pushes the branch first if it has no upstream.

    argv-only (no shell); title rides `--title=` and body rides stdin so neither a
    leading-`-` title nor a huge body can be mis-parsed. Returns (ok, url_or_stderr).
    """
    gh_env = {**os.environ, "GH_PROMPT_DISABLED": "1"}

    upstream = subprocess.run(
        ["git", "rev-parse", "--abbrev-ref", "@{u}"],
        cwd=worktree_path,
        capture_output=True,
        text=True,
        timeout=10,
    )
    if upstream.returncode != 0:
        head = subprocess.run(
            ["git", "rev-parse", "--abbrev-ref", "HEAD"],
            cwd=worktree_path,
            capture_output=True,
            text=True,
            timeout=10,
        )
        branch = head.stdout.strip()
        if not branch or branch == "HEAD":
            return False, "detached HEAD — cannot open a PR"
        push = subprocess.run(
            ["git", "push", "-u", "origin", branch],
            cwd=worktree_path,
            capture_output=True,
            text=True,
            timeout=60,
            env=gh_env,
        )
        if push.returncode != 0:
            return False, (push.stdout + push.stderr).strip() or "git push failed"

    result = subprocess.run(
        ["gh", "pr", "create", f"--title={title}", "--body-file", "-"],
        cwd=worktree_path,
        input=body,
        capture_output=True,
        text=True,
        timeout=30,
        env=gh_env,
    )
    if result.returncode != 0:
        return False, (result.stdout + result.stderr).strip() or "gh pr create failed"
    return True, result.stdout.strip()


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
