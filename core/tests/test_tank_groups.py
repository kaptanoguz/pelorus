# ruff: noqa: F811  (fixtures imported from test_ship_app are used as arguments)
from pelorus_core.tank_groups import CARGO_TANKS, MACHINERY_TANKS

from .test_ship_app import client, services  # noqa: F401


def opts(client, book, code, field):
    r = client.get("/v1/form-options", params={"book": book, "entry_code": code})
    assert r.status_code == 200, r.text
    return r.json()["fields"][field]


def test_group_sizes():
    assert len(CARGO_TANKS) == 14 and len(MACHINERY_TANKS) == 15
    assert len(set(CARGO_TANKS)) == 14 and len(set(MACHINERY_TANKS)) == 15


def test_orb_part_i_offers_the_machinery_tanks(client):
    o = opts(client, "orb_part_i", "A", "tanks")
    assert o["source"] == "tanks" and o["multi"] and o["options"] == list(MACHINERY_TANKS)


def test_cargo_record_and_orb_part_ii_offer_the_cargo_tanks(client):
    assert opts(client, "cargo_record", "A", "tanks")["options"] == list(CARGO_TANKS)
    assert opts(client, "orb_part_ii", "A", "tanks")["options"] == list(CARGO_TANKS)


def test_other_books_keep_their_own_list(client):
    r = client.get("/v1/form-options", params={"book": "ballast_water", "entry_code": "A"}).json()
    assert r["fields"].get("tanks", {"options": []})["options"] != list(CARGO_TANKS)
