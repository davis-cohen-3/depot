from __future__ import annotations

from textual.app import App

from depot.config import Project, load_projects
from depot.screens.dashboard import DashboardScreen
from depot.servers import ServerManager


class DepotApp(App):
    TITLE = "Depot"

    CSS = """
    #tree {
        height: 1fr;
    }
    #detail {
        height: 3;
        border-top: solid $accent;
        padding: 0 1;
        content-align: left middle;
    }
    """

    def __init__(self, projects: list[Project] | None = None) -> None:
        super().__init__()
        self.projects = projects if projects is not None else load_projects()
        self.server_manager = ServerManager()

    def on_mount(self) -> None:
        self.push_screen(DashboardScreen())


def main() -> None:
    DepotApp().run()


if __name__ == "__main__":
    main()
