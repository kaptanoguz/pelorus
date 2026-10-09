"""Runs ``ShipSync`` rounds on the ship server, on a timer, in a background thread.

One round at a time. A round that cannot reach the office is not an error: the state is ``offline`` and the next
round tries again. ``ChainDiverged`` (or a request the office refuses) stops the runner in ``halted`` with the
reason; a person has to look at it, retrying will not fix it.
"""

from __future__ import annotations

import threading
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime

from ..store import SqliteEventStore
from .ship import ChainDiverged, LinkDown, ShipSync, SyncError


@dataclass(frozen=True)
class RunnerStatus:
    state: str  # "online" | "offline" | "halted"
    last_success_at: datetime | None
    unsent_events: int
    detail: str | None


class ShipSyncRunner:
    def __init__(
        self,
        sync: ShipSync,
        store: SqliteEventStore,
        interval_s: float = 60.0,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        self._sync = sync
        self._store = store
        self._interval = interval_s
        self._clock = clock
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._lock = threading.Lock()
        self._state = "offline"
        self._last_success: datetime | None = None
        self._office_seq = 0
        self._detail: str | None = "Not synced yet"

    def start(self) -> None:
        self._thread = threading.Thread(target=self._loop, name="pelorus-office-sync", daemon=True)
        self._thread.start()

    def close(self) -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=5)
        self._sync.close()

    def status(self) -> RunnerStatus:
        with self._lock:
            local_seq, _ = self._store.head()
            return RunnerStatus(
                state=self._state,
                last_success_at=self._last_success,
                unsent_events=max(0, local_seq - self._office_seq),
                detail=self._detail,
            )

    def run_once(self) -> None:
        """One round; records the outcome. Never raises."""
        try:
            report = self._sync.run()
        except LinkDown as e:
            self._set("offline", detail=f"Office unreachable: {e}")
        except ChainDiverged as e:
            self._set("halted", detail=str(e))
        except SyncError as e:
            self._set("halted", detail=str(e))
        except Exception as e:  # noqa: BLE001 - the loop must survive anything
            self._set("offline", detail=f"Sync round failed: {e}")
        else:
            with self._lock:
                self._state, self._detail = "online", None
                self._last_success = self._clock()
                if report.ship_head is not None:
                    self._office_seq = report.ship_head.sequence

    def _set(self, state: str, detail: str) -> None:
        with self._lock:
            self._state, self._detail = state, detail

    def _loop(self) -> None:
        while not self._stop.is_set():
            if self.status().state != "halted":
                self.run_once()
            self._stop.wait(self._interval)
