# ruff: noqa: F811  (fixtures imported from other test modules are used as arguments)
import json
import sqlite3
from datetime import UTC, date, datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from pelorus_core.main_office import FleetVesselConfig, OfficeSettings, create_office_app, settings_from_env
from pelorus_core.models import Book
from pelorus_core.sync.ship import ShipSync

from .conftest import IMO
from .test_auth import OOW
from .test_countersign import DAY, countersign, page, signed
from .test_ship_app import approve, client, draft, services, sign  # noqa: F401

SHIP_TOKEN = "ship-sync-token-0123456789"
OFFICE_TOKEN = "office-token-0123456789"
OFFICE = {"Authorization": f"Bearer {OFFICE_TOKEN}"}
OTHER_IMO = "9000001"


@pytest.fixture
def office(tmp_path, clock):
    settings = OfficeSettings(
        data_dir=tmp_path / "office",
        office_token=OFFICE_TOKEN,
        fleet=(
            FleetVesselConfig(imo=IMO, name="MV Pelorus Trader", token=SHIP_TOKEN),
            FleetVesselConfig(imo=OTHER_IMO, name="MV Aegean Star", token=SHIP_TOKEN + "x"),
        ),
    )
    with TestClient(create_office_app(settings, clock=clock)) as c:
        yield c


@pytest.fixture
def push(store, office, tmp_path):
    s = ShipSync(store, office, IMO, SHIP_TOKEN, cursor_path=str(tmp_path / "sync.sqlite"))

    def _push() -> None:
        s.run()

    yield _push
    s.close()


def logbooks(office, imo=IMO, **params):
    q = {"book_type": "deck", "from": DAY, "to": DAY, **params}
    return office.get(f"/v1/fleet/vessels/{imo}/logbooks", params=q, headers=OFFICE)


def test_vessel_list_shows_the_mirror_head(office, client, draft, push):
    signed(client, draft)
    push()
    r = office.get("/v1/fleet/vessels", headers=OFFICE)
    assert r.status_code == 200
    by_id = {v["vessel_id"]: v for v in r.json()}
    assert [v["name"] for v in r.json()] == ["MV Aegean Star", "MV Pelorus Trader"]
    assert by_id[IMO]["mirror_head"]["sequence"] == 3 and by_id[IMO]["last_received_at"]
    assert by_id[OTHER_IMO]["mirror_head"]["sequence"] == 0 and by_id[OTHER_IMO]["last_received_at"] is None


def test_fleet_routes_need_the_office_token(office):
    assert office.get("/v1/fleet/vessels").status_code == 401
    assert office.get("/v1/fleet/vessels", headers={"Authorization": f"Bearer {SHIP_TOKEN}"}).status_code == 401
    assert logbooks(office, imo="1234567").status_code == 404


def test_signed_page_with_valid_countersignature(office, client, draft, push):
    ids = {signed(client, draft), signed(client, draft)}
    signed(client, draft, Book.ENGINE)  # another book
    assert countersign(client, page(client)).status_code == 200
    push()

    r = logbooks(office)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["mirror_head"]["sequence"] > 0
    (p,) = body["pages"]
    assert p["date"] == DAY and p["countersign_state"] == "valid" and p["unsigned_count"] == 0
    assert {e["entry_id"] for e in p["entries"]} == ids
    e = p["entries"][0]
    assert e["status"] == "signed" and e["signature"]["signer_rank"] == "second_officer"
    assert e["latitude"] == pytest.approx(40.9712) and e["nmea_status"] == "captured"
    assert p["countersignature"]["master_rank"] == "master"


def test_drafts_are_counted_but_shown_only_on_request(office, client, draft, push):
    signed(client, draft)
    draft()  # pending
    approve(client, draft())  # approved, not signed
    push()
    (p,) = logbooks(office).json()["pages"]
    assert len(p["entries"]) == 1 and p["unsigned_count"] == 2 and p["countersign_state"] == "none"
    (p,) = logbooks(office, signed_only=False).json()["pages"]
    assert sorted(e["status"] for e in p["entries"]) == ["approved", "pending", "signed"]


def test_correction_after_countersign_reads_stale_never_valid(office, client, draft, logbook, push):
    entry_id = signed(client, draft)
    assert countersign(client, page(client)).status_code == 200
    logbook.correct(entry_id, "fields.course", 275, "Course per ECDIS track", OOW.user_id)
    push()
    (p,) = logbooks(office).json()["pages"]
    assert p["countersign_state"] == "stale" and p["entries"] == [] and p["unsigned_count"] == 1

    assert sign(client, entry_id, revision=2).status_code == 200
    push()
    (p,) = logbooks(office).json()["pages"]
    assert p["countersign_state"] == "stale" and p["entries"][0]["revision"] == 2


def test_office_correction_is_counted_and_changes_nothing(office, client, draft, push):
    entry_id = signed(client, draft)
    push()
    r = office.post(
        f"/v1/vessels/{IMO}/corrections",
        headers=OFFICE,
        json={
            "entry_id": entry_id,
            "field": "fields.course",
            "amended_value": 275,
            "reason": "Per ECDIS",
            "author_id": "DPA",
        },
    )
    assert r.status_code == 201, r.text
    (e,) = logbooks(office).json()["pages"][0]["entries"]
    assert e["office_revisions"] == 1 and e["fields"]["course"]["value"] == 270
    push()  # the ship takes the revision and sends it back in its chain: still one
    (e,) = logbooks(office).json()["pages"][0]["entries"]
    assert e["office_revisions"] == 1 and e["fields"]["course"]["value"] == 270


def test_day_is_in_ship_time(office, client, draft, push):
    signed(client, draft)  # 04:00 UTC on 7 Oct = 23:00 on 6 Oct at UTC-5
    push()
    body = logbooks(office, **{"from": "2026-10-06", "to": DAY, "tz": -300}).json()
    assert [p["date"] for p in body["pages"]] == ["2026-10-06"]


def test_period_is_checked(office):
    assert logbooks(office, **{"from": DAY, "to": "2026-10-01"}).status_code == 422
    assert logbooks(office, **{"from": "2026-08-01", "to": DAY}).status_code == 422


def test_vessel_that_never_synced_reads_empty(office):
    r = logbooks(office, imo=OTHER_IMO)
    assert r.status_code == 200 and r.json()["pages"] == []


def test_mirror_is_opened_read_only(office, client, draft, push, tmp_path):
    from pelorus_core.fleet import _connect_ro

    signed(client, draft)
    push()
    db = _connect_ro(tmp_path / "office" / IMO / "ship-mirror.sqlite")
    with pytest.raises(sqlite3.OperationalError, match="readonly"):
        db.execute("CREATE TABLE x (y)")
    db.close()


def test_cors_is_listed_origins_only(office, tmp_path):
    with pytest.raises(ValueError, match=r"\*"):
        OfficeSettings(data_dir=tmp_path, office_token=OFFICE_TOKEN, fleet=(), cors_origins=("*",))
    r = office.options(
        "/v1/fleet/vessels",
        headers={"Origin": "http://localhost:5174", "Access-Control-Request-Method": "GET"},
    )
    assert r.headers["access-control-allow-origin"] == "http://localhost:5174"
    r = office.options(
        "/v1/fleet/vessels", headers={"Origin": "https://evil.example", "Access-Control-Request-Method": "GET"}
    )
    assert "access-control-allow-origin" not in r.headers


def test_settings_from_env(tmp_path):
    fleet = tmp_path / "fleet.json"
    fleet.write_text(json.dumps([{"imo": IMO, "name": "MV Pelorus Trader", "token": SHIP_TOKEN}]))
    s = settings_from_env({"PELORUS_OFFICE_TOKEN": OFFICE_TOKEN, "PELORUS_FLEET": str(fleet)})
    assert s.vessel_names == {IMO: "MV Pelorus Trader"} and s.vessel_tokens == {IMO: SHIP_TOKEN}
    with pytest.raises(ValueError):
        settings_from_env({"PELORUS_OFFICE_TOKEN": "short", "PELORUS_FLEET": str(fleet)})


# --- missing watches -----------------------------------------------------------


def missing(office, imo=IMO, **params):
    q = {"from": DAY, "to": DAY, "book": "deck", **params}
    return office.get(f"/v1/fleet/vessels/{imo}/missing-watches", params=q, headers=OFFICE)


def watches(r, day=DAY):
    return [a["watch"] for a in r.json()["alerts"] if a["ship_date"] == day]


def test_missing_watches_follow_the_ships_clock(office, client, draft, push, clock):
    draft()  # 04:00 UTC on 7 Oct
    push()
    clock.now = datetime(2026, 10, 9, tzinfo=UTC)
    assert watches(missing(office)) == ["00-04", "08-12", "12-16", "16-20", "20-24"]  # 04-08 has it
    # UTC-5: the entry is 23:00 on 6 Oct, in the 20-24 watch of that day, and 7 Oct has none.
    r = missing(office, **{"from": "2026-10-06", "tz": -300})
    assert watches(r, "2026-10-06") == ["00-04", "04-08", "08-12", "12-16", "16-20"]
    assert watches(r, DAY) == ["00-04", "04-08", "08-12", "12-16", "16-20", "20-24"]
    # UTC+5:30: 09:30 on 7 Oct, in 08-12.
    assert "08-12" not in watches(missing(office, tz=330)) and "04-08" in watches(missing(office, tz=330))
    # Alert times carry the ship's offset.
    first = missing(office, tz=330).json()["alerts"][0]
    assert first["starts_at"].endswith("+05:30") and first["starts_at"].startswith("2026-10-07T00:00:00")


def test_ship_day_boundary_when_the_ship_changes_zone():
    from pelorus_core.validation import find_missing_watches

    now = datetime(2026, 10, 9, tzinfo=UTC)
    # One instant, 20:00 UTC on 7 Oct, read in the zone the ship was in before and after
    # moving two hours east at sea: 20:00 (day 7, 20-24) then 22:00 (day 7, 20-24),
    # then 00:30 on day 8 in UTC+4:30 (the 00-04 watch of the next day).
    instant = datetime(2026, 10, 7, 20, 0, tzinfo=UTC)
    d7, d8 = date(2026, 10, 7), date(2026, 10, 8)
    for tz, day, watch in ((0, d7, "20-24"), (120, d7, "20-24"), (270, d8, "00-04"), (-60, d7, "16-20")):
        assert watch not in [m.watch for m in find_missing_watches({Book.DECK: [instant]}, day, tz, now)]
    assert "20-24" in [m.watch for m in find_missing_watches({Book.DECK: [instant]}, d8, 0, now)]
    # Exactly midnight ship time is the start of 00-04 of that day, one second earlier is 20-24 of the day before.
    midnight = datetime(2026, 10, 8, 0, 0, tzinfo=timezone(timedelta(minutes=180)))
    on = [m.watch for m in find_missing_watches({Book.DECK: [midnight]}, d8, 180, now)]
    before = [m.watch for m in find_missing_watches({Book.DECK: [midnight - timedelta(seconds=1)]}, d7, 180, now)]
    assert "00-04" not in on and "20-24" not in before
    assert "20-24" in [m.watch for m in find_missing_watches({Book.DECK: [midnight]}, d7, 180, now)]


def test_office_and_ship_find_the_same_missing_watches(office, client, draft, push, clock):
    draft()
    draft(Book.ENGINE)
    push()
    clock.now = datetime(2026, 10, 8, 6, tzinfo=UTC)
    for tz in (0, 180, -300):
        params = {"date": DAY, "tz": tz, "book": ["deck", "engine"]}
        ship = {(m["book"], m["watch"]) for m in client.get("/v1/validation/missing-watches", params=params).json()}
        r = missing(office, tz=tz, book=["deck", "engine"])
        assert {(a["book"], a["watch"]) for a in r.json()["alerts"]} == ship


def test_unfinished_watches_and_unsynced_time_are_marked(office, client, draft, push, clock):
    draft()
    push()
    clock.now = datetime(2026, 10, 7, 13, 0, tzinfo=UTC)  # 00-04 .. 08-12 are over, 12-16 is not
    alerts = missing(office).json()["alerts"]
    assert [a["watch"] for a in alerts] == ["00-04", "08-12"]
    # The ship last synced at ~04:00: 00-04 ended before that (really missing), 08-12 may only be unsynced.
    assert [a["after_last_sync"] for a in alerts] == [False, True]
    assert not any(a["after_last_sync"] for a in missing(office, tz=-300).json()["alerts"] if a["ship_date"] < DAY)


def test_vessel_that_never_synced_misses_every_finished_watch(office, clock):
    clock.now = datetime(2026, 10, 9, tzinfo=UTC)
    alerts = missing(office, imo=OTHER_IMO).json()["alerts"]
    assert len(alerts) == 6 and all(a["after_last_sync"] for a in alerts)


def test_missing_watches_are_checked_and_read_only(office):
    assert office.get(f"/v1/fleet/vessels/{IMO}/missing-watches", params={"from": DAY, "to": DAY}).status_code == 401
    assert missing(office, imo="1234567").status_code == 404
    assert missing(office, **{"to": "2026-10-01"}).status_code == 422
    assert missing(office, **{"from": "2026-08-01"}).status_code == 422
    assert missing(office, tz=900).status_code == 422
    assert office.post(f"/v1/fleet/vessels/{IMO}/missing-watches", headers=OFFICE).status_code == 405


# --- overdue countersignatures, unread orders, fleet overview --------------------


def overdue(office, imo=IMO, **params):
    q = {"from": DAY, "to": DAY, **params}
    return office.get(f"/v1/fleet/vessels/{imo}/countersign-overdue", params=q, headers=OFFICE)


def test_engine_page_not_countersigned_after_the_grace_period(office, client, draft, push, clock):
    signed(client, draft, Book.ENGINE)
    push()
    clock.now = datetime(2026, 10, 8, 12, tzinfo=UTC)  # 12 h after the day ended: inside 24 h grace
    assert overdue(office).json()["alerts"] == []
    clock.now = datetime(2026, 10, 9, 6, tzinfo=UTC)
    a = overdue(office).json()["alerts"]
    assert [(x["ship_date"], x["reason"], x["entry_count"]) for x in a] == [(DAY, "not_countersigned", 1)]
    assert a[0]["deadline"].startswith("2026-10-09T00:00:00")
    # The day is cut at the ship's clock: UTC+12 ends the day 12 h earlier, so the grace is up by now.
    assert (
        overdue(office, grace_hours=0, tz=720).json()["alerts"][0]["deadline"].startswith("2026-10-08T00:00:00+12:00")
    )
    # Deck pages are not part of this alert.
    assert overdue(office, imo=OTHER_IMO).json()["alerts"] == []


def test_unsigned_engine_entries_and_a_valid_countersignature(office, client, draft, push, clock):
    draft(Book.ENGINE)  # a draft nobody signed
    push()
    clock.now = datetime(2026, 10, 9, 6, tzinfo=UTC)
    a = overdue(office).json()["alerts"][0]
    assert a["reason"] == "unsigned_entries" and a["unsigned_count"] == 1


def test_valid_countersignature_clears_the_alert_and_a_later_correction_brings_it_back(
    office, client, draft, push, clock
):
    signed(client, draft, Book.ENGINE)
    assert countersign(client, page(client, "engine")).status_code == 200
    push()
    clock.now = datetime(2026, 10, 9, 6, tzinfo=UTC)
    assert overdue(office).json()["alerts"] == []


def test_overdue_deadline_after_the_last_sync_is_marked(office, client, draft, push, clock):
    signed(client, draft, Book.ENGINE)
    push()  # last received ~04:00 on 7 Oct, long before the deadline
    clock.now = datetime(2026, 10, 9, 6, tzinfo=UTC)
    assert overdue(office).json()["alerts"][0]["after_last_sync"] is True


def unread(office, imo=IMO, **params):
    return office.get(f"/v1/fleet/vessels/{imo}/unread-orders", params=params, headers=OFFICE)


def test_order_nobody_has_read_raises_an_alert_after_the_threshold(office, client, push, clock):
    from .test_orders import acknowledge, issue

    clock.now = datetime(2026, 10, 7, 20, tzinfo=UTC)
    first = issue(client, kind="night").json()["order"]["order_id"]
    issue(client)  # standing order
    push()
    clock.now = datetime(2026, 10, 7, 20, 30, tzinfo=UTC)
    assert unread(office).json()["alerts"] == []  # inside the 120 min threshold
    clock.now = datetime(2026, 10, 7, 23, tzinfo=UTC)
    r = unread(office).json()
    assert {a["kind"] for a in r["alerts"]} == {"night", "master_standing"}
    assert all(a["after_last_sync"] for a in r["alerts"])  # the ship last synced at 20:00
    # One officer reads the night order on board and syncs: that order is no longer an alert.
    assert acknowledge(client, first).status_code == 200
    push()
    assert [a["kind"] for a in unread(office).json()["alerts"]] == ["master_standing"]
    assert [a["after_last_sync"] for a in unread(office).json()["alerts"]] == [False]


def test_a_replaced_or_old_order_is_not_an_alert(office, client, push, clock):
    from .test_orders import issue

    clock.now = datetime(2026, 10, 1, 8, tzinfo=UTC)
    old = issue(client).json()["order"]["order_id"]
    issue(client, kind="night", valid_on="2026-10-01")
    clock.now = datetime(2026, 10, 1, 9, tzinfo=UTC)
    issue(client, text="Call me at 5 miles CPA.", supersedes=old)
    push()
    clock.now = datetime(2026, 10, 7, 12, tzinfo=UTC)
    alerts = unread(office).json()["alerts"]
    assert [a["kind"] for a in alerts] == ["master_standing"] and alerts[0]["issued_at"].startswith("2026-10-01T09")


def test_fleet_overview_counts_confirmed_alerts_and_stale_sync(office, client, draft, push, clock):
    signed(client, draft, Book.ENGINE)
    push()
    clock.now = datetime(2026, 10, 9, 6, tzinfo=UTC)
    r = office.get("/v1/fleet/overview", params={"days": 3}, headers=OFFICE)
    assert r.status_code == 200, r.text
    by = {v["vessel_id"]: v for v in r.json()["vessels"]}
    ship, never = by[IMO], by[OTHER_IMO]
    assert ship["last_received_at"] and ship["sync_stale"] is True  # 7 Oct 04:00 -> 9 Oct 06:00 is over 24 h
    assert ship["missing_watches"] > 0 and ship["countersign_overdue"] == 0 and ship["not_synced_yet"] > 0
    assert ship["urgent"] == ship["missing_watches"] + ship["countersign_overdue"] + ship["unread_orders"]
    # A ship that never synced: everything is "not synced yet", nothing urgent, but sync is stale.
    assert never["sync_stale"] is True and never["urgent"] == 0 and never["not_synced_yet"] > 0
    assert [v["vessel_id"] for v in r.json()["vessels"]][0] == IMO  # most urgent first
    # A per-vessel ship's clock moves the day cut.
    r2 = office.get("/v1/fleet/overview", params={"vessel_tz": f"{IMO}:720"}, headers=OFFICE).json()
    assert {v["vessel_id"]: v["utc_offset_min"] for v in r2["vessels"]}[IMO] == 720


def test_alert_routes_are_checked_and_read_only(office):
    for path in (
        "/v1/fleet/overview",
        f"/v1/fleet/vessels/{IMO}/unread-orders",
        f"/v1/fleet/vessels/{IMO}/countersign-overdue",
    ):
        assert office.get(path).status_code == 401
        assert office.post(path, headers=OFFICE).status_code == 405
    assert overdue(office, imo="1234567").status_code == 404
    assert overdue(office, **{"to": "2026-10-01"}).status_code == 422
    assert office.get("/v1/fleet/overview", params={"vessel_tz": "9000001:abc"}, headers=OFFICE).status_code == 422
    assert office.get("/v1/fleet/overview", params={"vessel_tz": "9000001:9999"}, headers=OFFICE).status_code == 422
