"""Every module imports cleanly — catches syntax errors and broken deps."""

from depot import app, config, ports, pr_status, servers, worktrees
from depot.screens import confirm, dashboard, logs, new_worktree


def test_modules_import() -> None:
    for module in (
        app,
        config,
        ports,
        pr_status,
        servers,
        worktrees,
        confirm,
        dashboard,
        logs,
        new_worktree,
    ):
        assert module.__name__
