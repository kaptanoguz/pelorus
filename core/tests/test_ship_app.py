from datetime import timedelta

import pytest
from fastapi.testclient import TestClient

from pelorus_core.auth import AuthService, CrewDirectory, PinHasher, SigningService
from pelorus_core.bridge import EngineDeckBridge
from pelorus_core.main import DEV_ORIGINS, ShipServices, ShipSettings, create_ship_app, settings_from_env
from pelorus_core.models import Book
from pelorus_core.projection import EntryStatus

from .test_auth import CHIEF, MASTER, OOW, PINS

TOKEN = "station-token-0123456789"


@pytest.fixture
def services(logbook, tmp_path, clock):
    directory = CrewDirectory(str(tmp_path / "ship.sqlite"))
    auth = AuthService(directory, PinHasher(time_cost=1, memory_cost_kib=8, parallelism=1), clock=clock)
    auth.enrol(MASTER, PINS[MASTER.user_id], None)
    for m in (OOW, CHIEF):
        auth.enrol(m, PINS[m.user_id], (MASTER.user_id, PINS[MASTER.user_id]))
    yield ShipServices(
        logbook=logbook,
        directory=directory,
        auth=auth,
        signing=SigningService(logbook, auth),
        bridge=EngineDeckBridge(logbook),
    )
    directory.close()


@pytest.fixture
def client(services):
    return TestClient(create_ship_app(services, ShipSettings(station_token=TOKEN)))


@pytest.fixture
def draft(logbook, make_entry):
    def _make(book: Book = Book.DECK) -> str:
        e = make_entry(book, course=270)
        logbook.create(e, "2O-ALTUN")
        return str(e.entry_id)

    return _make


def sign(client, entry_id: str, signer: str = OOW.user_id, pin: str | None = None, revision: int = 1):
    pin = PINS[signer] if pin is None else pin
    return client.post(f"/v1/entries/{entry_id}/sign", json={"revision": revision, "signer_id": signer, "pin": pin})


def approve(client, entry_id: str, officer: str | None = None, revision: int = 1):
    """Approve as the officer who keeps the entry's book (deck officer, or the chief engineer for engine books)."""
    if officer is None:
        queue = client.get("/v1/entries/queue").json()
        book = next((e["current"]["book"] for e in queue if e["current"]["entry_id"] == entry_id), "deck")
        officer = CHIEF.user_id if book in ("engine", "orb_part_i", "annex_vi") else OOW.user_id
    return client.post(f"/v1/entries/{entry_id}/approve", json={"revision": revision, "officer_id": officer})


# --- end to end ------------------------------------------------------------------


def test_queue_approve_sign_end_to_end(client, draft, logbook):
    entry_id = draft()
    queue = client.get("/v1/entries/queue").json()
    assert [(q["current"]["entry_id"], q["status"]) for q in queue] == [(entry_id, "pending")]

    r = approve(client, entry_id)
    assert r.status_code == 200 and r.json()["approved_by"] == OOW.user_id
    assert client.get("/v1/entries/queue").json()[0]["status"] == "approved"

    r = sign(client, entry_id)
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "signed"
    assert body["signature"]["signer_id"] == OOW.user_id
    assert body["signature"]["signer_role"] == "oow"
    assert body["signature"]["method"] == "pin+sha256-chain"
    assert client.get("/v1/entries/queue").json() == []
    assert logbook.state(body["current"]["entry_id"]).status is EntryStatus.SIGNED


def test_crew_list_never_carries_pin_hashes(client):
    r = client.get("/v1/auth/crew")
    assert r.status_code == 200
    assert {m["user_id"] for m in r.json()} == {MASTER.user_id, OOW.user_id, CHIEF.user_id}
    assert "argon2" not in r.text and "pin" not in r.text.lower()


def test_dismiss_needs_a_reason_and_leaves_the_queue(client, draft):
    entry_id = draft()
    r = client.post(f"/v1/entries/{entry_id}/dismiss", json={"revision": 1, "officer_id": OOW.user_id, "reason": ""})
    assert r.status_code == 422
    r = client.post(
        f"/v1/entries/{entry_id}/dismiss", json={"revision": 1, "officer_id": OOW.user_id, "reason": "Duplicate"}
    )
    assert r.status_code == 200 and r.json()["status"] == "dismissed"
    assert client.get("/v1/entries/queue").json() == []


def test_send_back_needs_a_reason_and_keeps_the_line_pending(client, draft):
    entry_id = draft()
    body = {"revision": 1, "officer_id": OOW.user_id}
    assert client.post(f"/v1/entries/{entry_id}/send-back", json={**body, "reason": ""}).status_code == 422
    r = client.post(f"/v1/entries/{entry_id}/send-back", json={**body, "reason": "Check the position"})
    assert r.status_code == 200 and r.json()["status"] == "pending"
    assert r.json()["sent_back_reason"] == "Check the position"
    assert [s["status"] for s in client.get("/v1/entries/queue").json()] == ["pending"]


# --- error codes -----------------------------------------------------------------


def test_wrong_pin_is_401_with_attempts_left_then_423_locked(client, draft, services, clock):
    entry_id = draft()
    approve(client, entry_id)
    for left in (4, 3, 2, 1):
        r = sign(client, entry_id, pin="999999")
        assert r.status_code == 401
        assert r.json()["detail"] == {"error": "invalid_pin", "message": "invalid user or PIN", "attempts_left": left}
    r = sign(client, entry_id, pin="999999")
    assert r.status_code == 423
    detail = r.json()["detail"]
    assert detail["error"] == "locked"
    assert "locked_until" in detail
    # Locked even with the right PIN, until the lockout ends.
    assert sign(client, entry_id).status_code == 423
    clock.now += timedelta(minutes=5)
    assert sign(client, entry_id).status_code == 200


def test_unknown_signer_gets_no_attempt_count(client, draft):
    entry_id = draft()
    approve(client, entry_id)
    r = client.post(f"/v1/entries/{entry_id}/sign", json={"revision": 1, "signer_id": "NOBODY", "pin": "4071"})
    assert r.status_code == 401 and r.json()["detail"]["attempts_left"] is None


def test_stale_revision_is_409_on_approve_and_sign(client, draft, logbook, services):
    entry_id = draft()
    assert approve(client, entry_id, revision=2).json()["detail"]["error"] == "stale_revision"
    approve(client, entry_id)
    r = sign(client, entry_id, revision=2)
    assert r.status_code == 409 and r.json()["detail"]["error"] == "stale_revision"


def test_wrong_role_for_the_book_is_403(client, draft):
    entry_id = draft(Book.DECK)
    approve(client, entry_id)
    r = sign(client, entry_id, signer=CHIEF.user_id)
    assert r.status_code == 403 and r.json()["detail"]["error"] == "not_authorized"


def test_sign_before_approve_is_409(client, draft):
    r = sign(client, draft())
    assert r.status_code == 409 and r.json()["detail"]["error"] == "invalid_transition"


def test_approve_by_unknown_officer_is_404(client, draft):
    r = approve(client, draft(), officer="demo-2o")
    assert r.status_code == 404 and r.json()["detail"]["error"] == "unknown_user"


def test_unknown_entry_is_404(client):
    r = approve(client, "00000000-0000-4000-8000-000000000000")
    assert r.status_code == 404 and r.json()["detail"]["error"] == "unknown_entry"


# --- CORS ------------------------------------------------------------------------


def test_cors_allows_listed_origins_only(client):
    ok = client.options(
        "/v1/entries/x/sign",
        headers={"Origin": "http://localhost:5173", "Access-Control-Request-Method": "POST"},
    )
    assert ok.status_code == 200
    assert ok.headers["access-control-allow-origin"] == "http://localhost:5173"

    bad = client.options(
        "/v1/entries/x/sign",
        headers={"Origin": "http://evil.example", "Access-Control-Request-Method": "POST"},
    )
    assert "access-control-allow-origin" not in bad.headers
    r = client.get("/v1/auth/crew", headers={"Origin": "http://evil.example"})
    assert "access-control-allow-origin" not in r.headers


def test_cors_wildcard_is_refused():
    with pytest.raises(ValueError):
        ShipSettings(cors_origins=("*",))


def test_cors_origins_from_env():
    assert settings_from_env({}).cors_origins == DEV_ORIGINS
    s = settings_from_env({"PELORUS_CORS_ORIGINS": "http://bridge-pc.local:8080, http://10.0.0.5:8080"})
    assert s.cors_origins == ("http://bridge-pc.local:8080", "http://10.0.0.5:8080")


# --- station token on the engine-deck bridge ---------------------------------------


def test_engine_deck_needs_the_station_token(client):
    assert client.get("/engine-deck/config").status_code == 401
    assert client.get("/engine-deck/config", headers={"Authorization": "Bearer wrong"}).status_code == 401
    assert client.get("/engine-deck/config", headers={"Authorization": f"Bearer {TOKEN}"}).status_code == 200


def test_engine_deck_is_closed_without_a_configured_token(services):
    c = TestClient(create_ship_app(services, ShipSettings()))
    assert c.get("/engine-deck/config", headers={"Authorization": "Bearer anything"}).status_code == 503


def test_office_sync_routes_are_not_on_the_ship_app(client):
    assert client.get("/health").json()["status"] == "ok"
    paths = set(client.app.openapi()["paths"])
    assert "/v1/entries/{entry_id}/sign" in paths
    assert not any(p.startswith("/v1/vessels") for p in paths)


# --- inspector PDF download -------------------------------------------------------------


@pytest.fixture
def reports_client(services):
    pytest.importorskip("reportlab")
    services.verify_base_url = "https://office.example.com/pelorus"
    return TestClient(create_ship_app(services, ShipSettings(station_token=TOKEN)))


def test_report_pdf_needs_the_station_token(reports_client):
    url = "/v1/reports/garbage.pdf?from=2026-10-07&to=2026-10-07"
    assert reports_client.get(url).status_code == 401
    assert reports_client.get(url, headers={"Authorization": "Bearer wrong"}).status_code == 401
    r = reports_client.get(url, headers={"Authorization": f"Bearer {TOKEN}"})
    assert r.status_code == 200
    assert r.headers["content-type"] == "application/pdf" and r.content.startswith(b"%PDF")
    assert r.headers["cache-control"] == "no-store"


def test_report_pdf_is_closed_without_a_configured_token(services):
    pytest.importorskip("reportlab")
    services.verify_base_url = "https://office.example.com/pelorus"
    c = TestClient(create_ship_app(services, ShipSettings()))
    assert c.get("/v1/reports/deck.pdf?from=2026-10-07&to=2026-10-07").status_code == 503


def test_report_pdf_refuses_books_without_a_layout(reports_client):
    auth = {"Authorization": f"Bearer {TOKEN}"}
    assert reports_client.get("/v1/reports/annex_vi.pdf?from=2026-10-07&to=2026-10-07", headers=auth).status_code == 404
    assert reports_client.get("/v1/reports/deck.pdf?from=2026-10-08&to=2026-10-07", headers=auth).status_code == 422


def test_report_pdf_with_a_crew_pin_needs_no_station_token(reports_client):
    body = {"officer_id": OOW.user_id, "pin": PINS[OOW.user_id], "from": "2026-10-07", "to": "2026-10-07"}
    r = reports_client.post("/v1/reports/garbage.pdf", json=body)
    assert r.status_code == 200 and r.content.startswith(b"%PDF")
    assert r.headers["content-disposition"].endswith('.pdf"')
    wrong = reports_client.post("/v1/reports/garbage.pdf", json={**body, "pin": "9999"})
    assert wrong.status_code == 401 and wrong.json()["detail"]["error"] == "invalid_pin"
    unknown = reports_client.post("/v1/reports/garbage.pdf", json={**body, "officer_id": "nobody"})
    assert unknown.status_code == 401


def test_queue_shows_each_officer_their_own_lines(client, logbook, make_entry):
    from pelorus_core.auth.roles import Role  # noqa: F401

    mine = make_entry()
    logbook.create(mine, OOW.user_id)
    other = make_entry(book=Book.ENGINE).model_copy(
        update={"entry_id": mine.entry_id.__class__(int=mine.entry_id.int ^ 1), "author_id": CHIEF.user_id}
    )
    logbook.create(other, CHIEF.user_id)
    orphan = make_entry().model_copy(
        update={"entry_id": mine.entry_id.__class__(int=mine.entry_id.int ^ 2), "author_id": "ghost"}
    )
    logbook.create(orphan, "ghost")

    def ids(officer):
        r = client.get("/v1/entries/queue", params={"officer_id": officer} if officer else {})
        assert r.status_code == 200, r.text
        return {e["current"]["entry_id"] for e in r.json()}

    m, o, g = str(mine.entry_id), str(other.entry_id), str(orphan.entry_id)
    assert ids(None) == {m, o, g}
    assert ids(OOW.user_id) == {m, g}  # not the chief engineer's line; the unowned one stays visible
    assert ids(CHIEF.user_id) == {o, g}
    assert ids(MASTER.user_id) == {m, o, g}
    assert client.get("/v1/entries/queue", params={"officer_id": "nobody"}).status_code == 404
