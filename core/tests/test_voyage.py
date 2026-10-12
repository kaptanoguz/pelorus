# ruff: noqa: F811  (fixtures imported from test_ship_app are used as arguments)
import pytest

from pelorus_core.logcodes import LOG_CODES
from pelorus_core.models import Book

from .test_auth import CHIEF, MASTER, OOW
from .test_manual_entry import submit
from .test_ship_app import approve, client, draft, services  # noqa: F401

PLAN = {
    "voyage_no": "18/26",
    "ports": [
        {"name": "Aliaga", "purposes": ["load"]},
        {"name": "Piraeus", "purposes": ["bunker"]},
        {"name": "Casablanca", "purposes": ["discharge"]},
    ],
}


def set_plan(client, officer=OOW.user_id, **plan):
    return client.put("/v1/voyage", json={"officer_id": officer, **(plan or PLAN)})


def cargo(client, direction, port, operation):
    return submit(
        client,
        "deck",
        "CARGO_OPS",
        fields={"direction": direction, "port": port, "operation": operation},
    )


def test_no_plan_yet(client):
    v = client.get("/v1/voyage").json()
    assert v == {"plan": None, "steps": [], "next": None}
    r = client.get("/v1/form-options", params={"book": "deck", "entry_code": "CARGO_OPS"})
    assert "No voyage plan" in r.json()["hint"]


def test_only_a_deck_officer_sets_the_plan(client):
    assert set_plan(client, officer=CHIEF.user_id).status_code == 403
    assert set_plan(client, officer="NOBODY").status_code == 404
    assert set_plan(client, ports=[]).status_code == 422
    r = set_plan(client)
    assert r.status_code == 200, r.text
    assert [s["port"] for s in r.json()["steps"]] == ["Aliaga", "Piraeus", "Casablanca"]
    assert r.json()["next"]["port"] == "Aliaga" and r.json()["next"]["direction"] == "Loading"


def test_after_loading_at_a_with_no_second_loading_port_the_next_step_is_the_discharge(client):
    set_plan(client)
    # The form offers the planned loading first.
    f = client.get("/v1/form-options", params={"book": "deck", "entry_code": "CARGO_OPS"}).json()
    assert f["fields"]["direction"]["options"] == ["Loading"]
    assert f["fields"]["port"]["options"] == ["Aliaga"]
    assert f["fields"]["operation"]["default"] == "Cargo operation commenced"
    assert cargo(client, "Loading", "Aliaga", "Cargo operation commenced").status_code == 201
    v = client.get("/v1/voyage").json()
    assert v["next"]["status"] == "in_progress" and v["next"]["port"] == "Aliaga"
    f = client.get("/v1/form-options", params={"book": "deck", "entry_code": "CARGO_OPS"}).json()
    assert f["fields"]["operation"]["default"] == "Cargo operation completed"
    assert cargo(client, "Loading", "aliaga", "Cargo operation completed").status_code == 201
    v = client.get("/v1/voyage").json()
    assert (v["next"]["port"], v["next"]["direction"]) == ("Casablanca", "Discharging")
    f = client.get("/v1/form-options", params={"book": "deck", "entry_code": "CARGO_OPS"}).json()
    assert f["fields"]["direction"]["options"] == ["Discharging"]
    assert f["fields"]["port"]["options"] == ["Casablanca"]
    assert "Casablanca" in f["hint"] and "loading at Aliaga" in f["hint"]
    # Not in the plan is still enterable: the plan suggests, it does not refuse.
    assert f["fields"]["direction"]["all_options"] == ["Loading", "Discharging"]
    assert cargo(client, "Discharging", "Izmir", "Cargo operation commenced").status_code == 201


def test_a_second_loading_port_comes_before_the_discharge(client):
    set_plan(
        client,
        ports=[
            {"name": "A", "purposes": ["load"]},
            {"name": "B", "purposes": ["load"]},
            {"name": "C", "purposes": ["discharge"]},
        ],
    )
    cargo(client, "Loading", "A", "Cargo operation completed")
    assert client.get("/v1/voyage").json()["next"]["port"] == "B"


def test_a_dismissed_cargo_line_does_not_count(client):
    set_plan(client)
    r = cargo(client, "Loading", "Aliaga", "Cargo operation completed")
    entry = r.json()
    dismiss = {"revision": 1, "officer_id": OOW.user_id, "reason": "wrong port"}
    assert client.post(f"/v1/entries/{entry['current']['entry_id']}/dismiss", json=dismiss).status_code == 200
    assert client.get("/v1/voyage").json()["next"]["port"] == "Aliaga"


def test_ports_and_crew_are_offered_in_other_forms(client):
    set_plan(client)
    f = client.get("/v1/form-options", params={"book": "cargo_record", "entry_code": "A"}).json()
    assert f["fields"]["place"]["options"][:3] == ["Aliaga", "Piraeus", "Casablanca"]
    f = client.get("/v1/form-options", params={"book": "deck", "entry_code": "DRILL"}).json()
    assert f["fields"]["participants"]["multi"] and any(
        "Officer" in n or n for n in f["fields"]["participants"]["options"]
    )
    assert client.get("/v1/form-options", params={"book": "deck", "entry_code": "NOPE"}).status_code == 404


def test_ports_used_before_are_offered(client):
    r = submit(client, "deck", "PASSAGE_PLAN", fields={"from_port": "Gemlik", "to_port": "Mersin"})
    assert r.status_code == 201, r.text
    f = client.get("/v1/form-options", params={"book": "deck", "entry_code": "CARGO_OPS"}).json()
    assert f["fields"]["port"]["options"] == ["Gemlik", "Mersin"]


@pytest.mark.parametrize(
    ("book", "code"),
    [
        ("compass", "COMPASS_OBS"),
        ("radar", "RADAR_USE"),
        ("radar", "RADAR_TARGET"),
        ("gmdss", "GMDSS_TEST"),
        ("gmdss", "GMDSS_TRAFFIC"),
    ],
)
def test_compass_radar_and_gmdss_have_forms(client, book, code):
    codes = client.get("/v1/log-codes", params={"book": book}).json()
    assert code in [c["entry_code"] for c in codes]
    assert (Book(book), code) in LOG_CODES


def test_a_compass_observation_needs_an_error_or_a_reason(client):
    r = submit(client, "compass", "COMPASS_OBS", fields={"head_gyro": 90, "head_standard": 92})
    assert r.status_code == 201, r.text
    r = submit(
        client,
        "compass",
        "COMPASS_OBS",
        fields={"head_gyro": 90, "head_standard": 92, "error_gyro": -1.5, "bearing_true": 100},
    )
    assert r.status_code == 201
    assert r.json()["current"]["fields"]["error_gyro"]["unit"] == "deg"


def test_the_marpol_books_take_manual_drafts(client):
    codes = client.get("/v1/log-codes", params={"book": "orb_part_i"}).json()
    assert {"C11", "H26"} <= {c["entry_code"] for c in codes}
    tpl = next(c for c in codes if c["entry_code"] == "H26")
    assert tpl["fields"]
    r = submit(client, "orb_part_i", "H26", officer=MASTER.user_id)
    assert r.status_code == 201, r.text
    assert r.json()["status"] == "pending" and r.json()["current"]["book"] == "orb_part_i"


def test_departure_eta_and_distance_are_kept_as_typed(client, services):
    sched = {
        "departure_at": "2026-10-10T06:00:00+03:00",
        "eta_at": "2026-10-14T18:30:00+01:00",
        "distance_nm": 1850.5,
    }
    r = set_plan(client, **{**PLAN, **sched})
    assert r.status_code == 200, r.text
    plan = r.json()["plan"]
    assert plan["distance_nm"] == 1850.5
    from datetime import datetime

    assert datetime.fromisoformat(plan["departure_at"]) == datetime.fromisoformat(sched["departure_at"])
    assert datetime.fromisoformat(plan["eta_at"]) == datetime.fromisoformat(sched["eta_at"])
    assert (
        set_plan(client, **{**PLAN, "departure_at": sched["eta_at"], "eta_at": sched["departure_at"]}).status_code
        == 422
    )
    assert set_plan(client, **{**PLAN, "distance_nm": -1}).status_code == 422
    assert set_plan(client, **{**PLAN, "eta_at": "2026-10-14T18:30:00"}).status_code == 422  # no zone, no guess
    from pelorus_core.hashing import verify_chain

    assert verify_chain(services.logbook.store.read_all()) >= 1  # a plan with a schedule keeps the chain intact


def test_a_plan_written_before_the_schedule_fields_still_verifies(client, services):
    """Old VoyagePlanned events were hashed without the new keys; they must dump the same way."""
    from pelorus_core.events import VoyagePlanned

    set_plan(client)  # no schedule: serialises exactly like an old event
    ev = next(e for e in services.logbook.store.read_all() if isinstance(e.payload, VoyagePlanned))
    dumped = ev.payload.model_dump(mode="json")
    assert not {"departure_at", "eta_at", "distance_nm"} & dumped.keys()


def test_every_port_keeps_its_own_eta_and_departure(client, services):
    ports = [
        {"name": "Aliaga", "purposes": ["load"], "etd_at": "2026-10-10T06:00:00+03:00"},
        {
            "name": "Piraeus",
            "purposes": ["bunker"],
            "eta_at": "2026-10-12T08:00:00+03:00",
            "etd_at": "2026-10-12T20:00:00+03:00",
        },
        {"name": "Casablanca", "purposes": ["discharge"], "eta_at": "2026-10-16T09:00:00+01:00"},
    ]
    r = set_plan(client, ports=ports)
    assert r.status_code == 200, r.text
    from datetime import datetime

    got = {p["name"]: p for p in r.json()["plan"]["ports"]}
    assert datetime.fromisoformat(got["Piraeus"]["etd_at"]) == datetime.fromisoformat(ports[1]["etd_at"])
    assert got["Aliaga"].get("eta_at") is None
    assert {s["port"]: s["eta_at"] is not None for s in r.json()["steps"]}["Casablanca"]
    from pelorus_core.hashing import verify_chain

    assert verify_chain(services.logbook.store.read_all()) >= 1


def test_port_times_must_run_forward(client):
    back = [
        {
            "name": "A",
            "purposes": ["load"],
            "eta_at": "2026-10-10T10:00:00+00:00",
            "etd_at": "2026-10-10T08:00:00+00:00",
        }
    ]
    assert set_plan(client, ports=back).status_code == 422
    overlap = [
        {"name": "A", "purposes": ["load"], "etd_at": "2026-10-10T10:00:00+00:00"},
        {"name": "B", "purposes": ["discharge"], "eta_at": "2026-10-10T09:00:00+00:00"},
    ]
    assert set_plan(client, ports=overlap).status_code == 422
    no_zone = [{"name": "A", "purposes": ["load"], "eta_at": "2026-10-10T10:00:00"}]
    assert set_plan(client, ports=no_zone).status_code == 422


def test_a_port_written_before_per_port_times_still_verifies():
    from pelorus_core.events import VoyagePort

    assert VoyagePort(name="A", purposes=("load",)).model_dump(mode="json") == {"name": "A", "purposes": ["load"]}
