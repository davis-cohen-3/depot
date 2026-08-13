"""Every active module imports cleanly — catches syntax errors and broken dependencies."""

from depot import cli, config, doctor, install, ports, project_registry, worktrees
from depot.daemon import (
    app,
    artifacts,
    bridge,
    confine,
    dev_servers,
    diff,
    env,
    events,
    launch,
    middleware,
    reconcile,
    store,
    tmux,
    tree,
)


def test_modules_import() -> None:
    for module in (
        cli,
        config,
        doctor,
        install,
        ports,
        project_registry,
        worktrees,
        app,
        artifacts,
        bridge,
        confine,
        dev_servers,
        diff,
        env,
        events,
        launch,
        middleware,
        reconcile,
        store,
        tmux,
        tree,
    ):
        assert module.__name__
