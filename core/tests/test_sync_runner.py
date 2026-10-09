from datetime import UTC, datetime

import httpx
import pytest

from pelorus_core.main_office import FleetVesselConfig, OfficeSettings, create_office_app
from pelorus_core.store import SqliteEventStore
from pelorus_core.sync.runner import ShipSyncRunner
from pelorus_core.sync.ship import ShipSync

pytest.importorskip("fastapi")
from fastapi.testclient import TestClient  # noqa: E402

IMO = "9000001"
TOKEN = "ship-sync-token-0123456789"


def _runner(tmp_path, transport=None):
    settings = OfficeSettings(
        data_dir=tmp_path / "office",
        office_token="office-token-0123456789",
        fleet=[FleetVesselConfig(imo=IMO, name="MV Test", token=TOKEN)],
    )
    client = TestClient(create_office_app(settings))
    store = SqliteEventStore(":memory:")
    http = httpx.Client(base_url="http://office", transport=transport or httpx.MockTransport(lambda r: _via(client, r)))
    clock = lambda: datetime(2026, 10, 9, tzinfo=UTC)  # noqa: E731
    return ShipSyncRunner(ShipSync(store, http, IMO, TOKEN), store, clock=clock), store


def _via(client, request):
    url = request.url.path + ("?" + request.url.query.decode() if request.url.query else "")
    resp = client.request(request.method, url, headers=dict(request.headers), content=request.content)
    kind = resp.headers.get("content-type", "")
    return httpx.Response(resp.status_code, content=resp.content, headers={"content-type": kind})


def test_unreachable_office_is_offline_not_an_error(tmp_path):
    def down(request):
        raise httpx.ConnectError("no route")

    runner, _ = _runner(tmp_path, httpx.MockTransport(down))
    runner.run_once()
    s = runner.status()
    assert s.state == "offline" and s.last_success_at is None and "unreachable" in s.detail


def test_round_against_office_goes_online(tmp_path):
    runner, _ = _runner(tmp_path)
    runner.run_once()
    s = runner.status()
    assert s.state == "online" and s.unsent_events == 0 and s.last_success_at is not None


def test_refused_round_halts(tmp_path):
    runner, _ = _runner(tmp_path, httpx.MockTransport(lambda r: httpx.Response(403, text="bad token")))
    runner.run_once()
    assert runner.status().state == "halted"
