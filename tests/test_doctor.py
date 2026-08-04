from __future__ import annotations

import io
import json
import os
import subprocess
from pathlib import Path

from depot.cli import run
from depot.doctor import (
    DaemonDiagnostic,
    ToolDiagnostic,
    inspect_daemon,
    inspect_installation,
    inspect_tailscale,
)


def test_doctor_cli_reports_projects_and_launchers_without_provider_probing(tmp_path: Path) -> None:
    config = tmp_path / "projects.yaml"
    config.write_text("launchers:\n  shell:\n    launch: zsh\n    kind: terminal\nprojects: {}\n")
    stdout = io.StringIO()

    exit_code = run(
        ["doctor", "--config", str(config), "--json"],
        environ={"DEPOT_STATE_DIR": str(tmp_path / "state")},
        stdin=io.StringIO(),
        stdout=stdout,
        stderr=io.StringIO(),
    )

    payload = json.loads(stdout.getvalue())
    assert exit_code == 0
    assert payload["data"]["launchers"] == [
        {"name": "shell", "launch": "zsh", "provider": None, "kind": "terminal"}
    ]
    assert "providers" not in payload["data"]
    assert "workspaces" not in payload["data"]


def test_installed_depot_dispatches_operational_doctor(tmp_path: Path) -> None:
    config = tmp_path / "projects.yaml"
    config.write_text("launchers: {}\nprojects: {}\n")
    result = subprocess.run(
        ["uv", "run", "depot", "doctor", "--config", str(config), "--json"],
        capture_output=True,
        text=True,
        timeout=5,
        env={**os.environ, "DEPOT_STATE_DIR": str(tmp_path / "state")},
    )

    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout)["data"]["launchers"] == []


def test_tailscale_diagnostic_reports_private_serve(tmp_path: Path) -> None:
    executable = tmp_path / "tailscale"
    executable.write_text("#!/bin/sh\n")
    executable.chmod(0o755)

    def runner(command, **kwargs):
        if command[1:3] == ["status", "--json"]:
            stdout = json.dumps({"BackendState": "Running", "Self": {"DNSName": "mac.ts.net."}})
        else:
            stdout = json.dumps({"AllowFunnel": {}, "Web": {"mac.ts.net:443": {}}})
        return subprocess.CompletedProcess(command, 0, stdout=stdout, stderr="")

    diagnostic = inspect_tailscale(app_path=executable, which=lambda _: None, runner=runner)

    assert diagnostic.state == "Running"
    assert diagnostic.serve_url == "https://mac.ts.net/"
    assert diagnostic.funnel is False


def test_installation_report_keeps_remote_and_daemon_diagnostics(tmp_path: Path) -> None:
    config = tmp_path / "projects.yaml"
    config.write_text("launchers: {}\nprojects: {}\n")
    tailscale = ToolDiagnostic(True, "/app/Tailscale", "application", None, funnel=False)
    daemon = DaemonDiagnostic(True, "http://127.0.0.1:33768", "prod", True, None)

    report = inspect_installation(config, tailscale=tailscale, daemon=daemon)

    assert report.tailscale == tailscale
    assert report.daemon == daemon
    assert report.projects == ()
    assert report.launchers == ()


def test_daemon_diagnostic_reports_health_projection() -> None:
    class Response:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return None

        def read(self):
            return json.dumps({"status": "ok", "env": "prod", "tmux_alive": True}).encode()

    diagnostic = inspect_daemon(port=33768, opener=lambda *args, **kwargs: Response())

    assert diagnostic.reachable is True
    assert diagnostic.environment == "prod"
    assert diagnostic.tmux_alive is True
