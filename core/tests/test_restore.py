import pytest

from pelorus_core.hashing import verify_chain
from pelorus_core.restore import RestoreError, restore_from_office
from pelorus_core.store import SqliteEventStore
from pelorus_core.sync.protocol import ChainHead

from .conftest import IMO
from .test_sync import SHIP_TOKEN, link, office_client, ship_sync, signed_entry, sync_until_done  # noqa: F401


def test_a_lost_ship_is_rebuilt_from_the_office_mirror(store, ship_sync, signed_entry, office_client):  # noqa: F811
    sync_until_done(ship_sync)
    original = list(store.read_all())
    assert original

    fresh = SqliteEventStore(":memory:")
    head = restore_from_office(fresh, office_client, IMO, SHIP_TOKEN)

    assert head == ChainHead(sequence=original[-1].sequence, hash=original[-1].hash)
    assert list(fresh.read_all()) == original
    assert verify_chain(fresh.read_all()) == len(original)


def test_restore_refuses_a_store_that_holds_events(store, ship_sync, signed_entry, office_client):  # noqa: F811
    sync_until_done(ship_sync)
    with pytest.raises(RestoreError, match="empty"):
        restore_from_office(store, office_client, IMO, SHIP_TOKEN)


def test_restore_refuses_the_wrong_token(office_client):  # noqa: F811
    with pytest.raises(RestoreError, match="refused"):
        restore_from_office(SqliteEventStore(":memory:"), office_client, IMO, "nope")


def test_store_restore_rejects_a_broken_chain_and_writes_nothing(store, signed_entry):  # noqa: F811
    events = list(store.read_all())
    broken = [events[0], events[1].model_copy(update={"prev_hash": "0" * 64})]
    target = SqliteEventStore(":memory:")
    with pytest.raises(Exception, match="broken link"):
        target.restore(broken)
    assert target.head()[0] == 0
