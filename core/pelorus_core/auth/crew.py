"""Crew accounts on board: who may sign, in which roles, with which PIN hash.

Kept in its own SQLite table, next to the event log but outside it. The
table is ship-local and is never synced: PIN hashes do not leave the ship.
What reaches the record is the signature itself, with the signer, rank, role
and ``method="pin+sha256-chain"``.
"""

from __future__ import annotations

import sqlite3
import threading
from datetime import datetime

from pydantic import AwareDatetime, Field, model_validator

from ..models import Model, Officer, Rank
from .roles import ROLE_RANKS, Role

_SCHEMA = """
CREATE TABLE IF NOT EXISTS crew_credentials (
    user_id         TEXT PRIMARY KEY,
    body            TEXT NOT NULL,
    pin_hash        TEXT NOT NULL,
    failed_attempts INTEGER NOT NULL DEFAULT 0,
    locked_until    TEXT,
    lock_level      INTEGER NOT NULL DEFAULT 0,
    pin_temporary   INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS applied_assignments (assignment_id TEXT PRIMARY KEY);
"""


class CrewMember(Model):
    """A person who can sign. ``user_id`` is the ``officer_id`` on every
    signature and event they write."""

    user_id: str = Field(min_length=1, pattern=r"^[A-Za-z0-9._-]+$")
    name: str = Field(min_length=1)
    rank: Rank
    roles: tuple[Role, ...] = ()
    active: bool = True

    @model_validator(mode="after")
    def _roles_fit_rank(self) -> CrewMember:
        for role in self.roles:
            if self.rank not in ROLE_RANKS[role]:
                raise ValueError(f"{self.rank} cannot hold the {role} role")
        if len(set(self.roles)) != len(self.roles):
            raise ValueError("roles repeat")
        return self

    def officer(self) -> Officer:
        return Officer(officer_id=self.user_id, name=self.name, rank=self.rank)


class CrewCredential(Model):
    member: CrewMember
    pin_hash: str
    failed_attempts: int = 0
    locked_until: AwareDatetime | None = None
    lock_level: int = Field(default=0, ge=0, description="Lockouts since the last right PIN; sets the next lock time.")
    pin_temporary: bool = Field(
        default=False, description="Set by the office: the PIN only works to choose a new one (no signing)."
    )


class CrewDirectory:
    """SQLite table of crew credentials. Can share the ship's database file."""

    def __init__(self, path: str = ":memory:") -> None:
        self._db = sqlite3.connect(path, isolation_level=None, check_same_thread=False)
        self._db.execute("PRAGMA journal_mode=WAL")
        self._db.execute("PRAGMA busy_timeout=5000")
        self._db.execute("PRAGMA synchronous=FULL")  # a power cut must not lose a committed change
        self._db.executescript(_SCHEMA)
        try:  # databases made before the escalating lockout
            self._db.execute("ALTER TABLE crew_credentials ADD COLUMN lock_level INTEGER NOT NULL DEFAULT 0")
        except sqlite3.OperationalError:
            pass
        try:  # databases made before office-assigned accounts
            self._db.execute("ALTER TABLE crew_credentials ADD COLUMN pin_temporary INTEGER NOT NULL DEFAULT 0")
        except sqlite3.OperationalError:
            pass
        self._lock = threading.Lock()

    def close(self) -> None:
        self._db.close()

    def get(self, user_id: str) -> CrewCredential | None:
        with self._lock:
            row = self._db.execute(
                "SELECT body, pin_hash, failed_attempts, locked_until, lock_level, pin_temporary "
                "FROM crew_credentials WHERE user_id = ?",
                (user_id,),
            ).fetchone()
        if row is None:
            return None
        return CrewCredential(
            member=CrewMember.model_validate_json(row[0]),
            pin_hash=row[1],
            failed_attempts=row[2],
            locked_until=datetime.fromisoformat(row[3]) if row[3] else None,
            lock_level=row[4],
            pin_temporary=bool(row[5]),
        )

    def members(self) -> list[CrewMember]:
        with self._lock:
            rows = self._db.execute("SELECT body FROM crew_credentials ORDER BY user_id").fetchall()
        return [CrewMember.model_validate_json(r[0]) for r in rows]

    def mark_assignment_applied(self, assignment_id: str) -> bool:
        """True the first time an office assignment is seen; False when it was applied before (its ack was lost)."""
        with self._lock:
            self._db.execute("INSERT OR IGNORE INTO applied_assignments (assignment_id) VALUES (?)", (assignment_id,))
            # changes(), not cursor.rowcount: some Python/SQLite builds report -1 for this statement.
            return self._db.execute("SELECT changes()").fetchone()[0] == 1

    def is_empty(self) -> bool:
        with self._lock:
            return self._db.execute("SELECT 1 FROM crew_credentials LIMIT 1").fetchone() is None

    def insert(self, member: CrewMember, pin_hash: str) -> None:
        with self._lock:
            try:
                self._db.execute(
                    "INSERT INTO crew_credentials (user_id, body, pin_hash) VALUES (?, ?, ?)",
                    (member.user_id, member.model_dump_json(), pin_hash),
                )
            except sqlite3.IntegrityError as e:
                raise KeyError(f"{member.user_id} already enrolled") from e

    def put(self, cred: CrewCredential) -> None:
        with self._lock:
            self._db.execute(
                "UPDATE crew_credentials SET body = ?, pin_hash = ?, failed_attempts = ?, "
                "locked_until = ?, lock_level = ?, pin_temporary = ? "
                "WHERE user_id = ?",
                (
                    cred.member.model_dump_json(),
                    cred.pin_hash,
                    cred.failed_attempts,
                    cred.locked_until.isoformat() if cred.locked_until else None,
                    cred.lock_level,
                    int(cred.pin_temporary),
                    cred.member.user_id,
                ),
            )
