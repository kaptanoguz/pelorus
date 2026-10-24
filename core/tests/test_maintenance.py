import sqlite3
from datetime import timedelta

from pelorus_core.maintenance import PREFIX, IntegrityMonitor
from pelorus_core.store import SqliteEventStore

from .test_store import new_event


def file_store(tmp_path):
    return SqliteEventStore(str(tmp_path / "ship.sqlite"))


def test_verify_reports_a_good_chain(tmp_path, make_entry, clock):
    store = file_store(tmp_path)
    for i in range(3):
        store.append(new_event(make_entry(course=i), clock), 0)
    m = IntegrityMonitor(store, None)
    assert m.state.chain == "pending" and m.summary() == "pending"
    m.verify()
    assert m.state.chain == "ok" and m.state.chain_events == 3 and m.summary() == "ok"


def test_verify_flags_a_tampered_chain(tmp_path, make_entry, clock):
    store = file_store(tmp_path)
    for i in range(3):
        store.append(new_event(make_entry(course=i), clock), 0)
    # Someone with file access drops the trigger and edits an event.
    store._db.execute("DROP TRIGGER events_no_update")
    store._db.execute("UPDATE events SET body = replace(body, '\"course\"', '\"x\"') WHERE sequence = 2")
    m = IntegrityMonitor(store, None)
    m.verify()
    assert m.state.chain == "failed" and m.summary() == "failed" and m.state.chain_error


def test_backup_is_verified_rotated_and_skipped_when_nothing_changed(tmp_path, make_entry, clock):
    store = file_store(tmp_path)
    store.append(new_event(make_entry(course=1), clock), 0)
    copy = tmp_path / "usb"
    m = IntegrityMonitor(store, tmp_path / "backups", copy, keep=2, clock=clock)
    first = m.backup()
    assert first is not None and first.name.startswith(PREFIX) and m.state.backup_error is None
    assert (copy / first.name).exists()
    assert m.backup() is None  # chain did not move
    for i in range(3):
        store.append(new_event(make_entry(course=10 + i), clock), 0)
        m.clock = lambda i=i: clock() + timedelta(minutes=i + 1)  # file names sort by time
        assert m.backup() is not None
    assert len(list((tmp_path / "backups").glob(f"{PREFIX}*.sqlite"))) == 2
    assert len(list(copy.glob(f"{PREFIX}*.sqlite"))) == 2
    # the newest copy opens and holds the whole chain
    newest = sorted((tmp_path / "backups").glob(f"{PREFIX}*.sqlite"))[-1]
    assert sqlite3.connect(newest).execute("SELECT count(*) FROM events").fetchone()[0] == 4


def test_unwritable_copy_dir_is_shown_but_the_local_backup_stands(tmp_path, make_entry, clock):
    store = file_store(tmp_path)
    store.append(new_event(make_entry(course=1), clock), 0)
    blocker = tmp_path / "not-a-dir"
    blocker.write_text("x")
    m = IntegrityMonitor(store, tmp_path / "backups", blocker / "sub")
    assert m.backup() is not None
    assert m.state.copy_error and m.state.backup_error is None


def test_health_and_integrity_routes(tmp_path, make_entry, clock):
    from fastapi.testclient import TestClient

    from pelorus_core.maintenance import create_router

    store = file_store(tmp_path)
    m = IntegrityMonitor(store, tmp_path / "backups")
    m.verify()
    from fastapi import FastAPI

    app = FastAPI()
    app.include_router(create_router(m))
    body = TestClient(app).get("/v1/system/integrity").json()
    assert body["status"] == "ok" and body["backup"]["enabled"] is True
