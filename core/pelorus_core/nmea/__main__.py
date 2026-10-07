"""Watch a feed and print the snapshot a draft would get, for setting up on board.

python -m pelorus_core.nmea --udp 10110
python -m pelorus_core.nmea --tcp 192.168.1.20:10110
python -m pelorus_core.nmea --signalk bridge-pc:8375
python -m pelorus_core.nmea --serial /dev/ttyUSB0:4800
"""

from __future__ import annotations

import argparse
import time

from pelorus_core.nmea.listener import LineSource, NmeaListener, SerialSource, TcpSource, UdpSource
from pelorus_core.nmea.state import NavState


def _host_port(value: str, default: int) -> tuple[str, int]:
    host, _, port = value.rpartition(":")
    return (host, int(port)) if host else (value, default)


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(prog="python -m pelorus_core.nmea", description=__doc__.splitlines()[0])
    group = ap.add_mutually_exclusive_group(required=True)
    group.add_argument("--udp", type=int, metavar="PORT")
    group.add_argument("--tcp", metavar="HOST:PORT")
    group.add_argument("--signalk", metavar="HOST:PORT", help="Signal K server TCP delta stream (default port 8375)")
    group.add_argument("--serial", metavar="DEVICE[:BAUD]")
    ap.add_argument("--every", type=float, default=5.0, help="seconds between snapshots")
    args = ap.parse_args(argv)

    source: LineSource
    if args.udp is not None:
        source, feed = UdpSource(args.udp), f"nmea0183://udp:{args.udp}"
    elif args.tcp:
        host, port = _host_port(args.tcp, 10110)
        source, feed = TcpSource(host, port), f"nmea0183://{host}:{port}"
    elif args.signalk:
        host, port = _host_port(args.signalk, 8375)
        source, feed = TcpSource(host, port), f"signalk://{host}:{port}"
    else:
        device, _, baud = args.serial.partition(":")
        source, feed = SerialSource(device, int(baud or 4800)), f"nmea0183://serial:{device}"

    state = NavState(feed)
    with NmeaListener(state, [source]) as listener:
        try:
            while True:
                time.sleep(args.every)
                print(state.snapshot().model_dump_json(exclude_none=True))
                s = state.stats()
                err = listener.source_errors.get(source.name) or s.last_error
                line = f"# lines={s.lines} used={s.used} ignored={s.ignored} errors={s.errors}"
                print(line + (f" ({err})" if err else ""))
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
