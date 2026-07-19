"""Per-session state monitor: classify agent sessions, record transitions, notify, seed.

Runs entirely off the event loop (blocking tmux/sqlite/ntfy calls). `tick()` returns the events
to publish; the async `run()` loop publishes them on the loop thread, since the event bus's
asyncio queues must not be touched from a worker thread.

Agent-only: non-agent profiles (ad-hoc terminals, dev servers — task 08) and adopted sessions
with no known profile are never classified or notified on.
"""

from __future__ import annotations

import asyncio
import logging
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable

from depot.config import DEFAULT_CONFIG_PATH, Profile, load_profiles
from depot.daemon import tmux as tmux_mod
from depot.daemon.classify import DEFAULT_IDLE_SECONDS, classify, patterns_for
from depot.daemon.env import DaemonEnv
from depot.daemon.notify import build_notification, post_ntfy
from depot.daemon.store import Store

_ATTENTION = ("needs-input", "done")
_QUIET_STATES = ("needs-input", "idle")

log = logging.getLogger(__name__)


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


class Monitor:
    def __init__(
        self,
        env: DaemonEnv,
        registry_path: Path = DEFAULT_CONFIG_PATH,
        *,
        tmux=tmux_mod,
        notify_post: Callable[..., bool] = post_ntfy,
        read_output: Callable[[str], str] | None = None,
        monotonic: Callable[[], float] = time.monotonic,
        now_iso: Callable[[], str] = _now_iso,
        idle_seconds: float = DEFAULT_IDLE_SECONDS,
        interval: float = 1.5,
    ) -> None:
        self.env = env
        self.registry_path = registry_path
        self.tmux = tmux
        self.notify_post = notify_post
        self.read_output = read_output or self._capture_pane
        self.monotonic = monotonic
        self.now_iso = now_iso
        self.idle_seconds = idle_seconds
        self.interval = interval
        self._output_seen: dict[str, tuple[str, float]] = {}
        self._piping: set[str] = set()

    def _store(self) -> Store:
        return Store(self.env.state_dir / "depot.db")

    def _log_path(self, session: str) -> Path:
        return self.env.state_dir / "logs" / f"{session}.log"

    def _capture_pane(self, session: str) -> str:
        # Rendered screen content — the reliable prompt-pattern source. Content changing across
        # ticks (spinner/output) marks activity for the idle timer; a static screen means rest.
        return self.tmux.capture_pane(self.env.socket, session)

    def tick(self) -> list[dict[str, object]]:
        profiles = load_profiles(self.registry_path)
        store = self._store()
        live = {cid: s for s, cid in self.tmux.session_chat_ids(self.env.socket).items() if cid}
        events: list[dict[str, object]] = []
        for chat in store.open_chats():
            session = live.get(chat.id)
            if session is None:
                continue
            profile = profiles.get(chat.profile)
            if profile is None or not profile.agent:
                continue  # agent-only
            events.extend(
                self._track(store, chat.id, chat.profile, chat.workspace, session, profile)
            )
        return events

    def _track(
        self,
        store: Store,
        chat_id: str,
        profile_name: str,
        workspace: str,
        session: str,
        profile: Profile,
    ) -> list[dict[str, object]]:
        if session not in self._piping:
            self._log_path(session).parent.mkdir(parents=True, exist_ok=True)
            self.tmux.pipe_pane(self.env.socket, session, str(self._log_path(session)))
            self._piping.add(session)

        state = self.tmux.pane_state(self.env.socket, session)
        if state is None:
            return []
        latest = store.latest_transition(chat_id)
        prior_state = latest[0] if latest else None
        tail, last_output_at = self._output_signal(session, prior_state)
        computed = classify(
            pane_dead=state.dead,
            exit_status=state.exit_status,
            tail=tail,
            last_output_at=last_output_at,
            now=self.monotonic(),
            patterns=patterns_for(profile.launch, provider=profile.provider),
            idle_seconds=self.idle_seconds,
        )

        events: list[dict[str, object]] = []
        if latest is None or latest[0] != computed:
            at = self.now_iso()
            store.record_transition(chat_id, computed, at)
            events.append({"type": "tree_changed"})
        else:
            at = latest[1]

        seeded = False
        if computed == "needs-input":
            pending = store.pending_seed(chat_id)
            if pending is not None:
                self.tmux.send_keys(self.env.socket, session, pending)
                store.clear_pending_seed(chat_id)
                seeded = True  # the seed IS the input — don't page the user for it
                # Populate the debounce key so the next tick (still needs-input, same
                # transition) doesn't fire a push the seed already answered.
                store.mark_notified(chat_id, computed, at)

        if not seeded and computed in _ATTENTION and self.env.ntfy_topic:
            if not store.was_notified(chat_id, computed, at):
                note = build_notification(
                    state=computed,
                    profile=profile_name,
                    workspace=workspace,
                    chat_id=chat_id,
                    ts_host=self.env.ts_host,
                )
                if self.notify_post(self.env.ntfy_server, self.env.ntfy_topic, note):
                    store.mark_notified(chat_id, computed, at)
        return events

    def _output_signal(self, session: str, prior_state: str | None) -> tuple[str, float | None]:
        tail = self.read_output(session)
        now = self.monotonic()
        prev = self._output_seen.get(session)
        if prev is None:
            # First sight (also every daemon restart — this map is in-memory). Seed the idle
            # clock from the PERSISTED state so a restart re-derives a parked state instead of
            # manufacturing a `running` blip + a duplicate notification: if the chat was last
            # quiet (needs-input/idle), treat it as already-quiet; otherwise assume just-active.
            seed = now - self.idle_seconds if prior_state in _QUIET_STATES else now
            self._output_seen[session] = (tail, seed)
            return tail, seed
        prev_tail, last_grow = prev
        if tail != prev_tail:
            last_grow = now
        self._output_seen[session] = (tail, last_grow)
        return tail, last_grow

    async def run(self, bus) -> None:
        while True:
            try:
                events = await asyncio.to_thread(self.tick)
                for event in events:
                    bus.publish(event)
            except Exception:  # a bad tick must not kill the monitor
                log.exception("monitor tick failed")
            await asyncio.sleep(self.interval)
