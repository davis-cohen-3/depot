from __future__ import annotations

import subprocess
from datetime import datetime, timezone
from pathlib import Path

from depot.workspace.service import WorkspaceService
from depot.workspace.validate import validate_workspace


def test_validate_reports_unknown_paths_without_modifying_them(tmp_path: Path) -> None:
    root = tmp_path / "project"
    root.mkdir()
    subprocess.run(["git", "init"], cwd=root, check=True, capture_output=True)
    WorkspaceService(
        state_dir=tmp_path / "state",
        clock=lambda: datetime(2026, 7, 18, 21, 0, tzinfo=timezone.utc),
        id_factory=lambda: "019f77bb-7f19-77a3-9252-2b057256faa7",
    ).initialize(root=root, title="Depot delivery", objective="Ship workspace memory.")
    unknown = root / ".workspace" / "messages.md"
    unknown.write_text("not part of v1")

    report = validate_workspace(root)

    assert [(issue.code, issue.path) for issue in report.issues] == [
        ("unknown_path", ".workspace/messages.md")
    ]
    assert unknown.read_text() == "not part of v1"


def test_validate_reports_missing_workspace_map(tmp_path: Path) -> None:
    root = tmp_path / "project"
    root.mkdir()
    subprocess.run(["git", "init"], cwd=root, check=True, capture_output=True)

    report = validate_workspace(root)

    assert [(issue.code, issue.path) for issue in report.issues] == [
        ("workspace_missing", ".workspace/workspace.md")
    ]


def test_validate_reports_a_malformed_workspace_map(tmp_path: Path) -> None:
    root = tmp_path / "project"
    root.mkdir()
    subprocess.run(["git", "init"], cwd=root, check=True, capture_output=True)
    (root / ".workspace").mkdir()
    (root / ".workspace" / "workspace.md").write_text("not a workspace map")

    report = validate_workspace(root)

    assert [(issue.code, issue.path) for issue in report.issues] == [
        ("invalid_workspace", ".workspace/workspace.md")
    ]


def test_validate_rejects_symlinks_even_at_an_allowed_artifact_path(tmp_path: Path) -> None:
    root = tmp_path / "project"
    root.mkdir()
    subprocess.run(["git", "init"], cwd=root, check=True, capture_output=True)
    WorkspaceService(
        state_dir=tmp_path / "state",
        clock=lambda: datetime(2026, 7, 18, 21, 0, tzinfo=timezone.utc),
        id_factory=lambda: "019f77bb-7f19-77a3-9252-2b057256faa7",
    ).initialize(root=root, title="Depot delivery", objective="Ship workspace memory.")
    outside = tmp_path / "outside.txt"
    outside.write_text("private")
    artifacts = root / ".workspace" / "artifacts"
    artifacts.mkdir()
    (artifacts / "outside.txt").symlink_to(outside)

    report = validate_workspace(root)

    assert [(issue.code, issue.path) for issue in report.issues] == [
        ("symlink_not_allowed", ".workspace/artifacts/outside.txt")
    ]
