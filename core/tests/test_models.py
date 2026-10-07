from datetime import UTC, datetime
from uuid import uuid4

import pytest
from pydantic import ValidationError

from pelorus_core.models import CorrectionEvent, NmeaSnapshot, Origin


def correction(**kw):
    base = dict(
        correction_id=uuid4(),
        entry_id=uuid4(),
        base_revision=1,
        field="fields.course",
        original_value=270,
        amended_value=272,
        amendment_reason="Typo, course read from gyro repeater",
        author_id="2O-ALTUN",
        corrected_at=datetime(2026, 10, 7, tzinfo=UTC),
        origin=Origin.SHIP,
    )
    base.update(kw)
    return CorrectionEvent(**base)


def test_correction_requires_reason():
    with pytest.raises(ValidationError):
        correction(amendment_reason="")


def test_correction_rejects_no_op():
    with pytest.raises(ValidationError):
        correction(amended_value=270)


def test_correction_field_must_be_known():
    with pytest.raises(ValidationError):
        correction(field="entry_id")


def test_naive_datetimes_are_rejected():
    with pytest.raises(ValidationError):
        correction(corrected_at=datetime(2026, 10, 7))


def test_snapshot_must_explain_absence():
    with pytest.raises(ValidationError):
        NmeaSnapshot(status="unavailable")
    assert NmeaSnapshot.unavailable("GPS feed lost").reason == "GPS feed lost"


def test_models_are_frozen():
    c = correction()
    with pytest.raises(ValidationError):
        c.amended_value = 1  # type: ignore[misc]


def test_log_entry_requires_nmea_snapshot(make_entry):
    data = make_entry().model_dump()
    del data["nmea_snapshot"]
    from pelorus_core.models import LogEntry

    with pytest.raises(ValidationError):
        LogEntry.model_validate(data)


def test_clock_offset_is_derived_from_gps_utc(snapshot):
    assert snapshot.system_clock_offset_s == 2.5  # system clock 2.5 s ahead of GNSS
    assert snapshot.offset_measured_at == snapshot.gps_utc


def test_clock_offset_cannot_be_typed_in_wrong(snapshot):
    data = snapshot.model_dump()
    data["system_clock_offset_s"] = 0.0
    with pytest.raises(ValidationError, match="does not match"):
        NmeaSnapshot.model_validate(data)


def test_lost_feed_keeps_last_known_offset():
    s = NmeaSnapshot.unavailable(
        "GPS 1 no fix",
        captured_at=datetime(2026, 10, 7, 6, 0, tzinfo=UTC),
        last_offset_s=2.5,
        last_offset_measured_at=datetime(2026, 10, 7, 4, 0, tzinfo=UTC),
    )
    assert s.system_clock_offset_s == 2.5
    with pytest.raises(ValidationError, match="go together"):
        NmeaSnapshot.unavailable("GPS 1 no fix", last_offset_s=2.5)
