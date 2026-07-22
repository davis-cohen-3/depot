from __future__ import annotations

import subprocess
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path

import pytest
from fastapi import WebSocket
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

import yaml

from depot.daemon import tmux
from depot.daemon.app import create_app
from depot.daemon.env import DaemonEnv
from depot.daemon.store import Chat, Store
from depot.workspace.service import WorkspaceService


def make_env(ts_host: str | None = None, state_dir: Path | None = None) -> DaemonEnv:
    return DaemonEnv(
        name="dev",
        socket=f"depot-test-{uuid.uuid4().hex[:8]}",
        port=33769,
        state_dir=state_dir or Path("/tmp/depot-test-state"),
        ts_host=ts_host,
    )


def init_worktree(root: Path, name: str) -> Path:
    path = root / name
    path.mkdir(parents=True)
    subprocess.run(["git", "init", "-q", "-b", "main", str(path)], check=True)
    subprocess.run(
        [
            "git",
            "-C",
            str(path),
            "-c",
            "user.email=t@t",
            "-c",
            "user.name=t",
            "commit",
            "--allow-empty",
            "-q",
            "-m",
            "init",
        ],
        check=True,
    )
    return path


def write_registry(
    tmp_path: Path,
    worktree_root: Path,
    archive_cmd: str | None = None,
    dev_cmd: str | None = None,
    single_instance: bool | None = None,
    extra_profiles: dict[str, dict] | None = None,
    setup_cmd: str | None = None,
) -> Path:
    project: dict[str, object] = {
        "repo": str(tmp_path / "repo"),
        "worktree_root": str(worktree_root),
    }
    if archive_cmd is not None:
        project["archive_cmd"] = archive_cmd
    if dev_cmd is not None:
        project["dev_cmd"] = dev_cmd
    if single_instance is not None:
        project["single_instance"] = single_instance
    if setup_cmd is not None:
        project["setup_cmd"] = setup_cmd
    profiles: dict[str, dict] = {
        "claude": {"launch": "sleep 30", "seed_via": "arg"},
        "codex": {"launch": "sleep 30", "seed_via": "send_keys"},
    }
    if extra_profiles:
        profiles.update(extra_profiles)
    registry = tmp_path / "projects.yaml"
    registry.write_text(yaml.safe_dump({"projects": {"testproj": project}, "profiles": profiles}))
    return registry


def tree_chat(chat_id: str, workspace: str, session: str) -> Chat:
    return Chat(
        id=chat_id,
        project="testproj",
        workspace=workspace,
        profile="claude",
        tmux_session=session,
        created_at="2026-07-11T10:00:00+00:00",
        closed_at=None,
    )


def make_client(env: DaemonEnv) -> TestClient:
    return TestClient(create_app(env), base_url=f"http://localhost:{env.port}")


def test_health_reports_env_and_dead_tmux() -> None:
    env = make_env()
    client = make_client(env)

    response = client.get("/api/health")

    assert response.status_code == 200
    assert response.json() == {
        "status": "ok",
        "env": "dev",
        "socket": env.socket,
        "port": 33769,
        "tmux_alive": False,
    }


def test_foreign_origin_is_rejected() -> None:
    client = make_client(make_env())

    response = client.get("/api/health", headers={"Origin": "https://evil.example"})

    assert response.status_code == 403


def test_allowed_localhost_origin_passes() -> None:
    client = make_client(make_env())

    response = client.get("/api/health", headers={"Origin": "http://localhost:33769"})

    assert response.status_code == 200


def test_foreign_host_is_rejected() -> None:
    client = make_client(make_env())

    response = client.get("/api/health", headers={"Host": "attacker.example:33769"})

    assert response.status_code == 403


def test_missing_origin_on_post_is_rejected() -> None:
    env = make_env()
    # no static mount — this test appends its own route after create_app
    app = create_app(env, web_dist=Path("/nonexistent"))

    @app.post("/api/echo")
    def echo() -> dict[str, bool]:
        return {"ok": True}

    client = TestClient(app, base_url=f"http://localhost:{env.port}")

    assert client.post("/api/echo").status_code == 403
    assert (
        client.post("/api/echo", headers={"Origin": f"http://localhost:{env.port}"}).status_code
        == 200
    )


def test_duplicate_origin_headers_are_rejected() -> None:
    client = make_client(make_env())

    response = client.get(
        "/api/health",
        headers=[
            ("Origin", "https://evil.example"),
            ("Origin", "http://localhost:33769"),
        ],
    )

    assert response.status_code == 403


def test_configured_ts_host_origin_and_host_pass() -> None:
    env = make_env(ts_host="mac.tail1234.ts.net")
    client = TestClient(create_app(env), base_url="https://mac.tail1234.ts.net")

    response = client.get("/api/health", headers={"Origin": "https://mac.tail1234.ts.net"})

    assert response.status_code == 200


def test_websocket_handshake_with_foreign_origin_is_rejected() -> None:
    env = make_env()
    # no static mount — this test appends its own route after create_app
    app = create_app(env, web_dist=Path("/nonexistent"))

    @app.websocket("/ws/echo")
    async def echo(ws: WebSocket) -> None:
        await ws.accept()
        await ws.send_text("hi")

    client = TestClient(app, base_url=f"http://localhost:{env.port}")

    # websocket_connect ignores base_url for the Host header, so set it explicitly
    host = {"Host": f"localhost:{env.port}"}

    with pytest.raises(WebSocketDisconnect):
        with client.websocket_connect(
            "/ws/echo", headers={"Origin": "https://evil.example", **host}
        ) as ws:
            ws.receive_text()

    with pytest.raises(WebSocketDisconnect):
        with client.websocket_connect("/ws/echo", headers=host) as ws:
            ws.receive_text()

    with client.websocket_connect(
        "/ws/echo", headers={"Origin": f"http://localhost:{env.port}", **host}
    ) as ws:
        assert ws.receive_text() == "hi"


def test_tree_joins_registry_worktrees_and_live_chats(tmp_path: Path) -> None:
    env = make_env(state_dir=tmp_path)
    root = tmp_path / "workspaces"
    init_worktree(root, "main")
    registry = write_registry(tmp_path, root)
    store = Store(tmp_path / "depot.db")
    store.add_chat(tree_chat("uuid-live", "main", "chat-live"))
    store.add_chat(tree_chat("uuid-dead", "main", "chat-dead"))
    subprocess.run(["tmux", "-L", env.socket, "new-session", "-d", "-s", "chat-live"], check=True)
    subprocess.run(
        ["tmux", "-L", env.socket, "set-option", "-t", "chat-live", "@depot_chat_id", "uuid-live"],
        check=True,
    )
    try:
        client = TestClient(
            create_app(env, projects_path=registry), base_url=f"http://localhost:{env.port}"
        )

        tree = client.get("/api/tree").json()

        (project,) = tree["projects"]
        assert project["name"] == "testproj"
        (workspace,) = project["workspaces"]
        assert workspace["name"] == "main"
        assert workspace["branch"] == "main"
        assert workspace["missing"] is False
        chats = {c["id"]: c for c in workspace["chats"]}
        assert chats["uuid-live"]["live"] is True
        assert chats["uuid-dead"]["live"] is False
        assert chats["uuid-live"]["state"] == "unknown"
    finally:
        subprocess.run(["tmux", "-L", env.socket, "kill-server"], capture_output=True)


def test_app_uses_config_path_from_daemon_environment(tmp_path: Path) -> None:
    root = tmp_path / "workspaces"
    init_worktree(root, "main")
    registry = write_registry(tmp_path, root)
    state_dir = tmp_path / "state"
    state_dir.mkdir()
    env = DaemonEnv(
        name="dev",
        socket=f"depot-test-{uuid.uuid4().hex[:8]}",
        port=33769,
        state_dir=state_dir,
        config_path=registry,
    )
    client = TestClient(create_app(env), base_url=f"http://localhost:{env.port}")

    tree = client.get("/api/tree").json()

    assert [project["name"] for project in tree["projects"]] == ["testproj"]


def test_project_add_api_registers_local_repository_and_refreshes_tree(tmp_path: Path) -> None:
    state_dir = tmp_path / "state"
    state_dir.mkdir()
    env = make_env(state_dir=state_dir)
    registry = tmp_path / "projects.yaml"
    registry.write_text("profiles: {}\nprojects: {}\n", encoding="utf-8")
    repo = init_worktree(tmp_path / "code", "depot")
    client = TestClient(
        create_app(env, projects_path=registry), base_url=f"http://localhost:{env.port}"
    )

    response = post_json(
        client,
        "/api/projects",
        {
            "name": "depot",
            "source": {"kind": "local", "path": str(repo)},
            "worktree_root": str(tmp_path / "workspaces" / "depot"),
            "setup_cmd": "make setup",
        },
    )

    assert response.status_code == 201
    assert response.json() == {
        "name": "depot",
        "repo": str(repo.resolve()),
        "worktree_root": str((tmp_path / "workspaces" / "depot").resolve()),
        "setup_cmd": "make setup",
        "dev_cmd": None,
        "archive_cmd": None,
        "single_instance": True,
    }
    assert [project["name"] for project in client.get("/api/tree").json()["projects"]] == ["depot"]


def test_project_add_api_returns_typed_invalid_repository_error(tmp_path: Path) -> None:
    state_dir = tmp_path / "state"
    state_dir.mkdir()
    env = make_env(state_dir=state_dir)
    registry = tmp_path / "projects.yaml"
    registry.write_text("profiles: {}\nprojects: {}\n", encoding="utf-8")
    source = tmp_path / "not-a-repository"
    source.mkdir()
    client = TestClient(
        create_app(env, projects_path=registry), base_url=f"http://localhost:{env.port}"
    )

    response = post_json(
        client,
        "/api/projects",
        {"name": "notes", "source": {"kind": "local", "path": str(source)}},
    )

    assert response.status_code == 400
    assert response.json()["detail"]["code"] == "repository_invalid"


def test_tree_surfaces_recorded_transition_state(tmp_path: Path) -> None:
    env = make_env(state_dir=tmp_path)
    root = tmp_path / "workspaces"
    init_worktree(root, "main")
    registry = write_registry(tmp_path, root)
    store = Store(tmp_path / "depot.db")
    store.add_chat(tree_chat("uuid-ni", "main", "chat-ni"))
    store.record_transition("uuid-ni", "running", "2026-07-12T10:00:00+00:00")
    store.record_transition("uuid-ni", "needs-input", "2026-07-12T10:00:09+00:00")
    client = TestClient(
        create_app(env, projects_path=registry), base_url=f"http://localhost:{env.port}"
    )

    tree = client.get("/api/tree").json()

    (chat,) = tree["projects"][0]["workspaces"][0]["chats"]
    assert chat["id"] == "uuid-ni"
    assert chat["state"] == "needs-input"


def test_workspace_memory_projection_is_read_only_and_typed(tmp_path: Path) -> None:
    env = make_env(state_dir=tmp_path)
    root = tmp_path / "workspaces"
    worktree = init_worktree(root, "main")
    registry = write_registry(tmp_path, root)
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
        state_dir=env.state_dir,
        clock=lambda: next(times),
        id_factory=lambda: next(ids),
    )
    initialized = service.initialize(
        root=worktree, title="Depot delivery", objective="Ship workspace memory."
    )
    checkpoint = service.checkpoint(
        root=worktree,
        expected_updated_at=initialized.updated_at,
        author="human:davis",
        progress="Projection is ready.",
    )
    client = TestClient(
        create_app(env, projects_path=registry), base_url=f"http://localhost:{env.port}"
    )

    response = client.get("/api/workspaces/testproj/main/memory")

    assert response.status_code == 200
    data = response.json()
    assert data["map"]["objective"] == "Ship workspace memory."
    assert data["validation"] == {"valid": True, "issues": []}
    assert data["history"][0]["record_id"] == checkpoint.record_id


def test_workspace_memory_api_initializes_and_registers_existing_worktree(tmp_path: Path) -> None:
    state_dir = tmp_path / "state"
    state_dir.mkdir()
    env = make_env(state_dir=state_dir)
    root = tmp_path / "workspaces"
    worktree = init_worktree(root, "main")
    registry = write_registry(tmp_path, root)
    client = TestClient(
        create_app(env, projects_path=registry), base_url=f"http://localhost:{env.port}"
    )

    response = post_json(
        client,
        "/api/workspaces/testproj/main/memory",
        {"title": "Investigate checkout", "objective": "Find the payment race."},
    )

    assert response.status_code == 201
    created = response.json()
    registered = Store(state_dir / "depot.db").workspace_for_pair("testproj", "main")
    assert registered is not None
    assert created["workspace_id"] == registered.id
    assert created["objective"] == "Find the payment race."
    assert (worktree / ".workspace" / "workspace.md").is_file()
    assert client.get("/api/workspaces/testproj/main/memory").json()["map"]["workspace_id"] == (
        registered.id
    )


def test_workspace_checkpoint_api_updates_memory_and_history(tmp_path: Path) -> None:
    state_dir = tmp_path / "state"
    state_dir.mkdir()
    env = make_env(state_dir=state_dir)
    root = tmp_path / "workspaces"
    init_worktree(root, "main")
    registry = write_registry(tmp_path, root)
    client = TestClient(
        create_app(env, projects_path=registry), base_url=f"http://localhost:{env.port}"
    )
    initialized = post_json(
        client,
        "/api/workspaces/testproj/main/memory",
        {"title": "Investigate checkout", "objective": "Find the payment race."},
    ).json()

    response = post_json(
        client,
        "/api/workspaces/testproj/main/checkpoints",
        {
            "expected_updated_at": initialized["updated_at"],
            "progress": "Reproduced the duplicate charge.",
            "current_position": "Race is isolated to webhook replay.",
            "next_milestone": "Implement the idempotency guard.",
        },
    )

    assert response.status_code == 201
    checkpoint = response.json()
    memory = client.get("/api/workspaces/testproj/main/memory").json()
    assert memory["map"]["updated_at"] == checkpoint["updated_at"]
    assert memory["map"]["current_position"] == "Race is isolated to webhook replay."
    assert memory["history"][0]["record_id"] == checkpoint["record_id"]


def test_tree_projects_workspace_identity_memory_and_setup_state(tmp_path: Path) -> None:
    env = make_env(state_dir=tmp_path)
    root = tmp_path / "workspaces"
    worktree = init_worktree(root, "main")
    registry = write_registry(tmp_path, root)
    initialized = WorkspaceService(
        state_dir=env.state_dir,
        clock=lambda: datetime(2026, 7, 18, 21, 0, tzinfo=timezone.utc),
        id_factory=lambda: "019f77bb-7f19-77a3-9252-2b057256faa7",
    ).initialize(root=worktree, title="Depot delivery", objective="Ship workspace memory.")
    store = Store(tmp_path / "depot.db")
    store.ensure_workspace(
        workspace_id=initialized.workspace_id,
        project="testproj",
        name="main",
        repo_path=str(tmp_path / "repo"),
        worktree_path=str(worktree.resolve()),
        registered_at=initialized.created_at,
        initialized_at=initialized.created_at,
    )
    store.start_setup_run(
        run_id="setup-1",
        workspace_id=initialized.workspace_id,
        command="make setup",
        log_path="/state/setup-1.log",
        started_at="t2",
    )
    store.finish_setup_run("setup-1", status="failed", finished_at="t3", exit_code=7)
    client = TestClient(
        create_app(env, projects_path=registry), base_url=f"http://localhost:{env.port}"
    )

    workspace = client.get("/api/tree").json()["projects"][0]["workspaces"][0]

    assert workspace["workspace_id"] == initialized.workspace_id
    assert workspace["memory_initialized"] is True
    assert workspace["setup"]["status"] == "failed"
    assert workspace["setup"]["exit_code"] == 7


def test_workspace_setup_projection_reads_persisted_run_and_log(tmp_path: Path) -> None:
    state_dir = tmp_path / "state"
    state_dir.mkdir()
    env = make_env(state_dir=state_dir)
    root = tmp_path / "workspaces"
    worktree = init_worktree(root, "main")
    registry = write_registry(tmp_path, root, setup_cmd="make setup")
    service = WorkspaceService(
        state_dir=state_dir,
        clock=lambda: datetime(2026, 7, 19, 15, 0, tzinfo=timezone.utc),
        id_factory=lambda: "019f77bb-7f19-77a3-9252-2b057256faa7",
        registry=Store(state_dir / "depot.db"),
    )
    initialized = service.initialize(
        root=worktree,
        title="Depot delivery",
        objective="Make setup observable.",
    )
    service.register(root=worktree, project="testproj", name="main")
    log_path = state_dir / "setup" / initialized.workspace_id / "setup-1.log"
    log_path.parent.mkdir(parents=True)
    log_path.write_text("installing\nsetup failed\n", encoding="utf-8")
    store = Store(state_dir / "depot.db")
    store.start_setup_run(
        run_id="setup-1",
        workspace_id=initialized.workspace_id,
        command="make setup",
        log_path=str(log_path),
        started_at="2026-07-19T15:00:00Z",
    )
    store.finish_setup_run(
        "setup-1",
        status="failed",
        finished_at="2026-07-19T15:00:03Z",
        exit_code=2,
    )
    client = TestClient(
        create_app(env, projects_path=registry), base_url=f"http://localhost:{env.port}"
    )

    response = client.get("/api/workspaces/testproj/main/setup")

    assert response.status_code == 200
    assert response.json() == {
        "configured": True,
        "run": {
            "id": "setup-1",
            "workspace_id": initialized.workspace_id,
            "command": "make setup",
            "status": "failed",
            "started_at": "2026-07-19T15:00:00Z",
            "finished_at": "2026-07-19T15:00:03Z",
            "exit_code": 2,
        },
        "log": "installing\nsetup failed\n",
        "truncated": False,
    }


def test_tree_puts_orphan_chats_in_missing_workspace(tmp_path: Path) -> None:
    env = make_env(state_dir=tmp_path)
    root = tmp_path / "workspaces"
    root.mkdir()
    registry = write_registry(tmp_path, root)
    Store(tmp_path / "depot.db").add_chat(tree_chat("uuid-orphan", "gone", "chat-orphan"))
    client = TestClient(
        create_app(env, projects_path=registry), base_url=f"http://localhost:{env.port}"
    )

    tree = client.get("/api/tree").json()

    (workspace,) = tree["projects"][0]["workspaces"]
    assert workspace["name"] == "gone"
    assert workspace["missing"] is True
    assert workspace["chats"][0]["id"] == "uuid-orphan"
    assert workspace["path"] is None
    assert workspace["branch"] is None


def test_tree_surfaces_adopted_chats_without_project(tmp_path: Path) -> None:
    env = make_env(state_dir=tmp_path)
    root = tmp_path / "workspaces"
    root.mkdir()
    registry = write_registry(tmp_path, root)
    adopted = Chat(
        id="uuid-adopted",
        project="",
        workspace="",
        profile="",
        tmux_session="chat-handmade",
        created_at="2026-07-11T10:00:00+00:00",
        closed_at=None,
    )
    Store(tmp_path / "depot.db").add_chat(adopted)
    client = TestClient(
        create_app(env, projects_path=registry), base_url=f"http://localhost:{env.port}"
    )

    tree = client.get("/api/tree").json()

    assert tree["unassigned"][0]["id"] == "uuid-adopted"


def launch_client(tmp_path: Path, env: DaemonEnv) -> TestClient:
    root = tmp_path / "workspaces"
    init_worktree(root, "main")
    registry = write_registry(tmp_path, root)
    return TestClient(
        create_app(env, projects_path=registry), base_url=f"http://localhost:{env.port}"
    )


def post_json(client: TestClient, url: str, body: dict | None = None):
    origin = {"Origin": f"http://localhost:{client.base_url.port}"}
    return client.post(url, json=body, headers=origin)


def create_workspace_body(branch: str, project: str = "testproj") -> dict[str, str]:
    return {
        "project": project,
        "branch": branch,
        "title": branch or "Invalid branch",
        "objective": f"Work on {branch or 'the requested change'}.",
    }


def test_tree_includes_profile_names(tmp_path: Path) -> None:
    env = make_env(state_dir=tmp_path)
    client = launch_client(tmp_path, env)

    tree = client.get("/api/tree").json()

    assert tree["profiles"] == ["claude", "codex"]


def test_tree_includes_provider_neutral_profile_readiness(tmp_path: Path) -> None:
    env = make_env(state_dir=tmp_path / "state")
    env.state_dir.mkdir()
    root = tmp_path / "workspaces"
    init_worktree(root, "main")
    registry = write_registry(
        tmp_path,
        root,
        extra_profiles={
            "local-ready": {
                "launch": "/bin/sh",
                "provider": "local",
                "agent": True,
            },
            "local-missing": {
                "launch": "/definitely/missing/depot-agent",
                "provider": "local",
                "agent": True,
            },
        },
    )
    client = TestClient(
        create_app(env, projects_path=registry), base_url=f"http://localhost:{env.port}"
    )

    statuses = {item["name"]: item for item in client.get("/api/tree").json()["profile_statuses"]}

    assert statuses["local-ready"] == {
        "name": "local-ready",
        "provider": "local",
        "agent": True,
        "available": True,
        "executable": "/bin/sh",
        "source": "explicit",
        "error": None,
    }
    assert statuses["local-missing"]["available"] is False
    assert "unavailable" in statuses["local-missing"]["error"]


@pytest.mark.parametrize(
    "body, missing",
    [
        ({"project": "nope", "workspace": "main", "profile": "claude"}, "project"),
        ({"project": "testproj", "workspace": "nope", "profile": "claude"}, "workspace"),
        ({"project": "testproj", "workspace": "main", "profile": "nope"}, "profile"),
    ],
)
def test_launch_unknown_target_is_404(tmp_path: Path, body: dict, missing: str) -> None:
    env = make_env(state_dir=tmp_path)
    client = launch_client(tmp_path, env)

    response = post_json(client, "/api/chats", body)

    assert response.status_code == 404
    assert missing in response.json()["detail"]


def test_launch_creates_live_chat_visible_in_tree(tmp_path: Path) -> None:
    env = make_env(state_dir=tmp_path)
    client = launch_client(tmp_path, env)
    try:
        response = post_json(
            client,
            "/api/chats",
            {"project": "testproj", "workspace": "main", "profile": "claude", "prompt": ""},
        )

        assert response.status_code == 201
        chat = response.json()
        assert chat["project"] == "testproj"
        assert chat["workspace"] == "main"
        assert chat["profile"] == "claude"
        assert chat["live"] is True
        assert (
            tmux.get_session_option(env.socket, chat["tmux_session"], "@depot_chat_id")
            == (chat["id"])
        )

        tree = client.get("/api/tree").json()
        (workspace,) = tree["projects"][0]["workspaces"]
        assert [c["id"] for c in workspace["chats"]] == [chat["id"]]
    finally:
        subprocess.run(["tmux", "-L", env.socket, "kill-server"], capture_output=True)


def test_launch_safely_registers_workspace_memory_before_starting_chat(tmp_path: Path) -> None:
    env = make_env(state_dir=tmp_path)
    client = launch_client(tmp_path, env)
    worktree = tmp_path / "workspaces" / "main"
    initialized = WorkspaceService(
        state_dir=env.state_dir,
        clock=lambda: datetime(2026, 7, 19, 12, 0, tzinfo=timezone.utc),
        id_factory=lambda: "019f77bb-7f19-77a3-9252-2b057256faa7",
    ).initialize(root=worktree, title="Depot", objective="Keep one workspace identity.")
    try:
        response = post_json(
            client,
            "/api/chats",
            {"project": "testproj", "workspace": "main", "profile": "claude", "prompt": ""},
        )

        assert response.status_code == 201
        chat = response.json()
        assert chat["workspace_id"] == initialized.workspace_id
        registered = Store(tmp_path / "depot.db").workspace_for_pair("testproj", "main")
        assert registered.id == initialized.workspace_id
        assert (
            tmux.get_session_option(env.socket, chat["tmux_session"], "@depot_workspace_id")
            == initialized.workspace_id
        )
    finally:
        subprocess.run(["tmux", "-L", env.socket, "kill-server"], capture_output=True)


def test_launch_blocks_mismatched_workspace_identity_before_tmux(tmp_path: Path) -> None:
    env = make_env(state_dir=tmp_path)
    client = launch_client(tmp_path, env)
    worktree = tmp_path / "workspaces" / "main"
    initialized = WorkspaceService(
        state_dir=env.state_dir,
        clock=lambda: datetime(2026, 7, 19, 12, 0, tzinfo=timezone.utc),
        id_factory=lambda: "019f77bb-7f19-77a3-9252-2b057256faa7",
    ).initialize(root=worktree, title="Depot", objective="Keep one workspace identity.")
    store = Store(tmp_path / "depot.db")
    registered = store.ensure_workspace(
        workspace_id="019f77bb-7f19-77a3-9252-2b057256faa8",
        project="testproj",
        name="main",
        repo_path=str(tmp_path / "repo"),
        worktree_path=str(worktree),
        registered_at=initialized.created_at,
        initialized_at=None,
    )

    response = post_json(
        client,
        "/api/chats",
        {"project": "testproj", "workspace": "main", "profile": "claude", "prompt": ""},
    )

    assert response.status_code == 409
    assert response.json()["detail"] == {
        "code": "workspace_identity_not_ready",
        "status": "conflict",
        "memory_id": initialized.workspace_id,
        "registry_id": registered.id,
        "message": None,
    }
    assert store.open_chats() == []
    assert tmux.server_alive(env.socket) is False


def test_launch_is_blocked_while_latest_setup_failed(tmp_path: Path) -> None:
    env = make_env(state_dir=tmp_path)
    root = tmp_path / "workspaces"
    worktree = init_worktree(root, "main")
    registry = write_registry(tmp_path, root)
    initialized = WorkspaceService(
        state_dir=env.state_dir,
        clock=lambda: datetime(2026, 7, 18, 21, 0, tzinfo=timezone.utc),
        id_factory=lambda: "019f77bb-7f19-77a3-9252-2b057256faa7",
    ).initialize(root=worktree, title="Depot", objective="Ship it.")
    store = Store(tmp_path / "depot.db")
    store.ensure_workspace(
        workspace_id=initialized.workspace_id,
        project="testproj",
        name="main",
        repo_path=str(tmp_path / "repo"),
        worktree_path=str(worktree),
        registered_at="t1",
        initialized_at="t1",
    )
    store.start_setup_run(
        run_id="setup-1",
        workspace_id=initialized.workspace_id,
        command="make setup",
        log_path="/state/setup-1.log",
        started_at="t2",
    )
    store.finish_setup_run("setup-1", status="failed", finished_at="t3", exit_code=7)
    client = TestClient(
        create_app(env, projects_path=registry), base_url=f"http://localhost:{env.port}"
    )

    response = post_json(
        client,
        "/api/chats",
        {"project": "testproj", "workspace": "main", "profile": "claude"},
    )

    assert response.status_code == 409
    assert response.json()["detail"]["code"] == "setup_not_ready"


def test_close_kills_session_and_stamps_manifest(tmp_path: Path) -> None:
    env = make_env(state_dir=tmp_path)
    client = launch_client(tmp_path, env)
    try:
        chat = post_json(
            client,
            "/api/chats",
            {"project": "testproj", "workspace": "main", "profile": "claude"},
        ).json()

        response = post_json(client, f"/api/chats/{chat['id']}/close")

        assert response.status_code == 200
        assert tmux.has_session(env.socket, chat["tmux_session"]) is False
        (kept,) = Store(tmp_path / "depot.db").all_chats()
        assert kept.closed_at is not None
    finally:
        subprocess.run(["tmux", "-L", env.socket, "kill-server"], capture_output=True)


def test_close_with_session_already_dead_still_stamps(tmp_path: Path) -> None:
    env = make_env(state_dir=tmp_path)
    store = Store(tmp_path / "depot.db")
    store.add_chat(tree_chat("uuid-gone", "main", "chat-gone"))
    client = launch_client(tmp_path, env)

    response = post_json(client, "/api/chats/uuid-gone/close")

    assert response.status_code == 200
    (kept,) = store.all_chats()
    assert kept.closed_at is not None


def test_close_never_kills_a_session_with_mismatched_tag(tmp_path: Path) -> None:
    env = make_env(state_dir=tmp_path)
    store = Store(tmp_path / "depot.db")
    store.add_chat(tree_chat("uuid-mine", "main", "chat-taken"))
    subprocess.run(["tmux", "-L", env.socket, "new-session", "-d", "-s", "chat-taken"], check=True)
    subprocess.run(
        ["tmux", "-L", env.socket, "set-option", "-t", "chat-taken", "@depot_chat_id", "other"],
        check=True,
    )
    try:
        client = launch_client(tmp_path, env)

        response = post_json(client, "/api/chats/uuid-mine/close")

        assert response.status_code == 200
        assert tmux.has_session(env.socket, "chat-taken") is True
    finally:
        subprocess.run(["tmux", "-L", env.socket, "kill-server"], capture_output=True)


def test_close_unknown_chat_is_404(tmp_path: Path) -> None:
    env = make_env(state_dir=tmp_path)
    client = launch_client(tmp_path, env)

    assert post_json(client, "/api/chats/no-such/close").status_code == 404


def test_lifespan_reconciles_manifest_at_boot(tmp_path: Path) -> None:
    env = make_env(state_dir=tmp_path)
    store = Store(tmp_path / "depot.db")
    store.add_chat(tree_chat("uuid-stale", "main", "chat-stale"))
    try:
        with make_client(env):
            pass
    finally:
        subprocess.run(["tmux", "-L", env.socket, "kill-server"], capture_output=True)

    (chat,) = store.all_chats()
    assert chat.closed_at is not None


def test_web_dist_is_served_when_present(tmp_path: Path) -> None:
    dist = tmp_path / "dist"
    dist.mkdir()
    (dist / "index.html").write_text("<html>depot shell</html>")
    env = make_env(state_dir=tmp_path)
    client = TestClient(create_app(env, web_dist=dist), base_url=f"http://localhost:{env.port}")

    assert "depot shell" in client.get("/").text
    assert client.get("/api/health").status_code == 200


# --- task 10: PWA deep-link SPA fallback + manifest MIME -------------------


def test_chat_deeplink_serves_spa_shell(tmp_path: Path) -> None:
    dist = tmp_path / "dist"
    dist.mkdir()
    (dist / "index.html").write_text("<html>depot shell</html>")
    env = make_env(state_dir=tmp_path)
    client = TestClient(create_app(env, web_dist=dist), base_url=f"http://localhost:{env.port}")

    response = client.get("/chat/8f3a1c2d-0001-4abc-9def-000000000001")

    assert response.status_code == 200
    assert "depot shell" in response.text


def test_chat_deeplink_stays_origin_guarded(tmp_path: Path) -> None:
    dist = tmp_path / "dist"
    dist.mkdir()
    (dist / "index.html").write_text("<html>depot shell</html>")
    env = make_env(state_dir=tmp_path)
    client = TestClient(create_app(env, web_dist=dist), base_url=f"http://localhost:{env.port}")

    response = client.get("/chat/abc", headers={"Origin": "https://evil.example"})

    assert response.status_code == 403


def test_webmanifest_served_with_manifest_content_type(tmp_path: Path) -> None:
    dist = tmp_path / "dist"
    dist.mkdir()
    (dist / "index.html").write_text("<html>depot shell</html>")
    (dist / "manifest.webmanifest").write_text('{"name": "depot"}')
    env = make_env(state_dir=tmp_path)
    client = TestClient(create_app(env, web_dist=dist), base_url=f"http://localhost:{env.port}")

    response = client.get("/manifest.webmanifest")

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("application/manifest+json")


def test_pwa_entrypoints_must_revalidate_between_builds(tmp_path: Path) -> None:
    dist = tmp_path / "dist"
    dist.mkdir()
    (dist / "index.html").write_text("<html>depot shell</html>")
    (dist / "sw.js").write_text("self.skipWaiting()")
    env = make_env(state_dir=tmp_path)
    client = TestClient(create_app(env, web_dist=dist), base_url=f"http://localhost:{env.port}")

    shell = client.get("/")
    worker = client.get("/sw.js")

    assert shell.headers["cache-control"] == "no-cache, no-store, must-revalidate"
    assert worker.headers["cache-control"] == "no-cache, no-store, must-revalidate"
    assert worker.headers["service-worker-allowed"] == "/"


# --- task 07: workspace lifecycle + PR parity -----------------------------


def ws_client(tmp_path: Path, env: DaemonEnv, *, archive_cmd: str | None = None) -> TestClient:
    """A client whose project.repo is a real git repo and worktree_root is empty."""
    repo = init_worktree(tmp_path, "repo")
    origin = tmp_path / "origin.git"
    subprocess.run(["git", "init", "-q", "--bare", str(origin)], check=True)
    subprocess.run(["git", "-C", str(repo), "remote", "add", "origin", str(origin)], check=True)
    subprocess.run(["git", "-C", str(repo), "push", "-q", "-u", "origin", "main"], check=True)
    subprocess.run(
        ["git", "-C", str(origin), "symbolic-ref", "HEAD", "refs/heads/main"], check=True
    )
    root = tmp_path / "workspaces"
    root.mkdir(exist_ok=True)
    registry = write_registry(tmp_path, root, archive_cmd=archive_cmd)
    return TestClient(
        create_app(env, projects_path=registry), base_url=f"http://localhost:{env.port}"
    )


def workspaces(client: TestClient) -> dict:
    tree = client.get("/api/tree").json()
    return {w["name"]: w for w in tree["projects"][0]["workspaces"]}


def kill(env: DaemonEnv) -> None:
    subprocess.run(["tmux", "-L", env.socket, "kill-server"], capture_output=True)


def test_create_workspace_adds_worktree_and_returns_201(tmp_path: Path) -> None:
    env = make_env(state_dir=tmp_path)
    client = ws_client(tmp_path, env)

    response = post_json(
        client,
        "/api/workspaces",
        {
            "project": "testproj",
            "branch": "feat/thing",
            "title": "Fresh workspace",
            "objective": "Prove the complete creation path.",
        },
    )

    assert response.status_code == 201
    assert response.json()["name"] == "thing"
    assert response.json()["workspace_id"]
    assert (tmp_path / "workspaces" / "thing").is_dir()
    assert (tmp_path / "workspaces" / "thing" / ".workspace" / "workspace.md").is_file()
    registered = Store(tmp_path / "depot.db").get_workspace(response.json()["workspace_id"])
    assert registered.worktree_path == str((tmp_path / "workspaces" / "thing").resolve())
    assert "thing" in workspaces(client)


@pytest.mark.parametrize("branch", ["foo/..", "x/.", "--flag", "bad\nname", ""])
def test_create_workspace_rejects_dangerous_branch_with_400(tmp_path: Path, branch: str) -> None:
    env = make_env(state_dir=tmp_path)
    client = ws_client(tmp_path, env)

    response = post_json(client, "/api/workspaces", create_workspace_body(branch))

    assert response.status_code == 400


def test_create_workspace_on_existing_dir_is_409(tmp_path: Path) -> None:
    env = make_env(state_dir=tmp_path)
    client = ws_client(tmp_path, env)
    post_json(client, "/api/workspaces", create_workspace_body("feat/thing"))

    response = post_json(client, "/api/workspaces", create_workspace_body("fix/thing"))

    assert response.status_code == 409


def test_create_workspace_unknown_project_is_404(tmp_path: Path) -> None:
    env = make_env(state_dir=tmp_path)
    client = ws_client(tmp_path, env)

    response = post_json(client, "/api/workspaces", create_workspace_body("x", "nope"))

    assert response.status_code == 404


def test_create_workspace_clears_a_stale_archived_row(tmp_path: Path) -> None:
    env = make_env(state_dir=tmp_path)
    client = ws_client(tmp_path, env)
    Store(tmp_path / "depot.db").archive_workspace("testproj", "thing", at="t")

    post_json(client, "/api/workspaces", create_workspace_body("feat/thing"))

    assert workspaces(client)["thing"]["archived"] is False


def test_archive_marks_workspace_and_unarchive_restores(tmp_path: Path) -> None:
    env = make_env(state_dir=tmp_path)
    root = tmp_path / "workspaces"
    init_worktree(root, "main")
    registry = write_registry(tmp_path, root)
    client = TestClient(
        create_app(env, projects_path=registry), base_url=f"http://localhost:{env.port}"
    )

    assert post_json(client, "/api/workspaces/testproj/main/archive").status_code == 200
    assert workspaces(client)["main"]["archived"] is True
    # idempotent
    assert post_json(client, "/api/workspaces/testproj/main/archive").status_code == 200

    assert post_json(client, "/api/workspaces/testproj/main/unarchive").status_code == 200
    assert post_json(client, "/api/workspaces/testproj/main/unarchive").status_code == 200
    assert workspaces(client)["main"]["archived"] is False


@pytest.mark.parametrize(
    ("path", "body"),
    [
        ("/api/workspaces/testproj/main/archive", None),
        ("/api/workspaces/testproj/main/unarchive", None),
        ("/api/workspaces/testproj/main/trash", None),
        ("/api/workspaces/testproj/main/pr", {"title": "Must not open"}),
        ("/api/dev-servers/testproj/main/start", None),
    ],
)
def test_workspace_mutation_rejects_conflicting_identity(
    tmp_path: Path,
    path: str,
    body: dict[str, str] | None,
) -> None:
    env = make_env(state_dir=tmp_path)
    root = tmp_path / "workspaces"
    worktree = init_worktree(root, "main")
    registry = write_registry(tmp_path, root, dev_cmd="sleep 30")
    initialized = WorkspaceService(
        state_dir=tmp_path / "memory-state",
        clock=lambda: datetime(2026, 7, 19, 12, 0, tzinfo=timezone.utc),
        id_factory=lambda: "019f77bb-7f19-77a3-9252-2b057256faa7",
    ).initialize(root=worktree, title="Main", objective="Protect archive identity.")
    manifest = Store(tmp_path / "depot.db")
    stale = manifest.ensure_workspace(
        workspace_id="019f77bb-7f19-77a3-9252-2b057256faa8",
        project="testproj",
        name="main",
        repo_path=str(tmp_path / "repo"),
        worktree_path=str(worktree),
        registered_at=initialized.created_at,
        initialized_at=None,
    )
    client = TestClient(
        create_app(env, projects_path=registry), base_url=f"http://localhost:{env.port}"
    )

    response = post_json(client, path, body)

    assert response.status_code == 409
    assert response.json()["detail"]["code"] == "workspace_identity_not_ready"
    assert (stale.project, stale.name) not in manifest.archived_workspaces()
    assert worktree.exists()


def test_archived_orphan_renders_as_a_stub_row(tmp_path: Path) -> None:
    env = make_env(state_dir=tmp_path)
    root = tmp_path / "workspaces"
    root.mkdir()
    registry = write_registry(tmp_path, root)
    client = TestClient(
        create_app(env, projects_path=registry), base_url=f"http://localhost:{env.port}"
    )

    post_json(client, "/api/workspaces/testproj/ghost/archive")

    stub = workspaces(client)["ghost"]
    assert stub["archived"] is True
    assert stub["missing"] is True


def test_trash_removes_worktree_kills_session_and_tombstones(tmp_path: Path) -> None:
    env = make_env(state_dir=tmp_path)
    client = ws_client(tmp_path, env)
    try:
        post_json(client, "/api/workspaces", create_workspace_body("feat/gone"))
        chat = post_json(
            client, "/api/chats", {"project": "testproj", "workspace": "gone", "profile": "claude"}
        ).json()
        assert tmux.has_session(env.socket, chat["tmux_session"]) is True

        response = post_json(client, "/api/workspaces/testproj/gone/trash")

        assert response.status_code == 200
        assert (tmp_path / "workspaces" / "gone").exists() is False
        assert tmux.has_session(env.socket, chat["tmux_session"]) is False
        assert "gone" not in workspaces(client)
        assert len(Store(tmp_path / "depot.db").all_chats()) == 1  # tombstone, not purge
    finally:
        kill(env)


def test_trash_blocks_on_live_dev_session_with_409(tmp_path: Path) -> None:
    env = make_env(state_dir=tmp_path)
    client = ws_client(tmp_path, env)
    try:
        post_json(client, "/api/workspaces", create_workspace_body("feat/live"))
        dev = tmux.dev_session_name("testproj", "live")
        subprocess.run(["tmux", "-L", env.socket, "new-session", "-d", "-s", dev], check=True)

        response = post_json(client, "/api/workspaces/testproj/live/trash")

        assert response.status_code == 409
        assert (tmp_path / "workspaces" / "live").exists() is True
    finally:
        kill(env)


def test_trash_aborts_when_archive_cmd_fails(tmp_path: Path) -> None:
    env = make_env(state_dir=tmp_path)
    client = ws_client(tmp_path, env, archive_cmd="exit 9")
    try:
        post_json(client, "/api/workspaces", create_workspace_body("feat/keep"))
        chat = post_json(
            client, "/api/chats", {"project": "testproj", "workspace": "keep", "profile": "claude"}
        ).json()

        response = post_json(client, "/api/workspaces/testproj/keep/trash")

        assert response.status_code == 502
        assert (tmp_path / "workspaces" / "keep").exists() is True
        assert tmux.has_session(env.socket, chat["tmux_session"]) is True
        assert Store(tmp_path / "depot.db").open_chats() != []
    finally:
        kill(env)


def test_trash_missing_workspace_is_chat_only_cleanup(tmp_path: Path) -> None:
    env = make_env(state_dir=tmp_path)
    root = tmp_path / "workspaces"
    root.mkdir()
    registry = write_registry(tmp_path, root)
    store = Store(tmp_path / "depot.db")
    store.add_chat(tree_chat("uuid-miss", "ghost", "chat-miss"))
    subprocess.run(["tmux", "-L", env.socket, "new-session", "-d", "-s", "chat-miss"], check=True)
    subprocess.run(
        ["tmux", "-L", env.socket, "set-option", "-t", "chat-miss", "@depot_chat_id", "uuid-miss"],
        check=True,
    )
    client = TestClient(
        create_app(env, projects_path=registry), base_url=f"http://localhost:{env.port}"
    )
    try:
        response = post_json(client, "/api/workspaces/testproj/ghost/trash")

        assert response.status_code == 200
        assert tmux.has_session(env.socket, "chat-miss") is False
        assert store.open_chats() == []
    finally:
        kill(env)


def test_trash_unknown_workspace_is_404(tmp_path: Path) -> None:
    env = make_env(state_dir=tmp_path)
    root = tmp_path / "workspaces"
    root.mkdir()
    registry = write_registry(tmp_path, root)
    client = TestClient(
        create_app(env, projects_path=registry), base_url=f"http://localhost:{env.port}"
    )

    assert post_json(client, "/api/workspaces/testproj/nope/trash").status_code == 404


def test_trash_rechecks_dev_session_started_during_archive(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    env = make_env(state_dir=tmp_path)
    client = ws_client(tmp_path, env)
    try:
        post_json(client, "/api/workspaces", create_workspace_body("feat/race"))
        dev = tmux.dev_session_name("testproj", "race")

        def fake_hook(project, worktree):  # a dev session appears during archive_cmd
            subprocess.run(["tmux", "-L", env.socket, "new-session", "-d", "-s", dev], check=True)
            return (True, "")

        monkeypatch.setattr("depot.worktrees.run_archive_hook", fake_hook)

        response = post_json(client, "/api/workspaces/testproj/race/trash")

        assert response.status_code == 409
        assert (tmp_path / "workspaces" / "race").exists() is True  # aborted before --force
    finally:
        kill(env)


def test_trash_aborts_and_keeps_chat_when_kill_fails(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    env = make_env(state_dir=tmp_path)
    client = ws_client(tmp_path, env)
    try:
        post_json(client, "/api/workspaces", create_workspace_body("feat/stuck"))
        chat = post_json(
            client, "/api/chats", {"project": "testproj", "workspace": "stuck", "profile": "claude"}
        ).json()
        monkeypatch.setattr("depot.daemon.tmux.kill_session", lambda *a, **k: None)  # kill no-ops

        response = post_json(client, "/api/workspaces/testproj/stuck/trash")

        assert response.status_code == 500
        # A tombstone must never hide a still-live session: the chat stays visible.
        assert Store(tmp_path / "depot.db").open_chats() != []
        assert tmux.has_session(env.socket, chat["tmux_session"]) is True
    finally:
        kill(env)


def test_stream_setup_publishes_output_then_done(tmp_path: Path) -> None:
    import asyncio
    import json

    from depot.config import Project
    from depot.daemon import app as app_module
    from depot.daemon.events import EventBus

    (tmp_path / "workspaces" / "ws1").mkdir(parents=True)
    project = Project(
        name="p",
        repo=tmp_path / "repo",
        worktree_root=tmp_path / "workspaces",
        setup_cmd="printf 'line-a\\nline-b\\n'",
    )

    async def go():
        bus = EventBus()
        queue = bus.subscribe()
        await app_module._stream_setup(bus, project, "ws1")
        return [json.loads(queue.get_nowait()) for _ in range(queue.qsize())]

    frames = asyncio.run(go())

    outputs = [f["line"] for f in frames if f["type"] == "setup_output"]
    assert "line-a" in outputs and "line-b" in outputs
    assert any(f["type"] == "setup_done" and f["code"] == 0 for f in frames)
    assert frames[-1]["type"] == "tree_changed"


def test_stream_setup_reports_failure_on_nonzero_exit(tmp_path: Path) -> None:
    import asyncio
    import json

    from depot.config import Project
    from depot.daemon import app as app_module
    from depot.daemon.events import EventBus

    (tmp_path / "workspaces" / "ws2").mkdir(parents=True)
    project = Project(
        name="p", repo=tmp_path / "repo", worktree_root=tmp_path / "workspaces", setup_cmd="exit 3"
    )

    async def go():
        bus = EventBus()
        queue = bus.subscribe()
        await app_module._stream_setup(bus, project, "ws2")
        return [json.loads(queue.get_nowait()) for _ in range(queue.qsize())]

    frames = asyncio.run(go())

    assert any(f["type"] == "setup_failed" and f["code"] == 3 for f in frames)


def test_stream_setup_persists_authoritative_state_and_log(tmp_path: Path) -> None:
    import asyncio

    from depot.config import Project
    from depot.daemon import app as app_module
    from depot.daemon.events import EventBus

    workspace_path = tmp_path / "workspaces" / "ws1"
    workspace_path.mkdir(parents=True)
    project = Project(
        name="p",
        repo=tmp_path / "repo",
        worktree_root=tmp_path / "workspaces",
        setup_cmd="printf 'line-a\nline-b\n'",
    )
    store = Store(tmp_path / "depot.db")
    workspace = store.ensure_workspace(
        workspace_id="019f77bb-7f19-77a3-9252-2b057256faa7",
        project="p",
        name="ws1",
        repo_path=str(project.repo),
        worktree_path=str(workspace_path),
        registered_at="t1",
        initialized_at="t1",
    )

    asyncio.run(
        app_module._stream_setup(
            EventBus(),
            project,
            "ws1",
            store=store,
            workspace_id=workspace.id,
            state_dir=tmp_path,
        )
    )

    setup = Store(tmp_path / "depot.db").latest_setup_run(workspace.id)
    assert setup.status == "succeeded"
    assert setup.exit_code == 0
    assert Path(setup.log_path).read_text() == "line-a\nline-b\n"


def test_failed_workspace_setup_can_be_retried(tmp_path: Path) -> None:
    env = make_env(state_dir=tmp_path)
    root = tmp_path / "workspaces"
    worktree = init_worktree(root, "main")
    registry = write_registry(
        tmp_path,
        root,
        setup_cmd="printf 'setup retried\\n'",
    )
    initialized = WorkspaceService(
        state_dir=tmp_path,
        clock=lambda: datetime(2026, 7, 18, 21, 0, tzinfo=timezone.utc),
        id_factory=lambda: "019f77bb-7f19-77a3-9252-2b057256faa7",
    ).initialize(root=worktree, title="Main", objective="Retry setup.")
    manifest = Store(tmp_path / "depot.db")
    workspace = manifest.ensure_workspace(
        workspace_id=initialized.workspace_id,
        project="testproj",
        name="main",
        repo_path=str(tmp_path / "repo"),
        worktree_path=str(worktree),
        registered_at=initialized.created_at,
        initialized_at=initialized.created_at,
    )
    manifest.start_setup_run(
        run_id="failed-run",
        workspace_id=workspace.id,
        command="false",
        log_path=str(tmp_path / "failed.log"),
        started_at="t1",
    )
    manifest.finish_setup_run("failed-run", status="failed", finished_at="t2", exit_code=1)

    try:
        with TestClient(
            create_app(env, projects_path=registry),
            base_url=f"http://localhost:{env.port}",
        ) as client:
            response = post_json(client, "/api/workspaces/testproj/main/setup/retry")
            deadline = time.monotonic() + 2
            while time.monotonic() < deadline:
                latest = Store(tmp_path / "depot.db").latest_setup_run(workspace.id)
                if latest is not None and latest.status == "succeeded":
                    break
                time.sleep(0.01)
    finally:
        subprocess.run(["tmux", "-L", env.socket, "kill-server"], capture_output=True)

    assert response.status_code == 202
    assert latest.id != "failed-run"
    assert latest.command == "printf 'setup retried\\n'"
    assert latest.status == "succeeded"
    assert Path(latest.log_path).read_text() == "setup retried\n"


def test_workspace_setup_retry_rejects_conflicting_identity(tmp_path: Path) -> None:
    env = make_env(state_dir=tmp_path)
    root = tmp_path / "workspaces"
    worktree = init_worktree(root, "main")
    registry = write_registry(tmp_path, root, setup_cmd="printf 'must not run\n'")
    initialized = WorkspaceService(
        state_dir=tmp_path / "memory-state",
        clock=lambda: datetime(2026, 7, 19, 12, 0, tzinfo=timezone.utc),
        id_factory=lambda: "019f77bb-7f19-77a3-9252-2b057256faa7",
    ).initialize(root=worktree, title="Main", objective="Protect setup identity.")
    manifest = Store(tmp_path / "depot.db")
    stale = manifest.ensure_workspace(
        workspace_id="019f77bb-7f19-77a3-9252-2b057256faa8",
        project="testproj",
        name="main",
        repo_path=str(tmp_path / "repo"),
        worktree_path=str(worktree),
        registered_at=initialized.created_at,
        initialized_at=None,
    )

    try:
        with TestClient(
            create_app(env, projects_path=registry),
            base_url=f"http://localhost:{env.port}",
        ) as client:
            response = post_json(client, "/api/workspaces/testproj/main/setup/retry")
    finally:
        subprocess.run(["tmux", "-L", env.socket, "kill-server"], capture_output=True)

    assert response.status_code == 409
    assert response.json()["detail"]["code"] == "workspace_identity_not_ready"
    assert manifest.latest_setup_run(stale.id) is None


def test_create_pr_endpoint_maps_success(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    env = make_env(state_dir=tmp_path)
    root = tmp_path / "workspaces"
    init_worktree(root, "main")
    registry = write_registry(tmp_path, root)
    monkeypatch.setattr(
        "depot.pr_status.create_pr", lambda path, title, body: (True, "https://gh/pull/5")
    )
    client = TestClient(
        create_app(env, projects_path=registry), base_url=f"http://localhost:{env.port}"
    )

    response = post_json(client, "/api/workspaces/testproj/main/pr", {"title": "t", "body": "b"})

    assert response.status_code == 200
    assert response.json()["pr"] == "https://gh/pull/5"


def test_create_pr_endpoint_maps_failure_to_502(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    env = make_env(state_dir=tmp_path)
    root = tmp_path / "workspaces"
    init_worktree(root, "main")
    registry = write_registry(tmp_path, root)
    monkeypatch.setattr(
        "depot.pr_status.create_pr", lambda *a: (False, "a pull request already exists")
    )
    client = TestClient(
        create_app(env, projects_path=registry), base_url=f"http://localhost:{env.port}"
    )

    response = post_json(client, "/api/workspaces/testproj/main/pr", {"title": "t", "body": ""})

    assert response.status_code == 502
    assert "already exists" in response.json()["detail"]


def test_create_pr_endpoint_requires_title(tmp_path: Path) -> None:
    env = make_env(state_dir=tmp_path)
    root = tmp_path / "workspaces"
    init_worktree(root, "main")
    registry = write_registry(tmp_path, root)
    client = TestClient(
        create_app(env, projects_path=registry), base_url=f"http://localhost:{env.port}"
    )

    response = post_json(client, "/api/workspaces/testproj/main/pr", {"title": "  ", "body": "b"})

    assert response.status_code == 400


def test_pr_endpoints_on_missing_workspace_are_404(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    env = make_env(state_dir=tmp_path)
    root = tmp_path / "workspaces"
    root.mkdir()
    registry = write_registry(tmp_path, root)
    client = TestClient(
        create_app(env, projects_path=registry), base_url=f"http://localhost:{env.port}"
    )

    assert post_json(client, "/api/workspaces/testproj/ghost/pr", {"title": "t"}).status_code == 404
    assert client.get("/api/workspaces/testproj/ghost/pr").status_code == 404


def test_pr_status_endpoint_returns_gh_status(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    env = make_env(state_dir=tmp_path)
    root = tmp_path / "workspaces"
    init_worktree(root, "main")
    registry = write_registry(tmp_path, root)
    monkeypatch.setattr("depot.pr_status.pr_status", lambda path: "#5 open")
    client = TestClient(
        create_app(env, projects_path=registry), base_url=f"http://localhost:{env.port}"
    )

    assert client.get("/api/workspaces/testproj/main/pr").json() == {"status": "#5 open"}


# --- task 08: dev servers + ad-hoc terminals ------------------------------


def dev_client(
    tmp_path: Path,
    env: DaemonEnv,
    *,
    single_instance: bool,
    workspaces: tuple[str, ...] = ("main",),
    dev_cmd: str = "sleep 30",
) -> TestClient:
    root = tmp_path / "workspaces"
    for workspace in workspaces:
        init_worktree(root, workspace)
    registry = write_registry(tmp_path, root, dev_cmd=dev_cmd, single_instance=single_instance)
    return TestClient(
        create_app(env, projects_path=registry), base_url=f"http://localhost:{env.port}"
    )


def show_env(env: DaemonEnv, session: str) -> str:
    return subprocess.run(
        ["tmux", "-L", env.socket, "show-environment", "-t", session],
        capture_output=True,
        text=True,
        check=True,
    ).stdout


def test_start_dev_server_creates_tagged_session_with_port(tmp_path: Path) -> None:
    env = make_env(state_dir=tmp_path)
    client = dev_client(tmp_path, env, single_instance=False)
    try:
        response = post_json(client, "/api/dev-servers/testproj/main/start")

        assert response.status_code == 201
        body = response.json()
        assert body["session"] == "dev-testproj--main"
        assert body["state"] == "running"
        assert 43000 <= body["port"] < 44000
        assert tmux.get_session_option(env.socket, body["session"], tmux.DEV_TAG) is not None
        assert f"DEPOT_PORT={body['port']}" in show_env(env, body["session"])
    finally:
        kill(env)


def test_start_dev_server_without_dev_cmd_is_400(tmp_path: Path) -> None:
    env = make_env(state_dir=tmp_path)
    client = launch_client(tmp_path, env)  # registry project has no dev_cmd

    response = post_json(client, "/api/dev-servers/testproj/main/start")

    assert response.status_code == 400


def test_start_dev_server_unknown_target_is_404(tmp_path: Path) -> None:
    env = make_env(state_dir=tmp_path)
    client = dev_client(tmp_path, env, single_instance=False)
    try:
        assert post_json(client, "/api/dev-servers/nope/main/start").status_code == 404
        assert post_json(client, "/api/dev-servers/testproj/nope/start").status_code == 404
    finally:
        kill(env)


def test_second_start_in_single_instance_project_is_409(tmp_path: Path) -> None:
    env = make_env(state_dir=tmp_path)
    client = dev_client(tmp_path, env, single_instance=True, workspaces=("main", "other"))
    try:
        assert post_json(client, "/api/dev-servers/testproj/main/start").status_code == 201

        response = post_json(client, "/api/dev-servers/testproj/other/start")

        assert response.status_code == 409
        detail = response.json()["detail"]
        assert detail["reason"] == "single_instance"
        assert detail["running_workspace"] == "main"
    finally:
        kill(env)


def test_non_single_instance_project_runs_concurrently(tmp_path: Path) -> None:
    env = make_env(state_dir=tmp_path)
    client = dev_client(tmp_path, env, single_instance=False, workspaces=("main", "other"))
    try:
        assert post_json(client, "/api/dev-servers/testproj/main/start").status_code == 201
        assert post_json(client, "/api/dev-servers/testproj/other/start").status_code == 201
    finally:
        kill(env)


def test_start_when_already_running_is_409_already_running(tmp_path: Path) -> None:
    env = make_env(state_dir=tmp_path)
    client = dev_client(tmp_path, env, single_instance=False)
    try:
        assert post_json(client, "/api/dev-servers/testproj/main/start").status_code == 201

        response = post_json(client, "/api/dev-servers/testproj/main/start")

        assert response.status_code == 409
        assert response.json()["detail"]["reason"] == "already_running"
    finally:
        kill(env)


def test_stop_kills_the_dev_session(tmp_path: Path) -> None:
    env = make_env(state_dir=tmp_path)
    client = dev_client(tmp_path, env, single_instance=False)
    try:
        post_json(client, "/api/dev-servers/testproj/main/start")
        assert tmux.has_session(env.socket, "dev-testproj--main") is True

        response = post_json(client, "/api/dev-servers/testproj/main/stop")

        assert response.status_code == 200
        assert tmux.has_session(env.socket, "dev-testproj--main") is False
    finally:
        kill(env)


def _free_localhost_port() -> int:
    import socket

    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


def _await_listening(port: int, *, listening: bool, tries: int = 250) -> bool:
    import socket
    import time

    for _ in range(tries):
        with socket.socket() as probe:
            is_listening = probe.connect_ex(("127.0.0.1", port)) == 0
        if is_listening == listening:
            return True
        time.sleep(0.02)
    return False


def test_stop_frees_a_dev_servers_child_process_port(tmp_path: Path) -> None:
    # Real dev servers (e.g. smoke-screen) background their web/API child under the shell that
    # tmux runs and `wait`. Stop = kill-session, which hangs up the pane's whole process group —
    # not just the parent shell. This guards against a regression to a parent-only kill that would
    # orphan those children and leave their (often pinned) ports held.
    env = make_env(state_dir=tmp_path)
    port = _free_localhost_port()
    dev_cmd = f"python3 -m http.server {port} --bind 127.0.0.1 & wait"
    client = dev_client(tmp_path, env, single_instance=False, dev_cmd=dev_cmd)
    try:
        assert post_json(client, "/api/dev-servers/testproj/main/start").status_code == 201
        # The port is held by a CHILD of the pane's shell, not the shell itself.
        assert _await_listening(port, listening=True), "dev server child never bound its port"

        assert post_json(client, "/api/dev-servers/testproj/main/stop").status_code == 200

        assert _await_listening(port, listening=False), "stop orphaned the child — port still held"
    finally:
        kill(env)  # tears down the pane group too, so a failed assertion can't leak the child


def test_stop_never_kills_an_untagged_session_in_the_reserved_name(tmp_path: Path) -> None:
    env = make_env(state_dir=tmp_path)
    client = dev_client(tmp_path, env, single_instance=False)
    session = tmux.dev_session_name("testproj", "main")
    # A collision occupying the reserved name but NOT tagged @depot_dev — not provably ours.
    subprocess.run(["tmux", "-L", env.socket, "new-session", "-d", "-s", session], check=True)
    try:
        response = post_json(client, "/api/dev-servers/testproj/main/stop")

        assert response.status_code == 200
        assert tmux.has_session(env.socket, session) is True  # guarded: never force-killed
    finally:
        kill(env)


async def _asgi_status(app, method: str, path: str, port: int) -> int:
    # Drive the ASGI app directly so two requests share ONE event loop and genuinely overlap —
    # a TestClient/thread pair would each run its own loop, and the asyncio dev_start_lock only
    # serializes coroutines on the same loop.
    scope = {
        "type": "http",
        "asgi": {"version": "3.0", "spec_version": "2.3"},
        "http_version": "1.1",
        "method": method,
        "scheme": "http",
        "path": path,
        "raw_path": path.encode(),
        "query_string": b"",
        "root_path": "",
        "headers": [
            (b"host", f"localhost:{port}".encode()),
            (b"origin", f"http://localhost:{port}".encode()),
        ],
        "server": ("localhost", port),
        "client": ("127.0.0.1", 5555),
    }
    messages = iter([{"type": "http.request", "body": b"", "more_body": False}])

    async def receive():
        return next(messages, {"type": "http.disconnect"})

    captured: dict[str, int] = {}

    async def send(message) -> None:
        if message["type"] == "http.response.start":
            captured["status"] = message["status"]

    await app(scope, receive, send)
    return captured["status"]


def test_concurrent_single_instance_starts_yield_one_201_and_one_409(tmp_path: Path) -> None:
    import asyncio

    env = make_env(state_dir=tmp_path)
    root = tmp_path / "workspaces"
    for workspace in ("main", "other"):
        init_worktree(root, workspace)
    registry = write_registry(tmp_path, root, dev_cmd="sleep 30", single_instance=True)
    app = create_app(env, projects_path=registry)

    async def race() -> list[int]:
        return sorted(
            await asyncio.gather(
                _asgi_status(app, "POST", "/api/dev-servers/testproj/main/start", env.port),
                _asgi_status(app, "POST", "/api/dev-servers/testproj/other/start", env.port),
            )
        )

    try:
        # dev_start_lock makes the single_instance check-and-create atomic per project: exactly
        # one start wins, the other is rejected — never two live servers.
        assert asyncio.run(race()) == [201, 409]
    finally:
        kill(env)


def test_tree_surfaces_running_dev_server_and_dev_flag(tmp_path: Path) -> None:
    env = make_env(state_dir=tmp_path)
    client = dev_client(tmp_path, env, single_instance=False)
    try:
        start = post_json(client, "/api/dev-servers/testproj/main/start").json()

        project = client.get("/api/tree").json()["projects"][0]

        assert project["dev"] is True
        (workspace,) = project["workspaces"]
        dev = workspace["dev_server"]
        assert dev["session"] == "dev-testproj--main"
        assert dev["state"] == "running"
        assert dev["port"] == start["port"]
    finally:
        kill(env)


def test_tree_dev_flag_false_and_dev_server_null_without_dev_cmd(tmp_path: Path) -> None:
    env = make_env(state_dir=tmp_path)
    client = launch_client(tmp_path, env)

    project = client.get("/api/tree").json()["projects"][0]

    assert project["dev"] is False
    assert project["workspaces"][0]["dev_server"] is None


def test_tree_splits_agent_and_terminal_profiles(tmp_path: Path) -> None:
    env = make_env(state_dir=tmp_path)
    root = tmp_path / "workspaces"
    init_worktree(root, "main")
    registry = write_registry(
        tmp_path, root, extra_profiles={"shell": {"launch": "zsh", "agent": False}}
    )
    client = TestClient(
        create_app(env, projects_path=registry), base_url=f"http://localhost:{env.port}"
    )

    tree = client.get("/api/tree").json()

    assert tree["profiles"] == ["claude", "codex"]
    assert tree["terminal_profiles"] == ["shell"]


def test_lifespan_boots_tmux_server_with_options() -> None:
    env = make_env()
    try:
        with make_client(env):
            assert tmux.server_alive(env.socket) is True
            shown = subprocess.run(
                ["tmux", "-L", env.socket, "show-options", "-gw"],
                capture_output=True,
                text=True,
                check=True,
            ).stdout
        assert "window-size latest" in shown
        assert "aggressive-resize on" in shown
    finally:
        subprocess.run(["tmux", "-L", env.socket, "kill-server"], capture_output=True)


# --- task 09: diff + artifact viewer ---------------------------------------


def diff_client(tmp_path: Path) -> tuple[TestClient, Path]:
    env = make_env(state_dir=tmp_path)
    root = tmp_path / "workspaces"
    worktree = init_worktree(root, "main")
    registry = write_registry(tmp_path, root)
    client = TestClient(
        create_app(env, projects_path=registry), base_url=f"http://localhost:{env.port}"
    )
    return client, worktree


def test_diff_endpoint_lists_worktree_changes(tmp_path: Path) -> None:
    client, worktree = diff_client(tmp_path)
    (worktree / "notes.md").write_text("# notes\nline two\n")

    body = client.get("/api/workspaces/testproj/main/diff").json()

    files = {file["path"]: file for file in body["files"]}
    assert files["notes.md"]["status"] == "untracked"
    assert files["notes.md"]["hunks"]


def test_diff_endpoint_reflects_a_fresh_edit(tmp_path: Path) -> None:
    client, worktree = diff_client(tmp_path)

    before = client.get("/api/workspaces/testproj/main/diff").json()
    (worktree / "fresh.md").write_text("new\n")
    after = client.get("/api/workspaces/testproj/main/diff").json()

    assert before["files"] == []
    assert [file["path"] for file in after["files"]] == ["fresh.md"]


def test_diff_endpoint_unknown_workspace_is_404(tmp_path: Path) -> None:
    client, _ = diff_client(tmp_path)

    assert client.get("/api/workspaces/testproj/ghost/diff").status_code == 404


def test_file_endpoint_returns_markdown(tmp_path: Path) -> None:
    client, worktree = diff_client(tmp_path)
    (worktree / "specs").mkdir()
    (worktree / "specs" / "spec.md").write_text("# Spec\n\nbody\n")

    body = client.get("/api/workspaces/testproj/main/file", params={"path": "specs/spec.md"}).json()

    assert body["kind"] == "markdown"
    assert body["content"] == "# Spec\n\nbody\n"
    assert body["path"] == "specs/spec.md"


def test_file_endpoint_rejects_dotdot_traversal(tmp_path: Path) -> None:
    client, _ = diff_client(tmp_path)

    response = client.get(
        "/api/workspaces/testproj/main/file", params={"path": "../../../../etc/passwd"}
    )

    assert response.status_code == 400


def test_file_endpoint_rejects_absolute_path(tmp_path: Path) -> None:
    client, _ = diff_client(tmp_path)

    response = client.get("/api/workspaces/testproj/main/file", params={"path": "/etc/passwd"})

    assert response.status_code == 400


def test_file_endpoint_rejects_symlink_escape(tmp_path: Path) -> None:
    client, worktree = diff_client(tmp_path)
    (tmp_path / "secret.txt").write_text("SECRET\n")
    (worktree / "escape.md").symlink_to(tmp_path / "secret.txt")

    response = client.get("/api/workspaces/testproj/main/file", params={"path": "escape.md"})

    assert response.status_code == 400


def test_file_endpoint_missing_file_is_404(tmp_path: Path) -> None:
    client, _ = diff_client(tmp_path)

    response = client.get("/api/workspaces/testproj/main/file", params={"path": "ghost.md"})

    assert response.status_code == 404


def test_file_endpoint_rejects_symlink_loop(tmp_path: Path) -> None:
    client, worktree = diff_client(tmp_path)
    (worktree / "loop.md").symlink_to(worktree / "loop.md")  # unresolvable, raises RuntimeError

    response = client.get("/api/workspaces/testproj/main/file", params={"path": "loop.md"})

    assert response.status_code == 400


def test_file_endpoint_binary_is_415(tmp_path: Path) -> None:
    client, worktree = diff_client(tmp_path)
    (worktree / "blob.md").write_bytes(b"# x\x00\x01\x02")

    response = client.get("/api/workspaces/testproj/main/file", params={"path": "blob.md"})

    assert response.status_code == 415


def test_file_endpoint_unknown_workspace_is_404(tmp_path: Path) -> None:
    client, _ = diff_client(tmp_path)

    response = client.get("/api/workspaces/testproj/ghost/file", params={"path": "README.md"})

    assert response.status_code == 404
