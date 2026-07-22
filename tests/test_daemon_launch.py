from __future__ import annotations

import subprocess
import uuid
from pathlib import Path
from typing import Iterator

import pytest

from depot.config import Profile
from depot.daemon import tmux
from depot.daemon.launch import launch_chat, render_command
from depot.daemon.store import Store
from depot.providers import ProviderAdapter, ProviderRegistry

NOW = "2026-07-12T10:00:00+00:00"

HOSTILE_PROMPTS = [
    "fix the bug; rm -rf /",
    "$(touch /tmp/pwned)",
    "`touch /tmp/pwned`",
    "it's a 'quoted' prompt",
    'she said "hello" && exit',
    "multi\nline\nprompt",
    "back\\slash and $HOME and ${HOME}",
    "| tee /etc/passwd",
]


def arg_profile(launch: str = "claude {prompt}") -> Profile:
    return Profile(name="claude", launch=launch, seed_via="arg")


def test_template_without_placeholder_is_unchanged() -> None:
    assert render_command(arg_profile("claude --resume"), prompt="") == "claude --resume"


def test_empty_prompt_renders_cleanly() -> None:
    assert render_command(arg_profile(), prompt="") == "claude"


@pytest.mark.parametrize("prompt", ["fix the bug", *HOSTILE_PROMPTS])
def test_prompt_becomes_exactly_one_shell_word(prompt: str) -> None:
    command = render_command(arg_profile("count {prompt}"), prompt=prompt)

    result = subprocess.run(
        ["/bin/sh", "-c", f'count() {{ echo "$#"; }}; {command}'],
        capture_output=True,
        text=True,
    )

    assert result.returncode == 0
    assert result.stdout.strip() == "1"


@pytest.mark.parametrize("prompt", HOSTILE_PROMPTS)
def test_hostile_prompts_are_inert_through_a_real_shell(prompt: str) -> None:
    command = render_command(arg_profile("printf %s {prompt}"), prompt=prompt)

    result = subprocess.run(["/bin/sh", "-c", command], capture_output=True, text=True)

    assert result.returncode == 0
    assert result.stdout == prompt


def test_send_keys_profile_renders_bare_even_with_prompt() -> None:
    profile = Profile(name="codex", launch="codex", seed_via="send_keys")

    assert render_command(profile, prompt="do the thing") == "codex"


@pytest.fixture
def socket() -> Iterator[str]:
    name = f"depot-test-{uuid.uuid4().hex[:8]}"
    tmux.ensure_server(name)
    yield name
    subprocess.run(["tmux", "-L", name, "kill-server"], capture_output=True)


def do_launch(
    store: Store,
    socket: str,
    tmp_path: Path,
    profile: Profile,
    prompt: str = "",
    workspace_path: Path | None = None,
    provider_registry: ProviderRegistry | None = None,
    workspace_id: str | None = None,
):
    provider_args = (
        {"provider_registry": provider_registry} if provider_registry is not None else {}
    )
    if workspace_id is None:
        workspace_id = store.ensure_legacy_workspace(
            project="testproj",
            name="main",
            repo_path="/repo",
            worktree_path=str(workspace_path or tmp_path),
            registered_at=NOW,
        ).id
    return launch_chat(
        store,
        socket,
        project="testproj",
        workspace="main",
        workspace_path=str(workspace_path or tmp_path),
        root_path="/repo",
        depot_env="dev",
        profile=profile,
        prompt=prompt,
        now=NOW,
        workspace_id=workspace_id,
        **provider_args,
    )


def test_launch_creates_tagged_session_with_manifest_row(socket: str, tmp_path: Path) -> None:
    store = Store(tmp_path / "depot.db")

    chat, error = do_launch(store, socket, tmp_path, arg_profile("sleep 30"))

    assert error == ""
    assert chat is not None
    assert chat.tmux_session == f"chat-{chat.id.replace('-', '')[:8]}"
    assert chat.project == "testproj"
    assert chat.workspace == "main"
    assert chat.workspace_id
    assert chat.profile == "claude"
    assert chat.created_at == NOW
    assert chat.closed_at is None
    assert tmux.has_session(socket, chat.tmux_session) is True
    assert tmux.get_session_option(socket, chat.tmux_session, "@depot_chat_id") == chat.id
    assert (
        tmux.get_session_option(socket, chat.tmux_session, "@depot_workspace_id")
        == chat.workspace_id
    )
    remain = subprocess.run(
        ["tmux", "-L", socket, "show-options", "-t", chat.tmux_session, "-v", "remain-on-exit"],
        capture_output=True,
        text=True,
    ).stdout.strip()
    assert remain == "on"
    shown = subprocess.run(
        ["tmux", "-L", socket, "show-environment", "-t", chat.tmux_session],
        capture_output=True,
        text=True,
        check=True,
    ).stdout
    assert "DEPOT_ROOT_PATH=/repo" in shown
    assert "DEPOT_WORKSPACE_NAME=main" in shown
    assert f"DEPOT_CHAT_ID={chat.id}" in shown
    assert f"DEPOT_WORKSPACE_ID={chat.workspace_id}" in shown
    assert "DEPOT_ENV=dev" in shown
    assert store.open_chats() == [chat]


def test_launch_rejects_a_resolved_identity_that_does_not_match_registry(
    socket: str, tmp_path: Path
) -> None:
    store = Store(tmp_path / "depot.db")
    store.ensure_workspace(
        workspace_id="019f77bb-7f19-77a3-9252-2b057256faa7",
        project="testproj",
        name="main",
        repo_path="/repo",
        worktree_path=str(tmp_path),
        registered_at=NOW,
        initialized_at=None,
    )

    chat, error = do_launch(
        store,
        socket,
        tmp_path,
        arg_profile("sleep 30"),
        workspace_id="019f77bb-7f19-77a3-9252-2b057256faa8",
    )

    assert chat is None
    assert "does not match" in error
    assert store.open_chats() == []


def test_launch_arg_mode_delivers_prompt_to_command(socket: str, tmp_path: Path) -> None:
    store = Store(tmp_path / "depot.db")
    out = tmp_path / "out"
    profile = arg_profile(f"printf %s {{prompt}} >{out}; sleep 30")

    chat, error = do_launch(store, socket, tmp_path, profile, prompt="hello world")

    assert error == "" and chat is not None
    for _ in range(100):
        if out.exists():
            break
        subprocess.run(["sleep", "0.02"])
    assert out.read_text() == "hello world"
    assert store.pending_seed(chat.id) is None


def test_launch_send_keys_mode_stores_pending_seed(socket: str, tmp_path: Path) -> None:
    store = Store(tmp_path / "depot.db")
    profile = Profile(name="codex", launch="sleep 30", seed_via="send_keys")

    chat, error = do_launch(store, socket, tmp_path, profile, prompt="do the thing")

    assert error == "" and chat is not None
    assert store.pending_seed(chat.id) == "do the thing"
    assert tmux.has_session(socket, chat.tmux_session) is True


def test_launch_resolves_auto_profile_before_starting_tmux(socket: str, tmp_path: Path) -> None:
    executable = tmp_path / "native-agent"
    executable.write_text("#!/bin/sh\nsleep 30\n")
    executable.chmod(0o755)
    registry = ProviderRegistry(
        adapters=(
            ProviderAdapter(
                name="future-agent",
                command_names=("future-agent",),
                application_paths=(executable,),
                launch_template="{executable}",
            ),
        ),
        which=lambda _: None,
    )
    store = Store(tmp_path / "depot.db")
    profile = Profile(
        name="future-agent",
        launch="auto",
        seed_via="send_keys",
    )

    chat, error = do_launch(
        store,
        socket,
        tmp_path,
        profile,
        provider_registry=registry,
    )

    assert error == ""
    assert chat is not None
    assert tmux.has_session(socket, chat.tmux_session) is True


def test_seed_orientation_preserves_the_explicit_prompt(socket: str, tmp_path: Path) -> None:
    store = Store(tmp_path / "depot.db")
    (tmp_path / ".workspace").mkdir()
    (tmp_path / ".workspace" / "workspace.md").write_text("initialized")
    profile = Profile(
        name="codex",
        launch="sleep 30",
        seed_via="send_keys",
        provider="codex",
        orient_via="seed",
    )

    chat, error = do_launch(store, socket, tmp_path, profile, prompt="Review the design.")

    assert error == "" and chat is not None
    seed = store.pending_seed(chat.id)
    assert "depot workspace" in seed
    assert "$" not in seed
    assert seed.endswith("Review the design.")


def test_send_keys_seed_is_stripped_of_control_bytes(socket: str, tmp_path: Path) -> None:
    store = Store(tmp_path / "depot.db")
    profile = Profile(name="codex", launch="sleep 30", seed_via="send_keys")
    # embedded CR/newline would submit extra lines; ESC/Ctrl bytes would drive the agent's TUI
    hostile = "ask a question\r\nrm -rf ~\rthen\x1b[Dmore\x03"

    chat, error = do_launch(store, socket, tmp_path, profile, prompt=hostile)

    assert error == "" and chat is not None
    seed = store.pending_seed(chat.id)
    assert "\r" not in seed and "\n" not in seed and "\x1b" not in seed and "\x03" not in seed
    assert seed == "ask a question rm -rf ~ then[Dmore"


def test_launch_rejects_nul_byte_prompt_without_raising(socket: str, tmp_path: Path) -> None:
    store = Store(tmp_path / "depot.db")

    chat, error = do_launch(store, socket, tmp_path, arg_profile("sleep 30"), prompt="a\x00b")

    assert chat is None
    assert "null" in error.lower()
    assert store.open_chats() == []


def test_launch_failure_leaves_no_manifest_row(socket: str, tmp_path: Path) -> None:
    store = Store(tmp_path / "depot.db")

    chat, error = do_launch(
        store,
        socket,
        tmp_path,
        arg_profile("sleep 30"),
        workspace_path=tmp_path / "nonexistent",
    )

    assert chat is None
    assert error != ""
    assert store.open_chats() == []
