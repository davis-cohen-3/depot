from __future__ import annotations

import io
import json
import os
import subprocess
from datetime import datetime, timezone
from pathlib import Path

from depot.cli import run
from depot.daemon.store import Chat, Store
from depot.workspace.service import WorkspaceService


def test_workspace_init_accepts_strict_stdin_json(tmp_path: Path) -> None:
    root = tmp_path / "project"
    root.mkdir()
    subprocess.run(["git", "init"], cwd=root, check=True, capture_output=True)
    stdout = io.StringIO()
    stderr = io.StringIO()

    code = run(
        ["workspace", "--root", str(root), "--json", "init", "--input", "-"],
        environ={"DEPOT_ENV": "dev"},
        stdin=io.StringIO(json.dumps({"title": "Depot delivery", "objective": "Ship it."})),
        stdout=stdout,
        stderr=stderr,
    )

    response = json.loads(stdout.getvalue())
    assert code == 0
    assert response["ok"] is True
    assert response["data"]["title"] == "Depot delivery"
    assert (root / ".workspace" / "workspace.md").is_file()
    assert stderr.getvalue() == ""


def test_workspace_init_reuses_registered_identity(tmp_path: Path) -> None:
    root = tmp_path / "project"
    root.mkdir()
    subprocess.run(["git", "init"], cwd=root, check=True, capture_output=True)
    state_dir = tmp_path / "state"
    state_dir.mkdir()
    registered = Store(state_dir / "depot.db").ensure_workspace(
        workspace_id="019f77bb-7f19-77a3-9252-2b057256faa7",
        project="depot",
        name="delivery",
        repo_path=str(root),
        worktree_path=str(root),
        registered_at="2026-07-19T12:00:00.000000Z",
        initialized_at=None,
    )
    stdout = io.StringIO()

    code = run(
        ["workspace", "--root", str(root), "--json", "init", "--input", "-"],
        environ={"DEPOT_ENV": "dev", "DEPOT_STATE_DIR": str(state_dir)},
        stdin=io.StringIO(json.dumps({"title": "Depot", "objective": "Reuse identity."})),
        stdout=stdout,
        stderr=io.StringIO(),
    )

    assert code == 0
    assert json.loads(stdout.getvalue())["data"]["workspace_id"] == registered.id


def test_installed_depot_dispatches_workspace_commands(tmp_path: Path) -> None:
    root = tmp_path / "project"
    root.mkdir()
    subprocess.run(["git", "init"], cwd=root, check=True, capture_output=True)

    result = subprocess.run(
        [
            "uv",
            "run",
            "depot",
            "workspace",
            "--root",
            str(root),
            "--json",
            "init",
            "--input",
            "-",
        ],
        input=json.dumps({"title": "Installed Depot", "objective": "Work outside the repo."}),
        capture_output=True,
        text=True,
        timeout=5,
        env={**os.environ, "DEPOT_ENV": "dev"},
    )

    assert result.returncode == 0
    assert json.loads(result.stdout)["data"]["title"] == "Installed Depot"


def test_workspace_orient_returns_the_bounded_json_projection(tmp_path: Path) -> None:
    root = tmp_path / "project"
    nested = root / "src"
    nested.mkdir(parents=True)
    subprocess.run(["git", "init"], cwd=root, check=True, capture_output=True)
    WorkspaceService(
        state_dir=tmp_path / "state",
        clock=lambda: datetime(2026, 7, 18, 21, 0, tzinfo=timezone.utc),
        id_factory=lambda: "019f77bb-7f19-77a3-9252-2b057256faa7",
    ).initialize(root=root, title="Depot delivery", objective="Ship it.")
    stdout = io.StringIO()

    code = run(
        ["workspace", "--root", str(nested), "--json", "orient"],
        environ={"DEPOT_ENV": "dev"},
        stdin=io.StringIO(),
        stdout=stdout,
        stderr=io.StringIO(),
    )

    data = json.loads(stdout.getvalue())["data"]
    assert code == 0
    assert data["objective"] == "Ship it."
    assert data["updated_at"] == "2026-07-18T21:00:00.000000Z"
    assert data["handoff"] is None


def test_workspace_validate_returns_findings_as_data(tmp_path: Path) -> None:
    root = tmp_path / "project"
    root.mkdir()
    subprocess.run(["git", "init"], cwd=root, check=True, capture_output=True)
    WorkspaceService(
        state_dir=tmp_path / "state",
        clock=lambda: datetime(2026, 7, 18, 21, 0, tzinfo=timezone.utc),
        id_factory=lambda: "019f77bb-7f19-77a3-9252-2b057256faa7",
    ).initialize(root=root, title="Depot delivery", objective="Ship it.")
    (root / ".workspace" / "messages.md").write_text("deferred")
    stdout = io.StringIO()

    code = run(
        ["workspace", "--root", str(root), "--json", "validate"],
        environ={"DEPOT_ENV": "dev"},
        stdin=io.StringIO(),
        stdout=stdout,
        stderr=io.StringIO(),
    )

    data = json.loads(stdout.getvalue())["data"]
    assert code == 0
    assert data["valid"] is False
    assert data["issues"][0]["code"] == "unknown_path"


def test_workspace_checkpoint_infers_author_and_updates_memory(tmp_path: Path) -> None:
    root = tmp_path / "project"
    root.mkdir()
    subprocess.run(["git", "init"], cwd=root, check=True, capture_output=True)
    initialized = WorkspaceService(
        state_dir=tmp_path / "state",
        clock=lambda: datetime(2026, 7, 18, 21, 0, tzinfo=timezone.utc),
        id_factory=lambda: "019f77bb-7f19-77a3-9252-2b057256faa7",
    ).initialize(root=root, title="Depot delivery", objective="Ship it.")
    stdout = io.StringIO()

    code = run(
        ["workspace", "--root", str(root), "--json", "checkpoint", "--input", "-"],
        environ={"DEPOT_ENV": "dev", "DEPOT_USER_ID": "davis"},
        stdin=io.StringIO(
            json.dumps(
                {
                    "expected_updated_at": initialized.updated_at,
                    "progress": "CLI checkpoint works.",
                    "current_position": "The semantic write path is usable.",
                }
            )
        ),
        stdout=stdout,
        stderr=io.StringIO(),
    )

    data = json.loads(stdout.getvalue())["data"]
    record = root / ".workspace" / data["path"]
    assert code == 0
    assert "author: human:davis" in record.read_text()


def test_workspace_checkpoint_rejects_chat_from_another_workspace(tmp_path: Path) -> None:
    root = tmp_path / "project"
    root.mkdir()
    subprocess.run(["git", "init"], cwd=root, check=True, capture_output=True)
    initialized = WorkspaceService(
        state_dir=tmp_path / "state",
        clock=lambda: datetime(2026, 7, 19, 12, 0, tzinfo=timezone.utc),
        id_factory=lambda: "019f77bb-7f19-77a3-9252-2b057256faa7",
    ).initialize(root=root, title="Depot", objective="Protect workspace identity.")
    stderr = io.StringIO()

    code = run(
        ["workspace", "--root", str(root), "--json", "checkpoint", "--input", "-"],
        environ={
            "DEPOT_ENV": "dev",
            "DEPOT_STATE_DIR": str(tmp_path / "state"),
            "DEPOT_CHAT_ID": "chat-other",
            "DEPOT_WORKSPACE_ID": "019f77bb-7f19-77a3-9252-2b057256faa8",
        },
        stdin=io.StringIO(
            json.dumps(
                {
                    "expected_updated_at": initialized.updated_at,
                    "progress": "This must not be written.",
                }
            )
        ),
        stdout=io.StringIO(),
        stderr=stderr,
    )

    assert code == 1
    assert json.loads(stderr.getvalue())["error"]["code"] == "workspace_identity_mismatch"
    assert not (root / ".workspace" / "history").exists()


def test_workspace_checkpoint_verifies_chat_row_not_only_environment(tmp_path: Path) -> None:
    root = tmp_path / "project"
    root.mkdir()
    subprocess.run(["git", "init"], cwd=root, check=True, capture_output=True)
    state_dir = tmp_path / "state"
    state_dir.mkdir()
    initialized = WorkspaceService(
        state_dir=state_dir,
        clock=lambda: datetime(2026, 7, 19, 12, 0, tzinfo=timezone.utc),
        id_factory=lambda: "019f77bb-7f19-77a3-9252-2b057256faa7",
    ).initialize(root=root, title="Depot", objective="Protect workspace identity.")
    store = Store(state_dir / "depot.db")
    store.ensure_workspace(
        workspace_id=initialized.workspace_id,
        project="depot",
        name="delivery",
        repo_path=str(root),
        worktree_path=str(root),
        registered_at=initialized.created_at,
        initialized_at=initialized.created_at,
    )
    store.add_chat(
        Chat(
            id="chat-other",
            project="other",
            workspace="other",
            profile="codex",
            tmux_session="chat-other",
            created_at=initialized.created_at,
            closed_at=None,
            workspace_id="019f77bb-7f19-77a3-9252-2b057256faa8",
        )
    )
    stderr = io.StringIO()

    code = run(
        ["workspace", "--root", str(root), "--json", "checkpoint", "--input", "-"],
        environ={
            "DEPOT_ENV": "dev",
            "DEPOT_STATE_DIR": str(state_dir),
            "DEPOT_CHAT_ID": "chat-other",
            "DEPOT_WORKSPACE_ID": initialized.workspace_id,
        },
        stdin=io.StringIO(
            json.dumps(
                {
                    "expected_updated_at": initialized.updated_at,
                    "progress": "This must not be written.",
                }
            )
        ),
        stdout=io.StringIO(),
        stderr=stderr,
    )

    assert code == 1
    assert json.loads(stderr.getvalue())["error"]["code"] == "workspace_identity_mismatch"
    assert not (root / ".workspace" / "history").exists()


def test_workspace_history_lists_and_shows_records(tmp_path: Path) -> None:
    root = tmp_path / "project"
    root.mkdir()
    subprocess.run(["git", "init"], cwd=root, check=True, capture_output=True)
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
    workspace = service.initialize(root=root, title="Depot delivery", objective="Ship it.")
    checkpoint = service.checkpoint(
        root=root,
        expected_updated_at=workspace.updated_at,
        author="human:davis",
        progress="Recover this context later.",
    )

    list_stdout = io.StringIO()
    list_code = run(
        ["workspace", "--root", str(root), "--json", "history", "list"],
        environ={"DEPOT_ENV": "dev"},
        stdin=io.StringIO(),
        stdout=list_stdout,
        stderr=io.StringIO(),
    )
    show_stdout = io.StringIO()
    show_code = run(
        [
            "workspace",
            "--root",
            str(root),
            "--json",
            "history",
            "show",
            checkpoint.record_id,
        ],
        environ={"DEPOT_ENV": "dev"},
        stdin=io.StringIO(),
        stdout=show_stdout,
        stderr=io.StringIO(),
    )

    listed = json.loads(list_stdout.getvalue())["data"]
    shown = json.loads(show_stdout.getvalue())["data"]
    assert list_code == show_code == 0
    assert listed[0]["record_id"] == checkpoint.record_id
    assert "Recover this context later." in shown["content"]


def test_workspace_register_persists_existing_identity_without_map_writes(
    tmp_path: Path,
) -> None:
    root = tmp_path / "project"
    root.mkdir()
    subprocess.run(["git", "init"], cwd=root, check=True, capture_output=True)
    initialized = WorkspaceService(
        state_dir=tmp_path / "state",
        clock=lambda: datetime(2026, 7, 18, 21, 0, tzinfo=timezone.utc),
        id_factory=lambda: "019f77bb-7f19-77a3-9252-2b057256faa7",
    ).initialize(root=root, title="Depot delivery", objective="Ship it.")
    map_path = root / ".workspace" / "workspace.md"
    before = map_path.read_bytes()
    stdout = io.StringIO()

    code = run(
        ["workspace", "--root", str(root), "--json", "register", "--input", "-"],
        environ={"DEPOT_ENV": "dev", "DEPOT_STATE_DIR": str(tmp_path / "state")},
        stdin=io.StringIO(json.dumps({"project": "depot", "name": "delivery"})),
        stdout=stdout,
        stderr=io.StringIO(),
    )

    data = json.loads(stdout.getvalue())["data"]
    registered = Store(tmp_path / "state" / "depot.db").get_workspace(initialized.workspace_id)
    assert code == 0
    assert data["workspace_id"] == initialized.workspace_id
    assert registered.name == "delivery"
    assert map_path.read_bytes() == before


def test_workspace_repair_previews_conflict_without_mutating_registry(tmp_path: Path) -> None:
    root = tmp_path / "project"
    root.mkdir()
    subprocess.run(["git", "init"], cwd=root, check=True, capture_output=True)
    initialized = WorkspaceService(
        state_dir=tmp_path / "memory-state",
        clock=lambda: datetime(2026, 7, 19, 12, 0, tzinfo=timezone.utc),
        id_factory=lambda: "019f77bb-7f19-77a3-9252-2b057256faa7",
    ).initialize(root=root, title="Depot", objective="Repair stale identity.")
    state_dir = tmp_path / "state"
    state_dir.mkdir()
    store = Store(state_dir / "depot.db")
    stale = store.ensure_workspace(
        workspace_id="019f77bb-7f19-77a3-9252-2b057256faa8",
        project="depot",
        name="delivery",
        repo_path=str(root),
        worktree_path=str(root),
        registered_at=initialized.created_at,
        initialized_at=None,
    )
    stdout = io.StringIO()

    code = run(
        ["workspace", "--root", str(root), "--json", "repair", "--input", "-"],
        environ={"DEPOT_ENV": "dev", "DEPOT_STATE_DIR": str(state_dir)},
        stdin=io.StringIO(json.dumps({"project": "depot", "name": "delivery"})),
        stdout=stdout,
        stderr=io.StringIO(),
    )

    data = json.loads(stdout.getvalue())["data"]
    assert code == 0
    assert data == {
        "action": "retire-conflict-and-register",
        "safe_to_apply": True,
        "applied": False,
        "memory_id": initialized.workspace_id,
        "registry_id": stale.id,
        "blockers": [],
    }
    assert Store(state_dir / "depot.db").workspace_for_pair("depot", "delivery").id == stale.id


def test_workspace_repair_apply_replaces_stale_identity(tmp_path: Path) -> None:
    root = tmp_path / "project"
    root.mkdir()
    subprocess.run(["git", "init"], cwd=root, check=True, capture_output=True)
    initialized = WorkspaceService(
        state_dir=tmp_path / "memory-state",
        clock=lambda: datetime(2026, 7, 19, 12, 0, tzinfo=timezone.utc),
        id_factory=lambda: "019f77bb-7f19-77a3-9252-2b057256faa7",
    ).initialize(root=root, title="Depot", objective="Repair stale identity.")
    state_dir = tmp_path / "state"
    state_dir.mkdir()
    store = Store(state_dir / "depot.db")
    stale = store.ensure_workspace(
        workspace_id="019f77bb-7f19-77a3-9252-2b057256faa8",
        project="depot",
        name="delivery",
        repo_path=str(root),
        worktree_path=str(root),
        registered_at=initialized.created_at,
        initialized_at=None,
    )
    stdout = io.StringIO()

    code = run(
        [
            "workspace",
            "--root",
            str(root),
            "--json",
            "repair",
            "--input",
            "-",
            "--apply",
        ],
        environ={"DEPOT_ENV": "dev", "DEPOT_STATE_DIR": str(state_dir)},
        stdin=io.StringIO(json.dumps({"project": "depot", "name": "delivery"})),
        stdout=stdout,
        stderr=io.StringIO(),
    )

    data = json.loads(stdout.getvalue())["data"]
    repaired = Store(state_dir / "depot.db")
    assert code == 0
    assert data["applied"] is True
    assert repaired.get_workspace(stale.id).retired_at is not None
    assert repaired.workspace_for_pair("depot", "delivery").id == initialized.workspace_id


def test_workspace_repair_apply_fails_when_open_chat_blocks_retirement(tmp_path: Path) -> None:
    root = tmp_path / "project"
    root.mkdir()
    subprocess.run(["git", "init"], cwd=root, check=True, capture_output=True)
    initialized = WorkspaceService(
        state_dir=tmp_path / "memory-state",
        clock=lambda: datetime(2026, 7, 19, 12, 0, tzinfo=timezone.utc),
        id_factory=lambda: "019f77bb-7f19-77a3-9252-2b057256faa7",
    ).initialize(root=root, title="Depot", objective="Repair stale identity.")
    state_dir = tmp_path / "state"
    state_dir.mkdir()
    store = Store(state_dir / "depot.db")
    stale = store.ensure_workspace(
        workspace_id="019f77bb-7f19-77a3-9252-2b057256faa8",
        project="depot",
        name="delivery",
        repo_path=str(root),
        worktree_path=str(root),
        registered_at=initialized.created_at,
        initialized_at=None,
    )
    store.add_chat(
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
    stderr = io.StringIO()

    code = run(
        [
            "workspace",
            "--root",
            str(root),
            "--json",
            "repair",
            "--input",
            "-",
            "--apply",
        ],
        environ={"DEPOT_ENV": "dev", "DEPOT_STATE_DIR": str(state_dir)},
        stdin=io.StringIO(json.dumps({"project": "depot", "name": "delivery"})),
        stdout=io.StringIO(),
        stderr=stderr,
    )

    error = json.loads(stderr.getvalue())["error"]
    assert code == 1
    assert error["code"] == "workspace_repair_blocked"
    assert error["details"] == {"blockers": ["open-chats"]}
    assert Store(state_dir / "depot.db").workspace_for_pair("depot", "delivery").id == stale.id


def test_concurrent_cli_checkpoints_serialize_across_processes(tmp_path: Path) -> None:
    root = tmp_path / "project"
    root.mkdir()
    subprocess.run(["git", "init"], cwd=root, check=True, capture_output=True)
    initialized = WorkspaceService(
        state_dir=tmp_path / "state",
        clock=lambda: datetime(2026, 7, 18, 21, 0, tzinfo=timezone.utc),
        id_factory=lambda: "019f77bb-7f19-77a3-9252-2b057256faa7",
    ).initialize(root=root, title="Depot delivery", objective="Ship it.")
    command = [
        "uv",
        "run",
        "depot",
        "workspace",
        "--root",
        str(root),
        "--json",
        "checkpoint",
        "--input",
        "-",
    ]
    env = {
        **os.environ,
        "DEPOT_ENV": "dev",
        "DEPOT_STATE_DIR": str(tmp_path / "state"),
    }
    processes = [
        subprocess.Popen(
            command,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            env=env,
        )
        for _ in range(2)
    ]
    results = [
        process.communicate(
            json.dumps(
                {
                    "expected_updated_at": initialized.updated_at,
                    "progress": f"Writer {index} completed.",
                }
            ),
            timeout=10,
        )
        for index, process in enumerate(processes)
    ]

    assert sorted(process.returncode for process in processes) == [0, 1]
    failures = [json.loads(stderr) for stdout, stderr in results if stderr]
    assert failures[0]["error"]["code"] == "workspace_changed"
    records = list((root / ".workspace" / "history").glob("*.md"))
    assert len(records) == 1
