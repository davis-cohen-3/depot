"""Chat launch: render a profile's command template and spawn the tmux session."""

from __future__ import annotations

import shlex
import shutil
import uuid
from dataclasses import replace
from pathlib import Path

from depot.config import Profile
from depot.daemon import tmux
from depot.daemon.store import Chat, Store
from depot.providers import ProviderRegistry, default_provider_registry


_ORIENTATION_SEED = (
    "First use the depot workspace CLI: run depot workspace --root . --json orient and "
    "use its bounded result to orient to this Depot workspace. Then follow the developer's "
    "request exactly as written:"
)


def render_command(profile: Profile, prompt: str) -> str:
    if profile.seed_via != "arg":
        return profile.launch.strip()
    quoted = shlex.quote(prompt) if prompt else ""
    return profile.launch.replace("{prompt}", quoted).strip()


def sanitize_seed(prompt: str) -> str:
    # A send_keys seed is typed verbatim into a live (possibly bypass-permissions) agent pty.
    # `send-keys -l` stops tmux from reading key names, but raw CR/LF/ESC/Ctrl bytes are still
    # interpreted by the guest program — a CR submits an extra line, ESC drives its TUI. Collapse
    # whitespace controls to a space, drop the rest, so the seed types as one line + one Enter.
    out = []
    for ch in prompt:
        if ch in "\n\r\t":
            out.append(" ")
        elif ord(ch) < 0x20 or ch == "\x7f":
            continue
        else:
            out.append(ch)
    return " ".join("".join(out).split())


def orientation_seed(prompt: str) -> str:
    return f"{_ORIENTATION_SEED} {prompt}".rstrip()


def launch_chat(
    store: Store,
    socket: str,
    *,
    project: str,
    workspace: str,
    workspace_path: str,
    root_path: str,
    depot_env: str,
    profile: Profile,
    prompt: str,
    now: str,
    workspace_id: str,
    provider_registry: ProviderRegistry | None = None,
) -> tuple[Chat | None, str]:
    if "\x00" in prompt:
        return None, "prompt contains a null byte"
    resolution = (provider_registry or default_provider_registry()).resolve(profile)
    if not resolution.available or resolution.launch is None:
        return None, resolution.error or f"profile {profile.name!r} is unavailable"
    profile = replace(profile, launch=resolution.launch)
    workspace_initialized = (Path(workspace_path) / ".workspace" / "workspace.md").is_file()
    effective_prompt = (
        orientation_seed(prompt)
        if workspace_initialized and profile.orient_via == "seed"
        else prompt
    )
    command = render_command(profile, effective_prompt)
    if not command:
        return None, f"profile {profile.name!r} renders an empty launch command"
    if not Path(workspace_path).is_dir():
        return None, f"workspace path {workspace_path!r} is not a directory"
    workspace_record = store.ensure_legacy_workspace(
        project=project,
        name=workspace,
        repo_path=root_path,
        worktree_path=workspace_path,
        registered_at=now,
    )
    if workspace_record.id != workspace_id:
        return None, "resolved workspace identity does not match the operational registry"
    chat_id = str(uuid.uuid4())
    session = f"chat-{chat_id.replace('-', '')[:8]}"
    ok, error = tmux.new_chat_session(
        socket,
        session,
        cwd=workspace_path,
        command=command,
        env_vars={
            "DEPOT_ROOT_PATH": root_path,
            "DEPOT_WORKSPACE_NAME": workspace,
            "DEPOT_CHAT_ID": chat_id,
            "DEPOT_WORKSPACE_ID": workspace_record.id,
            "DEPOT_ENV": depot_env,
            "DEPOT_CLI": shutil.which("depot") or "depot",
        },
    )
    if not ok:
        return None, error or "tmux new-session failed"
    tmux.set_session_option(socket, session, "@depot_chat_id", chat_id)
    tmux.set_session_option(socket, session, "@depot_workspace_id", workspace_record.id)
    tmux.set_session_option(socket, session, "remain-on-exit", "on")
    chat = Chat(
        id=chat_id,
        project=project,
        workspace=workspace,
        profile=profile.name,
        tmux_session=session,
        created_at=now,
        closed_at=None,
        workspace_id=workspace_record.id,
    )
    store.add_chat(chat)
    if profile.seed_via == "send_keys":
        seed = sanitize_seed(effective_prompt)
        if seed:
            store.set_pending_seed(chat_id, seed)
    return chat, ""
