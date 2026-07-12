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
from typing import AsyncIterator

from datetime import datetime, timezone

from fastapi import FastAPI, HTTPException, WebSocket
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from starlette.websockets import WebSocketDisconnect

from depot import worktrees
from depot.config import DEFAULT_CONFIG_PATH, load_profiles, load_projects
from depot.daemon import tmux
from depot.daemon.bridge import PtyBridge
from depot.daemon.env import DaemonEnv, resolve_env
from depot.daemon.events import EventBus
from depot.daemon.launch import launch_chat
from depot.daemon.middleware import OriginHostGuard
from depot.daemon.monitor import Monitor
from depot.daemon.reconcile import reconcile
from depot.daemon.store import Chat, Store

SERVER_OPTIONS = (("window-size", "latest"), ("aggressive-resize", "on"))


DEFAULT_WEB_DIST = Path(__file__).resolve().parents[3] / "web" / "dist"


class LaunchRequest(BaseModel):
    project: str
    workspace: str
    profile: str
    # Bounded: the prompt is seeded into a shell arg (arg mode) or typed into a
    # live session later (send_keys, task 06) — neither wants an unbounded blob.
    prompt: str = Field(default="", max_length=16384)


def create_app(
    env: DaemonEnv, projects_path: Path | None = None, web_dist: Path | None = None
) -> FastAPI:
    registry_path = projects_path or DEFAULT_CONFIG_PATH
    dist = web_dist or DEFAULT_WEB_DIST
    bus = EventBus()

    def store() -> Store:
        return Store(env.state_dir / "depot.db")

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        env.state_dir.mkdir(parents=True, exist_ok=True)
        tmux.ensure_server(env.socket)
        for option, value in SERVER_OPTIONS:
            tmux.set_global_option(env.socket, option, value)
        reconcile(store(), env.socket)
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
        live_ids = {chat_id for chat_id in tmux.session_chat_ids(env.socket).values() if chat_id}
        manifest = store()
        open_chats = manifest.open_chats()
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
            workspaces = []
            for wt in worktrees.discover(project):
                workspaces.append(
                    {
                        "name": wt.name,
                        "path": str(wt.path),
                        "branch": wt.branch,
                        "dirty": wt.dirty,
                        "ahead": wt.ahead,
                        "behind": wt.behind,
                        "missing": False,
                        "chats": _chat_dicts(chats_by_workspace.pop(wt.name, []), live_ids, states),
                    }
                )
            for name, chats in sorted(chats_by_workspace.items()):
                # Open chats whose worktree vanished must stay visible in the tree.
                workspaces.append(
                    {
                        "name": name,
                        "path": None,
                        "branch": None,
                        "dirty": None,
                        "ahead": None,
                        "behind": None,
                        "missing": True,
                        "chats": _chat_dicts(chats, live_ids, states),
                    }
                )
            projects.append(
                {"name": project.name, "repo": str(project.repo), "workspaces": workspaces}
            )
        return {
            "projects": projects,
            "unassigned": _chat_dicts(unassigned, live_ids, states),
            "profiles": sorted(load_profiles(registry_path)),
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
            chat, error = launch_chat(
                store(),
                env.socket,
                project=project.name,
                workspace=wt.name,
                workspace_path=str(wt.path),
                root_path=str(project.repo),
                profile=profile,
                prompt=body.prompt.strip(),
                now=datetime.now(timezone.utc).isoformat(),
            )
            if chat is None:
                raise HTTPException(502, f"launch failed: {error}")
            return chat

        chat = await asyncio.to_thread(blocking_launch)
        bus.publish({"type": "tree_changed"})
        return {**asdict(chat), "live": True, "state": "unknown"}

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
    with suppress(Exception):
        while True:
            await ws.send_text(await queue.get())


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
