"""GMDSS radio log page (Telsiz Jurnali / Radio Log Book), after the common
printed book: date and time | station called | calling station | events,
notes | frequency, channel, with the ship's MMSI and call sign at the head.

The events column carries what the book asks for: distress, urgency and
safety traffic with times, stations and positions; important incidents of
the radio service; the ship's position at least once a day; the daily,
weekly and monthly tests and checks. The book's particulars of ship and
qualified personnel pages are not part of the ship chain and are not printed.
"""

from __future__ import annotations

from ..models import Book
from .layout import fmt_time, value_html
from .table import Column, TableBookLayout, field, remarks, signed_by

CALLED, CALLING, FREQUENCY = "station_called", "calling_station", "frequency"

COLUMNS = (
    Column(
        "Tarih ve saat<br/>Date and time",
        26,
        lambda line, data: value_html(line.occurred_at, lambda v: fmt_time(str(v), data.request.tz)),
    ),
    Column("Aranan istasyon<br/>Station called", 36, field(CALLED)),
    Column("Arayan istasyon<br/>Calling station", 36, field(CALLING)),
    Column("Olaylar, notlar<br/>Events, notes", None, remarks(frozenset({CALLED, CALLING, FREQUENCY}), title=True)),
    Column("Frekans, kanal<br/>Frequency, channel", 30, field(FREQUENCY)),
    Column("İmza<br/>Signed", 30, signed_by),
)


class GmdssLayout(TableBookLayout):
    book = Book.GMDSS
    book_title = "GMDSS RADIO LOG BOOK · TELSİZ JURNALİ"
    form_note = (
        "No IMO form is prescribed; layout follows the common printed GMDSS radio log."
        " Electronic record format designed in line with MEPC.312(74)."
    )
    show_mmsi = True
    columns = COLUMNS
    officers_label = "Operators who signed on this page"
