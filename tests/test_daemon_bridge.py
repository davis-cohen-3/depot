from __future__ import annotations

import asyncio

import pytest

from depot.daemon.bridge import PtyBridge


async def read_all(bridge: PtyBridge, limit_seconds: float = 5.0) -> bytes:
    out = b""
    async with asyncio.timeout(limit_seconds):
        while True:
            chunk = await bridge.read()
            if chunk == b"":
                return out
            out += chunk


@pytest.mark.asyncio
async def test_child_stdout_arrives_through_read() -> None:
    bridge = PtyBridge(["/bin/sh", "-c", "printf hello-from-child"])
    await bridge.start()
    try:
        assert b"hello-from-child" in await read_all(bridge)
    finally:
        await bridge.close()


@pytest.mark.asyncio
async def test_written_bytes_reach_the_child() -> None:
    bridge = PtyBridge(["/bin/cat"])
    await bridge.start()
    try:
        bridge.write(b"ping\n")
        received = b""
        async with asyncio.timeout(5):
            while b"ping" not in received:
                received += await bridge.read()
    finally:
        await bridge.close()


@pytest.mark.asyncio
async def test_resize_changes_winsize_seen_by_child() -> None:
    bridge = PtyBridge(["/bin/sh", "-c", "sleep 0.4; stty size"])
    await bridge.start()
    try:
        bridge.resize(cols=101, rows=41)
        assert b"41 101" in await read_all(bridge)
    finally:
        await bridge.close()


@pytest.mark.asyncio
async def test_flood_is_bounded_and_lossless() -> None:
    total = 2_000_000
    bridge = PtyBridge(
        ["/bin/sh", "-c", f"head -c {total} /dev/zero | tr '\\0' 'x'"], max_pending=8
    )
    await bridge.start()
    received = 0
    max_seen = 0
    try:
        async with asyncio.timeout(30):
            while True:
                max_seen = max(max_seen, bridge._queue.qsize())
                chunk = await bridge.read()
                if chunk == b"":
                    break
                assert chunk == b"x" * len(chunk)
                received += len(chunk)
                await asyncio.sleep(0)
    finally:
        await bridge.close()

    assert received == total
    assert max_seen <= 8


@pytest.mark.asyncio
async def test_write_and_resize_after_child_death_do_not_raise() -> None:
    bridge = PtyBridge(["/bin/sh", "-c", "exit 0"])
    await bridge.start()
    try:
        assert await read_all(bridge) is not None
        bridge.write(b"into the void")
        bridge.resize(cols=80, rows=24)
    finally:
        await bridge.close()


@pytest.mark.asyncio
async def test_close_kills_running_child() -> None:
    bridge = PtyBridge(["/bin/cat"])
    await bridge.start()
    proc = bridge._proc
    assert proc is not None and proc.returncode is None

    await bridge.close()

    assert proc.returncode is not None
