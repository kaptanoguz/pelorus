# ruff: noqa: F811  (fixtures imported from test_ship_app are used as arguments)
from uuid import uuid4

import pytest

from pelorus_core.checklist_api import load_templates, template_problems
from pelorus_core.logcodes import LOG_CODES

from .test_auth import MASTER, OOW
from .test_manual_entry import issues, nav  # noqa: F401
from .test_ship_app import approve, client, services, sign  # noqa: F401

DEP = "deck.pre_departure"


def start(client, template=DEP, officer=OOW.user_id):
    return client.post(f"/v1/checklists/{template}/runs", json={"officer_id": officer})


def tick(client, run, item, officer=OOW.user_id, **body):
    return client.post(f"/v1/checklists/runs/{run}/items/{item}/complete", json={"officer_id": officer, **body})


def test_built_in_templates_fit_the_log_codes():
    t = load_templates()
    assert {"deck.pre_arrival", DEP, "safety.lsa_monthly", "safety.ffa_monthly"} <= set(t)
    assert template_problems(t, LOG_CODES) == []


def test_a_template_naming_a_field_the_code_lacks_is_found(tmp_path):
    t = load_templates()[DEP].model_dump(mode="json")
    t["items"][7]["log_template"]["fields"]["nope"] = {"source": "constant", "value": 1}
    (tmp_path / "x.json").write_text(__import__("json").dumps(t))
    assert template_problems(load_templates(tmp_path), LOG_CODES) == [
        "deck.pre_departure: STEERING_GEAR_TEST has no field nope"
    ]


def test_list_shows_templates_and_the_open_run(client):
    lists = {c["template_id"]: c for c in client.get("/v1/checklists").json()}
    assert lists[DEP]["run"] is None and lists[DEP]["item_count"] == 11 and lists[DEP]["priority"] == "high"
    run = start(client).json()
    assert run["status"] == "in_progress" and run["started_by"] == OOW.user_id
    assert {i["status"] for i in run["items"]} == {"open"}
    again = start(client)
    assert again.status_code == 200 and again.json()["run_id"] == run["run_id"]
    summary = {c["template_id"]: c for c in client.get("/v1/checklists").json()}[DEP]["run"]
    assert summary["run_id"] == run["run_id"] and summary["items"]["passage_plan"] == "open"
    assert client.get(f"/v1/checklists/runs/{run['run_id']}").json()["items"][0]["text"].startswith("Passage plan")


def test_trigger_item_opens_a_draft_that_approves(client, nav):
    run = start(client).json()["run_id"]
    r = tick(client, run, "steering_gear_test", note="Both pumps and full movement normal")
    assert r.status_code == 200
    entry_id = r.json()["pending_entry_id"]
    assert entry_id
    item = {i["item_id"]: i for i in r.json()["items"]}["steering_gear_test"]
    assert item["status"] == "done" and item["note"].startswith("Both pumps")
    queue = {q["current"]["entry_id"]: q for q in client.get("/v1/entries/queue").json()}
    assert queue[entry_id]["current"]["entry_code"] == "STEERING_GEAR_TEST"
    assert approve(client, entry_id).status_code == 200


def test_whole_run_to_the_completion_draft(client, nav):
    run = start(client).json()
    rid = run["run_id"]
    assert client.post(f"/v1/checklists/runs/{rid}/complete", json={"officer_id": OOW.user_id}).status_code == 409
    for i in run["items"]:
        if i["item_id"] == "navigation_lights":
            na = client.post(
                f"/v1/checklists/runs/{rid}/items/navigation_lights/not-applicable",
                json={"officer_id": OOW.user_id, "reason": "Daylight, ship in port"},
            )
            assert na.status_code == 200
        else:
            assert tick(client, rid, i["item_id"], note="OK").status_code == 200
    done = client.post(f"/v1/checklists/runs/{rid}/complete", json={"officer_id": OOW.user_id})
    assert done.status_code == 200 and done.json()["status"] == "completed" and done.json()["pending_entry_id"]
    assert [c["run"] for c in client.get("/v1/checklists").json() if c["template_id"] == DEP] == [None]
    assert approve(client, done.json()["pending_entry_id"]).status_code == 200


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
        f"/v1/checklists/runs/{rid}/items/whistle_test/not-applicable",
        json={"officer_id": OOW.user_id, "reason": "Not fitted"},
    )
    assert r.status_code == 409 and r.json()["detail"]["error"] == "invalid_transition"
    gone = client.post(
        f"/v1/checklists/runs/{rid}/abandon", json={"officer_id": OOW.user_id, "reason": "Sailing postponed"}
    )
    assert gone.json()["status"] == "abandoned"
    assert tick(client, rid, "passage_plan").status_code == 409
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
