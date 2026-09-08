"""Small operational CLI: diagnostics, installation, and project registration."""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
from collections.abc import Callable, Mapping, Sequence
from dataclasses import asdict
from pathlib import Path
from typing import TextIO

from pydantic import ValidationError

from depot.config import DEFAULT_CONFIG_PATH
from depot.daemon.env import REMOTE_GATEWAY_PORT, resolve_env
from depot.doctor import DoctorReport, gateway_identity, inspect_installation
from depot.install import InstallResult, install_launch_agent
from depot.project_registry import (
    AddProjectInput,
    ProjectRegistryError,
    ProjectRegistryService,
    project_data,
)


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
    return parser


def _read_input(source: str, stdin: TextIO) -> object:
    text = stdin.read() if source == "-" else Path(source).read_text(encoding="utf-8")
    return json.loads(text)


def _write_error(args: argparse.Namespace, stderr: TextIO, code: str, message: str) -> int:
    payload = {"ok": False, "error": {"code": code, "message": message}}
    if args.json:
        stderr.write(json.dumps(payload) + "\n")
    else:
        stderr.write(f"{code}: {message}\n")
    return 1


def run(
    argv: Sequence[str],
    *,
    environ: Mapping[str, str],
    stdin: TextIO,
    stdout: TextIO,
    stderr: TextIO,
    installer: Callable[..., InstallResult] = install_launch_agent,
    inspector: Callable[..., DoctorReport] = inspect_installation,
) -> int:
    parser = _parser()
    if not argv:
        stdout.write(parser.format_help())
        return 0
    args = parser.parse_args(argv)

    if args.surface == "doctor":
        env = resolve_env(environ)
        gateway_port = REMOTE_GATEWAY_PORT if env.name == "prod" else None
        home = Path(environ.get("HOME") or Path.home()).expanduser()
        ts_host, ts_owner_login = gateway_identity(environ, home)
        report = inspector(
            args.config,
            port=env.port,
            gateway_port=gateway_port,
            ts_host=ts_host,
            ts_owner_login=ts_owner_login,
        )
        data = {
            "config_path": report.config_path,
            "config_exists": report.config_exists,
            "projects": [project_data(project) for project in report.projects],
            "launchers": [asdict(launcher) for launcher in report.launchers],
            "tailscale": asdict(report.tailscale),
            "daemon": asdict(report.daemon),
            "gateway": asdict(report.gateway) if report.gateway else None,
            "faults": list(report.faults),
            "warnings": list(report.warnings),
        }
        if args.json:
            stdout.write(json.dumps({"ok": True, "data": data}) + "\n")
        else:
            stdout.write(
                f"Config: {report.config_path} ({'found' if report.config_exists else 'missing'})\n"
            )
            stdout.write(f"Projects: {len(report.projects)}\n")
            stdout.write(f"Launchers: {len(report.launchers)}\n")
            tailscale_status = report.tailscale.state or (
                "available" if report.tailscale.available else "unavailable"
            )
            stdout.write(f"Tailscale: {tailscale_status}\n")
            daemon_status = "ready" if report.daemon.reachable else "unavailable"
            stdout.write(f"Daemon: {daemon_status} ({report.daemon.url})\n")
            if report.gateway is not None:
                gateway_status = "ready" if report.gateway.reachable else "unavailable"
                stdout.write(f"Gateway: {gateway_status} ({report.gateway.url})\n")
            if report.faults:
                stdout.write("Faults:\n")
                for fault in report.faults:
                    stdout.write(f"  - {fault}\n")
            if report.warnings:
                stdout.write("Warnings:\n")
                for warning in report.warnings:
                    stdout.write(f"  - {warning}\n")
        return 1 if report.faults else 0

    if args.surface == "install":
        if not args.config.is_file():
            return _write_error(args, stderr, "config_missing", f"no Depot config at {args.config}")
        uv_command = str(args.uv) if args.uv else shutil.which("uv", path=environ.get("PATH"))
        if not uv_command:
            return _write_error(args, stderr, "uv_missing", "install uv before installing Depot")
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
            return _write_error(args, stderr, "install_failed", str(error))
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

    try:
        payload = AddProjectInput.model_validate(_read_input(args.input, stdin))
        service = ProjectRegistryService(
            config_path=args.config,
            home=Path(environ.get("HOME") or Path.home()).expanduser(),
        )
        added = service.add(payload)
    except ProjectRegistryError as error:
        return _write_error(args, stderr, error.code, str(error))
    except (OSError, json.JSONDecodeError, ValidationError) as error:
        return _write_error(args, stderr, "invalid_input", str(error))
    data = project_data(added)
    if args.json:
        stdout.write(json.dumps({"ok": True, "data": data}) + "\n")
    else:
        stdout.write(f"{added.name} ({added.repo})\n")
    return 0
