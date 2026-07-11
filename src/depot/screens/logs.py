from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Vertical
from textual.screen import Screen
from textual.widgets import Footer, Header, RichLog

from depot.servers import ServerHandle


class LogScreen(Screen):
    BINDINGS = [
        Binding("k", "kill", "Kill server"),
        Binding("escape", "app.pop_screen", "Back to dashboard"),
    ]

    def __init__(self, handle: ServerHandle) -> None:
        super().__init__()
        self._handle = handle

    def compose(self) -> ComposeResult:
        yield Header()
        with Vertical():
            yield RichLog(id="log", wrap=False, highlight=False, markup=False)
        yield Footer()

    def on_mount(self) -> None:
        self.title = f"{self._handle.project} / {self._handle.worktree} — dev server (pid {self._handle.process.pid})"
        log = self.query_one("#log", RichLog)
        for line in self._handle.log:
            log.write(line)
        self.set_interval(0.3, self._drain)
        self._last_len = len(self._handle.log)

    def _drain(self) -> None:
        log = self.query_one("#log", RichLog)
        new_lines = list(self._handle.log)[self._last_len :]
        for line in new_lines:
            log.write(line)
        self._last_len = len(self._handle.log)

    async def action_kill(self) -> None:
        await self.app.server_manager.stop(self._handle)
        self.app.pop_screen()
