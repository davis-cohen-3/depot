"""serve-setup.sh: derives the tailnet host and REFUSES unless funnel is definitively off.

Exercised against a stubbed `tailscale` (and, for the real path, a stubbed `launchctl` + a throwaway
plist under a temp HOME) so no real network exposure or daemon restart ever happens. The funnel-off
assertion must FAIL CLOSED — abort on "on" AND on any unparseable status output.
"""

from __future__ import annotations

import os
import plistlib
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
    echo '{"BackendState":"Running","Self":{"DNSName":"mac.tail1234.ts.net."}}' ;;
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

FAKE_LAUNCHCTL = '#!/usr/bin/env bash\necho "$*" >> "$TS_CALLLOG"\n'


def run_script(
    tmp_path: Path,
    *,
    args: list[str],
    funnel: str = "off",
    depot_env: str = "prod",
    home: Path | None = None,
) -> tuple[subprocess.CompletedProcess[str], list[str]]:
    fake_dir = tmp_path / "bin"
    fake_dir.mkdir()
    for name, body in (("tailscale", FAKE_TAILSCALE), ("launchctl", FAKE_LAUNCHCTL)):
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
    }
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


def test_real_run_serves_tailnet_target_and_injects_ts_host(tmp_path: Path) -> None:
    home = tmp_path / "home"
    agents = home / "Library" / "LaunchAgents"
    agents.mkdir(parents=True)
    plist = agents / "com.depot.daemon.plist"
    plist.write_bytes(
        plistlib.dumps({"Label": "com.depot.daemon", "EnvironmentVariables": {"DEPOT_ENV": "prod"}})
    )

    result, calls = run_script(tmp_path, args=[], funnel="off", home=home)

    assert result.returncode == 0, result.stderr
    assert any("serve --bg http://127.0.0.1:33768" in call for call in calls)
    injected = plistlib.loads(plist.read_bytes())
    assert injected["EnvironmentVariables"]["DEPOT_TS_HOST"] == "mac.tail1234.ts.net"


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
