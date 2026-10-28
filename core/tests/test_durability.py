"""Every ship-side SQLite file commits with synchronous=FULL: a power cut must not lose a committed change."""

from pelorus_core.auth.crew import CrewDirectory
from pelorus_core.crew_assign import AssignmentStore

FULL = 2


def _sync(db) -> int:
    return db._db.execute("PRAGMA synchronous").fetchone()[0]


def test_crew_directory_is_synchronous_full(tmp_path):
    assert _sync(CrewDirectory(str(tmp_path / "crew.sqlite"))) == FULL


def test_assignment_store_is_synchronous_full(tmp_path):
    assert _sync(AssignmentStore(tmp_path / "assign.sqlite")) == FULL
