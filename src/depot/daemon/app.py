"""FastAPI application for Depot's operational control plane."""

from __future__ import annotations

import asyncio
import json
import logging
import os
import uuid
from contextlib import asynccontextmanager, suppress
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Annotated, Any, AsyncIterator, Literal

from fastapi import FastAPI, HTTPException, Query, WebSocket
from fastapi.responses import FileResponse, HTMLResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field
from starlette.websockets import WebSocketDisconnect

from depot import worktrees
from depot.config import Project, launcher_migration_warning, load_launchers, load_projects
from depot.daemon import artifacts, confine, dev_servers, diff, tmux
from depot.daemon.bridge import PtyBridge
from depot.daemon.env import DaemonEnv, resolve_env
from depot.daemon.events import EventBus
from depot.daemon.launch import launch_session
from depot.daemon.middleware import OriginHostGuard, TailscaleIdentityGuard
from depot.daemon.reconcile import reconcile
from depot.daemon.store import Session, Store
from depot.daemon.tree import SessionNode, SessionState, Tree, build_tree
from depot.ports import allocate_port
from depot.project_registry import (
    AddProjectInput,
    ProjectRegistryError,
    ProjectRegistryService,
)

SERVER_OPTIONS = (("window-size", "latest"), ("aggressive-resize", "on"))
DEFAULT_WEB_DIST = Path(__file__).resolve().parents[3] / "web" / "dist"
PROJECT_ERROR_STATUS = {
    "invalid_project_name": 400,
    "repository_invalid": 400,
    "worktree_root_invalid": 400,
    "destination_exists": 409,
    "project_exists": 409,
    "clone_failed": 502,
    "github_cli_unavailable": 503,
}


class LaunchRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    project: str
    worktree: str
    launcher: str


class CreateWorktreeRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    project: str
    branch: str = Field(min_length=1, max_length=255)
    base: str = Field(default="origin/main", min_length=1, max_length=255)


class TrashRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    confirmed: bool = False
    allow_dirty: bool = False


# Conflict `detail` payloads. Declaring these on a route only describes them in the schema —
# `HTTPException` serializes whatever it is handed — so every raise site below constructs one of
# these and dumps it, which is what keeps the generated contract honest.


@dataclass(frozen=True)
class ProjectConflict:
    """`PROJECT_ERROR_STATUS` picks the status from `code`; `message` is free-form registry text."""

    code: str
    message: str


@dataclass(frozen=True)
class ConfirmationRequired:
    code: Literal["confirmation_required"]
    project: str
    worktree: str


@dataclass(frozen=True)
class DirtyWorktree:
    code: Literal["dirty_worktree"]
    dirty: Literal[True]
    message: str


@dataclass(frozen=True)
class DevAppRunning:
    code: Literal["dev_app_running"]
    session: str


@dataclass(frozen=True)
class AlreadyRunning:
    reason: Literal["already_running"]
    worktree: str


@dataclass(frozen=True)
class SingleInstance:
    reason: Literal["single_instance"]
    running_worktree: str


TrashConflict = Annotated[
    ConfirmationRequired | DirtyWorktree | DevAppRunning, Field(discriminator="code")
]
DevAppStartConflict = Annotated[AlreadyRunning | SingleInstance, Field(discriminator="reason")]


@dataclass(frozen=True)
class ProjectConflictBody:
    detail: ProjectConflict


@dataclass(frozen=True)
class TrashConflictBody:
    detail: TrashConflict


@dataclass(frozen=True)
class DevAppConflictBody:
    detail: DevAppStartConflict


PROJECT_CONFLICT_RESPONSES: dict[int | str, dict[str, Any]] = {
    status: {"model": ProjectConflictBody} for status in sorted(set(PROJECT_ERROR_STATUS.values()))
}


@dataclass(frozen=True)
class Health:
    status: Literal["ok"]
    env: str
    socket: str
    port: int
    tmux_alive: bool


@dataclass(frozen=True)
class CreatedWorktree:
    """Not a `tree.WorktreeNode`: the checkout is brand new, so nothing git-derived is unknown."""

    project: str
    name: str
    path: str
    branch: str
    missing: bool


@dataclass(frozen=True)
class StartedDevApp:
    """Narrower than `tree.DevApp`: a start that returns 201 always bound a port and is live."""

    session: str
    port: int
    state: Literal["live"]


@dataclass(frozen=True)
class Ok:
    ok: bool


@dataclass(frozen=True)
class SharedState:
    """Process-wide state every listener must see one copy of.

    Depot serves two applications from one process (loopback and gateway, see
    ``depot.daemon.__main__``).  A per-application bus would deliver a phone's ``tree_changed``
    only to phone tabs, and a per-application lock set would leave the trash-vs-dev-start
    exclusion holding within a listener but not across the pair.
    """

    bus: EventBus
    worktree_locks: dict[tuple[str, str], asyncio.Lock]
    dev_locks: dict[str, asyncio.Lock]
    booted: dict[str, bool]

    @classmethod
    def create(cls) -> SharedState:
        return cls(bus=EventBus(), worktree_locks={}, dev_locks={}, booted={})

    def claim_boot(self) -> bool:
        """True for the first listener to start only.

        Both listeners run their own ``lifespan``, but its body is process-wide boot work
        (tmux server options, reconciliation) that is wasted the second time.  Whichever
        listener starts first does it; the boot body is blocking and both lifespans run on
        one loop, so the second always observes a finished boot rather than a partial one.
        """
        if self.booted.get("done"):
            return False
        self.booted["done"] = True
        return True

    def worktree_lock(self, project: str, worktree: str) -> asyncio.Lock:
        key = (project, worktree)
        lock = self.worktree_locks.get(key)
        if lock is None:
            lock = self.worktree_locks[key] = asyncio.Lock()
        return lock

    def dev_lock(self, project: str) -> asyncio.Lock:
        lock = self.dev_locks.get(project)
        if lock is None:
            lock = self.dev_locks[project] = asyncio.Lock()
        return lock


def create_app(
    env: DaemonEnv,
    projects_path: Path | None = None,
    web_dist: Path | None = None,
    shared: SharedState | None = None,
) -> FastAPI:
    registry_path = projects_path or env.config_path
    dist = web_dist or DEFAULT_WEB_DIST
    shared_state = shared or SharedState.create()
    bus = shared_state.bus

    def store() -> Store:
        return Store(env.state_dir / "depot.db")

    def project_or_404(name: str) -> Project:
        project = next((item for item in load_projects(registry_path) if item.name == name), None)
        if project is None:
            raise HTTPException(404, f"unknown project {name!r}")
        return project

    def worktree_or_404(project: Project, name: str) -> worktrees.Worktree:
        # Status the one path instead of discovering the whole root: every mutating route runs
        # this, and a full discovery is the tree's cost paid again to answer a single lookup.
        # The guards below admit exactly what discover() would have.
        worktree = None
        if name and "/" not in name and "\\" not in name and name not in (".", ".."):
            worktree = worktrees.status_of(project, project.worktree_root / name)
        if worktree is None:
            raise HTTPException(404, f"unknown worktree {name!r}")
        return worktree

    def owns_session(session: Session) -> bool:
        tag = tmux.get_session_option(env.socket, session.tmux_session, tmux.SESSION_TAG)
        legacy_tag = tmux.get_session_option(env.socket, session.tmux_session, "@depot_chat_id")
        return tag == session.id or legacy_tag == session.id

    def kill_owned_session(session: Session) -> None:
        # Kill only a session provably this record's (tag match). A mismatched or absent tag is
        # a name collision Depot does not own: skip the kill and let the metadata operation
        # proceed — a stale tag must never wedge close or trash.
        if not tmux.has_session(env.socket, session.tmux_session):
            return
        if not owns_session(session):
            return
        tmux.kill_session(env.socket, session.tmux_session)
        if tmux.has_session(env.socket, session.tmux_session):
            raise HTTPException(500, f"failed to kill session {session.tmux_session!r}")

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        if shared_state.claim_boot():
            env.state_dir.mkdir(parents=True, exist_ok=True)
            warning = launcher_migration_warning(registry_path)
            if warning:
                logging.getLogger(__name__).warning(warning)
            tmux.ensure_server(env.socket)
            for option, value in SERVER_OPTIONS:
                tmux.set_global_option(env.socket, option, value)
            reconcile(store(), env.socket)
        yield

    app = FastAPI(lifespan=lifespan)
    app.state.shared = shared_state
    app.add_middleware(
        OriginHostGuard,
        allowed_origins=env.allowed_origins,
        allowed_hosts=env.allowed_hosts,
    )

    @app.get("/api/health")
    def health() -> Health:
        return Health(
            status="ok",
            env=env.name,
            socket=env.socket,
            port=env.port,
            tmux_alive=tmux.server_alive(env.socket),
        )

    @app.get("/api/tree")
    def tree() -> Tree:
        return build_tree(
            store(),
            env.socket,
            load_projects(registry_path),
            load_launchers(registry_path),
        )

    @app.post("/api/sessions", status_code=201)
    async def launch(body: LaunchRequest) -> SessionNode:
        def blocking() -> tuple[Session, SessionState]:
            project = project_or_404(body.project)
            worktree = worktree_or_404(project, body.worktree)
            launcher = load_launchers(registry_path).get(body.launcher)
            if launcher is None:
                raise HTTPException(404, f"unknown launcher {body.launcher!r}")
            session, error = launch_session(
                store(),
                env.socket,
                project=project.name,
                worktree=worktree.name,
                worktree_path=str(worktree.path),
                depot_env=env.name,
                launcher=launcher,
                now=datetime.now(timezone.utc).isoformat(),
            )
            if session is None:
                raise HTTPException(502, f"launch failed: {error}")
            # A command that dies on startup leaves a retained dead pane, not a live one.
            # Report what the pane actually is, still under the lock, so the cockpit shows
            # the failure instead of a phantom.
            pane = tmux.pane_state(env.socket, session.tmux_session)
            return session, "exited" if pane is not None and pane.dead else "live"

        async with shared_state.worktree_lock(body.project, body.worktree):
            session, state = await asyncio.to_thread(blocking)
        bus.publish({"type": "tree_changed"})
        return SessionNode(**asdict(session), live=True, state=state)

    @app.post("/api/sessions/{session_id}/close")
    async def close_session(session_id: str) -> Ok:
        def blocking() -> None:
            manifest = store()
            session = manifest.get_session(session_id)
            if session is None:
                raise HTTPException(404, f"unknown session {session_id!r}")
            kill_owned_session(session)
            manifest.close_session(session.id, datetime.now(timezone.utc).isoformat())

        await asyncio.to_thread(blocking)
        bus.publish({"type": "tree_changed"})
        return Ok(ok=True)

    @app.post("/api/projects", status_code=201, responses=PROJECT_CONFLICT_RESPONSES)
    async def add_project(body: AddProjectInput) -> Project:
        def blocking() -> Project:
            service = ProjectRegistryService(config_path=registry_path, home=Path.home())
            try:
                return service.add(body)
            except ProjectRegistryError as error:
                raise HTTPException(
                    PROJECT_ERROR_STATUS.get(error.code, 400),
                    detail=asdict(ProjectConflict(code=error.code, message=str(error))),
                ) from error

        project = await asyncio.to_thread(blocking)
        bus.publish({"type": "tree_changed"})
        return project

    @app.post("/api/worktrees", status_code=201)
    async def create_worktree(body: CreateWorktreeRequest) -> CreatedWorktree:
        project = await asyncio.to_thread(project_or_404, body.project)
        ok, reason = await asyncio.to_thread(
            worktrees.validate_branch_name, project.worktree_root, body.branch
        )
        if not ok:
            raise HTTPException(400, reason)
        name = body.branch.split("/")[-1]

        def blocking() -> CreatedWorktree:
            if (project.worktree_root / name).exists():
                raise HTTPException(409, f"worktree {name!r} already exists")
            # Buffered on purpose: the request returns only after setup_cmd finishes, so
            # npm-heavy projects hold the spinner for minutes. Streaming setup runs were
            # deleted with the old harness; restoring them is a spec-level follow-up.
            ok, message = worktrees.create_worktree(project, body.branch, base=body.base)
            if not ok:
                raise HTTPException(502, message)
            return CreatedWorktree(
                project=project.name,
                name=name,
                path=str(project.worktree_root / name),
                branch=body.branch,
                missing=False,
            )

        async with shared_state.worktree_lock(project.name, name):
            result = await asyncio.to_thread(blocking)
        bus.publish({"type": "tree_changed"})
        return result

    @app.post(
        "/api/worktrees/{project}/{worktree}/trash",
        responses={409: {"model": TrashConflictBody}},
    )
    async def trash_worktree(
        project: str, worktree: str, body: TrashRequest = TrashRequest()
    ) -> Ok:
        if not body.confirmed:
            raise HTTPException(
                409,
                detail=asdict(
                    ConfirmationRequired(
                        code="confirmation_required", project=project, worktree=worktree
                    )
                ),
            )

        def blocking() -> None:
            configured = project_or_404(project)
            target = worktree_or_404(configured, worktree)
            if target.dirty and not body.allow_dirty:
                raise HTTPException(
                    409,
                    detail=asdict(
                        DirtyWorktree(
                            code="dirty_worktree", dirty=True, message="worktree is dirty"
                        )
                    ),
                )
            if tmux.dev_session_live(env.socket, project, worktree):
                raise HTTPException(
                    409,
                    detail=asdict(
                        DevAppRunning(
                            code="dev_app_running",
                            session=tmux.dev_session_name(project, worktree),
                        )
                    ),
                )
            manifest = store()
            # The hook is the ONLY step allowed to abort, and it runs first — on a worktree
            # that is still intact, with its agents still running. An abort must cost the
            # operator nothing.
            ok, message = worktrees.run_archive_hook(
                configured, target, dev_port=manifest.last_dev_port(project, worktree)
            )
            if not ok:
                raise HTTPException(502, f"trash aborted: {message}")
            # Kill before the force-remove (the recorded 2026-07-12 decision said after): an
            # agent must not be writing into a directory git is deleting out from under it.
            for session in manifest.sessions_for(project, worktree):
                kill_owned_session(session)
            ok, message = worktrees.force_remove_worktree(configured, target)
            if not ok:
                raise HTTPException(502, f"trash aborted: {message}")
            manifest.delete_sessions_for(project, worktree)
            manifest.delete_dev_port(project, worktree)

        async with shared_state.worktree_lock(project, worktree):
            # Dev-app starts hold only dev_locks[project]; take it too so one cannot slip in
            # between the dev_session_live check and the force-remove.
            async with shared_state.dev_lock(project):
                await asyncio.to_thread(blocking)
        bus.publish({"type": "tree_changed"})
        return Ok(ok=True)

    @app.get("/api/worktrees/{project}/{worktree}/diff")
    async def worktree_diff(project: str, worktree: str) -> diff.WorktreeDiff:
        def blocking() -> diff.WorktreeDiff:
            target = worktree_or_404(project_or_404(project), worktree)
            return diff.worktree_diff(target.path)

        return await asyncio.to_thread(blocking)

    @app.get("/api/worktrees/{project}/{worktree}/file")
    async def worktree_file(
        project: str, worktree: str, path: str = Query(max_length=4096)
    ) -> artifacts.Artifact:
        def blocking() -> artifacts.Artifact:
            target = worktree_or_404(project_or_404(project), worktree)
            try:
                artifact = artifacts.read_artifact(target.path, path)
            except confine.PathEscape as error:
                raise HTTPException(400, "path escapes the worktree root") from error
            except FileNotFoundError as error:
                raise HTTPException(404, "file not found") from error
            except artifacts.TooLarge as error:
                raise HTTPException(413, "file too large to display") from error
            except artifacts.Unrenderable as error:
                raise HTTPException(415, "binary file is not renderable") from error
            return artifact

        return await asyncio.to_thread(blocking)

    @app.post(
        "/api/dev-apps/{project}/{worktree}/start",
        status_code=201,
        responses={409: {"model": DevAppConflictBody}},
    )
    async def start_dev_app(project: str, worktree: str) -> StartedDevApp:
        def blocking() -> StartedDevApp:
            configured = project_or_404(project)
            target = worktree_or_404(configured, worktree)
            if not configured.dev_cmd:
                raise HTTPException(400, f"{configured.name!r} has no dev_cmd configured")
            if tmux.dev_session_live(env.socket, project, worktree):
                raise HTTPException(
                    409,
                    detail=asdict(AlreadyRunning(reason="already_running", worktree=worktree)),
                )
            if configured.single_instance:
                others = [
                    name
                    for name in dev_servers.project_dev_worktrees(env.socket, project)
                    if name != worktree
                ]
                if others:
                    raise HTTPException(
                        409,
                        detail=asdict(
                            SingleInstance(reason="single_instance", running_worktree=others[0])
                        ),
                    )
            port = allocate_port(
                project,
                worktree,
                taken=dev_servers.all_dev_ports(env.socket),
            )
            ok, result = dev_servers.start_dev_server(
                env.socket,
                project=configured,
                worktree=target.name,
                worktree_path=str(target.path),
                port=port,
                depot_env=env.name,
            )
            if not ok:
                raise HTTPException(502, f"dev app start failed: {result}")
            store().record_dev_port(
                project, target.name, port, datetime.now(timezone.utc).isoformat()
            )
            return StartedDevApp(session=result, port=port, state="live")

        async with shared_state.dev_lock(project):
            result = await asyncio.to_thread(blocking)
        bus.publish({"type": "tree_changed"})
        return result

    @app.post("/api/dev-apps/{project}/{worktree}/stop")
    async def stop_dev_app(project: str, worktree: str) -> Ok:
        def blocking() -> None:
            project_or_404(project)
            # No worktree gate: the checkout may already be deleted (e.g. a manual
            # `git worktree remove --force`) while its dev session lives on holding the port —
            # stop must still work. The DEV_TAG check below is the only guard that matters.
            session = tmux.dev_session_name(project, worktree)
            if tmux.get_session_option(env.socket, session, tmux.DEV_TAG) is not None:
                tmux.kill_session(env.socket, session)

        await asyncio.to_thread(blocking)
        bus.publish({"type": "tree_changed"})
        return Ok(ok=True)

    @app.post("/api/refresh")
    async def refresh() -> Ok:
        bus.publish({"type": "tree_changed"})
        return Ok(ok=True)

    @app.websocket("/ws/events")
    async def events_ws(ws: WebSocket) -> None:
        await ws.accept()
        queue = bus.subscribe()
        try:
            sender = asyncio.create_task(_pump_events(queue, ws))
            try:
                while True:
                    message = await ws.receive()
                    if message["type"] == "websocket.disconnect":
                        break
            finally:
                sender.cancel()
                with suppress(asyncio.CancelledError):
                    await sender
        finally:
            bus.unsubscribe(queue)

    @app.websocket("/ws/term/{target}")
    async def term_ws(ws: WebSocket, target: str) -> None:
        if not await asyncio.to_thread(_viewable, env.socket, target):
            await ws.close(code=1008)
            return
        await ws.accept()
        viewer = f"view-{uuid.uuid4().hex[:8]}"
        bridge = PtyBridge(
            ["tmux", "-L", env.socket, "attach", "-t", viewer],
            env={**os.environ, "TERM": "xterm-256color"},
        )
        try:
            # Inside the cleanup scope: a viewer-creation failure (e.g. a wedged tmux server
            # timing out) must not leak a view-* session past the finally below.
            await asyncio.to_thread(tmux.new_viewer_session, env.socket, viewer, target)
            if not await asyncio.to_thread(_viewable, env.socket, target):
                await ws.close(code=1008)
                return
            await bridge.start()
            if not await _arm_destroy_unattached(env.socket, viewer, bridge):
                await ws.close(code=1011)
                return
            pump = asyncio.create_task(_pump_output(bridge, ws))
            try:
                await _pump_input(bridge, ws)
            finally:
                pump.cancel()
                with suppress(asyncio.CancelledError):
                    await pump
        finally:
            await bridge.close()
            await asyncio.to_thread(tmux.kill_session, env.socket, viewer)

    if env.name == "dev":
        # Excluded from the schema like every other shell asset below: these routes are
        # conditional on the environment and on a built web/dist, and the OpenAPI document is a
        # committed artifact that must not depend on either.
        @app.get("/dev/term.html", include_in_schema=False)
        def term_page() -> HTMLResponse:
            return HTMLResponse((Path(__file__).parent / "dev_term.html").read_text())

    if dist.is_dir():
        index_html = dist / "index.html"
        no_cache = {"Cache-Control": "no-cache, no-store, must-revalidate"}

        @app.get("/", include_in_schema=False)
        @app.get("/index.html", include_in_schema=False)
        def web_shell() -> FileResponse:
            return FileResponse(index_html, headers=no_cache)

        worker = dist / "sw.js"
        if worker.is_file():

            @app.get("/sw.js", include_in_schema=False)
            def service_worker() -> FileResponse:
                return FileResponse(
                    worker,
                    headers={**no_cache, "Service-Worker-Allowed": "/"},
                )

        @app.get("/session/{session_id}", include_in_schema=False)
        def session_deeplink(session_id: str) -> FileResponse:
            del session_id
            return FileResponse(index_html, headers=no_cache)

        app.mount("/", StaticFiles(directory=dist, html=True), name="web")

    return app


def _viewable(socket: str, target: str) -> bool:
    tags = tmux.session_tags(socket)
    tag = tags.get(target)
    if tag is not None and (
        (tag.session_id is not None and tag.kind is not None) or tag.legacy_id is not None
    ):
        return True
    return tmux.get_session_option(socket, target, tmux.DEV_TAG) is not None


def create_gateway_app(
    env: DaemonEnv,
    projects_path: Path | None = None,
    web_dist: Path | None = None,
    shared: SharedState | None = None,
) -> FastAPI:
    """Build the owner-authenticated application exposed through Tailscale Serve.

    The gateway has its own loopback listener (see ``depot.daemon.__main__``).  It shares the
    operational application factory, and shares its state whenever a ``shared`` is passed --
    which ``build_pair`` does, so the two listeners served together are one control plane.  Its
    outermost middleware requires the exact identity asserted by Tailscale Serve before any
    route, shell asset, or WebSocket handshake is reached.
    """

    if env.ts_owner_login is None:
        raise ValueError("DEPOT_TS_OWNER_LOGIN is required for the remote gateway")
    app = create_app(env, projects_path=projects_path, web_dist=web_dist, shared=shared)
    app.add_middleware(TailscaleIdentityGuard, owner_login=env.ts_owner_login)
    return app


async def _pump_events(queue: asyncio.Queue[str], ws: WebSocket) -> None:
    try:
        while True:
            await ws.send_text(await queue.get())
    except Exception as exc:
        if not isinstance(exc, (WebSocketDisconnect, RuntimeError)):
            logging.getLogger(__name__).warning("event pump failed: %r", exc)


async def _arm_destroy_unattached(socket: str, viewer: str, bridge: PtyBridge) -> bool:
    for _ in range(100):
        if await asyncio.to_thread(tmux.session_attached_count, socket, viewer) > 0:
            await asyncio.to_thread(
                tmux.set_session_option, socket, viewer, "destroy-unattached", "on"
            )
            return True
        proc = bridge._proc
        if proc is not None and proc.returncode is not None:
            return False
        await asyncio.sleep(0.02)
    return False


async def _pump_output(bridge: PtyBridge, ws: WebSocket) -> None:
    try:
        while True:
            data = await bridge.read()
            if data == b"":
                break
            await ws.send_bytes(data)
        await ws.close()
    except Exception as exc:
        if not isinstance(exc, (WebSocketDisconnect, RuntimeError)):
            logging.getLogger(__name__).warning("term output failed: %r", exc)


async def _pump_input(bridge: PtyBridge, ws: WebSocket) -> None:
    with suppress(WebSocketDisconnect):
        while True:
            message = await ws.receive()
            if message["type"] == "websocket.disconnect":
                break
            data = message.get("bytes")
            if data:
                bridge.write(data)
                continue
            text = message.get("text")
            if text:
                _apply_control_frame(bridge, text)


def _apply_control_frame(bridge: PtyBridge, text: str) -> None:
    try:
        frame = json.loads(text)
        if not isinstance(frame, dict) or frame.get("type") != "resize":
            return
        cols, rows = int(frame["cols"]), int(frame["rows"])
    except (ValueError, KeyError, TypeError, json.JSONDecodeError):
        return
    if 1 <= cols <= 1000 and 1 <= rows <= 1000:
        bridge.resize(cols=cols, rows=rows)


def build_pair(env: DaemonEnv) -> tuple[FastAPI, FastAPI]:
    """The loopback and gateway listeners, sharing one bus and one set of locks."""
    shared = SharedState.create()
    return (
        create_app(env, shared=shared),
        create_gateway_app(env, shared=shared),
    )


def create_default_app() -> FastAPI:
    return create_app(resolve_env(os.environ))


def create_default_gateway_app() -> FastAPI:
    return create_gateway_app(resolve_env(os.environ))
