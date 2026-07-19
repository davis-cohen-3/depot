import io
import json
import os
import subprocess
from pathlib import Path

from depot.config import Profile
from depot.cli import run
from depot.doctor import (
    DaemonDiagnostic,
    ToolDiagnostic,
    inspect_daemon,
    inspect_installation,
    inspect_providers,
    inspect_tailscale,
)
from depot.providers import ProviderAdapter, ProviderRegistry


def test_provider_diagnostics_report_available_and_missing_profiles(tmp_path: Path) -> None:
    executable = tmp_path / "agent"
    executable.write_text("#!/bin/sh\n")
    executable.chmod(0o755)
    registry = ProviderRegistry(
        adapters=(
            ProviderAdapter(
                name="native",
                command_names=("native",),
                application_paths=(executable,),
                launch_template="{executable}",
            ),
            ProviderAdapter(
                name="missing",
                command_names=("missing",),
                application_paths=(),
                launch_template="{executable}",
            ),
        ),
        which=lambda _: None,
    )
    profiles = {
        "ready": Profile(name="ready", provider="native", launch="auto"),
        "offline": Profile(name="offline", provider="missing", launch="auto"),
    }

    diagnostics = inspect_providers(profiles, registry)

    assert [item.name for item in diagnostics] == ["offline", "ready"]
    assert diagnostics[0].available is False
    assert diagnostics[0].error == "no executable found for provider 'missing'"
    assert diagnostics[1].available is True
    assert diagnostics[1].executable == str(executable)
    assert diagnostics[1].source == "application"


def test_doctor_cli_emits_provider_report_as_json(tmp_path: Path) -> None:
    config = tmp_path / "projects.yaml"
    config.write_text("profiles:\n  local:\n    launch: /bin/sh\n    agent: false\nprojects: {}\n")
    stdout = io.StringIO()
    stderr = io.StringIO()

    exit_code = run(
        ["doctor", "--config", str(config), "--json"],
        environ={"DEPOT_STATE_DIR": str(tmp_path / "state")},
        stdin=io.StringIO(),
        stdout=stdout,
        stderr=stderr,
    )

    payload = json.loads(stdout.getvalue())
    assert exit_code == 0
    assert stderr.getvalue() == ""
    assert payload["ok"] is True
    assert payload["data"]["config_path"] == str(config)
    assert payload["data"]["config_exists"] is True
    assert payload["data"]["providers"] == [
        {
            "name": "local",
            "provider": None,
            "available": True,
            "executable": "/bin/sh",
            "source": "explicit",
            "error": None,
        }
    ]


def test_installed_depot_dispatches_doctor(tmp_path: Path) -> None:
    config = tmp_path / "projects.yaml"
    config.write_text("profiles: {}\nprojects: {}\n")

    result = subprocess.run(
        ["uv", "run", "depot", "doctor", "--config", str(config), "--json"],
        capture_output=True,
        text=True,
        timeout=5,
        env={**os.environ, "DEPOT_STATE_DIR": str(tmp_path / "state")},
    )

    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout)["data"]["providers"] == []


def test_tailscale_diagnostic_discovers_standalone_app(tmp_path: Path) -> None:
    executable = tmp_path / "Tailscale.app" / "Contents" / "MacOS" / "Tailscale"
    executable.parent.mkdir(parents=True)
    executable.write_text("#!/bin/sh\n")
    executable.chmod(0o755)

    diagnostic = inspect_tailscale(app_path=executable, which=lambda _: None)

    assert diagnostic.available is True
    assert diagnostic.executable == str(executable)
    assert diagnostic.source == "application"


def test_tailscale_diagnostic_reports_connection_and_private_serve(tmp_path: Path) -> None:
    executable = tmp_path / "tailscale"
    executable.write_text("#!/bin/sh\n")
    executable.chmod(0o755)

    def runner(command, **kwargs):
        if command[1:3] == ["status", "--json"]:
            stdout = json.dumps(
                {
                    "BackendState": "Running",
                    "Self": {"DNSName": "mac.tail1234.ts.net."},
                }
            )
        else:
            stdout = json.dumps(
                {
                    "AllowFunnel": {},
                    "Web": {"mac.tail1234.ts.net:443": {"Handlers": {}}},
                }
            )
        return subprocess.CompletedProcess(command, 0, stdout=stdout, stderr="")

    diagnostic = inspect_tailscale(
        app_path=executable,
        which=lambda _: None,
        runner=runner,
    )

    assert diagnostic.state == "Running"
    assert diagnostic.dns_name == "mac.tail1234.ts.net"
    assert diagnostic.serve_url == "https://mac.tail1234.ts.net/"
    assert diagnostic.funnel is False
    assert diagnostic.error is None


def test_installation_report_includes_tailscale_diagnostic(tmp_path: Path) -> None:
    config = tmp_path / "projects.yaml"
    config.write_text("profiles: {}\nprojects: {}\n")
    tailscale = ToolDiagnostic(
        available=True,
        executable="/app/Tailscale",
        source="application",
        error=None,
        state="Running",
        dns_name="mac.example.ts.net",
        serve_url="https://mac.example.ts.net/",
        funnel=False,
    )
    daemon = DaemonDiagnostic(
        reachable=True,
        url="http://127.0.0.1:33768",
        environment="prod",
        tmux_alive=True,
        error=None,
    )

    report = inspect_installation(
        config,
        ProviderRegistry(adapters=(), which=lambda _: None),
        tailscale=tailscale,
        daemon=daemon,
    )

    assert report.tailscale == tailscale
    assert report.daemon == daemon


def test_daemon_diagnostic_reports_health_projection() -> None:
    class Response:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return None

        def read(self):
            return json.dumps(
                {
                    "status": "ok",
                    "env": "prod",
                    "socket": "depot",
                    "port": 33768,
                    "tmux_alive": True,
                }
            ).encode()

    diagnostic = inspect_daemon(port=33768, opener=lambda *args, **kwargs: Response())

    assert diagnostic.reachable is True
    assert diagnostic.url == "http://127.0.0.1:33768"
    assert diagnostic.environment == "prod"
    assert diagnostic.tmux_alive is True
    assert diagnostic.error is None
