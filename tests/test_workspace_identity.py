from datetime import datetime, timezone
from pathlib import Path
import subprocess

import pytest

from depot.daemon.store import Chat, Store
from depot.workspace.errors import WorkspaceError
from depot.workspace.identity import WorkspaceIdentityResolver
from depot.workspace.service import WorkspaceService


def test_initialized_unregistered_workspace_is_safe_to_register(tmp_path: Path) -> None:
    root = tmp_path / "project"
    root.mkdir()
    subprocess.run(["git", "init"], cwd=root, check=True, capture_output=True)
    initialized = WorkspaceService(
        state_dir=tmp_path / "state",
        clock=lambda: datetime(2026, 7, 19, 12, 0, tzinfo=timezone.utc),
        id_factory=lambda: "019f77bb-7f19-77a3-9252-2b057256faa7",
    ).initialize(root=root, title="Depot", objective="Ship identity reconciliation.")
    registry = Store(tmp_path / "depot.db")

    identity = WorkspaceIdentityResolver(registry).inspect(
        root=root,
        project="depot",
        name="delivery",
    )

    assert identity.status == "memory-unregistered"
    assert identity.memory_id == initialized.workspace_id
    assert identity.registry_id is None
    assert identity.ready is False
    assert registry.workspace_for_pair("depot", "delivery") is None


def test_matching_memory_and_registration_are_ready(tmp_path: Path) -> None:
    root = tmp_path / "project"
    root.mkdir()
    subprocess.run(["git", "init"], cwd=root, check=True, capture_output=True)
    registry = Store(tmp_path / "depot.db")
    service = WorkspaceService(
        state_dir=tmp_path / "state",
        clock=lambda: datetime(2026, 7, 19, 12, 0, tzinfo=timezone.utc),
        id_factory=lambda: "019f77bb-7f19-77a3-9252-2b057256faa7",
        registry=registry,
    )
    initialized = service.initialize(
        root=root,
        title="Depot",
        objective="Ship identity reconciliation.",
    )
    service.register(root=root, project="depot", name="delivery")

    identity = WorkspaceIdentityResolver(registry).inspect(
        root=root,
        project="depot",
        name="delivery",
    )

    assert identity.status == "aligned"
    assert identity.memory_id == initialized.workspace_id
    assert identity.registry_id == initialized.workspace_id
    assert identity.ready is True


def test_mismatched_memory_and_registration_fail_closed(tmp_path: Path) -> None:
    root = tmp_path / "project"
    root.mkdir()
    subprocess.run(["git", "init"], cwd=root, check=True, capture_output=True)
    registry = Store(tmp_path / "depot.db")
    initialized = WorkspaceService(
        state_dir=tmp_path / "state",
        clock=lambda: datetime(2026, 7, 19, 12, 0, tzinfo=timezone.utc),
        id_factory=lambda: "019f77bb-7f19-77a3-9252-2b057256faa7",
    ).initialize(root=root, title="Depot", objective="Ship identity reconciliation.")
    registered = registry.ensure_workspace(
        workspace_id="019f77bb-7f19-77a3-9252-2b057256faa8",
        project="depot",
        name="delivery",
        repo_path=str(root),
        worktree_path=str(root),
        registered_at="2026-07-19T12:00:00.000000Z",
        initialized_at=None,
    )

    identity = WorkspaceIdentityResolver(registry).inspect(
        root=root,
        project="depot",
        name="delivery",
    )

    assert identity.status == "conflict"
    assert identity.memory_id == initialized.workspace_id
    assert identity.registry_id == registered.id
    assert identity.ready is False


def test_registry_only_workspace_keeps_its_operational_identity(tmp_path: Path) -> None:
    root = tmp_path / "project"
    root.mkdir()
    subprocess.run(["git", "init"], cwd=root, check=True, capture_output=True)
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

    identity = WorkspaceIdentityResolver(registry).inspect(
        root=root,
        project="depot",
        name="delivery",
    )

    assert identity.status == "registry-only"
    assert identity.memory_id is None
    assert identity.registry_id == registered.id
    assert identity.ready is True


def test_ensure_safely_registers_valid_workspace_memory(tmp_path: Path) -> None:
    root = tmp_path / "project"
    root.mkdir()
    subprocess.run(["git", "init"], cwd=root, check=True, capture_output=True)
    initialized = WorkspaceService(
        state_dir=tmp_path / "state",
        clock=lambda: datetime(2026, 7, 19, 12, 0, tzinfo=timezone.utc),
        id_factory=lambda: "019f77bb-7f19-77a3-9252-2b057256faa7",
    ).initialize(root=root, title="Depot", objective="Ship identity reconciliation.")
    registry = Store(tmp_path / "depot.db")

    identity = WorkspaceIdentityResolver(registry).ensure(
        root=root,
        project="depot",
        name="delivery",
        registered_at="2026-07-19T12:00:00.000000Z",
    )

    assert identity.status == "aligned"
    assert identity.memory_id == initialized.workspace_id
    assert identity.registry_id == initialized.workspace_id
    assert identity.ready is True
    assert registry.workspace_for_pair("depot", "delivery").id == initialized.workspace_id


def test_ensure_registers_an_uninitialized_legacy_workspace(tmp_path: Path) -> None:
    root = tmp_path / "project"
    root.mkdir()
    subprocess.run(["git", "init"], cwd=root, check=True, capture_output=True)
    registry = Store(tmp_path / "depot.db")

    identity = WorkspaceIdentityResolver(registry).ensure(
        root=root,
        project="depot",
        name="delivery",
        registered_at="2026-07-19T12:00:00.000000Z",
    )

    registered = registry.workspace_for_pair("depot", "delivery")
    assert identity.status == "registry-only"
    assert identity.memory_id is None
    assert identity.registry_id == registered.id
    assert identity.ready is True
    assert registered.initialized_at is None


def test_workspace_id_registered_to_another_live_root_is_duplicate(tmp_path: Path) -> None:
    root = tmp_path / "project"
    root.mkdir()
    subprocess.run(["git", "init"], cwd=root, check=True, capture_output=True)
    initialized = WorkspaceService(
        state_dir=tmp_path / "state",
        clock=lambda: datetime(2026, 7, 19, 12, 0, tzinfo=timezone.utc),
        id_factory=lambda: "019f77bb-7f19-77a3-9252-2b057256faa7",
    ).initialize(root=root, title="Depot", objective="Ship identity reconciliation.")
    registry = Store(tmp_path / "depot.db")
    other_root = tmp_path / "other"
    other_root.mkdir()
    registry.ensure_workspace(
        workspace_id=initialized.workspace_id,
        project="other",
        name="copied",
        repo_path=str(other_root),
        worktree_path=str(other_root),
        registered_at="2026-07-19T12:00:00.000000Z",
        initialized_at="2026-07-19T12:00:00.000000Z",
    )

    identity = WorkspaceIdentityResolver(registry).inspect(
        root=root,
        project="depot",
        name="delivery",
    )

    assert identity.status == "duplicate-id"
    assert identity.memory_id == initialized.workspace_id
    assert identity.registry_id == initialized.workspace_id
    assert identity.ready is False


def test_conflicting_pair_is_duplicate_when_memory_id_is_active_elsewhere(tmp_path: Path) -> None:
    root = tmp_path / "project"
    root.mkdir()
    subprocess.run(["git", "init"], cwd=root, check=True, capture_output=True)
    initialized = WorkspaceService(
        state_dir=tmp_path / "state",
        clock=lambda: datetime(2026, 7, 19, 12, 0, tzinfo=timezone.utc),
        id_factory=lambda: "019f77bb-7f19-77a3-9252-2b057256faa7",
    ).initialize(root=root, title="Depot", objective="Reject copied identity.")
    other_root = tmp_path / "other"
    other_root.mkdir()
    registry = Store(tmp_path / "depot.db")
    registry.ensure_workspace(
        workspace_id=initialized.workspace_id,
        project="other",
        name="copied",
        repo_path=str(other_root),
        worktree_path=str(other_root),
        registered_at=initialized.created_at,
        initialized_at=initialized.created_at,
    )
    stale = registry.ensure_workspace(
        workspace_id="019f77bb-7f19-77a3-9252-2b057256faa8",
        project="depot",
        name="delivery",
        repo_path=str(root),
        worktree_path=str(root),
        registered_at=initialized.created_at,
        initialized_at=None,
    )

    identity = WorkspaceIdentityResolver(registry).inspect(
        root=root,
        project="depot",
        name="delivery",
    )
    repair = WorkspaceIdentityResolver(registry).repair(
        root=root,
        project="depot",
        name="delivery",
        applied_at="2026-07-19T13:00:00.000000Z",
        apply=False,
    )

    assert identity.status == "duplicate-id"
    assert identity.memory_id == initialized.workspace_id
    assert identity.registry_id == stale.id
    assert repair.action == "none"
    assert repair.safe_to_apply is False


def test_invalid_workspace_memory_is_reported_without_raising(tmp_path: Path) -> None:
    root = tmp_path / "project"
    root.mkdir()
    subprocess.run(["git", "init"], cwd=root, check=True, capture_output=True)
    memory = root / ".workspace"
    memory.mkdir()
    (memory / "workspace.md").write_text("not a workspace map\n")
    registry = Store(tmp_path / "depot.db")

    identity = WorkspaceIdentityResolver(registry).inspect(
        root=root,
        project="depot",
        name="delivery",
    )

    assert identity.status == "invalid-memory"
    assert identity.memory_id is None
    assert identity.registry_id is None
    assert identity.ready is False
    assert identity.error == "workspace metadata is missing"


def test_closed_schema_violation_is_invalid_memory(tmp_path: Path) -> None:
    root = tmp_path / "project"
    root.mkdir()
    subprocess.run(["git", "init"], cwd=root, check=True, capture_output=True)
    WorkspaceService(
        state_dir=tmp_path / "state",
        clock=lambda: datetime(2026, 7, 19, 12, 0, tzinfo=timezone.utc),
        id_factory=lambda: "019f77bb-7f19-77a3-9252-2b057256faa7",
    ).initialize(root=root, title="Depot", objective="Ship identity reconciliation.")
    (root / ".workspace" / "messages.md").write_text("not allowed\n")

    identity = WorkspaceIdentityResolver(Store(tmp_path / "depot.db")).inspect(
        root=root,
        project="depot",
        name="delivery",
    )

    assert identity.status == "invalid-memory"
    assert identity.memory_id == "019f77bb-7f19-77a3-9252-2b057256faa7"
    assert identity.ready is False
    assert identity.error == "unknown_path"


def test_memory_directory_without_map_is_invalid_memory(tmp_path: Path) -> None:
    root = tmp_path / "project"
    root.mkdir()
    subprocess.run(["git", "init"], cwd=root, check=True, capture_output=True)
    (root / ".workspace").mkdir()

    identity = WorkspaceIdentityResolver(Store(tmp_path / "depot.db")).inspect(
        root=root,
        project="depot",
        name="delivery",
    )

    assert identity.status == "invalid-memory"
    assert identity.memory_id is None
    assert identity.ready is False
    assert identity.error == "workspace_missing"


def test_matching_id_registered_to_different_path_is_conflict(tmp_path: Path) -> None:
    root = tmp_path / "project"
    root.mkdir()
    subprocess.run(["git", "init"], cwd=root, check=True, capture_output=True)
    initialized = WorkspaceService(
        state_dir=tmp_path / "state",
        clock=lambda: datetime(2026, 7, 19, 12, 0, tzinfo=timezone.utc),
        id_factory=lambda: "019f77bb-7f19-77a3-9252-2b057256faa7",
    ).initialize(root=root, title="Depot", objective="Ship identity reconciliation.")
    registry = Store(tmp_path / "depot.db")
    registry.ensure_workspace(
        workspace_id=initialized.workspace_id,
        project="depot",
        name="delivery",
        repo_path=str(root),
        worktree_path=str(tmp_path / "old-path"),
        registered_at="2026-07-19T12:00:00.000000Z",
        initialized_at="2026-07-19T12:00:00.000000Z",
    )

    identity = WorkspaceIdentityResolver(registry).inspect(
        root=root,
        project="depot",
        name="delivery",
    )

    assert identity.status == "conflict"
    assert identity.ready is False
    assert identity.error == "registered worktree path does not match"


def test_repair_preview_describes_conflict_without_mutating_registry(tmp_path: Path) -> None:
    root = tmp_path / "project"
    root.mkdir()
    subprocess.run(["git", "init"], cwd=root, check=True, capture_output=True)
    initialized = WorkspaceService(
        state_dir=tmp_path / "state",
        clock=lambda: datetime(2026, 7, 19, 12, 0, tzinfo=timezone.utc),
        id_factory=lambda: "019f77bb-7f19-77a3-9252-2b057256faa7",
    ).initialize(root=root, title="Depot", objective="Repair stale identity.")
    registry = Store(tmp_path / "depot.db")
    stale = registry.ensure_workspace(
        workspace_id="019f77bb-7f19-77a3-9252-2b057256faa8",
        project="depot",
        name="delivery",
        repo_path=str(root),
        worktree_path=str(root),
        registered_at=initialized.created_at,
        initialized_at=None,
    )

    result = WorkspaceIdentityResolver(registry).repair(
        root=root,
        project="depot",
        name="delivery",
        applied_at="2026-07-19T13:00:00.000000Z",
        apply=False,
    )

    assert result.action == "retire-conflict-and-register"
    assert result.safe_to_apply is True
    assert result.applied is False
    assert result.memory_id == initialized.workspace_id
    assert result.registry_id == stale.id
    assert registry.workspace_for_pair("depot", "delivery").id == stale.id
    assert registry.get_workspace(initialized.workspace_id) is None


def test_repair_is_blocked_while_conflicting_chat_is_open(tmp_path: Path) -> None:
    root = tmp_path / "project"
    root.mkdir()
    subprocess.run(["git", "init"], cwd=root, check=True, capture_output=True)
    initialized = WorkspaceService(
        state_dir=tmp_path / "state",
        clock=lambda: datetime(2026, 7, 19, 12, 0, tzinfo=timezone.utc),
        id_factory=lambda: "019f77bb-7f19-77a3-9252-2b057256faa7",
    ).initialize(root=root, title="Depot", objective="Repair stale identity.")
    registry = Store(tmp_path / "depot.db")
    stale = registry.ensure_workspace(
        workspace_id="019f77bb-7f19-77a3-9252-2b057256faa8",
        project="depot",
        name="delivery",
        repo_path=str(root),
        worktree_path=str(root),
        registered_at=initialized.created_at,
        initialized_at=None,
    )
    registry.add_chat(
        Chat(
            id="chat-open",
            project="depot",
            workspace="delivery",
            profile="codex",
            tmux_session="chat-open",
            created_at=initialized.created_at,
            closed_at=None,
            workspace_id=stale.id,
        )
    )

    result = WorkspaceIdentityResolver(registry).repair(
        root=root,
        project="depot",
        name="delivery",
        applied_at="2026-07-19T13:00:00.000000Z",
        apply=False,
    )

    assert result.safe_to_apply is False
    assert result.applied is False
    assert result.blockers == ("open-chats",)


def test_repair_is_blocked_while_conflicting_setup_is_running(tmp_path: Path) -> None:
    root = tmp_path / "project"
    root.mkdir()
    subprocess.run(["git", "init"], cwd=root, check=True, capture_output=True)
    initialized = WorkspaceService(
        state_dir=tmp_path / "state",
        clock=lambda: datetime(2026, 7, 19, 12, 0, tzinfo=timezone.utc),
        id_factory=lambda: "019f77bb-7f19-77a3-9252-2b057256faa7",
    ).initialize(root=root, title="Depot", objective="Repair stale identity.")
    registry = Store(tmp_path / "depot.db")
    stale = registry.ensure_workspace(
        workspace_id="019f77bb-7f19-77a3-9252-2b057256faa8",
        project="depot",
        name="delivery",
        repo_path=str(root),
        worktree_path=str(root),
        registered_at=initialized.created_at,
        initialized_at=None,
    )
    registry.start_setup_run(
        run_id="setup-running",
        workspace_id=stale.id,
        command="make setup",
        log_path="/tmp/setup.log",
        started_at=initialized.created_at,
    )

    result = WorkspaceIdentityResolver(registry).repair(
        root=root,
        project="depot",
        name="delivery",
        applied_at="2026-07-19T13:00:00.000000Z",
        apply=False,
    )

    assert result.safe_to_apply is False
    assert result.applied is False
    assert result.blockers == ("running-setup",)


def test_repair_apply_atomically_retires_stale_identity_and_registers_memory(
    tmp_path: Path,
) -> None:
    root = tmp_path / "project"
    root.mkdir()
    subprocess.run(["git", "init"], cwd=root, check=True, capture_output=True)
    initialized = WorkspaceService(
        state_dir=tmp_path / "state",
        clock=lambda: datetime(2026, 7, 19, 12, 0, tzinfo=timezone.utc),
        id_factory=lambda: "019f77bb-7f19-77a3-9252-2b057256faa7",
    ).initialize(root=root, title="Depot", objective="Repair stale identity.")
    registry = Store(tmp_path / "depot.db")
    stale = registry.ensure_workspace(
        workspace_id="019f77bb-7f19-77a3-9252-2b057256faa8",
        project="depot",
        name="delivery",
        repo_path=str(root),
        worktree_path=str(root),
        registered_at=initialized.created_at,
        initialized_at=None,
    )
    applied_at = "2026-07-19T13:00:00.000000Z"

    result = WorkspaceIdentityResolver(registry).repair(
        root=root,
        project="depot",
        name="delivery",
        applied_at=applied_at,
        apply=True,
    )

    assert result.safe_to_apply is True
    assert result.applied is True
    assert registry.get_workspace(stale.id).retired_at == applied_at
    active = registry.workspace_for_pair("depot", "delivery")
    assert active.id == initialized.workspace_id
    assert active.initialized_at == initialized.created_at


def test_repair_apply_reports_a_stable_error_when_registry_changes_midflight(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    root = tmp_path / "project"
    root.mkdir()
    subprocess.run(["git", "init"], cwd=root, check=True, capture_output=True)
    initialized = WorkspaceService(
        state_dir=tmp_path / "state",
        clock=lambda: datetime(2026, 7, 19, 12, 0, tzinfo=timezone.utc),
        id_factory=lambda: "019f77bb-7f19-77a3-9252-2b057256faa7",
    ).initialize(root=root, title="Depot", objective="Repair stale identity.")
    registry = Store(tmp_path / "depot.db")
    registry.ensure_workspace(
        workspace_id="019f77bb-7f19-77a3-9252-2b057256faa8",
        project="depot",
        name="delivery",
        repo_path=str(root),
        worktree_path=str(root),
        registered_at=initialized.created_at,
        initialized_at=None,
    )

    def reject_stale_repair(**kwargs) -> None:
        raise ValueError("stale workspace identity is no longer active")

    monkeypatch.setattr(registry, "replace_workspace_identity", reject_stale_repair)

    with pytest.raises(WorkspaceError) as raised:
        WorkspaceIdentityResolver(registry).repair(
            root=root,
            project="depot",
            name="delivery",
            applied_at="2026-07-19T13:00:00.000000Z",
            apply=True,
        )

    assert raised.value.code == "workspace_repair_changed"


def test_repair_path_conflict_updates_registration_without_changing_identity(
    tmp_path: Path,
) -> None:
    root = tmp_path / "project"
    root.mkdir()
    subprocess.run(["git", "init"], cwd=root, check=True, capture_output=True)
    initialized = WorkspaceService(
        state_dir=tmp_path / "state",
        clock=lambda: datetime(2026, 7, 19, 12, 0, tzinfo=timezone.utc),
        id_factory=lambda: "019f77bb-7f19-77a3-9252-2b057256faa7",
    ).initialize(root=root, title="Depot", objective="Repair a moved worktree.")
    old_root = tmp_path / "old-project-path"
    old_root.mkdir()
    registry = Store(tmp_path / "depot.db")
    registry.ensure_workspace(
        workspace_id=initialized.workspace_id,
        project="depot",
        name="delivery",
        repo_path=str(old_root),
        worktree_path=str(old_root),
        registered_at=initialized.created_at,
        initialized_at=initialized.created_at,
    )

    result = WorkspaceIdentityResolver(registry).repair(
        root=root,
        project="depot",
        name="delivery",
        applied_at="2026-07-19T13:00:00.000000Z",
        apply=True,
    )

    repaired = registry.get_workspace(initialized.workspace_id)
    assert result.action == "update-registration-path"
    assert result.applied is True
    assert repaired.worktree_path == str(root.resolve())
    assert repaired.retired_at is None
