from __future__ import annotations

import asyncio
import contextlib
import json
import socket
import threading
import time
from datetime import UTC, datetime, timedelta

import pytest

from pelorus_core.checklist import ChecklistEngine
from pelorus_core.models import NmeaSnapshot, SourceKind
from pelorus_core.nmea import NavState, NmeaError, NmeaListener, TcpSource, UdpSource, parse_sentence
from pelorus_core.nmea.parser import checksum
from pelorus_core.nmea.signalk import parse_signalk_delta


def s(body: str) -> str:
    return f"${body}*{checksum(body)}"


RMC = s("GPRMC,040000.00,A,4058.272,N,02847.346,E,11.4,272.0,071026,4.1,E,A")
GGA = s("GNGGA,040001.00,4058.280,N,02847.330,E,1,09,0.9,12.0,M,36.0,M,,")
HDT = s("HEHDT,270.5,T")
ZDA = s("GPZDA,040002.00,07,10,2026,00,00")
MWD = s("WIMWD,315.0,T,310.9,M,18.5,N,9.5,M")
DPT = s("SDDPT,42.7,0.5,")


class FakeClock:
    """System clock 2.5 s ahead of GNSS UTC; monotonic clock advanced by hand."""

    def __init__(self) -> None:
        self.mono = 1000.0
        self.base_wall = datetime(2026, 10, 7, 4, 0, 2, 500000, tzinfo=UTC)

    def wall(self) -> datetime:
        return self.base_wall + timedelta(seconds=self.mono - 1000.0)

    def tick(self, seconds: float) -> None:
        self.mono += seconds


@pytest.fixture
def fake() -> FakeClock:
    return FakeClock()


@pytest.fixture
def nav(fake) -> NavState:
    return NavState("nmea0183://udp:10110", wall=fake.wall, mono=lambda: fake.mono)


# --- parser -----------------------------------------------------------------


def test_rmc_gives_time_position_course_speed():
    r = parse_sentence(RMC)
    assert r is not None and r.sentence == "RMC"
    assert r.utc == datetime(2026, 10, 7, 4, 0, tzinfo=UTC)
    assert r.latitude == pytest.approx(40.971200)
    assert r.longitude == pytest.approx(28.789100)
    assert (r.sog_kn, r.cog_deg) == (11.4, 272.0)


def test_southern_and_western_hemisphere():
    r = parse_sentence(s("GPRMC,120000,A,3356.000,S,01825.500,W,0.0,,010126,,"))
    assert r is not None
    assert r.latitude == pytest.approx(-33.933333)
    assert r.longitude == pytest.approx(-18.425)
    assert r.cog_deg is None


def test_bad_checksum_is_rejected():
    with pytest.raises(NmeaError, match="checksum"):
        parse_sentence(RMC[:-2] + "00")


def test_missing_checksum_rejected_unless_allowed():
    body = RMC.split("*")[0]
    with pytest.raises(NmeaError, match="missing checksum"):
        parse_sentence(body)
    assert parse_sentence(body, require_checksum=False) is not None


def test_unused_and_proprietary_sentences_are_ignored():
    assert parse_sentence(s("GPGSV,3,1,11,03,03,111,00")) is None
    assert parse_sentence(s("PGRME,15.0,M,45.0,M,25.0,M")) is None
    assert parse_sentence("!AIVDM,1,1,,A,13aEOK?P00PD2wVMdLDRhgvL289?,0*26") is None


def test_tag_block_prefix_is_skipped():
    assert parse_sentence(f"\\s:GPS1,c:1696651200*5A\\{HDT}") is not None


def test_no_fix_sentences():
    assert parse_sentence(s("GPRMC,040000.00,V,,,,,,,071026,,,N")).no_fix == "RMC status V"
    assert parse_sentence(s("GPGGA,040000.00,,,,,0,00,99.9,,,,,,")).no_fix == "GGA fix quality 0"
    assert "dead reckoning" in parse_sentence(s("GPGGA,040000.00,4058.272,N,02847.346,E,6,00,,,,,,,")).no_fix


def test_heading_wind_depth():
    assert parse_sentence(HDT).heading_deg == 270.5
    assert parse_sentence(s("HETHS,359.999,A")).heading_deg == 0.0
    assert parse_sentence(s("HETHS,120.0,V")).heading_deg is None
    mwd = parse_sentence(MWD)
    assert (mwd.wind_dir_true_deg, mwd.wind_speed_kn) == (315.0, 18.5)
    mwv = parse_sentence(s("WIMWV,45.0,T,10.0,M,A"))
    assert mwv.wind_angle_true_rel_deg == 45.0 and mwv.wind_speed_kn == 19.44
    assert parse_sentence(s("WIMWV,45.0,R,10.0,N,A")).wind_angle_true_rel_deg is None  # apparent wind
    assert parse_sentence(DPT).depth_m == 42.7
    assert parse_sentence(s("SDDBT,100.0,f,,M,,F")).depth_m == 30.48


def test_corrupt_fields_raise():
    with pytest.raises(NmeaError):
        parse_sentence(s("GPRMC,040000.00,A,40xx.272,N,02847.346,E,11.4,272.0,071026,,"))
    with pytest.raises(NmeaError):
        parse_sentence(s("GPRMC,040000.00,A,4058.272,Q,02847.346,E,11.4,272.0,071026,,"))


# --- Signal K ---------------------------------------------------------------


def delta(*values: tuple[str, object]) -> str:
    return json.dumps(
        {
            "context": "vessels.self",
            "updates": [
                {
                    "$source": "n2k-gw.1",
                    "timestamp": "2026-10-07T04:00:00.000Z",
                    "values": [{"path": p, "value": v} for p, v in values],
                }
            ],
        }
    )


def test_signalk_delta_converts_si_units():
    readings = parse_signalk_delta(
        delta(
            ("navigation.position", {"latitude": 40.9712, "longitude": 28.7891}),
            ("navigation.courseOverGroundTrue", 4.747295),
            ("navigation.speedOverGround", 5.8646),
            ("navigation.headingTrue", 4.721115),
            ("environment.depth.belowTransducer", 42.7),
            ("navigation.datetime", "2026-10-07T04:00:00.000Z"),
            ("electrical.batteries.1.voltage", 24.1),
        )
    )
    by = {k: getattr(r, k) for r in readings for k in ("cog_deg", "sog_kn", "heading_deg", "depth_m") if getattr(r, k)}
    assert by == {"cog_deg": 272.0, "sog_kn": 11.4, "heading_deg": 270.5, "depth_m": 42.7}
    assert readings[0].latitude == 40.9712
    assert readings[-1].utc == datetime(2026, 10, 7, 4, 0, tzinfo=UTC)
    assert "[n2k-gw.1]" in readings[0].raw


def test_signalk_not_json():
    with pytest.raises(NmeaError):
        parse_signalk_delta("{not json")


# --- NavState snapshot ------------------------------------------------------


def test_no_data_is_no_feed_with_reason(nav):
    snap = nav.snapshot()
    assert snap.status == "no_feed"
    assert snap.reason == "no data received from nmea0183://udp:10110"
    assert snap.system_clock_offset_s is None


def test_snapshot_fills_values_and_measures_clock_offset(nav, fake):
    for line in (RMC, HDT, MWD, DPT):
        nav.feed_line(line)
    fake.tick(0.8)
    snap = nav.snapshot()
    assert snap.status == "captured"
    assert snap.feed == "nmea0183://udp:10110"
    assert (snap.latitude, snap.longitude) == (40.9712, 28.7891)
    assert (snap.cog_deg, snap.sog_kn, snap.heading_deg) == (272.0, 11.4, 270.5)
    assert (snap.wind_dir_true_deg, snap.wind_speed_kn, snap.depth_m) == (315.0, 18.5, 42.7)
    # System clock was 2.5 s ahead of GNSS when RMC arrived; GNSS time carried forward 0.8 s.
    assert snap.system_clock_offset_s == 2.5
    assert snap.gps_utc == datetime(2026, 10, 7, 4, 0, 0, 800000, tzinfo=UTC)
    assert snap.offset_measured_at == datetime(2026, 10, 7, 4, 0, tzinfo=UTC)
    assert snap.raw_sentences == (RMC, HDT, MWD, DPT)
    NmeaSnapshot.model_validate_json(snap.model_dump_json())  # round-trips


def test_gga_position_newer_than_rmc_wins(nav, fake):
    nav.feed_line(RMC)
    fake.tick(1)
    nav.feed_line(GGA)
    snap = nav.snapshot()
    assert snap.latitude == pytest.approx(40.971333)
    assert GGA in snap.raw_sentences and RMC in snap.raw_sentences  # RMC still gives time, COG, SOG


def test_true_wind_relative_to_bow_uses_heading(nav):
    nav.feed_line(RMC)
    nav.feed_line(HDT)
    nav.feed_line(s("WIMWV,100.0,T,20.0,N,A"))
    assert nav.snapshot().wind_dir_true_deg == 10.5


def test_fix_lost_keeps_last_offset_and_reason(nav, fake):
    nav.feed_line(RMC)
    fake.tick(3)
    nav.feed_line(s("GPRMC,040003.00,V,,,,,,,071026,,,N"))
    fake.tick(1)
    nav.feed_line(s("GPRMC,040004.00,V,,,,,,,071026,,,N"))
    fake.tick(1)
    snap = nav.snapshot()
    assert snap.status == "no_fix"
    assert snap.latitude is None  # the last good position is not carried
    assert snap.reason == "RMC status V (nmea0183://udp:10110, for 2 s)"
    assert snap.raw_sentences == (s("GPRMC,040004.00,V,,,,,,,071026,,,N"),)
    assert snap.system_clock_offset_s == 2.5
    assert snap.offset_measured_at == datetime(2026, 10, 7, 4, 0, tzinfo=UTC)
    assert snap.captured_at == fake.wall()


def test_feed_silent_goes_no_feed(nav, fake):
    nav.feed_line(RMC)
    fake.tick(5)
    assert nav.snapshot().status == "captured"
    fake.tick(1)
    snap = nav.snapshot()
    assert snap.status == "no_feed"
    assert snap.reason == "nmea0183://udp:10110 silent for 6 s"
    assert snap.latitude is None
    assert snap.system_clock_offset_s == 2.5


def test_feed_alive_without_position_sentence(nav, fake):
    nav.feed_line(RMC)
    for _ in range(7):
        fake.tick(1)
        nav.feed_line(HDT)
    snap = nav.snapshot()
    assert snap.status == "no_feed"
    assert snap.reason == "no position from nmea0183://udp:10110 for 7 s"


def test_corrupt_position_sentence_is_invalid_checksum_not_last_value(nav, fake):
    nav.feed_line(RMC)
    nav.feed_line(HDT)
    fake.tick(1)
    nav.feed_line(RMC[:-2] + "00")
    snap = nav.snapshot()
    assert snap.status == "invalid_checksum"
    assert snap.latitude is None and snap.heading_deg is None
    assert snap.reason == "RMC rejected (nmea0183://udp:10110, for 0 s)"
    assert snap.raw_sentences == (RMC[:-2] + "00",)  # the corrupt line is the evidence
    assert snap.system_clock_offset_s == 2.5  # drift still on record
    fake.tick(1)
    nav.feed_line(GGA)  # next valid position clears it
    assert nav.snapshot().status == "captured"


def test_corrupt_heading_drops_heading_only(nav):
    nav.feed_line(RMC)
    nav.feed_line(HDT)
    nav.feed_line(HDT[:-2] + "00")
    snap = nav.snapshot()
    assert snap.status == "captured" and snap.heading_deg is None
    assert snap.latitude == 40.9712


def test_stale_heading_dropped_while_position_fresh(nav, fake):
    nav.feed_line(HDT)
    fake.tick(31)
    nav.feed_line(RMC)
    snap = nav.snapshot()
    assert snap.status == "captured" and snap.heading_deg is None
    assert HDT not in snap.raw_sentences


def test_zda_without_fix_is_not_trusted(nav):
    nav.feed_line(ZDA)
    nav.feed_line(GGA)
    snap = nav.snapshot()
    assert snap.status == "captured"
    assert snap.gps_utc is None and snap.system_clock_offset_s is None


def test_time_older_than_fix_age_reports_last_offset(nav, fake):
    nav.feed_line(RMC)
    fake.tick(12)
    nav.feed_line(GGA)  # position fresh, no fresh time sentence
    snap = nav.snapshot()
    assert snap.status == "captured" and snap.gps_utc is None
    assert snap.system_clock_offset_s == 2.5


def test_bad_lines_are_counted_not_fatal(nav):
    nav.feed_line("garbage")
    nav.feed_line(HDT[:-2] + "00")
    nav.feed_line(s("GPRMC,040000.00,A,4058.272,N,02847.346,E,-1.0,272.0,071026,,"))
    nav.feed_line(s("GPGSV,3,1,11"))
    nav.feed_line(RMC)
    st = nav.stats()
    assert (st.lines, st.errors, st.ignored) == (5, 3, 1)
    assert nav.snapshot().status == "captured"


def test_signalk_feed_into_state(fake):
    nav = NavState("signalk://bridge-pc:8375", wall=fake.wall, mono=lambda: fake.mono)
    nav.feed_line(
        delta(
            ("navigation.position", {"latitude": 40.9712, "longitude": 28.7891}),
            ("navigation.datetime", "2026-10-07T04:00:00.000Z"),
        )
    )
    snap = nav.snapshot()
    assert snap.status == "captured" and snap.system_clock_offset_s == 2.5


# --- checklist engine integration -------------------------------------------


def test_checklist_draft_takes_fields_from_listener(logbook, pre_arrival, nav, second_officer):
    for line in (RMC, HDT):
        nav.feed_line(line)
    engine = ChecklistEngine(logbook, {pre_arrival.template_id: pre_arrival}, nav.snapshot)
    run = engine.start(pre_arrival.template_id, second_officer.officer_id)
    entry_id = None
    for item in pre_arrival.items:
        _, eid = engine.complete_item(run.run_id, item.item_id, second_officer.officer_id)
        if eid:
            entry_id = eid
            break
    assert entry_id is not None
    state = logbook.state(entry_id)
    assert state.status == "pending"  # sensor data only fills the draft
    entry = state.current
    assert entry.nmea_snapshot.feed == "nmea0183://udp:10110"
    nmea_fields = [f for f in entry.fields.values() if f.source == SourceKind.NMEA0183]
    assert nmea_fields and all(f.source_ref and "nmea0183://udp:10110" in f.source_ref for f in nmea_fields)


# --- sockets ----------------------------------------------------------------


def test_listener_runs_inside_an_asyncio_app():
    port = _free_port(socket.SOCK_DGRAM)
    nav = NavState(f"nmea0183://udp:{port}")

    async def main() -> None:
        task = asyncio.create_task(NmeaListener(nav, [UdpSource(port, bind="127.0.0.1")]).run())
        loop = asyncio.get_running_loop()
        tx, _ = await loop.create_datagram_endpoint(asyncio.DatagramProtocol, remote_addr=("127.0.0.1", port))
        for _ in range(100):
            tx.sendto(f"{RMC}\r\n".encode())
            await asyncio.sleep(0.02)
            if nav.stats().used:
                break
        tx.close()
        task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await task

    asyncio.run(main())
    assert nav.snapshot().status == "captured"


def _free_port(kind: int) -> int:
    with socket.socket(socket.AF_INET, kind) as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def _wait_for(pred, timeout: float = 5.0) -> bool:
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if pred():
            return True
        time.sleep(0.02)
    return False


def test_udp_listener_end_to_end():
    port = _free_port(socket.SOCK_DGRAM)
    nav = NavState(f"nmea0183://udp:{port}")
    with NmeaListener(nav, [UdpSource(port, bind="127.0.0.1")]):
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as tx:

            def sent_and_read() -> bool:
                tx.sendto(f"{RMC}\r\n{HDT}\r\n".encode(), ("127.0.0.1", port))
                return nav.stats().used >= 2

            assert _wait_for(sent_and_read)
    snap = nav.snapshot()
    assert snap.status == "captured" and snap.heading_deg == 270.5


def test_tcp_listener_reassembles_split_lines_and_reconnects():
    server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    server.bind(("127.0.0.1", 0))
    server.listen()
    port = server.getsockname()[1]
    nav = NavState(f"nmea0183://127.0.0.1:{port}")

    def serve() -> None:
        conn, _ = server.accept()
        payload = f"{RMC}\r\n{HDT}\r\n".encode()
        conn.sendall(payload[:20])
        time.sleep(0.05)
        conn.sendall(payload[20:])
        conn.close()  # the listener should note the drop and reconnect
        conn, _ = server.accept()
        conn.sendall(f"{DPT}\r\n".encode())
        time.sleep(0.2)
        conn.close()

    t = threading.Thread(target=serve, daemon=True)
    t.start()
    listener = NmeaListener(nav, [TcpSource("127.0.0.1", port)])
    with listener:
        assert _wait_for(lambda: nav.stats().used >= 3)
    t.join(2)
    server.close()
    snap = nav.snapshot()
    assert (snap.heading_deg, snap.depth_m) == (270.5, 42.7)
    assert nav.stats().errors == 0
