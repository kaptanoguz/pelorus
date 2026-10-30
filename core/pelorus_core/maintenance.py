"""Keeping the ship's record safe: scheduled backups and a chain check that does not wait for an export.

The ship database is the only copy of the log until the office has synced it. Two jobs run on the ship
server in the background:

- **Chain check.** The whole hash chain is verified at start and then every ``verify_every`` (default 6 h). A
  chain that fails is reported (log, ``/v1/system/integrity``, ``/health``); the ship keeps accepting entries,
  because stopping the log is worse than a flagged one, and the office sync refuses a diverged chain anyway.
- **Backup.** A consistent copy of the database file (``PELORUS_BACKUP_DIR``, default ``backups/`` next to the
  database) every ``backup_every`` (default 1 h), only when the chain moved since the last copy. Each copy is
  opened and checked (SQLite ``integrity_check``, event count, chain head) before it counts; a bad copy is
  removed. ``PELORUS_BACKUP_COPY_DIR`` (a USB disk, another drive) gets a second copy of each one. The last
  ``keep`` copies of each directory stay.

A backup on the same disk does not survive the disk. The copy directory and the office mirror are for that.
"""

from __future__ import annotations

import logging
import shutil
import sqlite3
import threading
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from .hashing import ChainError, verify_chain
from .store import SqliteEventStore

log = logging.getLogger(__name__)

PREFIX = "auto-"  # the updater's pre-update copies use "pelorus-"; the two rotate separately
DEFAULT_KEEP = 24


def _now() -> datetime:
    return datetime.now(UTC)


@dataclass
class IntegrityState:
    chain: str = "pending"  # pending | ok | failed
    chain_events: int = 0
    chain_checked_at: datetime | None = None
    chain_error: str | None = None
    backup_at: datetime | None = None
    backup_file: str | None = None
    backup_head: int = 0
    backup_error: str | None = None
    copy_error: str | None = None
    backups: list[str] = field(default_factory=list)


class IntegrityMonitor:
    def __init__(
        self,
        store: SqliteEventStore,
        backup_dir: Path | None,
        copy_dir: Path | None = None,
        verify_every: timedelta = timedelta(hours=6),
        backup_every: timedelta = timedelta(hours=1),
        keep: int = DEFAULT_KEEP,
        clock: Callable[[], datetime] = _now,
    ) -> None:
        self.store, self.backup_dir, self.copy_dir = store, backup_dir, copy_dir
        self.verify_every, self.backup_every, self.keep, self.clock = verify_every, backup_every, keep, clock
        self.state = IntegrityState()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._lock = threading.Lock()  # one check or backup at a time

    # -- jobs ---------------------------------------------------------------------------------------------

    def verify(self) -> IntegrityState:
        with self._lock:
            try:
                n = verify_chain(self.store.read_all())
            except ChainError as e:
                self.state.chain, self.state.chain_error = "failed", str(e)
                log.error("hash chain check FAILED: %s", e)
            except sqlite3.Error as e:  # the file itself is unreadable
                self.state.chain, self.state.chain_error = "failed", f"database error: {e}"
                log.error("hash chain check could not read the database: %s", e)
            else:
                self.state.chain, self.state.chain_error, self.state.chain_events = "ok", None, n
            self.state.chain_checked_at = self.clock()
            return self.state

    def backup(self, force: bool = False) -> Path | None:
        """One verified copy; None when there is nowhere to write, nothing new, or the copy did not check out."""
        if self.backup_dir is None:
            return None
        with self._lock:
            head, head_hash = self.store.head()
            if not force and head == self.state.backup_head and self.state.backup_file:
                return None
            stamp = self.clock().strftime("%Y%m%dT%H%M%SZ")
            dest = self.backup_dir / f"{PREFIX}{stamp}-seq{head}.sqlite"
            try:
                self.backup_dir.mkdir(parents=True, exist_ok=True)
                self.store.backup(str(dest))
                _check_copy(dest, head, head_hash)
            except (OSError, sqlite3.Error, ValueError, ChainError) as e:
                dest.unlink(missing_ok=True)
                self.state.backup_error = str(e)
                log.error("backup failed: %s", e)
                return None
            self.state.backup_error = None
            self.state.backup_at, self.state.backup_file, self.state.backup_head = self.clock(), dest.name, head
            _rotate(self.backup_dir, self.keep)
            self.state.backups = sorted(p.name for p in self.backup_dir.glob(f"{PREFIX}*.sqlite"))
            self._copy_out(dest)
            return dest

    def _copy_out(self, src: Path) -> None:
        if self.copy_dir is None:
            return
        try:
            self.copy_dir.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, self.copy_dir / src.name)
            _rotate(self.copy_dir, self.keep)
            self.state.copy_error = None
        except OSError as e:  # unplugged disk, full disk: the local copy stands, the failure is shown
            self.state.copy_error = str(e)
            log.error("backup copy to %s failed: %s", self.copy_dir, e)

    # -- schedule -----------------------------------------------------------------------------------------

    def start(self) -> None:
        if self._thread is None:
            self._thread = threading.Thread(target=self._run, name="pelorus-integrity", daemon=True)
            self._thread.start()

    def close(self) -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=5)

    def _run(self) -> None:
        next_verify = next_backup = self.clock()
        while not self._stop.is_set():
            now = self.clock()
            try:
                if now >= next_verify:
                    self.verify()
                    next_verify = now + self.verify_every
                if now >= next_backup:
                    self.backup()
                    next_backup = now + self.backup_every
            except Exception:  # a job must never take the loop down
                log.exception("integrity job failed")
            self._stop.wait(30)

    def summary(self) -> str:
        """For /health: ok | failed | pending (chain), and a failed backup also reads as failed."""
        if self.state.chain == "failed" or self.state.backup_error:
            return "failed"
        return self.state.chain


def _check_copy(path: Path, head: int, head_hash: str) -> None:
    """The copy must open, pass SQLite's own check and end at the chain head it was taken at."""
    db = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    try:
        result = db.execute("PRAGMA integrity_check").fetchone()
        if not result or result[0] != "ok":
            raise ValueError(f"copy failed integrity_check: {result}")
        row = db.execute("SELECT sequence, hash FROM events ORDER BY sequence DESC LIMIT 1").fetchone()
        if head and (row is None or row[0] < head):
            raise ValueError("copy is missing events")
        if head and row[0] == head and row[1] != head_hash:
            raise ValueError("copy ends at a different hash than the chain head")
    finally:
        db.close()


def _rotate(directory: Path, keep: int) -> None:
    for old in sorted(directory.glob(f"{PREFIX}*.sqlite"))[:-keep]:
        old.unlink(missing_ok=True)


def create_router(monitor: IntegrityMonitor) -> Any:
    from fastapi import APIRouter

    router = APIRouter(prefix="/v1/system", tags=["integrity"])

    @router.get("/integrity")
    def integrity() -> dict[str, Any]:
        s = monitor.state
        return {
            "status": monitor.summary(),
            "chain": {
                "status": s.chain,
                "events": s.chain_events,
                "checked_at": s.chain_checked_at,
                "error": s.chain_error,
            },
            "backup": {
                "enabled": monitor.backup_dir is not None,
                "last_at": s.backup_at,
                "last_file": s.backup_file,
                "error": s.backup_error,
                "second_copy": monitor.copy_dir is not None,
                "second_copy_error": s.copy_error,
                "kept": s.backups,
            },
        }

    return router
