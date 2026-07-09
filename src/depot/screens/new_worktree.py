from textual.app import ComposeResult
from textual.containers import Vertical, Horizontal
from textual.screen import ModalScreen
from textual.widgets import Button, Input, Label

from depot.config import Project


class NewWorktreeScreen(ModalScreen[str | None]):
    """Prompts for a branch name. Dismisses with the branch name, or None if cancelled."""

    DEFAULT_CSS = """
    NewWorktreeScreen {
        align: center middle;
    }
    #dialog {
        width: 70;
        height: auto;
        border: thick $accent;
        padding: 1 2;
        background: $surface;
    }
    #buttons {
        height: auto;
        align: right middle;
        padding-top: 1;
    }
    Button {
        margin-left: 1;
    }
    """

    def __init__(self, project: Project) -> None:
        super().__init__()
        self._project = project

    def compose(self) -> ComposeResult:
        with Vertical(id="dialog"):
            yield Label(f"New worktree: {self._project.name}")
            yield Input(placeholder="branch name (e.g. feat/oauth-retry)", id="branch")
            yield Label(f"→ {self._project.worktree_root}/<last-segment>", id="hint")
            with Horizontal(id="buttons"):
                yield Button("Cancel", id="cancel")
                yield Button("Create", id="create", variant="success")

    def on_mount(self) -> None:
        self.query_one("#branch", Input).focus()

    def on_input_submitted(self, event: Input.Submitted) -> None:
        self._submit()

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "create":
            self._submit()
        else:
            self.dismiss(None)

    def _submit(self) -> None:
        branch = self.query_one("#branch", Input).value.strip()
        self.dismiss(branch or None)
