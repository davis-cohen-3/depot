from __future__ import annotations

import asyncio
import json
import logging
import sqlite3
import subprocess
import threading
import uuid
from pathlib import Path
from typing import Iterator

import pytest
import yaml
from fastapi import WebSocket
from fastapi.testclient import TestClient
from pydantic import TypeAdapter
from starlette.websockets import WebSocketDisconnect

from depot import worktrees
from depot.daemon import tmux
from depot.daemon.app import (
    DevAppConflictBody,
    ProjectConflictBody,
    TrashConflictBody,
    create_app,
)
from depot.daemon.env import DaemonEnv
from depot.daemon.store import Session, Store


def git(*args: str) -> None:
    subprocess.run(["git", *args], check=True, capture_output=True)


@pytest.fixture
def fixture(tmp_path: Path) -> Iterator[tuple[DaemonEnv, Path, Path]]:
    repo = tmp_path / "repo"
    git("init", "-q", "-b", "main", str(repo))
    git(
        "-C",
        str(repo),
        "-c",
        "user.email=t@t",
        "-c",
        "user.name=t",
        "commit",
        "--allow-empty",
        "-q",
        "-m",
        "init",
    )
    root = tmp_path / "worktrees"
    root.mkdir()
    git("-C", str(repo), "worktree", "add", str(root / "main"), "-b", "worktree-main", "HEAD")
    registry = tmp_path / "projects.yaml"
    registry.write_text(
        yaml.safe_dump(
            {
                "projects": {
                    "depot": {
                        "repo": str(repo),
                        "worktree_root": str(root),
                        "dev_cmd": "sleep 30",
                    }
                },
                "launchers": {"shell": {"launch": "sleep 30", "kind": "terminal"}},
            }
        )
    )
    env = DaemonEnv(
        name="dev",
        socket=f"depot-test-{uuid.uuid4().hex[:8]}",
        port=33769,
        state_dir=tmp_path / "state",
        config_path=registry,
    )
    yield env, registry, root
    subprocess.run(["tmux", "-L", env.socket, "kill-server"], capture_output=True)


HEADERS = {"Host": "localhost:33769", "Origin": "http://localhost:33769"}


def test_operational_tree_and_session_lifecycle(fixture) -> None:
    env, registry, _root = fixture
    with TestClient(
        create_app(env, projects_path=registry), base_url="http://localhost:33769"
    ) as client:
        tree = client.get("/api/tree")
        assert tree.status_code == 200
        data = tree.json()
        assert set(data) == {"projects", "unassigned_sessions", "launchers"}
        worktree = data["projects"][0]["worktrees"][0]
        assert set(worktree) == {
            "name",
            "path",
            "branch",
            "dirty",
            "ahead",
            "behind",
            "touched_at",
            "missing",
            "sessions",
            "dev_app",
        }

        response = client.post(
            "/api/sessions",
            json={"project": "depot", "worktree": "main", "launcher": "shell"},
            headers=HEADERS,
        )
        assert response.status_code == 201
        session = response.json()
        assert session["kind"] == "terminal"
        assert "prompt" not in session
        assert (
            client.post(
                "/api/sessions",
                json={"project": "depot", "worktree": "main", "launcher": "shell", "prompt": "no"},
                headers=HEADERS,
            ).status_code
            == 422
        )
        assert (
            client.post(f"/api/sessions/{session['id']}/close", headers=HEADERS).status_code == 200
        )
        assert Store(env.state_dir / "depot.db").open_sessions() == []


def test_old_semantic_routes_and_missing_origin_are_not_accepted(fixture) -> None:
    env, registry, _root = fixture
    with TestClient(
        create_app(env, projects_path=registry), base_url="http://localhost:33769"
    ) as client:
        assert client.get("/api/workspaces/depot/main/memory").status_code == 404
        assert (
            client.post(
                "/api/sessions", json={"project": "depot", "worktree": "main", "launcher": "shell"}
            ).status_code
            == 403
        )
        assert (
            client.post(
                "/api/worktrees", json={"project": "depot", "branch": "feat/x", "base": "HEAD"}
            ).status_code
            == 403
        )


def test_create_file_diff_dev_and_guarded_trash_routes(fixture) -> None:
    env, registry, root = fixture
    (root / "main" / "notes.md").write_text("hello\n")
    with TestClient(
        create_app(env, projects_path=registry), base_url="http://localhost:33769"
    ) as client:
        create = client.post(
            "/api/worktrees",
            json={"project": "depot", "branch": "feat/x", "base": "HEAD"},
            headers=HEADERS,
        )
        assert create.status_code == 201
        assert create.json()["name"] == "x"

        artifact = client.get("/api/worktrees/depot/main/file", params={"path": "notes.md"})
        assert artifact.status_code == 200
        assert artifact.json()["content"] == "hello\n"
        assert (
            client.get(
                "/api/worktrees/depot/main/file", params={"path": "../repo/secret"}
            ).status_code
            == 400
        )
        assert client.get("/api/worktrees/depot/main/diff").status_code == 200

        dev = client.post("/api/dev-apps/depot/main/start", headers=HEADERS)
        assert dev.status_code == 201
        assert dev.json()["state"] == "live"
        assert (
            client.post(
                "/api/worktrees/depot/main/trash", json={"confirmed": True}, headers=HEADERS
            ).status_code
            == 409
        )
        assert client.post("/api/dev-apps/depot/main/stop", headers=HEADERS).status_code == 200

        assert (
            client.post("/api/worktrees/depot/main/trash", json={}, headers=HEADERS).status_code
            == 409
        )
        assert (
            client.post(
                "/api/worktrees/depot/main/trash",
                json={"confirmed": True, "allow_dirty": True},
                headers=HEADERS,
            ).status_code
            == 200
        )
        assert not (root / "main").exists()

        with sqlite3.connect(env.state_dir / "depot.db") as connection:
            assert (
                connection.execute(
                    "SELECT name FROM sqlite_master WHERE name = 'workspaces'"
                ).fetchone()
                is None
            )


def make_client(env: DaemonEnv, registry: Path) -> TestClient:
    # No context manager: these tests exercise routes without the lifespan's reconcile pass.
    env.state_dir.mkdir(parents=True, exist_ok=True)
    return TestClient(create_app(env, projects_path=registry), base_url="http://localhost:33769")


def seed_session(state_dir: Path, session_id: str, tmux_session: str) -> Store:
    state_dir.mkdir(parents=True, exist_ok=True)
    store = Store(state_dir / "depot.db")
    store.add_session(
        Session(
            id=session_id,
            project="depot",
            worktree="main",
            tmux_session=tmux_session,
            launcher="shell",
            provider=None,
            kind="terminal",
            created_at="2026-08-03T10:00:00+00:00",
            closed_at=None,
            last_seen_at=None,
        )
    )
    return store


def take_session_name(socket: str, name: str, owner: str) -> None:
    subprocess.run(
        ["tmux", "-L", socket, "new-session", "-d", "-s", name, "sleep", "30"], check=True
    )
    subprocess.run(
        ["tmux", "-L", socket, "set-option", "-t", name, tmux.SESSION_TAG, owner], check=True
    )


def test_close_with_session_already_dead_still_stamps(fixture) -> None:
    env, registry, _root = fixture
    store = seed_session(env.state_dir, "uuid-gone", "session-gone")
    client = make_client(env, registry)

    response = client.post("/api/sessions/uuid-gone/close", headers=HEADERS)

    assert response.status_code == 200
    (kept,) = store.all_sessions()
    assert kept.closed_at is not None


def test_close_never_kills_a_session_with_mismatched_tag(fixture) -> None:
    env, registry, _root = fixture
    store = seed_session(env.state_dir, "uuid-mine", "session-taken")
    take_session_name(env.socket, "session-taken", "someone-else")
    client = make_client(env, registry)

    response = client.post("/api/sessions/uuid-mine/close", headers=HEADERS)

    assert response.status_code == 200
    assert tmux.has_session(env.socket, "session-taken") is True
    (kept,) = store.all_sessions()
    assert kept.closed_at is not None


def test_close_unknown_session_is_404(fixture) -> None:
    env, registry, _root = fixture

    response = make_client(env, registry).post("/api/sessions/no-such/close", headers=HEADERS)

    assert response.status_code == 404


def test_trash_skips_a_mismatched_tag_session_and_still_removes_the_worktree(fixture) -> None:
    env, registry, root = fixture
    seed_session(env.state_dir, "uuid-mine", "session-taken")
    take_session_name(env.socket, "session-taken", "someone-else")
    client = make_client(env, registry)

    response = client.post(
        "/api/worktrees/depot/main/trash", json={"confirmed": True}, headers=HEADERS
    )

    assert response.status_code == 200
    assert not (root / "main").exists()
    assert tmux.has_session(env.socket, "session-taken") is True
    assert Store(env.state_dir / "depot.db").sessions_for("depot", "main") == []


def test_stop_dev_app_works_after_the_worktree_directory_is_gone(fixture) -> None:
    env, registry, root = fixture
    client = make_client(env, registry)
    start = client.post("/api/dev-apps/depot/main/start", headers=HEADERS)
    assert start.status_code == 201
    session = start.json()["session"]
    repo = root.parent / "repo"
    subprocess.run(
        ["git", "-C", str(repo), "worktree", "remove", "--force", str(root / "main")],
        check=True,
        capture_output=True,
    )

    response = client.post("/api/dev-apps/depot/main/stop", headers=HEADERS)

    assert response.status_code == 200
    assert tmux.has_session(env.socket, session) is False


def test_lifespan_warns_when_only_legacy_profiles_are_configured(
    fixture, tmp_path: Path, caplog
) -> None:
    env, _registry, _root = fixture
    legacy = tmp_path / "legacy.yaml"
    legacy.write_text(yaml.safe_dump({"projects": {}, "profiles": {"claude": {"launch": "auto"}}}))

    with caplog.at_level(logging.WARNING):
        with TestClient(create_app(env, projects_path=legacy), base_url="http://localhost:33769"):
            pass

    assert any(
        "profiles" in record.message and "launchers" in record.message for record in caplog.records
    )


async def _asgi_status(app, method: str, path: str, port: int, body: dict | None = None) -> int:
    # Drive the ASGI app directly so two requests share ONE event loop and genuinely overlap —
    # a TestClient/thread pair would each run its own loop, and the asyncio locks only
    # serialize coroutines on the same loop.
    payload = json.dumps(body).encode() if body is not None else b""
    headers = [
        (b"host", f"localhost:{port}".encode()),
        (b"origin", f"http://localhost:{port}".encode()),
    ]
    if body is not None:
        headers.append((b"content-type", b"application/json"))
        headers.append((b"content-length", str(len(payload)).encode()))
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
        "headers": headers,
        "server": ("localhost", port),
        "client": ("127.0.0.1", 5555),
    }
    messages = iter([{"type": "http.request", "body": payload, "more_body": False}])

    async def receive():
        return next(messages, {"type": "http.disconnect"})

    captured: dict[str, int] = {}

    async def send(message) -> None:
        if message["type"] == "http.response.start":
            captured["status"] = message["status"]

    await app(scope, receive, send)
    return captured["status"]


def test_concurrent_single_instance_starts_yield_one_201_and_one_409(fixture) -> None:
    env, registry, root = fixture
    repo = root.parent / "repo"
    git("-C", str(repo), "worktree", "add", str(root / "other"), "-b", "worktree-other", "HEAD")
    app = create_app(env, projects_path=registry)

    async def race() -> list[int]:
        return sorted(
            await asyncio.gather(
                _asgi_status(app, "POST", "/api/dev-apps/depot/main/start", env.port),
                _asgi_status(app, "POST", "/api/dev-apps/depot/other/start", env.port),
            )
        )

    # The dev lock makes the single_instance check-and-create atomic per project: exactly
    # one start wins, the other is rejected — never two live dev apps.
    assert asyncio.run(race()) == [201, 409]


def test_trash_serializes_with_dev_app_start(fixture, monkeypatch) -> None:
    env, registry, root = fixture
    env.state_dir.mkdir(parents=True, exist_ok=True)
    app = create_app(env, projects_path=registry)
    entered = threading.Event()
    release = threading.Event()
    real_remove = worktrees.force_remove_worktree

    def blocking_remove(project, worktree):
        entered.set()
        assert release.wait(timeout=10)
        return real_remove(project, worktree)

    monkeypatch.setattr(worktrees, "force_remove_worktree", blocking_remove)

    async def run() -> tuple[int, int]:
        trash = asyncio.create_task(
            _asgi_status(
                app, "POST", "/api/worktrees/depot/main/trash", env.port, {"confirmed": True}
            )
        )
        assert await asyncio.to_thread(entered.wait, 10)
        start = asyncio.create_task(
            _asgi_status(app, "POST", "/api/dev-apps/depot/main/start", env.port)
        )
        await asyncio.sleep(0.05)
        release.set()
        trash_status = await trash
        start_status = await start
        return trash_status, start_status

    trash_status, start_status = asyncio.run(run())

    # A dev app must not start between trash's dev_session_live check and the force-remove:
    # once trash holds the dev lock, the racing start waits and then finds the worktree gone.
    assert trash_status == 200
    assert start_status == 404
    assert tmux.dev_session_live(env.socket, "depot", "main") is False


def guard_env(tmp_path: Path, ts_host: str | None = None) -> DaemonEnv:
    return DaemonEnv(
        name="dev",
        socket=f"depot-test-{uuid.uuid4().hex[:8]}",
        port=33769,
        state_dir=tmp_path / "state",
        config_path=tmp_path / "missing.yaml",
        ts_host=ts_host,
    )


def test_foreign_origin_is_rejected(tmp_path: Path) -> None:
    env = guard_env(tmp_path)
    client = TestClient(create_app(env), base_url=f"http://localhost:{env.port}")

    response = client.get("/api/health", headers={"Origin": "https://evil.example"})

    assert response.status_code == 403


def test_allowed_localhost_origin_passes(tmp_path: Path) -> None:
    env = guard_env(tmp_path)
    client = TestClient(create_app(env), base_url=f"http://localhost:{env.port}")

    response = client.get("/api/health", headers={"Origin": f"http://localhost:{env.port}"})

    assert response.status_code == 200


def test_foreign_host_is_rejected(tmp_path: Path) -> None:
    env = guard_env(tmp_path)
    client = TestClient(create_app(env), base_url=f"http://localhost:{env.port}")

    response = client.get("/api/health", headers={"Host": f"attacker.example:{env.port}"})

    assert response.status_code == 403


def test_missing_origin_on_post_is_rejected(tmp_path: Path) -> None:
    env = guard_env(tmp_path)
    client = TestClient(create_app(env), base_url=f"http://localhost:{env.port}")

    assert client.post("/api/refresh").status_code == 403
    assert (
        client.post("/api/refresh", headers={"Origin": f"http://localhost:{env.port}"}).status_code
        == 200
    )


def test_duplicate_origin_headers_are_rejected(tmp_path: Path) -> None:
    env = guard_env(tmp_path)
    client = TestClient(create_app(env), base_url=f"http://localhost:{env.port}")

    response = client.get(
        "/api/health",
        headers=[
            ("Origin", "https://evil.example"),
            ("Origin", f"http://localhost:{env.port}"),
        ],
    )

    assert response.status_code == 403


def test_configured_ts_host_origin_and_host_pass(tmp_path: Path) -> None:
    env = guard_env(tmp_path, ts_host="mac.tail1234.ts.net")
    client = TestClient(create_app(env), base_url="https://mac.tail1234.ts.net")

    response = client.get("/api/health", headers={"Origin": "https://mac.tail1234.ts.net"})

    assert response.status_code == 200


def test_websocket_handshake_with_foreign_origin_is_rejected(tmp_path: Path) -> None:
    env = guard_env(tmp_path)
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


def test_trash_aborts_when_archive_cmd_fails_and_worktree_survives(fixture, tmp_path) -> None:
    env, registry, root = fixture
    data = yaml.safe_load(registry.read_text())
    data["projects"]["depot"]["archive_cmd"] = "exit 7"
    registry.write_text(yaml.safe_dump(data))
    with TestClient(
        create_app(env, projects_path=registry), base_url="http://localhost:33769"
    ) as client:
        launched = client.post(
            "/api/sessions",
            json={"project": "depot", "worktree": "main", "launcher": "shell"},
            headers=HEADERS,
        )
        assert launched.status_code == 201
        session = launched.json()

        response = client.post(
            "/api/worktrees/depot/main/trash", json={"confirmed": True}, headers=HEADERS
        )

        assert response.status_code == 502
        assert "archive_cmd failed" in response.json()["detail"]
        assert (root / "main").exists()
        # The hook is the only step allowed to abort, so an abort must cost the operator
        # nothing: the agents it refused to archive are still running.
        assert tmux.has_session(env.socket, session["tmux_session"]) is True
        worktree = client.get("/api/tree").json()["projects"][0]["worktrees"][0]
        assert [item["state"] for item in worktree["sessions"]] == ["live"]


def test_trash_runs_the_archive_hook_while_the_sessions_are_still_alive(fixture, tmp_path) -> None:
    env, registry, root = fixture
    listing = tmp_path / "sessions-at-archive-time"
    data = yaml.safe_load(registry.read_text())
    data["projects"]["depot"]["archive_cmd"] = f"tmux -L {env.socket} list-sessions > {listing}"
    registry.write_text(yaml.safe_dump(data))
    with TestClient(
        create_app(env, projects_path=registry), base_url="http://localhost:33769"
    ) as client:
        launched = client.post(
            "/api/sessions",
            json={"project": "depot", "worktree": "main", "launcher": "shell"},
            headers=HEADERS,
        )
        assert launched.status_code == 201
        session = launched.json()

        response = client.post(
            "/api/worktrees/depot/main/trash", json={"confirmed": True}, headers=HEADERS
        )

    assert response.status_code == 200
    assert session["tmux_session"] in listing.read_text()
    assert tmux.has_session(env.socket, session["tmux_session"]) is False
    assert not (root / "main").exists()
    assert Store(env.state_dir / "depot.db").sessions_for("depot", "main") == []


def test_trash_runs_archive_hook_before_removal(fixture, tmp_path) -> None:
    env, registry, root = fixture
    marker = tmp_path / "archived"
    data = yaml.safe_load(registry.read_text())
    data["projects"]["depot"]["archive_cmd"] = f"touch {marker}"
    registry.write_text(yaml.safe_dump(data))
    with TestClient(
        create_app(env, projects_path=registry), base_url="http://localhost:33769"
    ) as client:
        response = client.post(
            "/api/worktrees/depot/main/trash", json={"confirmed": True}, headers=HEADERS
        )

    assert response.status_code == 200
    assert marker.exists()
    assert not (root / "main").exists()


def test_create_worktree_route_runs_buffered_setup(fixture, tmp_path) -> None:
    env, registry, root = fixture
    marker = tmp_path / "setup-ran"
    data = yaml.safe_load(registry.read_text())
    data["projects"]["depot"]["setup_cmd"] = f"touch {marker}"
    registry.write_text(yaml.safe_dump(data))
    with TestClient(
        create_app(env, projects_path=registry), base_url="http://localhost:33769"
    ) as client:
        response = client.post(
            "/api/worktrees",
            json={"project": "depot", "branch": "feat/hooked", "base": "HEAD"},
            headers=HEADERS,
        )

    assert response.status_code == 201
    assert marker.exists()
    assert (root / "hooked").is_dir()


def test_trash_hands_archive_the_port_the_dev_server_actually_bound(
    fixture, tmp_path, monkeypatch
) -> None:
    env, registry, root = fixture
    monkeypatch.setattr("depot.daemon.app.allocate_port", lambda *args, **kwargs: 43999)
    captured = tmp_path / "captured-port"
    data = yaml.safe_load(registry.read_text())
    data["projects"]["depot"]["archive_cmd"] = f'echo "$DEPOT_PORT" > {captured}'
    registry.write_text(yaml.safe_dump(data))
    with TestClient(
        create_app(env, projects_path=registry), base_url="http://localhost:33769"
    ) as client:
        start = client.post("/api/dev-apps/depot/main/start", headers=HEADERS)
        assert start.status_code == 201
        assert start.json()["port"] == 43999
        assert client.post("/api/dev-apps/depot/main/stop", headers=HEADERS).status_code == 200
        trash = client.post(
            "/api/worktrees/depot/main/trash", json={"confirmed": True}, headers=HEADERS
        )
        assert trash.status_code == 200

    assert captured.read_text().strip() == "43999"
    assert Store(env.state_dir / "depot.db").last_dev_port("depot", "main") is None


TRASH_PATH = "/api/worktrees/{project}/{worktree}/trash"
DEV_START_PATH = "/api/dev-apps/{project}/{worktree}/start"


def assert_declared(client: TestClient, response, path_template: str, model: type) -> None:
    """The body validates against the model the route declares for that status — and the route
    really declares it, so the schema the frontend generates from cannot drift off the raise
    site."""
    TypeAdapter(model).validate_python(response.json())
    declared = client.app.openapi()["paths"][path_template]["post"]["responses"][
        str(response.status_code)
    ]["content"]["application/json"]["schema"]["$ref"]
    assert declared == f"#/components/schemas/{model.__name__}"


def local_project_body(name: str, repo: Path, worktree_root: Path) -> dict:
    return {
        "name": name,
        "source": {"kind": "local", "path": str(repo)},
        "worktree_root": str(worktree_root),
    }


@pytest.mark.parametrize("body", [{}, {"confirmed": False}])
def test_trash_without_confirmation_conflicts_with_the_declared_shape(fixture, body) -> None:
    env, registry, root = fixture
    client = make_client(env, registry)

    response = client.post("/api/worktrees/depot/main/trash", json=body, headers=HEADERS)

    assert response.status_code == 409
    assert response.json() == {
        "detail": {"code": "confirmation_required", "project": "depot", "worktree": "main"}
    }
    assert (root / "main").exists()
    assert_declared(client, response, TRASH_PATH, TrashConflictBody)


def test_trash_of_a_dirty_worktree_conflicts_with_the_declared_shape(fixture) -> None:
    env, registry, root = fixture
    (root / "main" / "scratch.txt").write_text("uncommitted\n")
    client = make_client(env, registry)

    response = client.post(
        "/api/worktrees/depot/main/trash", json={"confirmed": True}, headers=HEADERS
    )

    assert response.status_code == 409
    assert response.json() == {
        "detail": {"code": "dirty_worktree", "dirty": True, "message": "worktree is dirty"}
    }
    assert (root / "main").exists()
    assert_declared(client, response, TRASH_PATH, TrashConflictBody)


def test_trash_with_a_live_dev_app_conflicts_even_when_allow_dirty_is_set(fixture) -> None:
    env, registry, root = fixture
    client = make_client(env, registry)
    assert client.post("/api/dev-apps/depot/main/start", headers=HEADERS).status_code == 201

    # allow_dirty gates the dirty guard only; it must never open the dev-app guard.
    for body in ({"confirmed": True}, {"confirmed": True, "allow_dirty": True}):
        response = client.post("/api/worktrees/depot/main/trash", json=body, headers=HEADERS)

        assert response.status_code == 409
        assert response.json() == {
            "detail": {"code": "dev_app_running", "session": "dev-depot--main"}
        }
        assert (root / "main").exists()
        assert_declared(client, response, TRASH_PATH, TrashConflictBody)


def test_a_dirty_worktree_with_a_live_dev_app_reports_the_dirty_conflict_first(fixture) -> None:
    env, registry, root = fixture
    (root / "main" / "scratch.txt").write_text("uncommitted\n")
    client = make_client(env, registry)
    assert client.post("/api/dev-apps/depot/main/start", headers=HEADERS).status_code == 201

    response = client.post(
        "/api/worktrees/depot/main/trash", json={"confirmed": True}, headers=HEADERS
    )

    assert response.json()["detail"]["code"] == "dirty_worktree"
    assert (root / "main").exists()


def test_dev_app_start_conflicts_carry_the_declared_shapes(fixture) -> None:
    env, registry, root = fixture
    repo = root.parent / "repo"
    git("-C", str(repo), "worktree", "add", str(root / "other"), "-b", "worktree-other", "HEAD")
    client = make_client(env, registry)
    assert client.post("/api/dev-apps/depot/main/start", headers=HEADERS).status_code == 201

    again = client.post("/api/dev-apps/depot/main/start", headers=HEADERS)
    assert again.status_code == 409
    assert again.json() == {"detail": {"reason": "already_running", "worktree": "main"}}
    assert_declared(client, again, DEV_START_PATH, DevAppConflictBody)

    other = client.post("/api/dev-apps/depot/other/start", headers=HEADERS)
    assert other.status_code == 409
    assert other.json() == {"detail": {"reason": "single_instance", "running_worktree": "main"}}
    assert_declared(client, other, DEV_START_PATH, DevAppConflictBody)


def test_project_add_conflicts_carry_the_declared_shape(fixture, tmp_path: Path) -> None:
    env, registry, root = fixture
    repo = root.parent / "repo"
    client = make_client(env, registry)

    taken = client.post(
        "/api/projects",
        json=local_project_body("depot", repo, tmp_path / "wt-depot"),
        headers=HEADERS,
    )
    assert taken.status_code == 409
    assert taken.json() == {"detail": {"code": "project_exists", "message": "project_exists"}}
    assert_declared(client, taken, "/api/projects", ProjectConflictBody)

    # The same shape carries the 400 statuses; `message` is free-form, not a copy of `code`.
    named = client.post(
        "/api/projects",
        json=local_project_body("bad name", repo, tmp_path / "wt-bad"),
        headers=HEADERS,
    )
    assert named.status_code == 400
    assert named.json() == {
        "detail": {"code": "invalid_project_name", "message": "invalid_project_name"}
    }
    assert_declared(client, named, "/api/projects", ProjectConflictBody)

    nested = client.post(
        "/api/projects",
        json=local_project_body("nested", repo, repo / "inside"),
        headers=HEADERS,
    )
    assert nested.status_code == 400
    assert nested.json() == {
        "detail": {
            "code": "worktree_root_invalid",
            "message": "the worktree root and canonical repository must not overlap",
        }
    }
    assert_declared(client, nested, "/api/projects", ProjectConflictBody)


def test_launch_of_an_instantly_exiting_command_reports_exited_and_stays_attachable(
    fixture,
) -> None:
    env, registry, _root = fixture
    data = yaml.safe_load(registry.read_text())
    data["launchers"]["bogus"] = {"launch": "definitely-not-a-command-xyz", "kind": "agent"}
    registry.write_text(yaml.safe_dump(data))
    with TestClient(
        create_app(env, projects_path=registry), base_url="http://localhost:33769"
    ) as client:
        response = client.post(
            "/api/sessions",
            json={"project": "depot", "worktree": "main", "launcher": "bogus"},
            headers=HEADERS,
        )

        assert response.status_code == 201
        session = response.json()
        assert session["state"] == "exited"
        assert session["live"] is True

        worktree = client.get("/api/tree").json()["projects"][0]["worktrees"][0]
        assert [item["state"] for item in worktree["sessions"]] == ["exited"]
        assert worktree["missing"] is False

        with client.websocket_connect(f"/ws/term/{session['tmux_session']}", headers=HEADERS) as ws:
            assert ws.receive()


@pytest.mark.parametrize("name", ["..", ".", "%2e%2e", "sub%2Fdir"])
def test_routes_refuse_a_worktree_name_that_is_not_a_direct_child(fixture, name) -> None:
    env, registry, root = fixture
    # worktree_or_404 no longer discovers the whole root, so its own guard is the defense.
    outside = root.parent / "repo"
    client = make_client(env, registry)

    diff = client.get(f"/api/worktrees/depot/{name}/diff")
    trash = client.post(
        f"/api/worktrees/depot/{name}/trash", json={"confirmed": True}, headers=HEADERS
    )

    assert diff.status_code in (404, 405)
    assert trash.status_code in (404, 405)
    assert outside.is_dir()
    assert (root / "main").is_dir()
