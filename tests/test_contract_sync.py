"""contract-sync.sh: names the missing setup step rather than an internal path.

A fresh clone or `wt` worktree has no `web/node_modules`, so the generators the script shells out
to do not exist yet.  Left unguarded the gate dies with a bare "No such file or directory" naming
a path inside node_modules, which says nothing about the actual remedy (audit D10).
"""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "contract-sync.sh"


def _worktree_without_web_deps(tmp_path: Path) -> Path:
    root = tmp_path / "depot"
    (root / "scripts").mkdir(parents=True)
    (root / "web" / "src").mkdir(parents=True)
    shutil.copy(SCRIPT, root / "scripts" / "contract-sync.sh")
    return root


def test_contract_sync_names_make_setup_when_web_deps_are_absent(tmp_path: Path) -> None:
    root = _worktree_without_web_deps(tmp_path)

    result = subprocess.run(
        [str(root / "scripts" / "contract-sync.sh"), "--check"],
        capture_output=True,
        text=True,
    )

    assert result.returncode != 0
    assert "make setup" in result.stderr
