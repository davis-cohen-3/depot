"""serve-setup.sh: derives the tailnet host and REFUSES unless funnel is definitively off.

Exercised against a stubbed `tailscale` (and, for the real path, a stubbed `launchctl` + a throwaway
plist under a temp HOME) so no real network exposure or daemon restart ever happens. The funnel-off
assertion must FAIL CLOSED — abort on "on" AND on any unparseable status output.
"""

from __future__ import annotations

import os
import plistlib
import shutil
import subprocess
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "serve-setup.sh"

# FAKE_FUNNEL selects what `tailscale serve status --json` prints: off / on / garbled (non-JSON,
# e.g. a CLI update banner) / flip (off on the preflight call, on afterwards — to exercise the
# post-`serve` re-assert). `serve --bg` is a no-op that still lands in the call log.
FAKE_TAILSCALE = """#!/usr/bin/env bash
echo "$*" >> "$TS_CALLLOG"
case "$1 $2" in
  "status --json")
    echo '{"BackendState":"Running","Self":{"DNSName":"mac.tail1234.ts.net.","UserID":"owner"},"User":{"owner":{"LoginName":"davis@example.com"}}}' ;;
  "serve status")
    case "${FAKE_FUNNEL:-off}" in
      on) echo '{"AllowFunnel":{"mac.tail1234.ts.net:443":true}}' ;;
      garbled) echo 'WARNING: tailscale update available'; echo 'not json {' ;;
      flip)
        n=$(cat "$TS_FLIP" 2>/dev/null || echo 0); n=$((n + 1)); echo "$n" > "$TS_FLIP"
        if [ "$n" -le 1 ]; then echo '{"AllowFunnel":{}}'
        else echo '{"AllowFunnel":{"mac.tail1234.ts.net:443":true}}'; fi ;;
      *) echo '{"AllowFunnel":{}}' ;;
    esac ;;
esac
"""

FAKE_LAUNCHCTL = """#!/usr/bin/env bash
echo "$*" >> "$TS_CALLLOG"
if [ "$1" = bootstrap ]; then
  n=$(cat "$TS_LAUNCHCTL_COUNT" 2>/dev/null || echo 0)
  n=$((n + 1))
  echo "$n" > "$TS_LAUNCHCTL_COUNT"
  if [ "$n" -le "${TS_BOOTSTRAP_FAILURES:-0}" ]; then exit 5; fi
fi
"""

FAKE_CURL = """#!/usr/bin/env bash
echo "curl $*" >> "$TS_CALLLOG"
n=$(cat "$TS_CURL_COUNT" 2>/dev/null || echo 0)
n=$((n + 1))
echo "$n" > "$TS_CURL_COUNT"
if [ "$n" -le "${TS_CURL_FAILURES:-0}" ]; then exit 7; fi
echo '{"status":"ok"}'
"""


def run_script(
    tmp_path: Path,
    *,
    args: list[str],
    funnel: str = "off",
    depot_env: str = "prod",
    home: Path | None = None,
    tailscale_in_app: bool = False,
    bootstrap_failures: int = 0,
    healthcheck_failures: int = 0,
) -> tuple[subprocess.CompletedProcess[str], list[str]]:
    fake_dir = tmp_path / "bin"
    fake_dir.mkdir()
    tools = [("curl", FAKE_CURL), ("launchctl", FAKE_LAUNCHCTL)]
    if not tailscale_in_app:
        tools.append(("tailscale", FAKE_TAILSCALE))
    for name, body in tools:
        path = fake_dir / name
        path.write_text(body)
        path.chmod(0o755)
    calllog = tmp_path / "calls.log"

    env = {
        **os.environ,
        "PATH": f"{fake_dir}:{os.environ['PATH']}",
        "TS_CALLLOG": str(calllog),
        "TS_FLIP": str(tmp_path / "flip.count"),
        "FAKE_FUNNEL": funnel,
        "DEPOT_ENV": depot_env,
        "TS_LAUNCHCTL_COUNT": str(tmp_path / "launchctl.count"),
        "TS_BOOTSTRAP_FAILURES": str(bootstrap_failures),
        "TS_CURL_COUNT": str(tmp_path / "curl.count"),
        "TS_CURL_FAILURES": str(healthcheck_failures),
    }
    if tailscale_in_app:
        python = shutil.which("python3")
        assert python is not None
        (fake_dir / "python3").symlink_to(python)
        env["PATH"] = f"{fake_dir}:/usr/bin:/bin"
        app_cli = tmp_path / "Tailscale.app" / "Contents" / "MacOS" / "Tailscale"
        app_cli.parent.mkdir(parents=True)
        app_cli.write_text(FAKE_TAILSCALE)
        app_cli.chmod(0o755)
        env["DEPOT_TAILSCALE_APP"] = str(app_cli)
    if home is not None:
        env["HOME"] = str(home)
    result = subprocess.run(["bash", str(SCRIPT), *args], capture_output=True, text=True, env=env)
    calls = calllog.read_text().splitlines() if calllog.exists() else []
    return result, calls


def test_check_with_funnel_off_reports_host_and_port_and_never_serves(tmp_path: Path) -> None:
    result, calls = run_script(tmp_path, args=["--check"], funnel="off")

    assert result.returncode == 0, result.stderr
    assert "mac.tail1234.ts.net" in result.stdout
    assert "33768" in result.stdout
    assert not any("serve --bg" in call for call in calls)


def test_check_discovers_standalone_macos_app_cli(tmp_path: Path) -> None:
    result, calls = run_script(
        tmp_path,
        args=["--check"],
        funnel="off",
        tailscale_in_app=True,
    )

    assert result.returncode == 0, result.stderr
    assert "mac.tail1234.ts.net" in result.stdout
    assert "status --json" in calls


def test_check_aborts_when_funnel_is_on(tmp_path: Path) -> None:
    result, calls = run_script(tmp_path, args=["--check"], funnel="on")

    assert result.returncode != 0
    assert "funnel" in (result.stdout + result.stderr).lower()
    assert not any("serve --bg" in call for call in calls)


def test_check_fails_closed_on_unparseable_funnel_status(tmp_path: Path) -> None:
    result, calls = run_script(tmp_path, args=["--check"], funnel="garbled")

    assert result.returncode != 0
    assert "funnel" in (result.stdout + result.stderr).lower()
    assert not any("serve --bg" in call for call in calls)


def test_check_port_follows_depot_env(tmp_path: Path) -> None:
    result, _ = run_script(tmp_path, args=["--check"], funnel="off", depot_env="dev")

    assert result.returncode == 0, result.stderr
    assert "33769" in result.stdout


def test_real_run_serves_tailnet_gateway_and_injects_owner_identity(tmp_path: Path) -> None:
    home = tmp_path / "home"
    agents = home / "Library" / "LaunchAgents"
    agents.mkdir(parents=True)
    plist = agents / "com.depot.daemon.plist"
    plist.write_bytes(
        plistlib.dumps({"Label": "com.depot.daemon", "EnvironmentVariables": {"DEPOT_ENV": "prod"}})
    )

    result, calls = run_script(tmp_path, args=[], funnel="off", home=home)

    assert result.returncode == 0, result.stderr
    assert any("serve --bg http://127.0.0.1:33767" in call for call in calls)
    injected = plistlib.loads(plist.read_bytes())
    assert injected["EnvironmentVariables"]["DEPOT_TS_HOST"] == "mac.tail1234.ts.net"
    assert injected["EnvironmentVariables"]["DEPOT_TS_OWNER_LOGIN"] == "davis@example.com"
    assert f"bootout gui/{os.getuid()}/com.depot.daemon" in calls
    assert f"bootstrap gui/{os.getuid()} {plist}" in calls
    assert not any("kickstart" in call for call in calls)


def test_real_run_retries_launchd_bootstrap_release_race(tmp_path: Path) -> None:
    home = tmp_path / "home"
    agents = home / "Library" / "LaunchAgents"
    agents.mkdir(parents=True)
    plist = agents / "com.depot.daemon.plist"
    plist.write_bytes(
        plistlib.dumps({"Label": "com.depot.daemon", "EnvironmentVariables": {"DEPOT_ENV": "prod"}})
    )

    result, calls = run_script(
        tmp_path,
        args=[],
        funnel="off",
        home=home,
        bootstrap_failures=1,
    )

    assert result.returncode == 0, result.stderr
    bootstrap = [call for call in calls if call.startswith("bootstrap ")]
    assert bootstrap == [
        f"bootstrap gui/{os.getuid()} {plist}",
        f"bootstrap gui/{os.getuid()} {plist}",
    ]


def test_real_run_waits_for_production_health_after_reload(tmp_path: Path) -> None:
    home = tmp_path / "home"
    agents = home / "Library" / "LaunchAgents"
    agents.mkdir(parents=True)
    plist = agents / "com.depot.daemon.plist"
    plist.write_bytes(
        plistlib.dumps({"Label": "com.depot.daemon", "EnvironmentVariables": {"DEPOT_ENV": "prod"}})
    )

    result, calls = run_script(
        tmp_path,
        args=[],
        funnel="off",
        home=home,
        healthcheck_failures=1,
    )

    assert result.returncode == 0, result.stderr
    healthchecks = [call for call in calls if call.startswith("curl ")]
    assert len(healthchecks) == 2
    assert all("http://127.0.0.1:33768/api/health" in call for call in healthchecks)


def test_repeat_real_run_does_not_reload_launchd_when_host_is_unchanged(tmp_path: Path) -> None:
    home = tmp_path / "home"
    agents = home / "Library" / "LaunchAgents"
    agents.mkdir(parents=True)
    plist = agents / "com.depot.daemon.plist"
    plist.write_bytes(
        plistlib.dumps(
            {
                "Label": "com.depot.daemon",
                "EnvironmentVariables": {
                    "DEPOT_ENV": "prod",
                    "DEPOT_TS_HOST": "mac.tail1234.ts.net",
                    "DEPOT_TS_OWNER_LOGIN": "davis@example.com",
                },
            }
        )
    )

    result, calls = run_script(tmp_path, args=[], funnel="off", home=home)

    assert result.returncode == 0, result.stderr
    assert not any(call.startswith("bootout ") for call in calls)
    assert not any(call.startswith("bootstrap ") for call in calls)
    assert any("http://127.0.0.1:33768/api/health" in call for call in calls)


def test_real_run_aborts_if_funnel_flips_on_after_serve(tmp_path: Path) -> None:
    home = tmp_path / "home"
    agents = home / "Library" / "LaunchAgents"
    agents.mkdir(parents=True)
    plist = agents / "com.depot.daemon.plist"
    plist.write_bytes(plistlib.dumps({"EnvironmentVariables": {"DEPOT_ENV": "prod"}}))

    result, calls = run_script(tmp_path, args=[], funnel="flip", home=home)

    assert result.returncode != 0
    assert "after serve" in (result.stdout + result.stderr).lower()
    assert any("serve --bg" in call for call in calls)  # it served, THEN caught the flip
    assert "DEPOT_TS_HOST" not in plistlib.loads(plist.read_bytes())["EnvironmentVariables"]


def test_real_run_refuses_outside_prod_and_never_serves(tmp_path: Path) -> None:
    home = tmp_path / "home"
    (home / "Library" / "LaunchAgents").mkdir(parents=True)

    result, calls = run_script(tmp_path, args=[], funnel="off", depot_env="dev", home=home)

    assert result.returncode != 0
    assert "prod" in (result.stdout + result.stderr).lower()
    assert not any("serve --bg" in call for call in calls)


def test_unknown_flag_errors_without_serving(tmp_path: Path) -> None:
    result, calls = run_script(tmp_path, args=["--dryrun"], funnel="off")

    assert result.returncode != 0
    assert not any("serve --bg" in call for call in calls)
