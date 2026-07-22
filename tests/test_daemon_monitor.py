from __future__ import annotations

from pathlib import Path

from depot.daemon.env import DaemonEnv
from depot.daemon.monitor import Monitor
from depot.daemon.store import Chat, Store
from depot.daemon.tmux import PaneState


class FakeTmux:
    def __init__(self, sessions: dict[str, str], states: dict[str, PaneState]) -> None:
        self.sessions = sessions  # session_name -> chat_id
        self.states = states  # session_name -> PaneState
        self.piped: list[str] = []
        self.sent: list[tuple[str, str]] = []

    def session_chat_ids(self, socket):
        return dict(self.sessions)

    def pane_state(self, socket, session):
        return self.states.get(session)

    def pipe_pane(self, socket, session, log_path):
        self.piped.append(session)

    def send_keys(self, socket, session, text):
        self.sent.append((session, text))


def env_for(tmp_path: Path, ntfy_topic: str | None = None) -> DaemonEnv:
    return DaemonEnv(
        name="dev", socket="s", port=1, state_dir=tmp_path, ts_host="h", ntfy_topic=ntfy_topic
    )


def chat(chat_id: str, profile: str, session: str) -> Chat:
    return Chat(
        id=chat_id,
        project="p",
        workspace="w",
        profile=profile,
        tmux_session=session,
        created_at="t",
        closed_at=None,
    )


def registry(tmp_path: Path) -> Path:
    path = tmp_path / "projects.yaml"
    path.write_text(
        "profiles:\n"
        "  claude:\n    launch: claude {prompt}\n    agent: true\n"
        "  codex:\n    launch: auto\n    seed_via: send_keys\n    provider: codex\n"
        "  shell:\n    launch: zsh\n    agent: false\n"
    )
    return path


def alive(command: str = "claude") -> PaneState:
    return PaneState(dead=False, exit_status=None, command=command)


def make_monitor(tmp_path, tmux, *, ntfy_topic=None, outputs=None, posts=None, clock=None):
    outputs = outputs or {}
    posts = posts if posts is not None else []
    times = iter(clock or [0.0] * 50)
    return Monitor(
        env_for(tmp_path, ntfy_topic),
        registry(tmp_path),
        tmux=tmux,
        notify_post=lambda server, topic, note: posts.append((topic, note)) or True,
        read_output=lambda session: outputs.get(session, ""),
        monotonic=lambda: next(times),
        now_iso=lambda: f"t{len(posts)}-{next(times)}",
    )


def test_restart_does_not_renotify_a_chat_parked_at_needs_input(tmp_path: Path) -> None:
    store = Store(tmp_path / "depot.db")
    store.add_chat(chat("c1", "claude", "chat-1"))
    # pre-restart state: parked at needs-input, already pushed once
    store.record_transition("c1", "needs-input", "t-old")
    store.mark_notified("c1", "needs-input", "t-old")
    tmux = FakeTmux({"chat-1": "c1"}, {"chat-1": alive()})
    posts: list = []
    # a FRESH Monitor (empty _output_seen) is exactly the post-restart condition
    monitor = Monitor(
        env_for(tmp_path, "secret"),
        registry(tmp_path),
        tmux=tmux,
        notify_post=lambda s, t, n: posts.append(n) or True,
        read_output=lambda session: "? for shortcuts",
        monotonic=lambda: 0.0,
        now_iso=lambda: "t-new",
        idle_seconds=10.0,
    )

    events = monitor.tick()

    assert posts == []  # no duplicate push for a state already notified before restart
    assert events == []  # no spurious `running` blip transition
    assert store.latest_transition("c1") == ("needs-input", "t-old")


def test_non_agent_sessions_are_never_classified(tmp_path: Path) -> None:
    store = Store(tmp_path / "depot.db")
    store.add_chat(chat("c-shell", "shell", "chat-shell"))
    tmux = FakeTmux({"chat-shell": "c-shell"}, {"chat-shell": alive("zsh")})
    monitor = make_monitor(tmp_path, tmux)

    events = monitor.tick()

    assert events == []
    assert store.latest_transition("c-shell") is None
    assert tmux.piped == []  # not even streamed


def test_agent_transition_records_state_and_emits_event(tmp_path: Path) -> None:
    store = Store(tmp_path / "depot.db")
    store.add_chat(chat("c1", "claude", "chat-1"))
    tmux = FakeTmux({"chat-1": "c1"}, {"chat-1": alive()})
    monitor = make_monitor(tmp_path, tmux)

    events = monitor.tick()

    assert {"type": "tree_changed"} in events
    assert store.latest_transition("c1")[0] == "running"
    assert tmux.piped == ["chat-1"]


def test_no_event_when_state_unchanged(tmp_path: Path) -> None:
    store = Store(tmp_path / "depot.db")
    store.add_chat(chat("c1", "claude", "chat-1"))
    tmux = FakeTmux({"chat-1": "c1"}, {"chat-1": PaneState(True, 0, "claude")})
    monitor = make_monitor(tmp_path, tmux)

    monitor.tick()  # first: records "done"
    events = monitor.tick()  # second: unchanged

    assert events == []
    assert store.latest_transition("c1")[0] == "done"


def test_done_transition_pushes_one_notification_then_debounces(tmp_path: Path) -> None:
    store = Store(tmp_path / "depot.db")
    store.add_chat(chat("c1", "claude", "chat-1"))
    tmux = FakeTmux({"chat-1": "c1"}, {"chat-1": PaneState(True, 0, "claude")})
    posts: list = []
    monitor = make_monitor(tmp_path, tmux, ntfy_topic="secret", posts=posts)

    monitor.tick()
    monitor.tick()

    assert len(posts) == 1
    topic, note = posts[0]
    assert topic == "secret"
    assert note.message == "done"
    assert note.click == "https://h/chat/c1"


def test_no_notification_when_ntfy_unconfigured(tmp_path: Path) -> None:
    store = Store(tmp_path / "depot.db")
    store.add_chat(chat("c1", "claude", "chat-1"))
    tmux = FakeTmux({"chat-1": "c1"}, {"chat-1": PaneState(True, 1, "claude")})
    posts: list = []
    monitor = make_monitor(tmp_path, tmux, ntfy_topic=None, posts=posts)

    monitor.tick()

    assert posts == []
    assert store.latest_transition("c1")[0] == "crashed"


def test_pending_seed_injected_on_needs_input_and_not_notified(tmp_path: Path) -> None:
    store = Store(tmp_path / "depot.db")
    store.add_chat(chat("c1", "claude", "chat-1"))
    store.set_pending_seed("c1", "do the thing")
    # quiet + prompt tail => needs-input; clock advances past idle threshold
    tmux = FakeTmux({"chat-1": "c1"}, {"chat-1": alive()})
    posts: list = []
    # two monotonic reads per tick (_output_signal, then classify); advance far past the
    # idle threshold on the second tick so the quiet+prompt state resolves to needs-input.
    clock = iter([0.0, 0.0, 100.0, 100.0, 100.0, 100.0])
    monitor = Monitor(
        env_for(tmp_path, "secret"),
        registry(tmp_path),
        tmux=tmux,
        notify_post=lambda s, t, n: posts.append(n) or True,
        read_output=lambda session: "? for shortcuts",
        monotonic=lambda: next(clock),
        now_iso=lambda: "t",
        idle_seconds=10.0,
    )

    monitor.tick()  # first sight: last_output_at=None -> running, no seed
    monitor.tick()  # now quiet + prompt -> needs-input -> seed injected
    monitor.tick()  # STILL needs-input, seed gone: must NOT fire a spurious push

    assert tmux.sent == [("chat-1", "do the thing")]
    assert store.pending_seed("c1") is None
    assert posts == []  # seeding its own input must not page the user, now or next tick


def test_auto_provider_profile_injects_pending_seed_at_codex_prompt(tmp_path: Path) -> None:
    store = Store(tmp_path / "depot.db")
    store.add_chat(chat("c1", "codex", "chat-1"))
    store.set_pending_seed("c1", "orient first")
    tmux = FakeTmux({"chat-1": "c1"}, {"chat-1": alive("codex")})
    tail = (
        "› Find and fix a bug in @filename\n\n"
        "  gpt-5.6-sol medium · ~/workspaces/harness/depot-dogfood-1\n"
    )
    clock = iter([0.0, 0.0, 100.0, 100.0])
    monitor = Monitor(
        env_for(tmp_path),
        registry(tmp_path),
        tmux=tmux,
        read_output=lambda session: tail,
        monotonic=lambda: next(clock),
        now_iso=lambda: "t",
        idle_seconds=10.0,
    )

    monitor.tick()
    monitor.tick()

    assert tmux.sent == [("chat-1", "orient first")]
    assert store.pending_seed("c1") is None
