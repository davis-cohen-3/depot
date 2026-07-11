import socket

from depot.ports import PORT_BASE, PORT_SPAN, allocate_port, seed_port


def test_seed_port_deterministic() -> None:
    assert seed_port("melting-v1", "wt-a") == seed_port("melting-v1", "wt-a")


def test_seed_port_in_range() -> None:
    for i in range(50):
        assert PORT_BASE <= seed_port("proj", f"wt-{i}") < PORT_BASE + PORT_SPAN


def test_seed_port_spreads_across_worktrees() -> None:
    ports = {seed_port("melting-v1", f"wt-{i}") for i in range(50)}
    assert len(ports) >= 45  # sha256 spread; a rare collision or two is acceptable


def test_allocate_returns_seed_when_free() -> None:
    port = allocate_port("proj", "wt")
    # The seed could legitimately be squatted by another process on this
    # machine, so only pin the strict equality when it is actually free.
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        try:
            sock.bind(("", seed_port("proj", "wt")))
        except OSError:
            return
    assert port == seed_port("proj", "wt")


def test_allocate_probes_past_bound_port() -> None:
    first = allocate_port("proj", "wt")
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", first))
        second = allocate_port("proj", "wt")
    assert second != first
    assert PORT_BASE <= second < PORT_BASE + PORT_SPAN


def test_allocate_respects_taken() -> None:
    seed = seed_port("proj", "wt")
    assert allocate_port("proj", "wt", taken={seed}) != seed
