# ruff: noqa: F811  (fixtures imported from other test modules are used as arguments)
import io
import sqlite3

from pypdf import PdfReader

from pelorus_core.models import Book

from .conftest import IMO
from .test_auth import OOW
from .test_countersign import DAY, countersign, page, signed
from .test_fleet import OFFICE, SHIP_TOKEN, office, push  # noqa: F401
from .test_ship_app import approve, client, draft, services, sign  # noqa: F401


def inspection(office, **params):
    q = {"book_type": "deck", "from": DAY, "to": DAY, **params}
    return office.get(f"/v1/fleet/vessels/{IMO}/inspection", params=q, headers=OFFICE)


def pdf_text(data: bytes) -> str:
    return "\n".join(p.extract_text() for p in PdfReader(io.BytesIO(data)).pages)


def test_inspection_shows_who_created_approved_and_signed(office, client, draft, push):
    entry_id = signed(client, draft)
    assert countersign(client, page(client)).status_code == 200
    push()
    r = inspection(office)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["read_only"] is True
    assert body["chain"]["ok"] and body["chain"]["events"] == body["chain"]["head_sequence"] > 0
    assert body["totals"]["signed_entries"] == 1 and body["totals"]["countersigned_pages"] == 1
    (p,) = body["pages"]
    assert p["countersign_state"] == "valid"
    (e,) = p["entries"]
    assert e["entry_id"] == entry_id and e["signed_current_revision"] is True
    assert e["created_by"] and e["approved_by"]
    assert [t["kind"] for t in e["trail"]] == ["created", "approved", "signed"]
    assert all(len(t["event_hash"]) == 64 for t in e["trail"])
    assert e["signatures"][0]["signer_rank"] == "second_officer"
    assert body["seals"]["pdf_pages"] >= 1 and len(body["seals"]["seals"]) == body["seals"]["pdf_pages"]


def test_inspection_shows_ship_and_office_corrections(office, client, draft, logbook, push):
    entry_id = signed(client, draft)
    logbook.correct(entry_id, "fields.course", 275, "Course per ECDIS track", OOW.user_id)
    assert sign(client, entry_id, revision=2).status_code == 200
    push()
    assert (
        office.post(
            f"/v1/vessels/{IMO}/corrections",
            headers=OFFICE,
            json={
                "entry_id": entry_id,
                "field": "fields.course",
                "amended_value": 280,
                "reason": "Per log",
                "author_id": "DPA",
            },
        ).status_code
        == 201
    )
    (e,) = inspection(office).json()["pages"][0]["entries"]
    assert e["revision"] == 2 and e["corrections"] == 1 and e["office_revisions"] == 1
    assert [s["revision"] for s in e["signatures"]] == [1, 2]
    corrected = [t for t in e["trail"] if t["kind"] == "corrected"]
    assert len(corrected) == 1 and "Course per ECDIS track" in corrected[0]["detail"]
    assert e["fields"]["course"]["value"] == 275  # the ship record wins


def test_stale_countersignature_is_not_valid_and_drafts_are_not_shown(office, client, draft, logbook, push):
    entry_id = signed(client, draft)
    assert countersign(client, page(client)).status_code == 200
    logbook.correct(entry_id, "fields.course", 275, "Course per ECDIS track", OOW.user_id)
    draft()  # a pending draft
    push()
    body = inspection(office).json()
    (p,) = body["pages"]
    assert p["countersign_state"] == "stale" and p["unsigned_count"] == 2
    assert body["totals"]["countersign_not_valid_pages"] == 1 and body["totals"]["countersigned_pages"] == 0
    assert all(e["status"] in ("signed", "amended") for e in p["entries"])


def test_broken_mirror_chain_is_reported_and_nothing_is_shown(office, client, draft, push, tmp_path):
    signed(client, draft)
    push()
    db = sqlite3.connect(tmp_path / "office" / IMO / "ship-mirror.sqlite")
    db.execute("DROP TRIGGER ship_events_no_update")
    db.execute("UPDATE ship_events SET body = replace(body, 'course', 'courzz') WHERE sequence = 1")
    db.commit()
    db.close()
    body = inspection(office).json()
    assert body["chain"]["ok"] is False and "hash mismatch" in body["chain"]["error"]
    assert body["totals"] is None and body["pages"] == [] and body["seals"] is None
    assert (
        office.get(
            f"/v1/fleet/vessels/{IMO}/reports/deck.pdf", params={"from": DAY, "to": DAY}, headers=OFFICE
        ).status_code
        == 409
    )


def test_office_pdf_has_the_same_seals_as_the_inspection(office, client, draft, push):
    signed(client, draft)
    assert countersign(client, page(client)).status_code == 200
    push()
    r = office.get(f"/v1/fleet/vessels/{IMO}/reports/deck.pdf", params={"from": DAY, "to": DAY}, headers=OFFICE)
    assert r.status_code == 200 and r.headers["content-type"] == "application/pdf"
    assert r.headers["content-disposition"].startswith("attachment")
    assert (
        office.get(
            f"/v1/fleet/vessels/{IMO}/reports/deck.pdf", params={"from": DAY, "to": DAY, "inline": True}, headers=OFFICE
        )
        .headers["content-disposition"]
        .startswith("inline")
    )
    seals = inspection(office).json()["seals"]
    text = pdf_text(r.content)
    assert seals["seals"][-1][:16] in text.replace("\n", "").replace(" ", "")


def test_package_has_a_cover_and_every_book_with_signed_entries(office, client, draft, push):
    signed(client, draft)
    signed(client, draft, Book.ENGINE)
    push()
    r = office.get(f"/v1/fleet/vessels/{IMO}/inspection/package.pdf", params={"from": DAY, "to": DAY}, headers=OFFICE)
    assert r.status_code == 200, r.text
    text = pdf_text(r.content)
    assert "Inspection package" in text and "Deck Log" in text.replace("\n", " ") or "Deck" in text
    assert "Engine" in text
    assert "all " in text and "events link and hash correctly" in text
    assert "does not replace it" in text


def test_package_with_nothing_signed_is_only_the_cover(office, client, draft, push):
    draft()
    push()
    r = office.get(f"/v1/fleet/vessels/{IMO}/inspection/package.pdf", params={"from": DAY, "to": DAY}, headers=OFFICE)
    assert r.status_code == 200 and len(PdfReader(io.BytesIO(r.content)).pages) == 1
    assert "No book has signed entries" in pdf_text(r.content)


def test_routes_are_office_only_and_read_only(office):
    for path in ("inspection", "inspection/package.pdf", "reports/deck.pdf"):
        url = f"/v1/fleet/vessels/{IMO}/{path}"
        params = {"book_type": "deck", "from": DAY, "to": DAY}
        assert office.get(url, params=params).status_code == 401
        assert office.get(url, params=params, headers={"Authorization": f"Bearer {SHIP_TOKEN}"}).status_code == 401
        assert office.post(url, headers=OFFICE).status_code == 405
    assert inspection(office, **{"from": "2026-10-09", "to": "2026-10-01"}).status_code == 422
    assert inspection(office, **{"from": "2026-01-01", "to": "2026-10-01"}).status_code == 422
    assert (
        office.get(
            f"/v1/fleet/vessels/{IMO}/reports/annex_vi.pdf", params={"from": DAY, "to": DAY}, headers=OFFICE
        ).status_code
        == 404
    )


def test_empty_period_inspection_is_empty_not_an_error(office):
    body = inspection(office).json()
    assert body["chain"]["ok"] and body["chain"]["events"] == 0 and body["pages"] == [] and body["seals"] is None


def test_api_pages_are_off_and_cover_escapes_markup(office, client, monkeypatch):
    for app in (office, client):
        for path in ("/docs", "/redoc", "/openapi.json"):
            assert app.get(path).status_code == 404
    from datetime import UTC, date, datetime

    from pelorus_core.fleet_inspection import _cover_pdf
    from pelorus_core.reports.model import VesselParticulars

    chain = inspection(office).json()["chain"]
    from pelorus_core.fleet_inspection import ChainCheck

    pdf = _cover_pdf(
        VesselParticulars(name='<img src="/etc/hostname"/><b>X', imo=IMO, flag="<a href='x'>F"),
        date(2026, 10, 1),
        date(2026, 10, 2),
        "UTC",
        ChainCheck(**chain),
        datetime.now(UTC),
        [],
    )
    assert '<img src="/etc/hostname"/>' in pdf_text(pdf)
