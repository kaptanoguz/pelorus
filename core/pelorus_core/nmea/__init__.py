"""NMEA listener: turns the ship's navigation feed into ``NmeaSnapshot``s.

Reads NMEA 0183 sentences (serial, UDP or TCP) and Signal K delta lines
(which is how most NMEA 2000 networks reach a PC), keeps the latest valid
values, and hands a snapshot to whoever opens a draft entry::

    nav = NavState(feed="nmea0183://udp:10110")
    listener = NmeaListener(nav, [UdpSource(10110)])
    listener.start()
    engine = ChecklistEngine(logbook, templates, snapshot_provider=nav.snapshot)

Sensor data only fills the draft. Nothing here writes to the log.
"""

from pelorus_core.nmea.listener import LineSource, NmeaListener, SerialSource, TcpSource, UdpSource
from pelorus_core.nmea.parser import NmeaError, Reading, parse_sentence
from pelorus_core.nmea.signalk import parse_signalk_delta
from pelorus_core.nmea.state import NavState

__all__ = [
    "LineSource",
    "NavState",
    "NmeaError",
    "NmeaListener",
    "Reading",
    "SerialSource",
    "TcpSource",
    "UdpSource",
    "parse_sentence",
    "parse_signalk_delta",
]
