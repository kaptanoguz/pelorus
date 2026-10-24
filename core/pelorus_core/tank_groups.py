"""The ship's tank names the record-book forms offer under "Identity of tank(s)".

Fixed groups, one source for every form: cargo tanks (Cargo Record Book and Oil Record Book Part II),
machinery space tanks (Oil Record Book Part I) and ballast tanks (Ballast Water Record Book, and Oil Record
Book Part II codes F and L, the dedicated clean ballast tanks). The sludge inventory lines of Oil Record Book
Part I (item 11) take only the sludge, dirty oil and bilge tanks. The names are the identity written into the
book, so they are never reworded; a line already signed with another name keeps it.
"""

from .models import Book

CARGO_TANKS: tuple[str, ...] = (
    "1P", "1S", "2P", "2S", "3P", "3S", "4P", "4S", "5P", "5S", "6P", "6S",
    "Slop P", "Slop S",
)  # fmt: skip

MACHINERY_TANKS: tuple[str, ...] = (
    "FW Tank 1", "FW Tank 2",
    "Tech FW Tank 1", "Tech FW Tank 2",
    "FO Tank 1", "FO Tank 2", "FO Tank 3", "FO Tank 4",
    "MGO Tank 1", "MGO Tank 2", "MGO Tank 3", "MGO Tank 4",
    "Sludge Tank", "Dirty Oil Tank", "Bilge Tank",
)  # fmt: skip

# A default set of names for a typical tanker; the names are the identity written into the book.
BALLAST_TANKS: tuple[str, ...] = (
    "Fore Peak", "After Peak",
    "WBT 1P", "WBT 1S", "WBT 2P", "WBT 2S", "WBT 3P", "WBT 3S",
    "WBT 4P", "WBT 4S", "WBT 5P", "WBT 5S", "WBT 6P", "WBT 6S",
)  # fmt: skip

SLUDGE_TANKS: tuple[str, ...] = ("Sludge Tank", "Dirty Oil Tank", "Bilge Tank")

# Entry codes whose tank fields use a narrower group than their book's.
_ORB_I_SLUDGE_CODES = frozenset({"C11", "C11.4"})  # item 11, sludge retained and collected
_ORB_II_CBT_CODES = frozenset({"F", "L"})  # dedicated clean ballast tanks


def fixed_tanks(book: Book, entry_code: str | None = None) -> list[str] | None:
    """The tank group a form picks from, or None when it has no fixed list."""
    if book is Book.ORB_PART_I:
        return list(SLUDGE_TANKS if entry_code in _ORB_I_SLUDGE_CODES else MACHINERY_TANKS)
    if book is Book.ORB_PART_II and entry_code in _ORB_II_CBT_CODES:
        return list(BALLAST_TANKS)
    if book in (Book.ORB_PART_II, Book.CARGO_RECORD):
        return list(CARGO_TANKS)
    if book is Book.BALLAST_WATER:
        return list(BALLAST_TANKS)
    return None
