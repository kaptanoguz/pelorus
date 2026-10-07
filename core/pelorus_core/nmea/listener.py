"""Background readers that feed lines into a ``NavState``.

- ``UdpSource``: NMEA 0183 broadcast on the bridge LAN (IEC 61162-450 style
  UDP or a multiplexer's plain UDP output, usually port 10110).
- ``TcpSource``: a multiplexer or gateway that serves NMEA 0183 over TCP, or a
  Signal K server's TCP delta stream (port 8375). Reconnects on its own.
- ``SerialSource``: an RS-422/USB serial line. Needs the optional ``pyserial``
  package (``pip install -e ".[serial]"``).

Each source runs in its own daemon thread. A source that fails is retried
with a growing pause (1 s up to 30 s); the failure is kept in
``NmeaListener.source_errors`` and the snapshot turns ``unavailable`` once
the data is older than ``NavState.max_fix_age_s``.
"""

from __future__ import annotations

import socket
import threading
from collections.abc import Iterator, Sequence
from typing import Protocol

from pelorus_core.nmea.state import NavState

_READ_TIMEOUT_S = 1.0


class LineSource(Protocol):
    name: str

    def lines(self, stop: threading.Event) -> Iterator[str]:
        """Yield lines until ``stop`` is set. May raise ``OSError``; the listener retries."""
        ...


def _split(buffer: bytes, chunk: bytes) -> tuple[list[str], bytes]:
    buffer += chunk
    *complete, rest = buffer.split(b"\n")
    if len(rest) > 4096:  # no line end in sight: not NMEA, drop it
        rest = b""
    return [c.decode("ascii", errors="replace").strip() for c in complete if c.strip()], rest


class UdpSource:
    def __init__(self, port: int = 10110, bind: str = "0.0.0.0") -> None:
        self.port = port
        self.bind = bind
        self.name = f"udp://{bind}:{port}"

    def lines(self, stop: threading.Event) -> Iterator[str]:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            sock.bind((self.bind, self.port))
            sock.settimeout(_READ_TIMEOUT_S)
            while not stop.is_set():
                try:
                    data, _ = sock.recvfrom(65535)
                except TimeoutError:
                    continue
                lines, _ = _split(b"", data + b"\n")
                yield from lines


class TcpSource:
    def __init__(self, host: str, port: int = 10110) -> None:
        self.host = host
        self.port = port
        self.name = f"tcp://{host}:{port}"

    def lines(self, stop: threading.Event) -> Iterator[str]:
        with socket.create_connection((self.host, self.port), timeout=5) as sock:
            sock.settimeout(_READ_TIMEOUT_S)
            buffer = b""
            while not stop.is_set():
                try:
                    chunk = sock.recv(4096)
                except TimeoutError:
                    continue
                if not chunk:
                    raise ConnectionError(f"{self.name} closed the connection")
                lines, buffer = _split(buffer, chunk)
                yield from lines


class SerialSource:
    def __init__(self, device: str, baudrate: int = 4800) -> None:
        self.device = device
        self.baudrate = baudrate
        self.name = f"serial://{device}@{baudrate}"

    def lines(self, stop: threading.Event) -> Iterator[str]:
        try:
            import serial  # type: ignore[import-not-found]
        except ImportError as exc:  # pragma: no cover - depends on the install
            raise RuntimeError('serial input needs pyserial: pip install -e ".[serial]"') from exc
        with serial.Serial(self.device, self.baudrate, timeout=_READ_TIMEOUT_S) as port:
            buffer = b""
            while not stop.is_set():
                chunk = port.read(port.in_waiting or 1)
                if chunk:
                    lines, buffer = _split(buffer, chunk)
                    yield from lines


class NmeaListener:
    """Runs each source in a daemon thread and feeds its lines to ``state``."""

    def __init__(self, state: NavState, sources: Sequence[LineSource]) -> None:
        self.state = state
        self.sources = list(sources)
        self.source_errors: dict[str, str] = {}
        self._stop = threading.Event()
        self._threads: list[threading.Thread] = []

    def start(self) -> None:
        if self._threads:
            return
        self._stop.clear()
        for source in self.sources:
            t = threading.Thread(target=self._run, args=(source,), name=f"nmea {source.name}", daemon=True)
            t.start()
            self._threads.append(t)

    def stop(self, timeout: float = 5.0) -> None:
        self._stop.set()
        for t in self._threads:
            t.join(timeout)
        self._threads.clear()

    def __enter__(self) -> NmeaListener:
        self.start()
        return self

    def __exit__(self, *exc: object) -> None:
        self.stop()

    def _run(self, source: LineSource) -> None:
        pause = 1.0
        while not self._stop.is_set():
            try:
                for line in source.lines(self._stop):
                    self.state.feed_line(line)
                    pause = 1.0
                    self.source_errors.pop(source.name, None)
            except (OSError, RuntimeError) as exc:
                self.source_errors[source.name] = f"{type(exc).__name__}: {exc}"
            self._stop.wait(pause)
            pause = min(pause * 2, 30.0)
