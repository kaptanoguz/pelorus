# ruff: noqa: F811  (fixtures imported from test_ship_app are used as arguments)
from uuid import uuid4

from pelorus_core.hashing import verify_chain

from .test_auth import CHIEF, MASTER, OOW, PINS
from .test_ship_app import client, services  # noqa: F401


def issue(client, kind="master_standing", master=MASTER.user_id, pin=None, **extra):
    body = {
        "kind": kind,
        "title": "Bridge Standing Orders" if kind == "master_standing" else "Night orders",
        "text": "Call me if in doubt.",
        "master_id": master,
        "pin": PINS[master] if pin is None else pin,
        **({"valid_on": "2026-10-07"} if kind == "night" else {}),
        **extra,
    }
    return client.post("/v1/orders", json=body)


def acknowledge(client, order_id, officer=OOW.user_id, pin=None):
    return client.post(
        f"/v1/orders/{order_id}/acknowledge", json={"officer_id": officer, "pin": PINS[officer] if pin is None else pin}
    )


def test_master_issues_and_officer_signs_that_they_read_it(client, logbook):
    r = issue(client)
    assert r.status_code == 201, r.text
    s = r.json()
    o = s["order"]
    assert o["issued_by"] == MASTER.user_id and o["issued_by_rank"] == "master" and o["method"] == "pin+sha256-chain"
    assert s["superseded_by"] is None and s["acknowledgements"] == []
    assert [p["officer_id"] for p in s["pending"]] == [OOW.user_id] and not s["fully_acknowledged"]

    r = acknowledge(client, o["order_id"])
    assert r.status_code == 200, r.text
    after = r.json()
    ack = after["acknowledgements"][0]
    assert ack["officer_id"] == OOW.user_id and after["pending"] == [] and after["fully_acknowledged"]
    envs = list(logbook.store.read_all())
    assert verify_chain(envs) == len(envs)
    last = envs[-1].payload
    assert last.event_type == "OrderAcknowledged" and last.order_sign_hash == o["sign_hash"]
    assert last.sign_hash == ack["sign_hash"]


def test_only_the_master_issues_and_only_an_oow_acknowledges(client):
    assert issue(client, master=OOW.user_id).status_code == 403
    assert issue(client, master=CHIEF.user_id).status_code == 403
    order_id = issue(client).json()["order"]["order_id"]
    for who in (MASTER.user_id, CHIEF.user_id):
        r = acknowledge(client, order_id, officer=who)
        assert r.status_code == 403 and r.json()["detail"]["error"] == "not_authorized"


def test_wrong_pin_writes_nothing(client, logbook):
    n = len(list(logbook.store.read_all()))
    r = issue(client, pin="9999")
    assert r.status_code == 401 and r.json()["detail"]["error"] == "invalid_pin"
    order_id = issue(client).json()["order"]["order_id"]
    r = acknowledge(client, order_id, pin="1111")
    assert r.status_code == 401
    assert len(list(logbook.store.read_all())) == n + 1


def test_second_signature_of_the_same_officer_is_refused(client):
    order_id = issue(client).json()["order"]["order_id"]
    assert acknowledge(client, order_id).status_code == 200
    r = acknowledge(client, order_id)
    assert r.status_code == 409 and r.json()["detail"]["error"] == "already_acknowledged"


def test_a_new_text_supersedes_and_must_be_read_again(client):
    first = issue(client).json()["order"]["order_id"]
    acknowledge(client, first)
    second = issue(client, text="Call me at 5 miles CPA.", supersedes=first)
    assert second.status_code == 201
    new = second.json()
    assert [p["officer_id"] for p in new["pending"]] == [OOW.user_id]

    listed = {s["order"]["order_id"]: s for s in client.get("/v1/orders").json()}
    assert listed[first]["superseded_by"] == new["order"]["order_id"]
    r = acknowledge(client, first, pin=PINS[OOW.user_id])
    assert r.status_code == 409 and r.json()["detail"]["error"] == "superseded"
    assert issue(client, supersedes=first).status_code == 409  # already replaced
    assert issue(client, kind="night", supersedes=new["order"]["order_id"]).status_code == 422


def test_night_order_needs_its_date_and_lists_by_date(client):
    r = client.post(
        "/v1/orders",
        json={"kind": "night", "title": "Night orders", "text": "x" * 5, "master_id": MASTER.user_id, "pin": "4071"},
    )
    assert r.status_code == 422
    issue(client, kind="night")
    issue(client)
    assert [s["order"]["kind"] for s in client.get("/v1/orders", params={"kind": "night"}).json()] == ["night"]
    assert len(client.get("/v1/orders", params={"valid_on": "2026-10-07"}).json()) == 1
    assert client.get("/v1/orders", params={"valid_on": "2026-10-08"}).json() == []


def test_retry_with_the_same_order_id_does_not_duplicate(client):
    oid = str(uuid4())
    assert issue(client, order_id=oid).status_code == 201
    r = issue(client, order_id=oid)
    assert r.status_code == 409 and r.json()["detail"]["error"] == "order_exists"
    assert len(client.get("/v1/orders").json()) == 1


def test_unknown_order_is_404(client):
    assert acknowledge(client, str(uuid4())).status_code == 404
