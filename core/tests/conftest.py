from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import uuid4

import pytest

from pelorus_core.checklist import ChecklistEngine, ChecklistTemplate
from pelorus_core.logbook import Logbook
from pelorus_core.models import Book, FieldValue, LogEntry, NmeaSnapshot, Officer, Rank, SourceKind
from pelorus_core.store import SqliteEventStore

IMO = "9876543"
EXAMPLES = Path(__file__).resolve().parent.parent / "examples"


class Clock:
    def __init__(self) -> None:
        self.now = datetime(2026, 10, 7, 4, 0, tzinfo=UTC)

    def __call__(self) -> datetime:
        self.now += timedelta(seconds=30)
        return self.now


@pytest.fixture
def clock() -> Clock:
    return Clock()


@pytest.fixture
def store(tmp_path):
    s = SqliteEventStore(str(tmp_path / "ship.sqlite"))
    yield s
    s.close()


@pytest.fixture
def logbook(store, clock) -> Logbook:
    return Logbook(store, IMO, device_id="bridge-pc-1", clock=clock)


@pytest.fixture
def second_officer() -> Officer:
    return Officer(officer_id="2O-ALTUN", name="E. Altun", rank=Rank.SECOND_OFFICER)


@pytest.fixture
def chief_engineer() -> Officer:
    return Officer(officer_id="CE-KAYA", name="M. Kaya", rank=Rank.CHIEF_ENGINEER)


@pytest.fixture
def snapshot(clock) -> NmeaSnapshot:
    return NmeaSnapshot(
        status="captured",
        captured_at=datetime(2026, 10, 7, 4, 0, 2, 500000, tzinfo=UTC),
        gps_utc=datetime(2026, 10, 7, 4, 0, tzinfo=UTC),
        feed="nmea0183://bridge-gps-1",
        latitude=40.9712,
        longitude=28.7891,
        cog_deg=272.0,
        sog_kn=11.4,
        raw_sentences=("$GPGGA,040000.00,4058.272,N,02847.346,E,1,09,0.9,12.0,M,36.0,M,,*6B",),
    )


@pytest.fixture
def pre_arrival() -> ChecklistTemplate:
    return ChecklistTemplate.model_validate(json.loads((EXAMPLES / "pre-arrival-checklist.json").read_text()))


@pytest.fixture
def engine(logbook, pre_arrival, snapshot) -> ChecklistEngine:
    return ChecklistEngine(logbook, {pre_arrival.template_id: pre_arrival}, lambda: snapshot)


@pytest.fixture
def make_entry(snapshot):
    def _make(book: Book = Book.DECK, **fields: object) -> LogEntry:
        return LogEntry(
            entry_id=uuid4(),
            vessel_imo=IMO,
            book=book,
            entry_code="HOURLY_POSITION",
            title="Hourly position",
            occurred_at=datetime(2026, 10, 7, 4, 0, tzinfo=UTC),
            fields={k: FieldValue(value=v, source=SourceKind.OFFICER) for k, v in fields.items()},
            author_id="2O-ALTUN",
            nmea_snapshot=snapshot,
        )

    return _make
