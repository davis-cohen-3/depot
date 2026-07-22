from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import uuid
from collections.abc import Mapping, Sequence
from dataclasses import asdict
from datetime import datetime, timezone
from pathlib import Path
from typing import TextIO

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from depot.config import DEFAULT_CONFIG_PATH
from depot.daemon.env import resolve_env
from depot.daemon.store import Store
from depot.doctor import inspect_installation
from depot.install import install_launch_agent
from depot.project_registry import (
    AddProjectInput,
    ProjectRegistryError,
    ProjectRegistryService,
    project_data,
)
from depot.providers import default_provider_registry
from depot.workspace.errors import WorkspaceError
from depot.workspace.identity import WorkspaceIdentityResolver
from depot.workspace.models import ValidationReport
from depot.workspace.service import WorkspaceService


class InitInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str = Field(min_length=1)
    objective: str = Field(min_length=1)


class CheckpointInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    expected_updated_at: str = Field(min_length=1)
    progress: str = Field(min_length=1)
    current_position: str | None = None
    next_milestone: str | None = None
    blockers: tuple[str, ...] | None = None
    related: tuple[str, ...] = ()


class RegisterInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    project: str = Field(min_length=1)
    name: str = Field(min_length=1)


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="depot")
    commands = parser.add_subparsers(dest="surface", required=True)
    doctor = commands.add_parser("doctor")
    doctor.add_argument("--config", type=Path, default=DEFAULT_CONFIG_PATH)
    doctor.add_argument("--json", action="store_true")
    install = commands.add_parser("install")
    install.add_argument("--project-root", type=Path, required=True)
    install.add_argument("--uv", type=Path)
    install.add_argument("--config", type=Path, default=DEFAULT_CONFIG_PATH)
    install.add_argument("--json", action="store_true")
    project = commands.add_parser("project")
    project.add_argument("--config", type=Path, default=DEFAULT_CONFIG_PATH)
    project.add_argument("--json", action="store_true")
    project_commands = project.add_subparsers(dest="command", required=True)
    project_add = project_commands.add_parser("add")
    project_add.add_argument("--input", required=True)
    workspace = commands.add_parser("workspace")
    workspace.add_argument("--root", type=Path, default=Path.cwd())
    workspace.add_argument("--json", action="store_true")
    workspace_commands = workspace.add_subparsers(dest="command", required=True)
    initialize = workspace_commands.add_parser("init")
    initialize.add_argument("--input", required=True)
    register = workspace_commands.add_parser("register")
    register.add_argument("--input", required=True)
    repair = workspace_commands.add_parser("repair")
    repair.add_argument("--input", required=True)
    repair.add_argument("--apply", action="store_true")
    workspace_commands.add_parser("orient")
    workspace_commands.add_parser("validate")
    checkpoint = workspace_commands.add_parser("checkpoint")
    checkpoint.add_argument("--input", required=True)
    history = workspace_commands.add_parser("history")
    history_commands = history.add_subparsers(dest="history_command", required=True)
    history_list = history_commands.add_parser("list")
    history_list.add_argument(
        "--type", dest="record_type", choices=("checkpoint", "decision", "handoff")
    )
    history_list.add_argument("--limit", type=int, default=20)
    history_show = history_commands.add_parser("show")
    history_show.add_argument("record_id")
    return parser


def _read_input(source: str, stdin: TextIO) -> object:
    text = stdin.read() if source == "-" else Path(source).read_text(encoding="utf-8")
    return json.loads(text)


def _error_payload(error: WorkspaceError) -> dict[str, object]:
    return {
        "ok": False,
        "error": {
            "code": error.code,
            "message": error.message,
            "path": error.path,
            "details": error.details,
        },
    }


def run(
    argv: Sequence[str],
    *,
    environ: Mapping[str, str],
    stdin: TextIO,
    stdout: TextIO,
    stderr: TextIO,
    installer=install_launch_agent,
) -> int:
    parser = _parser()
    if not argv:
        stdout.write(parser.format_help())
        return 0
    args = parser.parse_args(argv)
    if args.surface == "doctor":
        doctor_env = resolve_env(environ)
        report = inspect_installation(
            args.config,
            default_provider_registry(),
            state_dir=doctor_env.state_dir,
            port=doctor_env.port,
        )
        data = asdict(report)
        if args.json:
            stdout.write(json.dumps({"ok": True, "data": data}) + "\n")
        else:
            stdout.write(f"Config: {report.config_path}\n")
            for provider in report.providers:
                status = "ready" if provider.available else "unavailable"
                detail = provider.executable or provider.error or "unknown"
                stdout.write(f"Provider {provider.name}: {status} ({detail})\n")
            tailscale_status = report.tailscale.state or (
                "available" if report.tailscale.available else "unavailable"
            )
            tailscale_detail = (
                report.tailscale.serve_url
                or report.tailscale.error
                or report.tailscale.executable
                or "unknown"
            )
            stdout.write(f"Tailscale: {tailscale_status} ({tailscale_detail})\n")
            daemon_status = "ready" if report.daemon.reachable else "unavailable"
            daemon_detail = report.daemon.error or report.daemon.url
            stdout.write(f"Daemon: {daemon_status} ({daemon_detail})\n")
            for workspace in report.workspaces:
                stdout.write(
                    f"Workspace {workspace.project}/{workspace.name}: {workspace.status} "
                    f"({workspace.error or workspace.path})\n"
                )
        return 0
    if args.surface == "install":
        if not args.config.is_file():
            stderr.write(f"config_missing: no Depot config at {args.config}\n")
            return 1
        uv_command = str(args.uv) if args.uv else shutil.which("uv", path=environ.get("PATH"))
        if not uv_command:
            stderr.write("uv_missing: install uv before installing Depot\n")
            return 1
        try:
            result = installer(
                project_root=args.project_root.resolve(),
                uv_path=Path(uv_command).absolute(),
                home=Path(environ.get("HOME") or Path.home()).expanduser(),
                path_value=environ.get("PATH") or os.defpath,
                uid=os.getuid(),
                config_path=args.config.resolve(),
            )
        except (OSError, ValueError, subprocess.CalledProcessError) as error:
            stderr.write(f"install_failed: {error}\n")
            return 1
        data = {
            "plist_path": str(result.plist_path),
            "action": result.action,
            "changed": result.changed,
        }
        if args.json:
            stdout.write(json.dumps({"ok": True, "data": data}) + "\n")
        else:
            stdout.write(
                f"Depot daemon {result.action} via {result.plist_path} "
                f"({'updated' if result.changed else 'unchanged'})\n"
            )
        return 0
    if args.surface == "project":
        try:
            payload = AddProjectInput.model_validate(_read_input(args.input, stdin))
            project_service = ProjectRegistryService(
                config_path=args.config,
                home=Path(environ.get("HOME") or Path.home()).expanduser(),
            )
            result = project_service.add(payload)
        except ProjectRegistryError as error:
            data = {"ok": False, "error": {"code": error.code, "message": str(error)}}
            if args.json:
                stderr.write(json.dumps(data) + "\n")
            else:
                stderr.write(f"{error.code}: {error}\n")
            return 1
        except (OSError, json.JSONDecodeError, ValidationError) as error:
            data = {"ok": False, "error": {"code": "invalid_input", "message": str(error)}}
            if args.json:
                stderr.write(json.dumps(data) + "\n")
            else:
                stderr.write(f"invalid_input: {error}\n")
            return 1
        data = project_data(result)
        if args.json:
            stdout.write(json.dumps({"ok": True, "data": data}) + "\n")
        else:
            stdout.write(f"{result.name} ({result.repo})\n")
        return 0
    env = resolve_env(environ)
    registry = None
    chat_id = environ.get("DEPOT_CHAT_ID")
    if args.command in {"init", "register", "repair"} or (args.command == "checkpoint" and chat_id):
        env.state_dir.mkdir(parents=True, exist_ok=True)
        registry = Store(env.state_dir / "depot.db")
    service = WorkspaceService(
        state_dir=env.state_dir,
        clock=lambda: datetime.now(timezone.utc),
        id_factory=lambda: str(uuid.uuid4()),
        registry=registry,
    )
    try:
        if args.command == "init":
            payload = InitInput.model_validate(_read_input(args.input, stdin))
            result = service.initialize(
                root=args.root,
                title=payload.title,
                objective=payload.objective,
            )
        elif args.command == "register":
            payload = RegisterInput.model_validate(_read_input(args.input, stdin))
            result = service.register(
                root=args.root,
                project=payload.project,
                name=payload.name,
            )
        elif args.command == "repair":
            payload = RegisterInput.model_validate(_read_input(args.input, stdin))
            assert registry is not None
            result = WorkspaceIdentityResolver(registry).repair(
                root=args.root,
                project=payload.project,
                name=payload.name,
                applied_at=datetime.now(timezone.utc).isoformat(),
                apply=args.apply,
            )
            if args.apply and not result.applied:
                raise WorkspaceError(
                    "workspace_repair_blocked",
                    "workspace identity repair is not safe to apply",
                    details={"blockers": list(result.blockers)},
                )
        elif args.command == "checkpoint":
            payload = CheckpointInput.model_validate(_read_input(args.input, stdin))
            if chat_id:
                actor_workspace_id = environ.get("DEPOT_WORKSPACE_ID")
                if not actor_workspace_id:
                    raise WorkspaceError(
                        "workspace_identity_missing",
                        "the calling Depot chat has no workspace identity",
                    )
                assert registry is not None
                WorkspaceIdentityResolver(registry).require_actor(
                    root=args.root,
                    workspace_id=actor_workspace_id,
                    chat_id=chat_id,
                )
            local_id = environ.get("DEPOT_USER_ID") or environ.get("USER") or "unknown"
            author = f"chat:{chat_id}" if chat_id else f"human:{local_id}"
            result = service.checkpoint(
                root=args.root,
                expected_updated_at=payload.expected_updated_at,
                author=author,
                progress=payload.progress,
                current_position=payload.current_position,
                next_milestone=payload.next_milestone,
                blockers=payload.blockers,
                related=payload.related,
            )
        elif args.command == "orient":
            result = service.orient(root=args.root)
        elif args.command == "history" and args.history_command == "list":
            result = service.history_list(
                root=args.root,
                record_type=args.record_type,
                limit=args.limit,
            )
        elif args.command == "history":
            result = service.history_show(root=args.root, record_id=args.record_id)
        else:
            result = service.validate(root=args.root)
    except WorkspaceError as error:
        if args.json:
            stderr.write(json.dumps(_error_payload(error)) + "\n")
        else:
            stderr.write(f"{error.code}: {error.message}\n")
        return 1
    except (OSError, json.JSONDecodeError, ValidationError) as error:
        workspace_error = WorkspaceError("invalid_input", str(error))
        if args.json:
            stderr.write(json.dumps(_error_payload(workspace_error)) + "\n")
        else:
            stderr.write(f"{workspace_error.code}: {workspace_error.message}\n")
        return 1
    data = [asdict(item) for item in result] if isinstance(result, tuple) else asdict(result)
    if isinstance(result, ValidationReport):
        data["valid"] = result.valid
    if args.json:
        stdout.write(json.dumps({"ok": True, "data": data}) + "\n")
    elif isinstance(result, tuple):
        stdout.write(
            "".join(f"{item.created_at} {item.record_type} {item.record_id}\n" for item in result)
        )
    elif args.command == "history":
        stdout.write(result.content)
    elif args.command == "register":
        stdout.write(f"{result.project}/{result.name} ({result.workspace_id})\n")
    elif args.command == "repair":
        status = "applied" if result.applied else "preview"
        stdout.write(f"{status}: {result.action}\n")
    else:
        stdout.write(f"{result.title} ({result.workspace_id})\n")
    return 0
