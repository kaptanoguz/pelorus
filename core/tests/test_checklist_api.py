# ruff: noqa: F811  (fixtures imported from test_ship_app are used as arguments)
from uuid import uuid4

import pytest

from pelorus_core.checklist_api import load_templates, template_problems
from pelorus_core.logcodes import LOG_CODES

from .test_auth import MASTER, OOW
from .test_manual_entry import issues, nav, submit  # noqa: F401
from .test_ship_app import approve, client, services, sign  # noqa: F401

DEP = "deck.pre_departure"
TEMPLATES = load_templates()
STEERING = next(
    i.item_id for i in TEMPLATES[DEP].items if i.is_log_trigger and i.log_template.entry_code == "STEERING_GEAR_TEST"
)
WHISTLE = next(
    i.item_id for i in TEMPLATES[DEP].items if i.is_log_trigger and i.log_template.entry_code == "WHISTLE_TEST"
)


def start(client, template=DEP, officer=OOW.user_id):
    return client.post(f"/v1/checklists/{template}/runs", json={"officer_id": officer})


def tick(client, run, item, officer=OOW.user_id, **body):
    return client.post(f"/v1/checklists/runs/{run}/items/{item}/complete", json={"officer_id": officer, **body})


def fill(client, run, skip=()):
    """Answer every item the way an officer who finds everything in order does."""
    for i in client.get(f"/v1/checklists/runs/{run}").json()["items"]:
        if i["item_id"] in skip or i["status"] != "open":
            continue
        body = {"note": "OK"} if i["is_log_trigger"] else {}
        if i["kind"] == "yes_no":
            body["answer"] = "yes"
        elif i["kind"] == "number":
            body["answer"] = "12.5"
        elif i["kind"] == "choice":
            body["answer"] = i["choices"][0]
        elif i["kind"] == "text":
            body["answer"] = "see remarks"
        assert tick(client, run, i["item_id"], **body).status_code == 200, i


def test_built_in_templates_fit_the_log_codes():
    t = load_templates()
    assert {
        "deck.pre_arrival",
        DEP,
        "safety.lsa_monthly",
        "safety.ffa_monthly",
        "deck.bridge_daily",
        "deck.anchorage_to_port",
        "deck.pilotage",
        "deck.pilotage_mooring_risk",
        "deck.manoeuvring_plan",
        "deck.pilot_card",
        "deck.master_pilot_exchange",
        "deck.ecdis_predeparture",
        "deck.stowaway_search",
        "deck.restricted_visibility",
        "deck.change_of_watch_sea",
        "deck.anchoring_watch",
        "deck.heavy_weather",
        "deck.narrow_waters",
        "deck.coastal_waters",
        "deck.ocean_waters",
        "deck.navigation_ice",
        "gmdss.radio_daily",
    } <= set(t)
    assert template_problems(t, LOG_CODES) == []


def test_company_forms_carry_no_company_identity():
    """The forms are the ship's own SMS forms: company names, logos and form numbers are not data."""
    text = " ".join(
        f"{t.title} {t.form_note} " + " ".join(i.text + i.hint + i.section for i in t.items)
        for t in load_templates().values()
    ).lower()
    for word in ("brostrom", "form no", "mpx", "navops", "bcl-", "4112", "4113"):
        assert word not in text


def test_a_template_naming_a_field_the_code_lacks_is_found(tmp_path):
    t = load_templates()[DEP].model_dump(mode="json")
    index = next(n for n, i in enumerate(t["items"]) if i["item_id"] == STEERING)
    t["items"][index]["log_template"]["fields"]["nope"] = {"source": "constant", "value": 1}
    (tmp_path / "x.json").write_text(__import__("json").dumps(t))
    assert template_problems(load_templates(tmp_path), LOG_CODES) == [
        "deck.pre_departure: STEERING_GEAR_TEST has no field nope"
    ]


def test_list_shows_templates_and_the_open_run(client):
    lists = {c["template_id"]: c for c in client.get("/v1/checklists").json()}
    assert (
        lists[DEP]["run"] is None
        and lists[DEP]["item_count"] == len(TEMPLATES[DEP].items)
        and lists[DEP]["priority"] == "high"
    )
    assert lists[DEP]["scope"] == "port" and lists["deck.change_of_watch_sea"]["scope"] == "sea"
    run = start(client).json()
    assert run["status"] == "in_progress" and run["started_by"] == OOW.user_id
    assert {i["status"] for i in run["items"]} == {"open"}
    assert run["form_note"].startswith("Complete this list 6 hours") and run["master_verifies"] is True
    again = start(client)
    assert again.status_code == 200 and again.json()["run_id"] == run["run_id"]
    summary = {c["template_id"]: c for c in client.get("/v1/checklists").json()}[DEP]["run"]
    assert summary["run_id"] == run["run_id"] and summary["items"]["1.2"] == "open"
    first = client.get(f"/v1/checklists/runs/{run['run_id']}").json()["items"][0]
    assert first["text"].startswith("Berth-to-berth passage plan") and first["section"] == "Passage plan"


def test_trigger_item_opens_a_draft_that_approves(client, nav):
    run = start(client).json()["run_id"]
    r = tick(client, run, STEERING, note="Both pumps and full movement normal")
    assert r.status_code == 200
    entry_id = r.json()["pending_entry_id"]
    assert entry_id
    item = {i["item_id"]: i for i in r.json()["items"]}[STEERING]
    assert item["status"] == "done" and item["note"].startswith("Both pumps")
    queue = {q["current"]["entry_id"]: q for q in client.get("/v1/entries/queue").json()}
    assert queue[entry_id]["current"]["entry_code"] == "STEERING_GEAR_TEST"
    assert approve(client, entry_id).status_code == 200


def test_whole_run_to_the_completion_draft(client, nav):
    run = start(client).json()
    rid = run["run_id"]
    assert client.post(f"/v1/checklists/runs/{rid}/complete", json={"officer_id": OOW.user_id}).status_code == 409
    na = client.post(
        f"/v1/checklists/runs/{rid}/items/2.1/not-applicable",
        json={"officer_id": OOW.user_id, "reason": "Daylight, ship in port"},
    )
    assert na.status_code == 200
    fill(client, rid)
    done = client.post(f"/v1/checklists/runs/{rid}/complete", json={"officer_id": OOW.user_id})
    assert done.status_code == 200 and done.json()["status"] == "completed" and done.json()["pending_entry_id"]
    assert [c["run"] for c in client.get("/v1/checklists").json() if c["template_id"] == DEP] == [None]
    entry = next(
        q for q in client.get("/v1/entries/queue").json() if q["current"]["entry_id"] == done.json()["pending_entry_id"]
    )
    cur = entry["current"]
    assert (
        cur["entry_code"] == "PRE_DEPARTURE_CHECKLIST"
        and cur["fields"]["checklist"]["value"] == "deck.pre_departure v2"
    )
    assert "N/A" in cur["fields"]["result"]["value"] and cur["fields"]["run_ref"]["value"] == rid[:8]
    assert "Exceptions: N/A:" in cur["remarks"] and "Daylight, ship in port" in cur["remarks"]
    assert approve(client, done.json()["pending_entry_id"]).status_code == 200


def test_form_items_carry_answers(client):
    rid = start(client, "deck.pilot_card").json()["run_id"]
    items = {i["item_id"]: i for i in client.get(f"/v1/checklists/runs/{rid}").json()["items"]}
    draft = next(i for i in items.values() if i["text"] == "Draft forward")
    assert draft["kind"] == "number" and draft["unit"] == "m" and draft["section"] == "Vessel information"
    # an answer must fit the item
    assert tick(client, rid, draft["item_id"]).status_code == 409  # a number item needs its number
    assert tick(client, rid, draft["item_id"], answer="deep").status_code == 409
    ok = tick(client, rid, draft["item_id"], answer="11,4", note="after bunkering")
    assert ok.status_code == 200
    got = {i["item_id"]: i for i in ok.json()["items"]}[draft["item_id"]]
    assert got["answer"] == "11,4" and got["note"] == "after bunkering" and got["status"] == "done"
    bulb = next(i for i in items.values() if i["text"] == "Bulbous bow")
    assert tick(client, rid, bulb["item_id"], answer="maybe").status_code == 409
    assert tick(client, rid, bulb["item_id"], answer="No").json()["items"]
    prop = next(i for i in items.values() if i["text"] == "Propeller arrangement")
    assert prop["choices"] == ["Controllable pitch", "Fixed"]
    assert tick(client, rid, prop["item_id"], answer="Sail").status_code == 409
    plain = start(client, "deck.bridge_daily").json()["run_id"]
    assert tick(client, plain, "1.1", answer="yes").status_code == 409  # a plain check takes no answer


def test_complete_many_ticks_plain_checks_in_one_go(client):
    rid = start(client, "deck.bridge_daily").json()["run_id"]
    ids = [i["item_id"] for i in client.get(f"/v1/checklists/runs/{rid}").json()["items"]]
    r = client.post(
        f"/v1/checklists/runs/{rid}/items/complete-many", json={"officer_id": OOW.user_id, "item_ids": ids[:5]}
    )
    assert r.status_code == 200 and [i["status"] for i in r.json()["items"]].count("done") == 5
    again = client.post(
        f"/v1/checklists/runs/{rid}/items/complete-many", json={"officer_id": OOW.user_id, "item_ids": ids[4:8]}
    )
    assert again.status_code == 409  # item 5 was already ticked: nothing is stored
    assert [i["status"] for i in client.get(f"/v1/checklists/runs/{rid}").json()["items"]].count("done") == 5
    missing = client.post(
        f"/v1/checklists/runs/{rid}/items/complete-many", json={"officer_id": OOW.user_id, "item_ids": ["9.9"]}
    )
    assert missing.status_code == 404
    # form items and log triggers are ticked one by one
    pid = start(client, DEP).json()["run_id"]
    for item in (STEERING, WHISTLE, "1.6"):
        many = client.post(
            f"/v1/checklists/runs/{pid}/items/complete-many", json={"officer_id": OOW.user_id, "item_ids": [item]}
        )
        assert many.status_code == 409, item


def test_a_no_answer_is_an_exception_on_the_log_line(client, nav):
    rid = start(client, "gmdss.radio_daily").json()["run_id"]
    items = client.get(f"/v1/checklists/runs/{rid}").json()["items"]
    assert tick(client, rid, items[0]["item_id"], answer="yes").status_code == 200
    assert tick(client, rid, items[1]["item_id"], answer="no", note="Battery 2 low").status_code == 200
    assert tick(client, rid, items[2]["item_id"], answer="yes").status_code == 200
    done = client.post(f"/v1/checklists/runs/{rid}/complete", json={"officer_id": OOW.user_id}).json()
    cur = next(
        q for q in client.get("/v1/entries/queue").json() if q["current"]["entry_id"] == done["pending_entry_id"]
    )["current"]
    assert (cur["book"], cur["entry_code"]) == ("gmdss", "GMDSS_TEST")
    assert cur["fields"]["test"]["value"] == "Daily test" and cur["fields"]["result"]["value"] == "Defect found"
    assert "Battery 2 low" in cur["fields"]["details"]["value"]


def _complete(client, template):
    rid = start(client, template).json()["run_id"]
    fill(client, rid)
    return rid, client.post(f"/v1/checklists/runs/{rid}/complete", json={"officer_id": OOW.user_id}).json()


def test_watch_handover_cites_the_form_for_what_the_ship_is_doing(client, nav):
    sea, anchor = "deck.change_of_watch_sea", "deck.anchoring_watch"
    refs = client.get("/v1/form-options", params={"book": "deck", "entry_code": "WATCH_HANDOVER"}).json()
    assert "checklist_ref" not in refs["fields"] or refs["fields"]["checklist_ref"]["options"] == []
    _complete(client, sea)
    _complete(client, anchor)
    # at sea: the change-of-watch form; at anchor: the anchor watch form
    for status, wanted in (("At sea", "Change of watch at sea"), ("At anchor", "Anchoring and anchor watch")):
        r = submit(
            client,
            "deck",
            "VESSEL_STATUS",
            fields={"status": status},
            occurred_at=f"2026-10-0{1 if status == 'At sea' else 2}T04:00:00Z",
        )
        assert r.status_code == 201, r.text
        opt = client.get("/v1/form-options", params={"book": "deck", "entry_code": "WATCH_HANDOVER"}).json()["fields"][
            "checklist_ref"
        ]
        assert opt["source"] == "checklists" and opt["default"].startswith(wanted), (status, opt)
        assert opt["options"][0] == opt["default"] and len(opt["options"]) == 2
    opt = client.get("/v1/form-options", params={"book": "deck", "entry_code": "ANCHORING"}).json()["fields"][
        "checklist_ref"
    ]
    assert [o.split(" · ")[0] for o in opt["options"]] == ["Anchoring and anchor watch"]
    # the reference is an ordinary field of the line
    ref = opt["default"]
    r = submit(
        client,
        "deck",
        "WATCH_HANDOVER",
        fields={
            "handed_over_by": "A",
            "taken_over_by": "B",
            "latitude": 40.1,
            "longitude": 29.1,
            "course_deg": 90,
            "speed_kn": 11,
            "checklist_ref": ref,
        },
    )
    assert r.status_code == 201 and r.json()["current"]["fields"]["checklist_ref"]["value"] == ref


def test_monthly_lsa_writes_a_safety_test_draft(client, nav):
    run = start(client, "safety.lsa_monthly").json()
    for i in run["items"]:
        assert tick(client, run["run_id"], i["item_id"]).status_code == 200
    done = client.post(f"/v1/checklists/runs/{run['run_id']}/complete", json={"officer_id": OOW.user_id}).json()
    entry = next(
        q for q in client.get("/v1/entries/queue").json() if q["current"]["entry_id"] == done["pending_entry_id"]
    )
    assert entry["current"]["entry_code"] == "SAFETY_TEST"
    assert entry["current"]["fields"]["kind"]["value"] == "LSA inspection (monthly)"
    assert approve(client, done["pending_entry_id"]).status_code == 200


def test_trigger_item_cannot_be_not_applicable_and_abandon_closes(client):
    rid = start(client).json()["run_id"]
    r = client.post(
        f"/v1/checklists/runs/{rid}/items/{WHISTLE}/not-applicable",
        json={"officer_id": OOW.user_id, "reason": "Not fitted"},
    )
    assert r.status_code == 409 and r.json()["detail"]["error"] == "invalid_transition"
    gone = client.post(
        f"/v1/checklists/runs/{rid}/abandon", json={"officer_id": OOW.user_id, "reason": "Sailing postponed"}
    )
    assert gone.json()["status"] == "abandoned"
    assert tick(client, rid, "1.2").status_code == 409
    assert start(client).json()["run_id"] != rid  # a new run may start


@pytest.mark.parametrize(
    "call,status,kind",
    [
        (lambda c: start(c, "nope"), 404, "unknown_template"),
        (lambda c: start(c, officer="ghost"), 404, "unknown_user"),
        (lambda c: c.get(f"/v1/checklists/runs/{uuid4()}"), 404, "unknown_run"),
    ],
)
def test_errors(client, call, status, kind):
    r = call(client)
    assert r.status_code == status and r.json()["detail"]["error"] == kind


def test_unknown_item(client):
    rid = start(client).json()["run_id"]
    r = tick(client, rid, "nope")
    assert r.status_code == 404 and r.json()["detail"]["error"] == "unknown_item"


def test_a_run_survives_a_server_restart(client, services):
    rid = start(client, officer=MASTER.user_id).json()["run_id"]
    from fastapi.testclient import TestClient

    from pelorus_core.main import ShipSettings, create_ship_app

    again = TestClient(create_ship_app(services, ShipSettings()))
    assert again.get(f"/v1/checklists/runs/{rid}").json()["started_by"] == MASTER.user_id
