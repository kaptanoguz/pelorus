"""asyncio readers that feed lines into a ``NavState``.

- ``UdpSource``: NMEA 0183 broadcast on the bridge LAN (a multiplexer's UDP
  output or IEC 61162-450 style, usually port 10110).
- ``TcpSource``: a multiplexer or gateway that serves NMEA 0183 over TCP, or a
  Signal K server's TCP delta stream (port 8375).
- ``WebSocketSource``: a Signal K server's WebSocket delta stream (needs the ``websockets`` package).
- ``SerialSource``: an RS-422/USB serial line. Needs the optional
  ``pyserial-asyncio`` package (``pip install -e ".[serial]"``).

All sources run as tasks on one event loop. A source that fails or closes is
reopened with a growing pause (1 s up to 30 s); the failure is kept in
``NmeaListener.source_errors`` and the snapshot reports ``no_feed`` once the
data is older than ``NavState.max_fix_age_s``.

Inside an asyncio application, ``await listener.run()``. From synchronous
code (the checklist engine, a desktop UI), ``listener.start()`` runs the loop
in a background thread and ``listener.stop()`` ends it.
"""

from __future__ import annotations

import asyncio
import contextlib
import threading
from collections.abc import AsyncIterator, Sequence
from typing import Protocol

from pelorus_core.nmea.state import NavState

_LINE_LIMIT = 64 * 1024  # a Signal K delta can be long; an NMEA line is at most 82 characters


class LineSource(Protocol):
    name: str

    def lines(self) -> AsyncIterator[str]:
        """Yield lines while the source is open. May raise ``OSError``; the listener reopens it."""
        ...


def _decode(raw: bytes) -> str:
    return raw.decode("ascii", errors="replace").strip()


async def _stream_lines(reader: asyncio.StreamReader, name: str) -> AsyncIterator[str]:
    while True:
        try:
            raw = await reader.readuntil(b"\n")
        except asyncio.IncompleteReadError as exc:
            if exc.partial.strip():
                yield _decode(exc.partial)
            raise ConnectionError(f"{name} closed the connection") from None
        except asyncio.LimitOverrunError:
            await reader.read(_LINE_LIMIT)  # no line end in sight: not NMEA, drop it
            continue
        if raw.strip():
            yield _decode(raw)


class _UdpProtocol(asyncio.DatagramProtocol):
    def __init__(self, queue: asyncio.Queue[bytes | Exception]) -> None:
        self.queue = queue

    def datagram_received(self, data: bytes, addr: object) -> None:
        with contextlib.suppress(asyncio.QueueFull):  # reader stalled; newer data will follow
            self.queue.put_nowait(data)

    def error_received(self, exc: Exception) -> None:
        with contextlib.suppress(asyncio.QueueFull):
            self.queue.put_nowait(exc)


class UdpSource:
    def __init__(self, port: int = 10110, bind: str = "0.0.0.0") -> None:
        self.port = port
        self.bind = bind
        self.name = f"udp://{bind}:{port}"

    async def lines(self) -> AsyncIterator[str]:
        queue: asyncio.Queue[bytes | Exception] = asyncio.Queue(maxsize=10_000)
        loop = asyncio.get_running_loop()
        transport, _ = await loop.create_datagram_endpoint(
            lambda: _UdpProtocol(queue), local_addr=(self.bind, self.port)
        )
        try:
            while True:
                item = await queue.get()
                if isinstance(item, Exception):
                    raise item
                for line in item.split(b"\n"):
                    if line.strip():
                        yield _decode(line)
        finally:
            transport.close()


class TcpSource:
    def __init__(self, host: str, port: int = 10110) -> None:
        self.host = host
        self.port = port
        self.name = f"tcp://{host}:{port}"

    async def lines(self) -> AsyncIterator[str]:
        reader, writer = await asyncio.wait_for(
            asyncio.open_connection(self.host, self.port, limit=_LINE_LIMIT), timeout=5
        )
        try:
            async for line in _stream_lines(reader, self.name):
                yield line
        finally:
            writer.close()


class WebSocketSource:
    """A Signal K server's WebSocket stream (``ws://host:3000/signalk/v1/stream?subscribe=all``)."""

    def __init__(self, host: str, port: int = 3000, path: str = "/signalk/v1/stream?subscribe=all") -> None:
        self.url = f"ws://{host}:{port}{path}"
        self.name = self.url

    async def lines(self) -> AsyncIterator[str]:
        try:
            from websockets.asyncio.client import connect
            from websockets.exceptions import WebSocketException
        except ImportError as exc:  # pragma: no cover - depends on the install
            raise RuntimeError('Signal K WebSocket input needs websockets: pip install -e ".[ship]"') from exc
        try:
            async with connect(self.url, open_timeout=5, max_size=_LINE_LIMIT) as ws:
                async for message in ws:
                    text = message if isinstance(message, str) else message.decode("utf-8", errors="replace")
                    for line in text.splitlines():
                        if line.strip():
                            yield line.strip()
        except WebSocketException as exc:
            raise ConnectionError(f"{self.url}: {exc}") from exc


class SerialSource:
    def __init__(self, device: str, baudrate: int = 4800) -> None:
        self.device = device
        self.baudrate = baudrate
        self.name = f"serial://{device}@{baudrate}"

    async def lines(self) -> AsyncIterator[str]:
        try:
            import serial_asyncio  # type: ignore[import-not-found]
        except ImportError as exc:  # pragma: no cover - depends on the install
            raise RuntimeError('serial input needs pyserial-asyncio: pip install -e ".[serial]"') from exc
        reader, writer = await serial_asyncio.open_serial_connection(
            url=self.device, baudrate=self.baudrate, limit=_LINE_LIMIT
        )
        try:
            async for line in _stream_lines(reader, self.name):
                yield line
        finally:
            writer.close()


class NmeaListener:
    """Runs every source on one event loop and feeds its lines to ``state``."""

    def __init__(self, state: NavState, sources: Sequence[LineSource]) -> None:
        self.state = state
        self.sources = list(sources)
        self.source_errors: dict[str, str] = {}
        self._thread: threading.Thread | None = None
        self._loop: asyncio.AbstractEventLoop | None = None
        self._main: asyncio.Task[None] | None = None

    async def run(self) -> None:
        """Run until cancelled."""
        async with asyncio.TaskGroup() as group:
            for source in self.sources:
                group.create_task(self._run_source(source), name=f"nmea {source.name}")

    async def _run_source(self, source: LineSource) -> None:
        pause = 1.0
        while True:
            try:
                async for line in source.lines():
                    self.state.feed_line(line)
                    pause = 1.0
                    self.source_errors.pop(source.name, None)
                raise ConnectionError(f"{source.name} ended")
            except (OSError, RuntimeError, TimeoutError) as exc:
                self.source_errors[source.name] = f"{type(exc).__name__}: {exc}"
            await asyncio.sleep(pause)
            pause = min(pause * 2, 30.0)

    # --- for synchronous callers ------------------------------------------

    def start(self) -> None:
        """Run the listener in a background thread with its own event loop."""
        if self._thread is not None:
            return
        ready = threading.Event()

        def main() -> None:
            loop = asyncio.new_event_loop()
            self._loop = loop
            self._main = loop.create_task(self.run())
            ready.set()
            with contextlib.suppress(asyncio.CancelledError):
                loop.run_until_complete(self._main)
            loop.close()

        self._thread = threading.Thread(target=main, name="nmea listener", daemon=True)
        self._thread.start()
        ready.wait()

    def stop(self, timeout: float = 5.0) -> None:
        if self._thread is None or self._loop is None or self._main is None:
            return
        self._loop.call_soon_threadsafe(self._main.cancel)
        self._thread.join(timeout)
        self._thread = self._loop = self._main = None

    def __enter__(self) -> NmeaListener:
        self.start()
        return self

    def __exit__(self, *exc: object) -> None:
        self.stop()
