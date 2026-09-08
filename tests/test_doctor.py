from __future__ import annotations

import io
import json
import os
import subprocess
from pathlib import Path

from depot.cli import run
from depot.install import render_launch_agent
from depot.doctor import (
    DaemonDiagnostic,
    gateway_identity,
    ToolDiagnostic,
    inspect_daemon,
    inspect_installation,
    inspect_tailscale,
)


def test_doctor_cli_reports_projects_and_launchers_without_provider_probing(tmp_path: Path) -> None:
    config = tmp_path / "projects.yaml"
    config.write_text("launchers:\n  shell:\n    launch: zsh\n    kind: terminal\nprojects: {}\n")
    stdout = io.StringIO()

    def inspector(config_path, *, port, gateway_port=None, ts_host=None, ts_owner_login=None):
        return inspect_installation(
            config_path,
            port=port,
            tailscale=HEALTHY_TAILSCALE,
            daemon=HEALTHY_DAEMON,
            which=_which,
        )

    exit_code = run(
        ["doctor", "--config", str(config), "--json"],
        environ={"DEPOT_STATE_DIR": str(tmp_path / "state")},
        stdin=io.StringIO(),
        stdout=stdout,
        stderr=io.StringIO(),
        inspector=inspector,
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
        timeout=15,
        env={**os.environ, "DEPOT_STATE_DIR": str(tmp_path / "state")},
    )

    # Zero launchers is now a deterministic fault, so the dispatch check rides on exit 1.
    assert result.returncode == 1, result.stderr
    data = json.loads(result.stdout)["data"]
    assert data["launchers"] == []
    assert any("no launchers" in fault for fault in data["faults"])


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


HEALTHY_TAILSCALE = ToolDiagnostic(
    True, "/usr/local/bin/tailscale", "path", None, state="Running", funnel=False
)
HEALTHY_DAEMON = DaemonDiagnostic(True, "http://127.0.0.1:33768", "prod", True, None)
HEALTHY_GATEWAY = DaemonDiagnostic(True, "http://127.0.0.1:33767", "prod", True, None)


def _which(command: str) -> str | None:
    return f"/usr/bin/{command}"


def test_profiles_only_registry_is_a_fault_carrying_migration_guidance(tmp_path: Path) -> None:
    config = tmp_path / "projects.yaml"
    config.write_text("profiles:\n  claude:\n    launch: claude {prompt}\nprojects: {}\n")

    report = inspect_installation(
        config, tailscale=HEALTHY_TAILSCALE, daemon=HEALTHY_DAEMON, which=_which
    )

    assert any("profiles" in fault and "launchers" in fault for fault in report.faults)


def test_empty_launchers_map_is_still_a_fault(tmp_path: Path) -> None:
    config = tmp_path / "projects.yaml"
    config.write_text("launchers: {}\nprojects: {}\n")

    report = inspect_installation(
        config, tailscale=HEALTHY_TAILSCALE, daemon=HEALTHY_DAEMON, which=_which
    )

    assert any("no launchers" in fault for fault in report.faults)


def test_missing_config_is_a_fault(tmp_path: Path) -> None:
    report = inspect_installation(
        tmp_path / "absent.yaml", tailscale=HEALTHY_TAILSCALE, daemon=HEALTHY_DAEMON, which=_which
    )

    assert any("absent.yaml" in fault for fault in report.faults)


def test_ignored_registry_keys_are_warned(tmp_path: Path) -> None:
    config = tmp_path / "projects.yaml"
    config.write_text(
        "profiles:\n  old: {launch: x}\n"
        "launchers:\n  shell:\n    launch: zsh\n    kind: terminal\n    seed_via: arg\n"
        "projects:\n  demo:\n    repo: /tmp/demo\n    worktree_root: /tmp/wt\n"
        "    notify_cmd: ./notify.sh\n    color: teal\n"
    )

    report = inspect_installation(
        config, tailscale=HEALTHY_TAILSCALE, daemon=HEALTHY_DAEMON, which=_which
    )

    text = "\n".join(report.warnings)
    assert "profiles" in text
    assert "seed_via" in text
    assert "notify_cmd" in text and "color" in text
    assert report.faults == ()


def test_gateway_unreachable_is_a_fault_and_dev_skips_the_probe(tmp_path: Path) -> None:
    config = tmp_path / "projects.yaml"
    config.write_text("launchers:\n  shell:\n    launch: zsh\nprojects: {}\n")
    dead_gateway = DaemonDiagnostic(False, "http://127.0.0.1:33767", None, None, "refused")

    faulted = inspect_installation(
        config,
        tailscale=HEALTHY_TAILSCALE,
        daemon=HEALTHY_DAEMON,
        gateway=dead_gateway,
        which=_which,
    )
    dev = inspect_installation(
        config, tailscale=HEALTHY_TAILSCALE, daemon=HEALTHY_DAEMON, which=_which
    )

    assert any("gateway" in fault for fault in faulted.faults)
    assert faulted.gateway == dead_gateway
    assert dev.gateway is None
    assert not any("gateway" in fault for fault in dev.faults)


def test_daemon_unreachable_and_funnel_on_are_faults(tmp_path: Path) -> None:
    config = tmp_path / "projects.yaml"
    config.write_text("launchers:\n  shell:\n    launch: zsh\nprojects: {}\n")
    dead_daemon = DaemonDiagnostic(False, "http://127.0.0.1:33768", None, None, "refused")
    funneled = ToolDiagnostic(
        True, "/usr/local/bin/tailscale", "path", None, state="Running", funnel=True
    )

    report = inspect_installation(config, tailscale=funneled, daemon=dead_daemon, which=_which)

    assert any("daemon" in fault.lower() for fault in report.faults)
    assert any("Funnel" in fault for fault in report.faults)


def test_launcher_command_sanity_warnings(tmp_path: Path) -> None:
    config = tmp_path / "projects.yaml"
    config.write_text(
        "launchers:\n"
        "  codex:\n    launch: auto\n"
        "  claude:\n    launch: claude {prompt}\n"
        "  ghost:\n    launch: not-a-command --flag\n"
        "projects: {}\n"
    )

    report = inspect_installation(
        config, tailscale=HEALTHY_TAILSCALE, daemon=HEALTHY_DAEMON, which=lambda _: None
    )

    text = "\n".join(report.warnings)
    assert "auto" in text
    assert "{prompt}" in text
    assert "not-a-command" in text


def test_stopped_tailscale_is_a_warning_not_a_fault(tmp_path: Path) -> None:
    config = tmp_path / "projects.yaml"
    config.write_text("launchers:\n  shell:\n    launch: zsh\nprojects: {}\n")
    stopped = ToolDiagnostic(
        True, "/usr/local/bin/tailscale", "path", None, state="Stopped", funnel=False
    )

    report = inspect_installation(config, tailscale=stopped, daemon=HEALTHY_DAEMON, which=_which)

    assert any("ailscale" in warning for warning in report.warnings)
    assert report.faults == ()


def test_healthy_installation_reports_no_faults(tmp_path: Path) -> None:
    config = tmp_path / "projects.yaml"
    config.write_text("launchers:\n  shell:\n    launch: zsh\n    kind: terminal\nprojects: {}\n")

    report = inspect_installation(
        config,
        tailscale=HEALTHY_TAILSCALE,
        daemon=HEALTHY_DAEMON,
        gateway=HEALTHY_GATEWAY,
        which=_which,
    )

    assert report.faults == ()
    assert report.warnings == ()


def test_doctor_cli_exits_nonzero_and_prints_faults(tmp_path: Path) -> None:
    config = tmp_path / "projects.yaml"
    config.write_text("profiles:\n  claude:\n    launch: claude {prompt}\nprojects: {}\n")
    stdout = io.StringIO()

    def inspector(config_path, *, port, gateway_port=None, ts_host=None, ts_owner_login=None):
        return inspect_installation(
            config_path, port=port, tailscale=HEALTHY_TAILSCALE, daemon=HEALTHY_DAEMON, which=_which
        )

    exit_code = run(
        ["doctor", "--config", str(config)],
        environ={"DEPOT_STATE_DIR": str(tmp_path / "state")},
        stdin=io.StringIO(),
        stdout=stdout,
        stderr=io.StringIO(),
        inspector=inspector,
    )

    assert exit_code == 1
    output = stdout.getvalue()
    assert "Faults:" in output
    assert "launchers" in output


def test_doctor_cli_json_carries_faults_warnings_and_gateway(tmp_path: Path) -> None:
    config = tmp_path / "projects.yaml"
    config.write_text("launchers:\n  shell:\n    launch: zsh\nprojects: {}\n")
    stdout = io.StringIO()

    def inspector(config_path, *, port, gateway_port=None, ts_host=None, ts_owner_login=None):
        return inspect_installation(
            config_path,
            port=port,
            tailscale=HEALTHY_TAILSCALE,
            daemon=HEALTHY_DAEMON,
            gateway=HEALTHY_GATEWAY,
            which=_which,
        )

    exit_code = run(
        ["doctor", "--config", str(config), "--json"],
        environ={"DEPOT_STATE_DIR": str(tmp_path / "state")},
        stdin=io.StringIO(),
        stdout=stdout,
        stderr=io.StringIO(),
        inspector=inspector,
    )

    payload = json.loads(stdout.getvalue())
    assert exit_code == 0
    assert payload["data"]["faults"] == []
    assert payload["data"]["warnings"] == []
    assert payload["data"]["gateway"]["reachable"] is True


def test_doctor_cli_probes_gateway_only_for_prod(tmp_path: Path) -> None:
    config = tmp_path / "projects.yaml"
    config.write_text("launchers:\n  shell:\n    launch: zsh\nprojects: {}\n")
    seen: list[int | None] = []

    def inspector(config_path, *, port, gateway_port=None, ts_host=None, ts_owner_login=None):
        seen.append(gateway_port)
        return inspect_installation(
            config_path, port=port, tailscale=HEALTHY_TAILSCALE, daemon=HEALTHY_DAEMON, which=_which
        )

    for env_name in ("prod", "dev"):
        run(
            ["doctor", "--config", str(config)],
            environ={"DEPOT_ENV": env_name, "DEPOT_STATE_DIR": str(tmp_path / "state")},
            stdin=io.StringIO(),
            stdout=io.StringIO(),
            stderr=io.StringIO(),
            inspector=inspector,
        )

    assert seen == [33767, None]


class _Response:
    def __init__(self, payload: dict) -> None:
        self._payload = payload

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return None

    def read(self):
        return json.dumps(self._payload).encode()


def test_gateway_probe_carries_the_identity_the_gateway_requires() -> None:
    seen: list[tuple[str, dict[str, str]]] = []

    def opener(request, **kwargs):
        seen.append((request.full_url, dict(request.headers)))
        return _Response({"status": "ok", "env": "prod", "tmux_alive": True})

    diagnostic = inspect_daemon(
        port=33767,
        opener=opener,
        headers={"Host": "mac.tail1234.ts.net", "tailscale-user-login": "owner@example.com"},
    )

    assert diagnostic.reachable is True
    url, headers = seen[0]
    assert url == "http://127.0.0.1:33767/api/health"
    assert headers["Host"] == "mac.tail1234.ts.net"
    assert headers["Tailscale-user-login"] == "owner@example.com"


def test_a_rejecting_gateway_faults_on_identity_not_reachability(tmp_path: Path) -> None:
    config = tmp_path / "projects.yaml"
    config.write_text("launchers:\n  shell:\n    launch: zsh\n    kind: terminal\nprojects: {}\n")
    rejected = DaemonDiagnostic(
        False, "http://127.0.0.1:33767", None, None, "HTTP Error 403: Forbidden"
    )

    report = inspect_installation(
        config,
        gateway_port=33767,
        tailscale=HEALTHY_TAILSCALE,
        daemon=HEALTHY_DAEMON,
        gateway=rejected,
        ts_host="mac.tail1234.ts.net",
        ts_owner_login="owner@example.com",
        which=_which,
    )

    (fault,) = report.faults
    assert "rejected the configured owner identity" in fault
    assert "owner@example.com" in fault
    assert "unreachable" not in fault


def test_an_unconfigured_gateway_warns_instead_of_faulting(tmp_path: Path) -> None:
    config = tmp_path / "projects.yaml"
    config.write_text("launchers:\n  shell:\n    launch: zsh\n    kind: terminal\nprojects: {}\n")

    report = inspect_installation(
        config,
        gateway_port=33767,
        tailscale=HEALTHY_TAILSCALE,
        daemon=HEALTHY_DAEMON,
        which=_which,
    )

    assert report.gateway is None
    assert report.faults == ()
    assert any("remote gateway not configured" in warning for warning in report.warnings)


def test_gateway_identity_prefers_the_environment_then_falls_back_per_field(
    tmp_path: Path,
) -> None:
    home = tmp_path / "home"
    plist_path = home / "Library" / "LaunchAgents" / "com.depot.daemon.plist"
    plist_path.parent.mkdir(parents=True)
    plist_path.write_bytes(
        render_launch_agent(
            project_root=tmp_path,
            uv_path=tmp_path / "uv",
            home=home,
            path_value="/usr/bin:/bin",
            ts_host="plist.tail1234.ts.net",
            ts_owner_login="plist@example.com",
        )
    )

    assert gateway_identity({}, home) == ("plist.tail1234.ts.net", "plist@example.com")
    assert gateway_identity({"DEPOT_TS_HOST": "env.ts.net"}, home) == (
        "env.ts.net",
        "plist@example.com",
    )
    assert gateway_identity({"DEPOT_TS_OWNER_LOGIN": "env@example.com"}, home) == (
        "plist.tail1234.ts.net",
        "env@example.com",
    )
    # An empty env var is "unset", not an override that blanks the discovered value.
    assert gateway_identity({"DEPOT_TS_HOST": ""}, home) == (
        "plist.tail1234.ts.net",
        "plist@example.com",
    )
    assert gateway_identity({}, tmp_path / "no-home") == (None, None)
