"""Approve, dismiss and send-back follow the signing table: the officer needs a role that keeps the entry's book."""

import pytest

from pelorus_core.models import Book
from pelorus_core.projection import EntryStatus

from .test_auth import CHIEF, MASTER, OOW
from .test_ship_app import client, draft, services  # noqa: F401

# ruff: noqa: F811

MISSING = "00000000-0000-0000-0000-000000000000"


def act(client, entry_id, action, officer, revision=1):
    body = {"revision": revision, "officer_id": officer}
    if action != "approve":
        body["reason"] = "Not for this officer"
    return client.post(f"/v1/entries/{entry_id}/{action}", json=body)


@pytest.mark.parametrize("action", ["approve", "dismiss", "send-back"])
def test_chief_engineer_cannot_act_on_a_deck_line(client, draft, logbook, action):
    entry_id = draft(Book.DECK)
    if action == "send-back":
        assert act(client, entry_id, "approve", OOW.user_id).status_code == 200
    before = logbook.state(entry_id)
    revision = before.revision
    r = act(client, entry_id, action, CHIEF.user_id, revision)
    assert r.status_code == 403
    assert r.json()["detail"]["error"] == "not_authorized"
    assert logbook.state(entry_id).status is before.status


@pytest.mark.parametrize("action", ["approve", "dismiss", "send-back"])
def test_deck_officer_cannot_act_on_an_engine_line(client, draft, logbook, action):
    entry_id = draft(Book.ENGINE)
    if action == "send-back":
        assert act(client, entry_id, "approve", CHIEF.user_id).status_code == 200
    before = logbook.state(entry_id)
    r = act(client, entry_id, action, OOW.user_id, before.revision)
    assert r.status_code == 403
    assert logbook.state(entry_id).status is before.status


def test_the_book_roles_may_act_and_so_may_the_master(client, draft, logbook):
    deck, engine = draft(Book.DECK), draft(Book.ENGINE)
    assert act(client, deck, "approve", OOW.user_id).status_code == 200
    assert act(client, engine, "approve", CHIEF.user_id).status_code == 200
    again = draft(Book.DECK)
    assert act(client, again, "dismiss", MASTER.user_id).status_code == 200
    assert logbook.state(again).status is EntryStatus.DISMISSED


def test_unknown_officer_and_unknown_entry_stay_404(client, draft):
    entry_id = draft(Book.DECK)
    assert act(client, entry_id, "approve", "nobody").status_code == 404
    assert act(client, MISSING, "approve", OOW.user_id).status_code == 404


def test_master_rejects_but_does_not_approve_an_engine_line(client, draft, logbook):
    entry_id = draft(Book.ENGINE)
    assert act(client, entry_id, "approve", MASTER.user_id).status_code == 403
    assert act(client, entry_id, "send-back", MASTER.user_id).status_code in (
        200,
        409,
    )  # allowed; 409: nothing to send back
    assert act(client, entry_id, "dismiss", MASTER.user_id).status_code == 200
    assert logbook.state(entry_id).status is EntryStatus.DISMISSED
