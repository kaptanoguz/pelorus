# ruff: noqa: F811  (fixtures imported from test_ship_app are used as arguments)
from datetime import UTC, date, datetime

import pytest

from pelorus_core.countersign import fold_page, page_stream_id
from pelorus_core.events import PageCountersigned
from pelorus_core.hashing import verify_chain
from pelorus_core.models import Book
from pelorus_core.projection import InvalidTransition

from .conftest import IMO
from .test_auth import MASTER, OOW, PINS
from .test_ship_app import approve, client, draft, services, sign  # noqa: F401

DAY = "2026-10-07"


def signed(client, draft, book: Book = Book.DECK) -> str:
    entry_id = draft(book)
    assert approve(client, entry_id).status_code == 200
    signer = OOW.user_id if book is Book.DECK else "CE-KAYA"
    assert sign(client, entry_id, signer).status_code == 200
    return entry_id


def page(client, book: str = "deck", day: str = DAY, tz: int = 0) -> dict:
    r = client.get(f"/v1/logbooks/{book}/pages/{day}", params={"tz": tz})
    assert r.status_code == 200, r.text
    return r.json()


def countersign(client, p: dict, master: str = MASTER.user_id, pin: str | None = None):
    return client.post(
        "/v1/logbooks/countersign",
        json={
            "book_type": p["book_type"],
            "date": p["date"],
            "utc_offset_min": p["utc_offset_min"],
            "master_id": master,
            "pin": PINS[master] if pin is None else pin,
            "entries": [{"entry_id": e["entry_id"], "revision": e["revision"]} for e in p["entries"]],
        },
    )


def test_master_countersigns_a_signed_day(client, draft, logbook):
    ids = {signed(client, draft), signed(client, draft)}
    signed(client, draft, Book.ENGINE)  # another book: not on the deck page
    p = page(client)
    assert {e["entry_id"] for e in p["entries"]} == ids
    assert p["can_countersign"] and not p["countersigned"] and not p["stale"]

    r = countersign(client, p)
    assert r.status_code == 200, r.text
    after = r.json()
    assert after["countersigned"] and not after["can_countersign"]
    cs = after["countersignatures"][-1]
    assert cs["master_id"] == MASTER.user_id and cs["master_rank"] == "master" and cs["signer_role"] == "master"
    assert cs["method"] == "pin+sha256-chain" and cs["prev_sign_hash"] is None
    assert {e["sign_hash"] for e in cs["entries"]} == {e["sign_hash"] for e in p["entries"]}

    envs = list(logbook.store.read_all())
    assert verify_chain(envs) == len(envs)
    last = envs[-1]
    assert last.payload.event_type == "PageCountersigned" and last.actor_id == MASTER.user_id
    assert last.stream_id == page_stream_id(IMO, Book.DECK, date(2026, 10, 7), 0)


def test_only_the_master_countersigns(client, draft):
    signed(client, draft)
    r = countersign(client, page(client), master=OOW.user_id)
    assert r.status_code == 403 and r.json()["detail"]["error"] == "not_authorized"


def test_wrong_pin_counts_and_locks(client, draft):
    signed(client, draft)
    p = page(client)
    r = countersign(client, p, pin="0000")
    assert r.status_code == 401 and r.json()["detail"]["attempts_left"] == 4
    for _ in range(3):
        countersign(client, p, pin="0000")
    r = countersign(client, p, pin="0000")
    assert r.status_code == 423 and r.json()["detail"]["error"] == "locked"
    assert countersign(client, p).status_code == 423
    assert page(client)["countersignatures"] == []


def test_unsigned_entries_block_the_page(client, draft):
    signed(client, draft)
    pending = draft()
    approved = draft()
    approve(client, approved)
    p = page(client)
    assert set(p["unsigned"]) == {pending, approved} and not p["can_countersign"]
    r = countersign(client, p)
    assert r.status_code == 409
    assert r.json()["detail"]["error"] == "unsigned_entries"
    assert set(r.json()["detail"]["entries"]) == {pending, approved}


def test_dismissed_drafts_are_not_on_the_page(client, draft):
    signed(client, draft)
    gone = draft()
    client.post(f"/v1/entries/{gone}/dismiss", json={"revision": 1, "officer_id": OOW.user_id, "reason": "Duplicate"})
    p = page(client)
    assert gone not in {e["entry_id"] for e in p["entries"]} and p["can_countersign"]


def test_page_changed_since_opened(client, draft):
    signed(client, draft)
    p = page(client)
    signed(client, draft)
    r = countersign(client, p)
    assert r.status_code == 409 and r.json()["detail"]["error"] == "stale_page"


def test_countersigning_twice_is_refused(client, draft):
    signed(client, draft)
    p = page(client)
    assert countersign(client, p).status_code == 200
    r = countersign(client, p)
    assert r.status_code == 409 and r.json()["detail"]["error"] == "already_countersigned"
    assert len(page(client)["countersignatures"]) == 1


def test_empty_page(client):
    r = countersign(
        client,
        {
            "book_type": "deck",
            "date": DAY,
            "utc_offset_min": 0,
            "entries": [{"entry_id": "00000000-0000-0000-0000-000000000001", "revision": 1}],
        },
    )
    assert r.status_code == 422 and r.json()["detail"]["error"] == "empty_page"


def test_correction_after_countersign_is_not_blocked_and_shows_stale(client, draft, logbook):
    entry_id = signed(client, draft)
    assert countersign(client, page(client)).status_code == 200

    logbook.correct(entry_id, "fields.course", 275, "Course per ECDIS track", OOW.user_id)
    p = page(client)
    assert p["stale"] and not p["countersigned"] and p["unsigned"] == [entry_id] and not p["can_countersign"]

    assert sign(client, entry_id, revision=2).status_code == 200
    p = page(client)
    assert p["stale"] and p["can_countersign"]
    r = countersign(client, p)
    assert r.status_code == 200
    first, second = r.json()["countersignatures"]
    assert second["prev_sign_hash"] == first["sign_hash"]
    assert second["entries"][0]["revision"] == 2
    assert r.json()["countersigned"] and not r.json()["stale"]


def test_day_is_in_ship_time(client, draft):
    signed(client, draft)  # 04:00 UTC on 7 Oct = 23:00 on 6 Oct at UTC-5
    assert page(client, day="2026-10-06", tz=-300)["entries"]
    assert page(client, day=DAY, tz=-300)["entries"] == []


def test_tampered_countersignature_is_detected(client, draft, logbook):
    signed(client, draft)
    countersign(client, page(client))
    cs = next(e.payload for e in logbook.store.read_all() if isinstance(e.payload, PageCountersigned))
    fold_page([cs])
    with pytest.raises(InvalidTransition):
        fold_page([cs.model_copy(update={"signed_at": datetime(2026, 10, 7, 23, 0, tzinfo=UTC)})])
    with pytest.raises(InvalidTransition):
        fold_page([cs, cs])
