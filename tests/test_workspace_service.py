from __future__ import annotations

import subprocess
from datetime import datetime, timezone
from pathlib import Path

import pytest

from depot.daemon.store import Store
from depot.workspace.codec import parse_workspace
from depot.workspace.errors import WorkspaceError
from depot.workspace.service import WorkspaceService


def git(*args: str, cwd: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True, text=True)


def test_initialize_creates_only_the_map_and_ignores_memory(tmp_path: Path) -> None:
    root = tmp_path / "project"
    root.mkdir()
    git("init", cwd=root)
    service = WorkspaceService(
        state_dir=tmp_path / "state",
        clock=lambda: datetime(2026, 7, 18, 21, 0, tzinfo=timezone.utc),
        id_factory=lambda: "019f77bb-7f19-77a3-9252-2b057256faa7",
    )

    initialized = service.initialize(
        root=root,
        title="Depot delivery",
        objective="Make Depot usable with durable workspace context.",
    )

    memory = root / ".workspace"
    assert [path.relative_to(memory) for path in memory.rglob("*")] == [Path("workspace.md")]
    assert parse_workspace((memory / "workspace.md").read_text()) == initialized
    assert initialized.workspace_id == "019f77bb-7f19-77a3-9252-2b057256faa7"
    assert git("check-ignore", ".workspace/workspace.md", cwd=root).stdout.strip()


def test_initialize_refuses_to_overwrite_existing_memory(tmp_path: Path) -> None:
    root = tmp_path / "project"
    root.mkdir()
    git("init", cwd=root)
    service = WorkspaceService(
        state_dir=tmp_path / "state",
        clock=lambda: datetime(2026, 7, 18, 21, 0, tzinfo=timezone.utc),
        id_factory=lambda: "019f77bb-7f19-77a3-9252-2b057256faa7",
    )
    service.initialize(root=root, title="Original", objective="Keep this exact memory.")
    map_path = root / ".workspace" / "workspace.md"
    original = map_path.read_bytes()

    with pytest.raises(WorkspaceError) as raised:
        service.initialize(root=root, title="Replacement", objective="Overwrite it.")

    assert raised.value.code == "workspace_already_exists"
    assert map_path.read_bytes() == original


def test_initialize_reuses_registry_only_workspace_identity(tmp_path: Path) -> None:
    root = tmp_path / "project"
    root.mkdir()
    git("init", cwd=root)
    registry = Store(tmp_path / "depot.db")
    registered = registry.ensure_workspace(
        workspace_id="019f77bb-7f19-77a3-9252-2b057256faa7",
        project="depot",
        name="delivery",
        repo_path=str(root),
        worktree_path=str(root),
        registered_at="2026-07-19T12:00:00.000000Z",
        initialized_at=None,
    )
    service = WorkspaceService(
        state_dir=tmp_path / "state",
        clock=lambda: datetime(2026, 7, 19, 12, 0, tzinfo=timezone.utc),
        id_factory=lambda: "019f77bb-7f19-77a3-9252-2b057256faa8",
        registry=registry,
    )

    initialized = service.initialize(
        root=root,
        title="Depot",
        objective="Reuse the operational identity.",
    )

    assert initialized.workspace_id == registered.id
    assert registry.get_workspace(registered.id).initialized_at == initialized.created_at


def test_orient_reads_the_concise_projection_from_a_nested_directory(tmp_path: Path) -> None:
    root = tmp_path / "project"
    nested = root / "src" / "feature"
    nested.mkdir(parents=True)
    git("init", cwd=root)
    service = WorkspaceService(
        state_dir=tmp_path / "state",
        clock=lambda: datetime(2026, 7, 18, 21, 0, tzinfo=timezone.utc),
        id_factory=lambda: "019f77bb-7f19-77a3-9252-2b057256faa7",
    )
    service.initialize(root=root, title="Depot delivery", objective="Ship workspace memory.")

    orientation = service.orient(root=nested)

    assert orientation.workspace_id == "019f77bb-7f19-77a3-9252-2b057256faa7"
    assert orientation.title == "Depot delivery"
    assert orientation.objective == "Ship workspace memory."
    assert orientation.current_position == "Workspace initialized."
    assert orientation.active_documents == ()
    assert orientation.handoff is None


def test_checkpoint_appends_history_and_updates_the_map(tmp_path: Path) -> None:
    root = tmp_path / "project"
    root.mkdir()
    git("init", cwd=root)
    times = iter(
        [
            datetime(2026, 7, 18, 21, 0, tzinfo=timezone.utc),
            datetime(2026, 7, 18, 21, 1, tzinfo=timezone.utc),
        ]
    )
    ids = iter(
        [
            "019f77bb-7f19-77a3-9252-2b057256faa7",
            "019f77bb-7f19-77a3-9252-2b057256faa8",
        ]
    )
    service = WorkspaceService(
        state_dir=tmp_path / "state",
        clock=lambda: next(times),
        id_factory=lambda: next(ids),
    )
    initialized = service.initialize(
        root=root,
        title="Depot delivery",
        objective="Ship workspace memory.",
    )

    result = service.checkpoint(
        root=root,
        expected_updated_at=initialized.updated_at,
        author="human:davis",
        progress="Implemented initialization and orientation.",
        current_position="The portable read path works.",
        next_milestone="Add stable operational identity.",
        blockers=(),
        related=("specs/workspace-memory-v1/plan.md#task-001",),
    )

    record = root / ".workspace" / result.path
    assert result.record_id == "019f77bb-7f19-77a3-9252-2b057256faa8"
    assert record.is_file()
    assert "## Progress\n\nImplemented initialization" in record.read_text()
    orientation = service.orient(root=root)
    assert orientation.current_position == "The portable read path works."
    assert orientation.next_milestone == "Add stable operational identity."
    assert orientation.recent_records == (result.path,)


def test_checkpoint_rejects_a_semantic_noop_without_writing(tmp_path: Path) -> None:
    root = tmp_path / "project"
    root.mkdir()
    git("init", cwd=root)
    ids = iter(
        [
            "019f77bb-7f19-77a3-9252-2b057256faa7",
            "019f77bb-7f19-77a3-9252-2b057256faa8",
        ]
    )
    service = WorkspaceService(
        state_dir=tmp_path / "state",
        clock=lambda: datetime(2026, 7, 18, 21, 0, tzinfo=timezone.utc),
        id_factory=lambda: next(ids),
    )
    initialized = service.initialize(root=root, title="Depot", objective="Ship it.")
    original = (root / ".workspace" / "workspace.md").read_bytes()

    with pytest.raises(WorkspaceError) as raised:
        service.checkpoint(
            root=root,
            expected_updated_at=initialized.updated_at,
            author="human:davis",
            progress="   ",
        )

    assert raised.value.code == "checkpoint_noop"
    assert not (root / ".workspace" / "history").exists()
    assert (root / ".workspace" / "workspace.md").read_bytes() == original


def test_checkpoint_rolls_back_record_when_map_commit_fails(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = tmp_path / "project"
    root.mkdir()
    git("init", cwd=root)
    ids = iter(
        [
            "019f77bb-7f19-77a3-9252-2b057256faa7",
            "019f77bb-7f19-77a3-9252-2b057256faa8",
        ]
    )
    service = WorkspaceService(
        state_dir=tmp_path / "state",
        clock=lambda: datetime(2026, 7, 18, 21, 0, tzinfo=timezone.utc),
        id_factory=lambda: next(ids),
    )
    initialized = service.initialize(root=root, title="Depot", objective="Ship it.")
    map_path = root / ".workspace" / "workspace.md"
    original = map_path.read_bytes()

    def fail_map_write(path: Path, content: str) -> None:
        raise OSError("injected map failure")

    monkeypatch.setattr("depot.workspace.service.atomic_write", fail_map_write)

    with pytest.raises(OSError, match="injected"):
        service.checkpoint(
            root=root,
            expected_updated_at=initialized.updated_at,
            author="human:davis",
            progress="This should roll back.",
        )

    assert list((root / ".workspace" / "history").glob("*.md")) == []
    assert map_path.read_bytes() == original


def test_checkpoint_rollback_preserves_existing_history_and_original_error(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = tmp_path / "project"
    root.mkdir()
    git("init", cwd=root)
    times = iter(
        [
            datetime(2026, 7, 18, 21, 0, tzinfo=timezone.utc),
            datetime(2026, 7, 18, 21, 1, tzinfo=timezone.utc),
            datetime(2026, 7, 18, 21, 2, tzinfo=timezone.utc),
        ]
    )
    ids = iter(
        [
            "019f77bb-7f19-77a3-9252-2b057256faa7",
            "019f77bb-7f19-77a3-9252-2b057256faa8",
            "019f77bb-7f19-77a3-9252-2b057256faa9",
        ]
    )
    service = WorkspaceService(
        state_dir=tmp_path / "state",
        clock=lambda: next(times),
        id_factory=lambda: next(ids),
    )
    initialized = service.initialize(root=root, title="Depot", objective="Ship it.")
    first = service.checkpoint(
        root=root,
        expected_updated_at=initialized.updated_at,
        author="human:davis",
        progress="First checkpoint.",
    )

    def fail_map_write(path: Path, content: str) -> None:
        raise OSError("injected second map failure")

    monkeypatch.setattr("depot.workspace.service.atomic_write", fail_map_write)

    with pytest.raises(OSError, match="injected second"):
        service.checkpoint(
            root=root,
            expected_updated_at=first.updated_at,
            author="human:davis",
            progress="Second checkpoint should roll back.",
        )

    assert [path.name for path in (root / ".workspace" / "history").glob("*.md")] == [
        Path(first.path).name
    ]


def test_history_lists_and_shows_an_exact_checkpoint(tmp_path: Path) -> None:
    root = tmp_path / "project"
    root.mkdir()
    git("init", cwd=root)
    times = iter(
        [
            datetime(2026, 7, 18, 21, 0, tzinfo=timezone.utc),
            datetime(2026, 7, 18, 21, 1, tzinfo=timezone.utc),
        ]
    )
    ids = iter(
        [
            "019f77bb-7f19-77a3-9252-2b057256faa7",
            "019f77bb-7f19-77a3-9252-2b057256faa8",
        ]
    )
    service = WorkspaceService(
        state_dir=tmp_path / "state",
        clock=lambda: next(times),
        id_factory=lambda: next(ids),
    )
    initialized = service.initialize(root=root, title="Depot", objective="Ship it.")
    checkpoint = service.checkpoint(
        root=root,
        expected_updated_at=initialized.updated_at,
        author="human:davis",
        progress="Checkpoint history works.",
    )

    entries = service.history_list(root=root, record_type="checkpoint", limit=10)
    shown = service.history_show(root=root, record_id=checkpoint.record_id)

    assert [(entry.record_id, entry.record_type, entry.path) for entry in entries] == [
        (checkpoint.record_id, "checkpoint", checkpoint.path)
    ]
    assert "Checkpoint history works." in shown.content
    assert shown.entry == entries[0]


def test_register_adds_operational_identity_without_rewriting_memory(tmp_path: Path) -> None:
    root = tmp_path / "project"
    root.mkdir()
    git("init", cwd=root)
    manifest = Store(tmp_path / "depot.db")
    service = WorkspaceService(
        state_dir=tmp_path / "state",
        clock=lambda: datetime(2026, 7, 18, 21, 0, tzinfo=timezone.utc),
        id_factory=lambda: "019f77bb-7f19-77a3-9252-2b057256faa7",
        registry=manifest,
    )
    initialized = service.initialize(root=root, title="Depot", objective="Ship it.")
    map_path = root / ".workspace" / "workspace.md"
    before = map_path.read_bytes()

    registered = service.register(root=root, project="depot", name="delivery")

    assert registered.workspace_id == initialized.workspace_id
    assert registered.worktree_path == str(root.resolve())
    assert manifest.get_workspace(initialized.workspace_id).name == "delivery"
    assert map_path.read_bytes() == before
