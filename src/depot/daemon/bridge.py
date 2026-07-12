"""Owned pty <-> async pump: one PtyBridge per viewer WebSocket."""

from __future__ import annotations

import asyncio
import fcntl
import os
import pty
import signal
import struct
import termios

_CHUNK = 65536
_EOF = b""


class PtyBridge:
    """Spawns cmd on a pty and pumps its output through a bounded queue.

    Backpressure: when the queue is full we stop reading the master fd — the
    kernel pty buffer fills and the child blocks. Nothing is dropped and
    nothing buffers unbounded in our memory.
    """

    def __init__(
        self, cmd: list[str], max_pending: int = 32, env: dict[str, str] | None = None
    ) -> None:
        self.cmd = cmd
        self.max_pending = max_pending
        self.env = env
        self._queue: asyncio.Queue[bytes] = asyncio.Queue()
        self._master = -1
        self._proc: asyncio.subprocess.Process | None = None
        self._paused = False
        self._eof = False
        self._pending_in = b""
        self._flushing = False

    async def start(self) -> None:
        self._master, slave = pty.openpty()
        os.set_blocking(self._master, False)
        try:
            self._proc = await asyncio.create_subprocess_exec(
                *self.cmd,
                stdin=slave,
                stdout=slave,
                stderr=slave,
                start_new_session=True,
                env=self.env,
            )
        finally:
            os.close(slave)
        asyncio.get_running_loop().add_reader(self._master, self._on_readable)

    def _on_readable(self) -> None:
        try:
            chunk = os.read(self._master, _CHUNK)
        except BlockingIOError:
            return
        except OSError:
            chunk = _EOF  # macOS raises EIO once the last slave fd is gone
        self._queue.put_nowait(chunk)
        if chunk == _EOF:
            self._eof = True
            asyncio.get_running_loop().remove_reader(self._master)
        elif self._queue.qsize() >= self.max_pending:
            self._paused = True
            asyncio.get_running_loop().remove_reader(self._master)

    async def read(self) -> bytes:
        chunk = await self._queue.get()
        if self._paused and self._queue.qsize() <= self.max_pending // 2:
            self._paused = False
            asyncio.get_running_loop().add_reader(self._master, self._on_readable)
        return chunk

    def write(self, data: bytes) -> None:
        # A dead child makes the master fd raise EIO — treat like typing at EOF.
        self._pending_in += data
        self._flush_input()

    def _flush_input(self) -> None:
        loop = asyncio.get_running_loop()
        try:
            written = os.write(self._master, self._pending_in)
            self._pending_in = self._pending_in[written:]
        except BlockingIOError:
            pass
        except OSError:
            self._pending_in = b""
            return
        if self._pending_in and not self._flushing:
            self._flushing = True
            loop.add_writer(self._master, self._on_writable)
        elif not self._pending_in and self._flushing:
            self._flushing = False
            loop.remove_writer(self._master)

    def _on_writable(self) -> None:
        self._flush_input()

    def resize(self, cols: int, rows: int) -> None:
        winsize = struct.pack("HHHH", rows, cols, 0, 0)
        try:
            fcntl.ioctl(self._master, termios.TIOCSWINSZ, winsize)
            if self._proc is not None and self._proc.returncode is None:
                # The child may lack a controlling tty, so deliver SIGWINCH ourselves.
                os.kill(self._proc.pid, signal.SIGWINCH)
        except (OSError, ProcessLookupError):
            pass

    async def close(self) -> None:
        loop = asyncio.get_running_loop()
        if self._master >= 0:
            if not self._eof and not self._paused:
                loop.remove_reader(self._master)
            if self._flushing:
                self._flushing = False
                loop.remove_writer(self._master)
            os.close(self._master)
            self._master = -1
        if self._proc is not None and self._proc.returncode is None:
            self._proc.kill()
        if self._proc is not None:
            await self._proc.wait()
