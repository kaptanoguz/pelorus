import socket
import time

import pytest
from fastapi.testclient import TestClient

from pelorus_core.bridge_status import VesselInfo
from pelorus_core.main import ShipSettings, create_ship_app
from pelorus_core.nmea.service import NmeaConfig, NmeaService
from pelorus_core.ship_profile import ShipProfileStore

from .test_auth import MASTER, OOW, PINS
from .test_ship_app import TOKEN, services  # noqa: F401  (fixture)

RMC = "$GPRMC,123519,A,4807.038,N,01131.000,E,022.4,084.4,230394,003.1,W*6A"


def free_udp_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def make_service(spec: str = "") -> NmeaService:
    return NmeaService(ShipProfileStore(":memory:", "9000001", VesselInfo()), spec)


def wait_for(cond, seconds: float = 5.0) -> bool:
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if cond():
            return True
        time.sleep(0.05)
    return False


@pytest.fixture
def client(services):  # noqa: F811
    services.nmea = make_service()
    services.snapshot_provider = services.nmea.snapshot
    services.closers.append(services.nmea)
    return TestClient(create_ship_app(services, ShipSettings(station_token=TOKEN)))


def put(c, body, who=MASTER):
    return c.put("/v1/nmea", json={**body, "officer_id": who.user_id, "pin": PINS[who.user_id]})


def test_off_by_default_and_drafts_say_why(client):
    v = client.get("/v1/nmea").json()
    assert v["config"]["enabled"] is False and v["status"]["state"] == "off"
    assert v["status"]["nav_status"] == "unavailable" and "Settings" in v["status"]["reason"]
    assert client.get("/v1/status").json()["nav"]["status"] == "unavailable"


def test_only_the_master_saves_and_bad_settings_are_refused(client):
    udp = {"enabled": True, "kind": "udp", "port": free_udp_port()}
    assert put(client, udp, OOW).status_code == 403
    assert client.put("/v1/nmea", json={**udp, "officer_id": MASTER.user_id, "pin": "0000"}).status_code == 401
    assert put(client, {"enabled": True, "kind": "tcp", "host": "bad host", "port": 10110}).status_code == 422
    assert put(client, {"enabled": True, "kind": "serial", "device": "/etc/passwd"}).status_code == 422
    assert put(client, {"enabled": True, "kind": "serial", "device": "/dev/../etc/x"}).status_code == 422
    assert put(client, {"enabled": True, "kind": "serial", "device": "/dev/ttyUSB0", "baud": 1234}).status_code == 422
    assert put(client, {"enabled": True, "kind": "udp", "port": 70000}).status_code == 422
    assert client.get("/v1/nmea").json()["config"]["enabled"] is False  # nothing was saved


def test_saving_starts_the_listener_and_shows_live_state_and_raw_lines(client):
    port = free_udp_port()
    r = put(client, {"enabled": True, "kind": "udp", "port": port})
    assert r.status_code == 200 and r.json()["updated_by"] == MASTER.name
    assert r.json()["status"]["state"] == "waiting"

    def delivered() -> bool:
        _send(port, RMC + "\r\n$GPGGA,garbage*00\r\n")
        return client.get("/v1/nmea").json()["status"]["lines"] >= 2

    assert wait_for(delivered)
    v = client.get("/v1/nmea").json()
    assert v["status"]["state"] == "receiving" and v["status"]["rejected"] >= 1
    assert v["status"]["last_line_at"] and v["status"]["feed"] == f"nmea0183://udp:{port}"
    assert any(line["text"].startswith("$GPRMC") for line in v["recent"])


def _send(port: int, text: str) -> None:
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        s.sendto(text.encode(), ("127.0.0.1", port))


def test_switching_off_stops_the_feed_and_the_setting_survives_a_restart():
    store = ShipProfileStore(":memory:", "9000001", VesselInfo())
    port = free_udp_port()
    one = NmeaService(store, f"udp:{port}")
    assert one.view().from_environment and one.view().status.state == "waiting"
    one.save(NmeaConfig(enabled=False), "Capt. X")
    assert one.view().status.state == "off" and not one.view().from_environment
    assert one.snapshot().status == "unavailable"
    one.close()
    two = NmeaService(store, f"udp:{port}")  # environment still says udp, the saved setting wins
    assert two.view().status.state == "off" and two.view().updated_by == "Capt. X"
    two.save(NmeaConfig(enabled=True, kind="udp", port=port), "Capt. X")  # port is free again after a restart
    assert two.view().status.state == "waiting"
    two.close()


def test_unreachable_server_is_reported_not_hidden():
    svc = make_service()
    svc.save(NmeaConfig(enabled=True, kind="tcp", host="127.0.0.1", port=free_udp_port()), "M")
    assert wait_for(lambda: svc.view().status.source_error)
    assert svc.view().status.nav_status == "no_feed"
    svc.close()


def test_environment_spec_forms():
    assert NmeaConfig.from_spec("udp").port == 10110
    assert NmeaConfig.from_spec("tcp:mux.local:2000").host == "mux.local"
    assert NmeaConfig.from_spec("signalk:sk.local").port == 8375
    s = NmeaConfig.from_spec("serial:/dev/ttyUSB0:38400")
    assert s.device == "/dev/ttyUSB0" and s.baud == 38400
    with pytest.raises(RuntimeError):
        NmeaConfig.from_spec("bluetooth:x")
