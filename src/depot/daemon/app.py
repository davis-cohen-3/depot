"""FastAPI app factory for the Depot daemon."""

from __future__ import annotations

import asyncio
import json
import logging
import os
import uuid
from contextlib import asynccontextmanager, suppress
from dataclasses import asdict
from pathlib import Path
from typing import AsyncIterator, Coroutine

from datetime import datetime, timezone

from fastapi import FastAPI, HTTPException, Query, WebSocket
from fastapi.responses import FileResponse, HTMLResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field
from starlette.websockets import WebSocketDisconnect

from depot import pr_status, worktrees
from depot.config import Project, load_profiles, load_projects
from depot.daemon import artifacts, confine, dev_servers, diff, tmux
from depot.daemon.bridge import PtyBridge
from depot.daemon.env import DaemonEnv, resolve_env
from depot.daemon.events import EventBus
from depot.daemon.launch import launch_chat
from depot.daemon.middleware import OriginHostGuard
from depot.daemon.monitor import Monitor
from depot.daemon.reconcile import prune_archived_workspaces, reconcile
from depot.daemon.store import Chat, Store, Workspace
from depot.ports import allocate_port
from depot.project_registry import (
    AddProjectInput,
    ProjectRegistryError,
    ProjectRegistryService,
    project_data,
)
from depot.providers import default_provider_registry
from depot.workspace.errors import WorkspaceError
from depot.workspace.identity import WorkspaceIdentityResolver
from depot.workspace.models import HistoryEntry, Orientation, ValidationIssue, WorkspaceMap
from depot.workspace.service import WorkspaceService

SERVER_OPTIONS = (("window-size", "latest"), ("aggressive-resize", "on"))
SETUP_LOG_LIMIT = 256 * 1024
PROJECT_ERROR_STATUS = {
    "invalid_project_name": 400,
    "repository_invalid": 400,
    "worktree_root_invalid": 400,
    "destination_exists": 409,
    "project_exists": 409,
    "clone_failed": 502,
    "github_cli_unavailable": 503,
}


DEFAULT_WEB_DIST = Path(__file__).resolve().parents[3] / "web" / "dist"


class LaunchRequest(BaseModel):
    project: str
    workspace: str
    profile: str
    # Bounded: the prompt is seeded into a shell arg (arg mode) or typed into a
    # live session later (send_keys, task 06) — neither wants an unbounded blob.
    prompt: str = Field(default="", max_length=16384)


class CreateWorkspaceRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    project: str
    branch: str = Field(max_length=255)
    title: str = Field(min_length=1, max_length=256)
    objective: str = Field(min_length=1, max_length=4096)
    base: str = Field(default="origin/main", min_length=1, max_length=255)


class InitializeWorkspaceRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str = Field(min_length=1, max_length=256)
    objective: str = Field(min_length=1, max_length=4096)


class WorkspaceCheckpointRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    expected_updated_at: str = Field(min_length=1)
    progress: str = Field(min_length=1)
    current_position: str | None = None
    next_milestone: str | None = None
    blockers: tuple[str, ...] | None = None
    related: tuple[str, ...] = ()


class PrRequest(BaseModel):
    title: str = Field(default="", max_length=256)
    body: str = Field(default="", max_length=16384)


class WorkspaceValidationProjection(BaseModel):
    valid: bool
    issues: tuple[ValidationIssue, ...]


class WorkspaceMemoryProjection(BaseModel):
    map: Orientation
    validation: WorkspaceValidationProjection
    history: tuple[HistoryEntry, ...]


class SetupRunProjection(BaseModel):
    id: str
    workspace_id: str
    command: str
    status: str
    started_at: str | None
    finished_at: str | None
    exit_code: int | None


class WorkspaceSetupProjection(BaseModel):
    configured: bool
    run: SetupRunProjection | None
    log: str
    truncated: bool


def create_app(
    env: DaemonEnv, projects_path: Path | None = None, web_dist: Path | None = None
) -> FastAPI:
    registry_path = projects_path or env.config_path
    dist = web_dist or DEFAULT_WEB_DIST
    bus = EventBus()
    providers = default_provider_registry()

    def store() -> Store:
        return Store(env.state_dir / "depot.db")

    def workspace_service() -> WorkspaceService:
        return WorkspaceService(
            state_dir=env.state_dir,
            clock=lambda: datetime.now(timezone.utc),
            id_factory=lambda: str(uuid.uuid4()),
        )

    # Per-(project, workspace) mutex on the loop thread. Serializes create/archive/unarchive/
    # trash AND chat-launch for the same target, so a launch can't slip a session past trash's
    # guarded-kill and then be hidden from reconcile by its own tombstone.
    workspace_locks: dict[tuple[str, str], asyncio.Lock] = {}

    def workspace_lock(project: str, workspace: str) -> asyncio.Lock:
        lock = workspace_locks.get((project, workspace))
        if lock is None:
            lock = asyncio.Lock()
            workspace_locks[(project, workspace)] = lock
        return lock

    # Per-project mutex so the single_instance check-and-create is atomic: two near-simultaneous
    # starts in one project can't both pass the "no other instance" test and race a second session.
    dev_start_locks: dict[str, asyncio.Lock] = {}

    def dev_start_lock(project: str) -> asyncio.Lock:
        lock = dev_start_locks.get(project)
        if lock is None:
            lock = asyncio.Lock()
            dev_start_locks[project] = lock
        return lock

    background: set[asyncio.Task[None]] = set()

    def spawn(coro: Coroutine[object, object, None]) -> None:
        task = asyncio.create_task(coro)
        background.add(task)
        task.add_done_callback(background.discard)

    def project_or_404(name: str) -> Project:
        project = next((p for p in load_projects(registry_path) if p.name == name), None)
        if project is None:
            raise HTTPException(404, f"unknown project {name!r}")
        return project

    def worktree_or_404(project: Project, workspace: str) -> worktrees.Worktree:
        wt = next((w for w in worktrees.discover(project) if w.name == workspace), None)
        if wt is None:
            raise HTTPException(404, f"unknown workspace {workspace!r}")
        return wt

    def require_workspace_identity(
        project: Project,
        worktree: worktrees.Worktree,
        *,
        now: str | None = None,
    ) -> tuple[Store, Workspace, str]:
        manifest = store()
        registered_at = now or datetime.now(timezone.utc).isoformat()
        identity = WorkspaceIdentityResolver(manifest).ensure(
            root=worktree.path,
            project=project.name,
            name=worktree.name,
            registered_at=registered_at,
        )
        if not identity.ready:
            raise HTTPException(
                409,
                detail={
                    "code": "workspace_identity_not_ready",
                    "status": identity.status,
                    "memory_id": identity.memory_id,
                    "registry_id": identity.registry_id,
                    "message": identity.error,
                },
            )
        registration = manifest.workspace_for_pair(project.name, worktree.name)
        assert registration is not None
        return manifest, registration, registered_at

    def kill_workspace_sessions(chats: list[Chat]) -> None:
        # Guarded kill: only a session provably this chat's (tag match) is destroyed — mirror close.
        for chat in chats:
            tag = tmux.get_session_option(env.socket, chat.tmux_session, "@depot_chat_id")
            if tag != chat.id:
                continue
            tmux.kill_session(env.socket, chat.tmux_session)
            # A tombstone hides the chat from every read INCLUDING reconcile, so it must never
            # follow a kill that didn't take — that would strand a live, unrecoverable session.
            if tmux.get_session_option(env.socket, chat.tmux_session, "@depot_chat_id") == chat.id:
                raise HTTPException(
                    500, f"failed to kill session {chat.tmux_session!r} — aborted before tombstone"
                )

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        env.state_dir.mkdir(parents=True, exist_ok=True)
        tmux.ensure_server(env.socket)
        for option, value in SERVER_OPTIONS:
            tmux.set_global_option(env.socket, option, value)
        reconcile(store(), env.socket)
        if store().archived_workspaces():
            # GC only when there is something to prune — avoids discovering every
            # worktree on every boot for the common (nothing-archived) case.
            try:
                projects = load_projects(registry_path)
            except FileNotFoundError:
                projects = []
            live_pairs = {(p.name, wt.name) for p in projects for wt in worktrees.discover(p)}
            prune_archived_workspaces(store(), live_pairs)
        monitor_task = asyncio.create_task(Monitor(env, registry_path).run(bus))
        try:
            yield
        finally:
            monitor_task.cancel()
            with suppress(asyncio.CancelledError):
                await monitor_task

    app = FastAPI(lifespan=lifespan)
    app.add_middleware(
        OriginHostGuard,
        allowed_origins=env.allowed_origins,
        allowed_hosts=env.allowed_hosts,
    )

    @app.get("/api/health")
    def health() -> dict[str, object]:
        return {
            "status": "ok",
            "env": env.name,
            "socket": env.socket,
            "port": env.port,
            "tmux_alive": tmux.server_alive(env.socket),
        }

    @app.get("/api/tree")
    def tree() -> dict[str, object]:
        sessions = tmux.session_chat_ids(env.socket)
        live_ids = {chat_id for chat_id in sessions.values() if chat_id}
        session_names = set(sessions)
        manifest = store()
        open_chats = manifest.open_chats()
        archived_pairs = manifest.archived_workspaces()
        states = {
            chat.id: (t[0] if (t := manifest.latest_transition(chat.id)) else "unknown")
            for chat in open_chats
        }
        registry = load_projects(registry_path)
        known_projects = {project.name for project in registry}
        # Adopted chats carry no project — surface them rather than dropping them.
        unassigned = [chat for chat in open_chats if chat.project not in known_projects]
        projects = []
        for project in registry:
            chats_by_workspace: dict[str, list[Chat]] = {}
            for chat in open_chats:
                if chat.project == project.name:
                    chats_by_workspace.setdefault(chat.workspace, []).append(chat)
            represented: set[str] = set()
            workspaces = []
            for wt in worktrees.discover(project):
                represented.add(wt.name)
                registration = manifest.workspace_for_pair(project.name, wt.name)
                setup = (
                    manifest.latest_setup_run(registration.id) if registration is not None else None
                )
                workspaces.append(
                    {
                        "name": wt.name,
                        "workspace_id": registration.id if registration else None,
                        "memory_initialized": (wt.path / ".workspace" / "workspace.md").is_file(),
                        "setup": asdict(setup) if setup else None,
                        "path": str(wt.path),
                        "branch": wt.branch,
                        "dirty": wt.dirty,
                        "ahead": wt.ahead,
                        "behind": wt.behind,
                        "missing": False,
                        "archived": (project.name, wt.name) in archived_pairs,
                        "chats": _chat_dicts(chats_by_workspace.pop(wt.name, []), live_ids, states),
                        "dev_server": dev_servers.dev_server_status(
                            env.socket, project.name, wt.name, session_names
                        ),
                    }
                )
            for name, chats in sorted(chats_by_workspace.items()):
                # Open chats whose worktree vanished must stay visible in the tree.
                represented.add(name)
                workspaces.append(
                    {
                        "name": name,
                        "path": None,
                        "branch": None,
                        "dirty": None,
                        "ahead": None,
                        "behind": None,
                        "missing": True,
                        "archived": (project.name, name) in archived_pairs,
                        "chats": _chat_dicts(chats, live_ids, states),
                        "dev_server": None,
                    }
                )
            for archived_project, archived_ws in sorted(archived_pairs):
                # An archived row with neither worktree nor open chat still renders a stub row
                # so unarchive stays reachable; boot reconcile GCs the genuinely-gone ones.
                if archived_project == project.name and archived_ws not in represented:
                    workspaces.append(
                        {
                            "name": archived_ws,
                            "path": None,
                            "branch": None,
                            "dirty": None,
                            "ahead": None,
                            "behind": None,
                            "missing": True,
                            "archived": True,
                            "chats": [],
                            "dev_server": None,
                        }
                    )
            projects.append(
                {
                    "name": project.name,
                    "repo": str(project.repo),
                    "dev": bool(project.dev_cmd),
                    "workspaces": workspaces,
                }
            )
        profiles = load_profiles(registry_path)
        profile_statuses = []
        for name, profile in sorted(profiles.items()):
            resolution = providers.resolve(profile)
            profile_statuses.append(
                {
                    "name": name,
                    "provider": profile.provider,
                    "agent": profile.agent,
                    "available": resolution.available,
                    "executable": str(resolution.executable) if resolution.executable else None,
                    "source": resolution.source,
                    "error": resolution.error,
                }
            )
        return {
            "projects": projects,
            "unassigned": _chat_dicts(unassigned, live_ids, states),
            # Agent profiles feed the chat picker; non-agent profiles are the Terminal affordance.
            "profiles": sorted(name for name, p in profiles.items() if p.agent),
            "terminal_profiles": sorted(name for name, p in profiles.items() if not p.agent),
            "profile_statuses": profile_statuses,
        }

    @app.post("/api/chats", status_code=201)
    async def launch(body: LaunchRequest) -> dict[str, object]:
        def blocking_launch() -> Chat:
            project = next(
                (p for p in load_projects(registry_path) if p.name == body.project), None
            )
            if project is None:
                raise HTTPException(404, f"unknown project {body.project!r}")
            profile = load_profiles(registry_path).get(body.profile)
            if profile is None:
                raise HTTPException(404, f"unknown profile {body.profile!r}")
            wt = next((w for w in worktrees.discover(project) if w.name == body.workspace), None)
            if wt is None:
                raise HTTPException(404, f"unknown workspace {body.workspace!r}")
            now = datetime.now(timezone.utc).isoformat()
            manifest, registration, _ = require_workspace_identity(project, wt, now=now)
            setup = manifest.latest_setup_run(registration.id)
            if setup is not None and setup.status != "succeeded":
                raise HTTPException(
                    409,
                    detail={
                        "code": "setup_not_ready",
                        "status": setup.status,
                        "setup_run_id": setup.id,
                    },
                )
            chat, error = launch_chat(
                manifest,
                env.socket,
                project=project.name,
                workspace=wt.name,
                workspace_path=str(wt.path),
                root_path=str(project.repo),
                depot_env=env.name,
                profile=profile,
                prompt=body.prompt.strip(),
                now=now,
                workspace_id=registration.id,
            )
            if chat is None:
                raise HTTPException(502, f"launch failed: {error}")
            return chat

        async with workspace_lock(body.project, body.workspace):
            chat = await asyncio.to_thread(blocking_launch)
        bus.publish({"type": "tree_changed"})
        return {**asdict(chat), "live": True, "state": "unknown"}

    @app.get("/api/workspaces/{project_name}/{workspace_name}/memory")
    def workspace_memory(project_name: str, workspace_name: str) -> WorkspaceMemoryProjection:
        project = project_or_404(project_name)
        worktree = worktree_or_404(project, workspace_name)
        service = workspace_service()
        try:
            orientation = service.orient(root=worktree.path)
            validation = service.validate(root=worktree.path)
        except WorkspaceError as error:
            raise HTTPException(
                409, detail={"code": error.code, "message": error.message}
            ) from error
        return WorkspaceMemoryProjection(
            map=orientation,
            validation=WorkspaceValidationProjection(
                valid=validation.valid,
                issues=validation.issues,
            ),
            history=service.history_list(root=worktree.path),
        )

    @app.post("/api/workspaces/{project_name}/{workspace_name}/memory", status_code=201)
    async def initialize_workspace_memory(
        project_name: str,
        workspace_name: str,
        body: InitializeWorkspaceRequest,
    ) -> dict[str, object]:
        def blocking() -> WorkspaceMap:
            project = project_or_404(project_name)
            worktree = worktree_or_404(project, workspace_name)
            manifest = store()
            service = WorkspaceService(
                state_dir=env.state_dir,
                clock=lambda: datetime.now(timezone.utc),
                id_factory=lambda: str(uuid.uuid4()),
                registry=manifest,
            )
            try:
                initialized = service.initialize(
                    root=worktree.path,
                    title=body.title,
                    objective=body.objective,
                )
                service.register(
                    root=worktree.path,
                    project=project.name,
                    name=worktree.name,
                )
            except WorkspaceError as error:
                raise HTTPException(
                    409,
                    detail={"code": error.code, "message": error.message},
                ) from error
            return initialized

        async with workspace_lock(project_name, workspace_name):
            initialized = await asyncio.to_thread(blocking)
        bus.publish({"type": "tree_changed"})
        return asdict(initialized)

    @app.post("/api/workspaces/{project_name}/{workspace_name}/checkpoints", status_code=201)
    async def create_workspace_checkpoint(
        project_name: str,
        workspace_name: str,
        body: WorkspaceCheckpointRequest,
    ) -> dict[str, object]:
        def blocking() -> dict[str, object]:
            project = project_or_404(project_name)
            worktree = worktree_or_404(project, workspace_name)
            require_workspace_identity(project, worktree)
            local_id = os.environ.get("DEPOT_USER_ID") or os.environ.get("USER") or "unknown"
            try:
                checkpoint = workspace_service().checkpoint(
                    root=worktree.path,
                    expected_updated_at=body.expected_updated_at,
                    author=f"human:{local_id}",
                    progress=body.progress,
                    current_position=body.current_position,
                    next_milestone=body.next_milestone,
                    blockers=body.blockers,
                    related=body.related,
                )
            except WorkspaceError as error:
                raise HTTPException(
                    409,
                    detail={"code": error.code, "message": error.message},
                ) from error
            return asdict(checkpoint)

        async with workspace_lock(project_name, workspace_name):
            checkpoint = await asyncio.to_thread(blocking)
        bus.publish({"type": "tree_changed"})
        return checkpoint

    @app.post("/api/chats/{chat_id}/close")
    async def close(chat_id: str) -> dict[str, bool]:
        def blocking_close() -> None:
            manifest = store()
            chat = manifest.get_chat(chat_id)
            if chat is None:
                raise HTTPException(404, f"unknown chat {chat_id!r}")
            # Kill only a session that is provably this chat's — a name collision
            # (adopted or hand-made session) must never be destroyed by mistake.
            tag = tmux.get_session_option(env.socket, chat.tmux_session, "@depot_chat_id")
            if tag == chat.id:
                tmux.kill_session(env.socket, chat.tmux_session)
            manifest.close_chat(chat.id, at=datetime.now(timezone.utc).isoformat())

        await asyncio.to_thread(blocking_close)
        bus.publish({"type": "tree_changed"})
        return {"ok": True}

    @app.post("/api/projects", status_code=201)
    async def add_project(body: AddProjectInput) -> dict[str, object]:
        def blocking() -> Project:
            service = ProjectRegistryService(config_path=registry_path, home=Path.home())
            try:
                return service.add(body)
            except ProjectRegistryError as error:
                raise HTTPException(
                    PROJECT_ERROR_STATUS.get(error.code, 400),
                    detail={"code": error.code, "message": str(error)},
                ) from error

        project = await asyncio.to_thread(blocking)
        bus.publish({"type": "tree_changed"})
        return project_data(project)

    @app.post("/api/workspaces", status_code=201)
    async def create_workspace(body: CreateWorkspaceRequest) -> dict[str, object]:
        # The worktree exists on disk before setup runs, so the request returns as soon as
        # `git worktree add` succeeds (that is the reliable, git-discovered signal); setup is
        # streamed best-effort afterward. Lock key is the derived dir segment = the workspace name.
        segment = body.branch.split("/")[-1]

        def resolve_and_validate() -> Project:
            # Off the loop, and BEFORE the lock, so a rejected branch never allocates a lock entry.
            project = project_or_404(body.project)
            ok, reason = worktrees.validate_branch_name(project.worktree_root, body.branch)
            if not ok:
                raise HTTPException(400, reason)
            return project

        project = await asyncio.to_thread(resolve_and_validate)

        def blocking() -> WorkspaceMap:
            if (project.worktree_root / segment).exists():
                raise HTTPException(409, f"workspace {segment!r} already exists")
            ok, message = worktrees.add_worktree(project, body.branch, base=body.base)
            if not ok:
                raise HTTPException(502, message)
            target = (project.worktree_root / segment).resolve()
            service = workspace_service()
            try:
                initialized = service.initialize(
                    root=target,
                    title=body.title,
                    objective=body.objective,
                )
            except WorkspaceError as error:
                raise HTTPException(
                    500, detail={"code": error.code, "message": error.message}
                ) from error
            manifest = store()
            manifest.ensure_workspace(
                workspace_id=initialized.workspace_id,
                project=project.name,
                name=segment,
                repo_path=str(project.repo.resolve()),
                worktree_path=str(target),
                registered_at=initialized.created_at,
                initialized_at=initialized.created_at,
            )
            manifest.unarchive_workspace(project.name, segment)
            return initialized

        async with workspace_lock(project.name, segment):
            initialized = await asyncio.to_thread(blocking)
        bus.publish({"type": "tree_changed"})
        if project.setup_cmd:
            spawn(
                _stream_setup(
                    bus,
                    project,
                    segment,
                    store=store(),
                    workspace_id=initialized.workspace_id,
                    state_dir=env.state_dir,
                )
            )
        return {
            "name": segment,
            "path": str(project.worktree_root / segment),
            "branch": body.branch,
            "workspace_id": initialized.workspace_id,
        }

    @app.post(
        "/api/workspaces/{project_name}/{workspace_name}/setup/retry",
        status_code=202,
    )
    async def retry_workspace_setup(project_name: str, workspace_name: str) -> dict[str, object]:
        def reserve() -> tuple[Project, str]:
            project = project_or_404(project_name)
            wt = worktree_or_404(project, workspace_name)
            if not project.setup_cmd:
                raise HTTPException(
                    409,
                    detail={
                        "code": "setup_not_configured",
                        "message": "this project has no setup command",
                    },
                )
            now = datetime.now(timezone.utc).isoformat()
            manifest, registration, _ = require_workspace_identity(project, wt, now=now)
            latest = manifest.latest_setup_run(registration.id)
            if latest is not None and latest.status == "running":
                raise HTTPException(
                    409,
                    detail={
                        "code": "setup_already_running",
                        "setup_run_id": latest.id,
                    },
                )
            run_id = str(uuid.uuid4())
            log_path = env.state_dir / "setup" / registration.id / f"{run_id}.log"
            manifest.start_setup_run(
                run_id=run_id,
                workspace_id=registration.id,
                command=project.setup_cmd,
                log_path=str(log_path),
                started_at=now,
            )
            return project, run_id

        async with workspace_lock(project_name, workspace_name):
            project, run_id = await asyncio.to_thread(reserve)
            registration = store().workspace_for_pair(project_name, workspace_name)
            assert registration is not None
            spawn(
                _stream_setup(
                    bus,
                    project,
                    workspace_name,
                    store=store(),
                    workspace_id=registration.id,
                    state_dir=env.state_dir,
                    run_id=run_id,
                    setup_started=True,
                )
            )
        bus.publish({"type": "tree_changed"})
        return {"setup_run_id": run_id, "status": "running"}

    @app.get("/api/workspaces/{project_name}/{workspace_name}/setup")
    async def workspace_setup(
        project_name: str,
        workspace_name: str,
    ) -> WorkspaceSetupProjection:
        def blocking() -> WorkspaceSetupProjection:
            project = project_or_404(project_name)
            worktree_or_404(project, workspace_name)
            manifest = store()
            registration = manifest.workspace_for_pair(project_name, workspace_name)
            run = manifest.latest_setup_run(registration.id) if registration is not None else None
            if run is None:
                return WorkspaceSetupProjection(
                    configured=bool(project.setup_cmd),
                    run=None,
                    log="",
                    truncated=False,
                )
            log_path = Path(run.log_path).resolve()
            allowed = (env.state_dir / "setup" / run.workspace_id).resolve()
            if not log_path.is_relative_to(allowed):
                raise HTTPException(
                    409,
                    detail={
                        "code": "setup_log_invalid",
                        "message": "setup log path is outside the managed state directory",
                    },
                )
            log = ""
            truncated = False
            if log_path.is_file():
                size = log_path.stat().st_size
                truncated = size > SETUP_LOG_LIMIT
                with log_path.open("rb") as stream:
                    if truncated:
                        stream.seek(-SETUP_LOG_LIMIT, 2)
                    log = stream.read().decode("utf-8", errors="replace")
            return WorkspaceSetupProjection(
                configured=bool(project.setup_cmd),
                run=SetupRunProjection(
                    id=run.id,
                    workspace_id=run.workspace_id,
                    command=run.command,
                    status=run.status,
                    started_at=run.started_at,
                    finished_at=run.finished_at,
                    exit_code=run.exit_code,
                ),
                log=log,
                truncated=truncated,
            )

        return await asyncio.to_thread(blocking)

    @app.post("/api/workspaces/{project}/{workspace}/archive")
    async def archive_workspace(project: str, workspace: str) -> dict[str, bool]:
        def blocking() -> None:
            proj = project_or_404(project)
            wt = next((item for item in worktrees.discover(proj) if item.name == workspace), None)
            manifest = store()
            if wt is not None:
                manifest, _, _ = require_workspace_identity(proj, wt)
            manifest.archive_workspace(
                project, workspace, at=datetime.now(timezone.utc).isoformat()
            )

        async with workspace_lock(project, workspace):
            await asyncio.to_thread(blocking)
        bus.publish({"type": "tree_changed"})
        return {"ok": True}

    @app.post("/api/workspaces/{project}/{workspace}/unarchive")
    async def unarchive_workspace(project: str, workspace: str) -> dict[str, bool]:
        def blocking() -> None:
            proj = project_or_404(project)
            wt = next((item for item in worktrees.discover(proj) if item.name == workspace), None)
            manifest = store()
            if wt is not None:
                manifest, _, _ = require_workspace_identity(proj, wt)
            manifest.unarchive_workspace(project, workspace)

        async with workspace_lock(project, workspace):
            await asyncio.to_thread(blocking)
        bus.publish({"type": "tree_changed"})
        return {"ok": True}

    @app.post("/api/workspaces/{project}/{workspace}/trash")
    async def trash_workspace(project: str, workspace: str) -> dict[str, bool]:
        def blocking() -> None:
            proj = project_or_404(project)
            manifest = store()
            now = datetime.now(timezone.utc).isoformat()
            wt = next((w for w in worktrees.discover(proj) if w.name == workspace), None)
            if wt is None:
                # missing:true — the worktree is already gone; only chats linger. Chat-only cleanup.
                chats = manifest.chats_for(project, workspace)
                if not chats:
                    raise HTTPException(404, f"unknown workspace {workspace!r}")
                kill_workspace_sessions(chats)
                manifest.trash_workspace_chats(project, workspace, at=now)
                return
            manifest, _, _ = require_workspace_identity(proj, wt, now=now)
            dev = tmux.dev_session_name(proj.name, wt.name)
            if tmux.dev_session_live(env.socket, proj.name, wt.name):
                raise HTTPException(409, f"dev server {dev!r} is running — stop it before trashing")
            ok, message = worktrees.run_archive_hook(proj, wt)
            if not ok:
                raise HTTPException(502, f"trash aborted: {message}")
            # TOCTOU: a dev session may start during archive_cmd (up to 120s), and dev-session
            # creation is NOT under this lock (task 08 owns it) — re-scan right before the --force.
            if tmux.dev_session_live(env.socket, proj.name, wt.name):
                raise HTTPException(409, f"dev server {dev!r} started during archive — aborted")
            ok, message = worktrees.force_remove_worktree(proj, wt)
            if not ok:
                raise HTTPException(502, f"trash aborted: {message}")
            # Kill sessions (verified) BEFORE tombstoning: a tombstone must never hide a live session.
            kill_workspace_sessions(manifest.chats_for(project, workspace))
            manifest.trash_workspace_chats(project, workspace, at=now)

        async with workspace_lock(project, workspace):
            await asyncio.to_thread(blocking)
        bus.publish({"type": "tree_changed"})
        return {"ok": True}

    @app.post("/api/workspaces/{project}/{workspace}/pr")
    async def create_workspace_pr(project: str, workspace: str, body: PrRequest) -> dict[str, str]:
        if not body.title.strip():
            raise HTTPException(400, "a PR title is required")

        def blocking() -> str:
            proj = project_or_404(project)
            wt = worktree_or_404(proj, workspace)
            require_workspace_identity(proj, wt)
            ok, message = pr_status.create_pr(wt.path, body.title, body.body)
            if not ok:
                raise HTTPException(502, message)
            return message

        result = await asyncio.to_thread(blocking)
        bus.publish({"type": "tree_changed"})
        return {"pr": result}

    @app.get("/api/workspaces/{project}/{workspace}/pr")
    async def workspace_pr_status(project: str, workspace: str) -> dict[str, str]:
        def blocking() -> str:
            proj = project_or_404(project)
            wt = worktree_or_404(proj, workspace)
            return pr_status.pr_status(wt.path)

        return {"status": await asyncio.to_thread(blocking)}

    @app.get("/api/workspaces/{project}/{workspace}/diff")
    async def workspace_diff(project: str, workspace: str) -> dict[str, object]:
        def blocking() -> dict[str, object]:
            proj = project_or_404(project)
            wt = worktree_or_404(proj, workspace)
            return asdict(diff.worktree_diff(wt.path))

        return await asyncio.to_thread(blocking)

    @app.get("/api/workspaces/{project}/{workspace}/file")
    async def workspace_file(
        project: str, workspace: str, path: str = Query(max_length=4096)
    ) -> dict[str, object]:
        # GET is a safe method (no Origin required); path confinement is the whole hotspot here.
        def blocking() -> dict[str, object]:
            proj = project_or_404(project)
            wt = worktree_or_404(proj, workspace)
            try:
                artifact = artifacts.read_artifact(wt.path, path)
            except confine.PathEscape:
                raise HTTPException(400, "path escapes the worktree root")
            except FileNotFoundError:
                raise HTTPException(404, "file not found")
            except artifacts.TooLarge:
                raise HTTPException(413, "file too large to display")
            except artifacts.Unrenderable:
                raise HTTPException(415, "binary file is not renderable")
            return asdict(artifact)

        return await asyncio.to_thread(blocking)

    @app.post("/api/dev-servers/{project}/{workspace}/start", status_code=201)
    async def start_dev_server(project: str, workspace: str) -> dict[str, object]:
        def blocking() -> dict[str, object]:
            proj = project_or_404(project)
            wt = worktree_or_404(proj, workspace)
            if not proj.dev_cmd:
                raise HTTPException(400, f"{proj.name!r} has no dev_cmd configured")
            require_workspace_identity(proj, wt)
            # The reserved name occupied (running OR a crashed remain-on-exit pane) blocks a
            # duplicate start — stop clears it first.
            if tmux.dev_session_live(env.socket, proj.name, wt.name):
                raise HTTPException(409, {"reason": "already_running", "workspace": wt.name})
            if proj.single_instance:
                others = [
                    ws
                    for ws in dev_servers.project_dev_workspaces(env.socket, proj.name)
                    if ws != wt.name
                ]
                if others:
                    raise HTTPException(
                        409, {"reason": "single_instance", "running_workspace": others[0]}
                    )
            port = allocate_port(proj.name, wt.name, taken=dev_servers.all_dev_ports(env.socket))
            ok, result = dev_servers.start_dev_server(
                env.socket,
                project=proj,
                workspace=wt.name,
                workspace_path=str(wt.path),
                port=port,
            )
            if not ok:
                raise HTTPException(502, f"dev server start failed: {result}")
            return {"session": result, "port": port, "state": "running"}

        async with dev_start_lock(project):
            result = await asyncio.to_thread(blocking)
        bus.publish({"type": "tree_changed"})
        return result

    @app.post("/api/dev-servers/{project}/{workspace}/stop")
    async def stop_dev_server(project: str, workspace: str) -> dict[str, bool]:
        def blocking() -> None:
            project_or_404(project)
            session = tmux.dev_session_name(project, workspace)
            # Guarded kill (mirrors kill_workspace_sessions / dev_server_status): destroy the
            # reserved name only when it is provably ours (@depot_dev-tagged). An untagged
            # collision is never force-killed out from under whoever owns it.
            if tmux.get_session_option(env.socket, session, tmux.DEV_TAG) is not None:
                tmux.kill_session(env.socket, session)

        await asyncio.to_thread(blocking)
        bus.publish({"type": "tree_changed"})
        return {"ok": True}

    @app.post("/api/refresh")
    async def refresh() -> dict[str, bool]:
        # async so publish touches the subscribers' asyncio queues on the loop
        # thread — a sync handler would run in the threadpool.
        bus.publish({"type": "tree_changed"})
        return {"ok": True}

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
        await asyncio.to_thread(tmux.new_viewer_session, env.socket, viewer, target)
        # The other end is xterm.js, whatever this process's own TERM says.
        bridge = PtyBridge(
            ["tmux", "-L", env.socket, "attach", "-t", viewer],
            env={**os.environ, "TERM": "xterm-256color"},
        )
        try:
            # Re-check the tag: the validated target could have been killed and
            # recreated untagged between validation and the grouping above.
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

        @app.get("/dev/term.html")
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

        # SPA fallback for the ntfy deep link (06 pushes https://{ts_host}/chat/{id}). StaticFiles
        # has no fallback, so a cold navigation to /chat/<id> would 404 — serve the shell and let
        # the app read the path. Returns a constant file, so chat_id never touches the filesystem.
        @app.get("/chat/{chat_id}")
        def chat_deeplink(chat_id: str) -> FileResponse:
            return FileResponse(index_html, headers=no_cache)

        # Mounted last so /api and /ws routes always win.
        app.mount("/", StaticFiles(directory=dist, html=True), name="web")

    return app


def _viewable(socket: str, target: str) -> bool:
    # Hotspot: this WS types keystrokes into the target — only sessions Depot
    # tagged (@depot_chat_id chats, @depot_dev dev servers) may ever be attached.
    tags = tmux.session_chat_ids(socket)
    if target not in tags:
        return False
    if tags[target] is not None:
        return True
    return tmux.get_session_option(socket, target, "@depot_dev") is not None


async def _pump_events(queue: asyncio.Queue[str], ws: WebSocket) -> None:
    try:
        while True:
            await ws.send_text(await queue.get())
    except Exception as exc:  # client gone mid-send is routine; log the rest
        if not isinstance(exc, (WebSocketDisconnect, RuntimeError)):
            logging.getLogger(__name__).warning("event pump_events failed: %r", exc)


async def _arm_destroy_unattached(socket: str, viewer: str, bridge: PtyBridge) -> bool:
    # Setting destroy-unattached before our pty client attaches would reap the
    # viewer instantly, so wait for the attach to land first — and if it never
    # does (dead child, timeout), fail the connection instead of arming anyway.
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
    except Exception as exc:  # client gone mid-send is routine; log the rest
        if not isinstance(exc, (WebSocketDisconnect, RuntimeError)):
            logging.getLogger(__name__).warning("term pump_output failed: %r", exc)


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
    except (ValueError, KeyError, TypeError):
        return
    if 1 <= cols <= 1000 and 1 <= rows <= 1000:
        bridge.resize(cols=cols, rows=rows)


async def _stream_setup(
    bus: EventBus,
    project: Project,
    workspace: str,
    *,
    store: Store | None = None,
    workspace_id: str | None = None,
    state_dir: Path | None = None,
    run_id: str | None = None,
    setup_started: bool = False,
) -> None:
    # Off-loop setup run driven ON the loop (servers.py idiom) so each line publishes as it
    # arrives. Frames ride the lossy events bus — advisory; the worktree already exists on disk.
    target = project.worktree_root / workspace
    name = project.name
    run_id = run_id or str(uuid.uuid4())
    log_stream = None
    if store is not None and workspace_id is not None and state_dir is not None:
        log_path = state_dir / "setup" / workspace_id / f"{run_id}.log"
        log_path.parent.mkdir(parents=True, exist_ok=True)
        log_stream = log_path.open("a", encoding="utf-8")
        if not setup_started:
            store.start_setup_run(
                run_id=run_id,
                workspace_id=workspace_id,
                command=project.setup_cmd or "",
                log_path=str(log_path),
                started_at=datetime.now(timezone.utc).isoformat(),
            )
    try:
        proc = await asyncio.create_subprocess_shell(
            project.setup_cmd or "",
            cwd=str(target),
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.STDOUT,
            env=worktrees.setup_env(project, workspace),
        )
        assert proc.stdout is not None
        async for raw in proc.stdout:
            decoded = raw.decode(errors="replace")
            if log_stream is not None:
                log_stream.write(decoded)
                log_stream.flush()
            line = decoded.rstrip()
            bus.publish(
                {"type": "setup_output", "project": name, "workspace": workspace, "line": line}
            )
        code = await proc.wait()
        kind = "setup_done" if code == 0 else "setup_failed"
        if store is not None:
            store.finish_setup_run(
                run_id,
                status="succeeded" if code == 0 else "failed",
                finished_at=datetime.now(timezone.utc).isoformat(),
                exit_code=code,
            )
        bus.publish({"type": kind, "project": name, "workspace": workspace, "code": code})
    except Exception as exc:
        logging.getLogger(__name__).warning(
            "setup stream for %s/%s failed: %r", name, workspace, exc
        )
        if store is not None:
            store.finish_setup_run(
                run_id,
                status="failed",
                finished_at=datetime.now(timezone.utc).isoformat(),
                exit_code=-1,
            )
        bus.publish({"type": "setup_failed", "project": name, "workspace": workspace, "code": -1})
    finally:
        if log_stream is not None:
            log_stream.close()
        bus.publish({"type": "tree_changed"})


def _chat_dicts(
    chats: list[Chat], live_ids: set[str], states: dict[str, str]
) -> list[dict[str, object]]:
    return [
        {**asdict(chat), "live": chat.id in live_ids, "state": states.get(chat.id, "unknown")}
        for chat in chats
    ]


def create_default_app() -> FastAPI:
    # uvicorn --reload factory entrypoint; env still resolves only via resolve_env
    return create_app(resolve_env(os.environ))
