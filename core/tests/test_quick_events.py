import json
from datetime import UTC, datetime
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from pelorus_core.auth import AuthService, CrewDirectory, PinHasher, SigningService
from pelorus_core.main import ShipServices, create_ship_app, no_nmea_feed
from pelorus_core.models import NmeaSnapshot
from pelorus_core.nmea import NavState
from pelorus_core.projection import EntryStatus
from pelorus_core.quick_events import DEFAULT_QUICK_EVENTS, QuickEvent, load_quick_events

from .test_auth import CHIEF, MASTER, OOW, PINS


@pytest.fixture
def directory(tmp_path, clock):
    d = CrewDirectory(str(tmp_path / "crew.sqlite"))
    auth = AuthService(d, PinHasher(time_cost=1, memory_cost_kib=8, parallelism=1), clock=clock)
    auth.enrol(MASTER, PINS[MASTER.user_id], None)
    for m in (OOW, CHIEF):
        auth.enrol(m, PINS[m.user_id], (MASTER.user_id, PINS[MASTER.user_id]))
    yield d, auth
    d.close()


@pytest.fixture
def make_client(logbook, directory):
    def _make(snapshot_provider=no_nmea_feed, events=DEFAULT_QUICK_EVENTS):
        d, auth = directory
        services = ShipServices(
            logbook=logbook,
            directory=d,
            auth=auth,
            signing=SigningService(logbook, auth),
            quick_events=events,
            snapshot_provider=snapshot_provider,
        )
        return TestClient(create_ship_app(services))

    return _make


def nmea(body: str) -> str:
    cs = 0
    for ch in body:
        cs ^= ord(ch)
    return f"${body}*{cs:02X}"


def press(client, code="PILOT_ON_BOARD", officer=OOW.user_id, request_id=None):
    body = {"quick_event": code, "officer_id": officer, "request_id": str(request_id or uuid4())}
    return client.post("/v1/entries", json=body)


def test_pilot_on_board_opens_a_pending_deck_draft_with_the_snapshot(make_client, snapshot, logbook):
    client = make_client(lambda: snapshot)
    r = press(client)
    assert r.status_code == 201
    body = r.json()
    e = body["current"]
    assert body["status"] == "pending"
    assert (e["book"], e["entry_code"], e["title"]) == ("deck", "POB", "Pilot on board")
    assert e["author_id"] == OOW.user_id
    assert e["origin_ref"]["kind"] == "quick_event"
    assert e["nmea_snapshot"]["latitude"] == 40.9712
    assert e["nmea_snapshot"]["gps_utc"] == "2026-10-07T04:00:00Z"
    assert e["occurred_at"] == "2026-10-07T04:00:02.500000Z"
    assert e["fields"]["latitude"] == {
        "value": 40.9712,
        "unit": "deg",
        "source": "nmea0183",
        "source_ref": "latitude @ nmea0183://bridge-gps-1 2026-10-07T04:00:02.500000+00:00",
    }
    assert e["fields"]["sog"]["value"] == 11.4
    assert e["fields"]["heading"]["value"] is None  # not in the snapshot: left empty, not guessed

    queue = client.get("/v1/entries/queue").json()
    assert [q["current"]["entry_id"] for q in queue] == [e["entry_id"]]
    assert logbook.state(e["entry_id"]).status is EntryStatus.PENDING


@pytest.mark.parametrize(
    "status,reason",
    [
        ("no_feed", "nmea0183://udp:10110 silent for 12 s"),
        ("no_fix", "receiver reports no GNSS fix (nmea0183://udp:10110, for 30 s)"),
        ("invalid_checksum", "bad checksum on GGA (nmea0183://udp:10110, for 3 s)"),
    ],
)
def test_absent_feed_goes_on_the_draft_as_is(make_client, status, reason):
    absent = NmeaSnapshot.unavailable(reason, captured_at=datetime(2026, 10, 7, 4, 1, tzinfo=UTC), status=status)
    r = press(make_client(lambda: absent), "STANDBY_ENGINE")
    assert r.status_code == 201
    e = r.json()["current"]
    assert e["entry_code"] == "SBE"
    assert e["nmea_snapshot"]["status"] == status
    assert e["nmea_snapshot"]["reason"] == reason
    assert e["nmea_snapshot"]["latitude"] is None
    assert e["fields"]["latitude"]["value"] is None
    assert e["fields"]["latitude"]["source_ref"] == f"unavailable: {reason}"


def test_no_last_good_value_after_the_feed_stops(make_client):
    mono = [0.0]
    nav = NavState("nmea0183://udp:10110", mono=lambda: mono[0])
    nav.feed_line(nmea("GPRMC,040000.00,A,4058.272,N,02847.346,E,11.4,272.0,071026,,,A"))
    client = make_client(nav.snapshot)
    live = press(client, "END_OF_SEA_PASSAGE").json()["current"]
    mono[0] = 60.0
    stale = press(client, "END_OF_SEA_PASSAGE").json()["current"]
    assert live["nmea_snapshot"]["status"] == "captured"
    assert live["fields"]["latitude"]["value"] == pytest.approx(40.9712, abs=1e-4)
    assert stale["nmea_snapshot"]["status"] == "no_feed"
    assert stale["fields"]["latitude"]["value"] is None
    assert stale["nmea_snapshot"]["latitude"] is None


def test_no_nmea_configured_still_opens_the_draft(make_client):
    e = press(make_client()).json()["current"]
    assert e["nmea_snapshot"]["status"] == "unavailable"
    assert "PELORUS_NMEA" in e["nmea_snapshot"]["reason"]


def test_a_broken_provider_records_why(make_client):
    def boom() -> NmeaSnapshot:
        raise OSError("serial port gone")

    e = press(make_client(boom)).json()["current"]
    assert e["nmea_snapshot"]["status"] == "unavailable"
    assert "serial port gone" in e["nmea_snapshot"]["reason"]


def test_same_request_id_returns_the_same_draft(make_client, logbook):
    client = make_client()
    rid = uuid4()
    first = press(client, request_id=rid)
    again = press(client, request_id=rid)
    assert (first.status_code, again.status_code) == (201, 200)
    assert first.json()["current"]["entry_id"] == again.json()["current"]["entry_id"]
    assert len(client.get("/v1/entries/queue").json()) == 1
    assert len(logbook.entries()) == 1


def test_request_id_reused_for_another_button_is_refused(make_client):
    client = make_client()
    rid = uuid4()
    assert press(client, "PILOT_ON_BOARD", request_id=rid).status_code == 201
    r = press(client, "STANDBY_ENGINE", request_id=rid)
    assert r.status_code == 409 and r.json()["detail"]["error"] == "idempotency_conflict"


def test_refusals(make_client):
    client = make_client()
    r = press(client, "NO_SUCH_EVENT")
    assert r.status_code == 404 and r.json()["detail"]["error"] == "unknown_event"
    r = press(client, officer="NOBODY")
    assert r.status_code == 404 and r.json()["detail"]["error"] == "unknown_user"
    r = press(client, officer=CHIEF.user_id)  # an engineer does not keep the deck log
    assert r.status_code == 403 and r.json()["detail"]["error"] == "not_authorized"
    r = press(client, "BUNKER_OPERATION")  # needs the form: details first
    assert r.status_code == 409 and r.json()["detail"]["error"] == "form_required"
    r = press(client, "SAFETY_DRILL")
    assert r.status_code == 409 and r.json()["detail"]["error"] == "form_required"
    r = client.post("/v1/entries", json={"quick_event": "PILOT_ON_BOARD", "officer_id": OOW.user_id})
    assert r.status_code == 422
    assert client.get("/v1/entries/queue").json() == []


def test_master_can_open_a_deck_draft(make_client):
    assert press(make_client(), officer=MASTER.user_id).status_code == 201


def test_quick_event_list(make_client):
    events = {e["event_code"]: e for e in make_client().get("/v1/quick-events").json()}
    assert list(events) == [
        "STANDBY_ENGINE",
        "PILOT_ON_BOARD",
        "END_OF_SEA_PASSAGE",
        "BUNKER_OPERATION",
        "SAFETY_DRILL",
    ]
    assert events["PILOT_ON_BOARD"] == {
        "event_code": "PILOT_ON_BOARD",
        "label": "Pilot on board",
        "reason": "Records time, position and speed",
        "book": "deck",
        "entry_code": "POB",
        "enabled": True,
        "disabled_reason": None,
        "opens_form": None,
    }
    # Bunker and drill need details, so their buttons open the deck form for that code.
    assert events["BUNKER_OPERATION"]["enabled"] and events["BUNKER_OPERATION"]["opens_form"] == "BUNKER_OPS"
    assert events["SAFETY_DRILL"]["enabled"] and events["SAFETY_DRILL"]["opens_form"] == "DRILL"


def test_table_is_configurable(tmp_path, make_client):
    path = tmp_path / "events.json"
    path.write_text(
        json.dumps(
            [
                {
                    "event_code": "ANCHOR_DROPPED",
                    "label": "Anchor dropped",
                    "book": "deck",
                    "entry_code": "LET_GO",
                    "title": "Let go anchor",
                    "fields": {"latitude": {"source": "nmea", "key": "latitude", "unit": "deg"}},
                }
            ]
        )
    )
    client = make_client(events=load_quick_events(path))
    assert press(client, "ANCHOR_DROPPED").json()["current"]["entry_code"] == "LET_GO"
    assert press(client, "PILOT_ON_BOARD").status_code == 404


def test_enabled_event_needs_a_code():
    with pytest.raises(ValueError):
        QuickEvent(event_code="X", label="X", book="deck")
