"""DEPOT_ENV resolution — the only module that reads the environment."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Mapping


DEFAULT_NTFY_SERVER = "https://ntfy.sh"


@dataclass(frozen=True)
class DaemonEnv:
    name: str
    socket: str
    port: int
    state_dir: Path
    config_path: Path = Path.home() / ".config" / "depot" / "projects.yaml"
    ts_host: str | None = None
    ntfy_topic: str | None = None
    ntfy_server: str = DEFAULT_NTFY_SERVER

    @property
    def allowed_origins(self) -> frozenset[str]:
        local = {f"http://localhost:{self.port}", f"http://127.0.0.1:{self.port}"}
        if self.ts_host:
            local.add(f"https://{self.ts_host}")
        return frozenset(local)

    @property
    def allowed_hosts(self) -> frozenset[str]:
        local = {f"localhost:{self.port}", f"127.0.0.1:{self.port}"}
        if self.ts_host:
            local.add(self.ts_host)
        return frozenset(local)


def resolve_env(environ: Mapping[str, str]) -> DaemonEnv:
    name = environ.get("DEPOT_ENV") or "prod"
    if name not in ("prod", "dev"):
        raise ValueError(f"DEPOT_ENV must be 'prod' or 'dev', got {name!r}")
    suffix = "" if name == "prod" else "-dev"
    return DaemonEnv(
        name=name,
        socket=f"depot{suffix}",
        port=33769 if name == "dev" else 33768,
        state_dir=(
            Path(environ["DEPOT_STATE_DIR"]).expanduser()
            if environ.get("DEPOT_STATE_DIR")
            else Path.home() / ".local" / "state" / f"depot{suffix}"
        ),
        config_path=(
            Path(environ["DEPOT_CONFIG_PATH"]).expanduser()
            if environ.get("DEPOT_CONFIG_PATH")
            else Path.home() / ".config" / "depot" / "projects.yaml"
        ),
        ts_host=environ.get("DEPOT_TS_HOST") or None,
        ntfy_topic=environ.get("DEPOT_NTFY_TOPIC") or None,
        ntfy_server=environ.get("DEPOT_NTFY_SERVER") or DEFAULT_NTFY_SERVER,
    )
