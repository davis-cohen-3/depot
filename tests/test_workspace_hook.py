from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path


HOOK = Path(__file__).parent.parent / ".claude" / "hooks" / "spec-session-orient.sh"


def test_claude_hook_uses_workspace_orientation_before_legacy_spec_logic(
    tmp_path: Path,
) -> None:
    root = tmp_path / "project"
    (root / ".workspace").mkdir(parents=True)
    (root / ".workspace" / "workspace.md").write_text("initialized")
    (root / ".claude").mkdir()
    (root / ".claude" / "active-spec").write_text("specs/legacy.md\n")
    subprocess.run(["git", "init", "-q", str(root)], check=True)
    depot = tmp_path / "depot"
    depot.write_text(
        "#!/bin/sh\n"
        'printf \'%s\\n\' \'{"ok":true,"data":{"workspace_id":"ws-1",'
        '"objective":"Ship Depot","current_position":"Runtime slice"}}\'\n'
    )
    depot.chmod(0o755)

    result = subprocess.run(
        [str(HOOK)],
        cwd=root,
        env={**os.environ, "DEPOT_CLI": str(depot)},
        capture_output=True,
        text=True,
        check=True,
    )

    context = json.loads(result.stdout)["hookSpecificOutput"]["additionalContext"]
    assert "Ship Depot" in context
    assert "Runtime slice" in context
    assert "legacy.md" not in context
