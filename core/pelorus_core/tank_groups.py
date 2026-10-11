"""The ship's tank names the record-book forms offer under "Identity of tank(s)".

Two fixed groups, one source for every form: cargo tanks (Cargo Record Book and Oil Record Book Part II) and
machinery space tanks (Oil Record Book Part I). The names are the identity written into the book, so they are
never reworded; a line already signed with another name keeps it.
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


def fixed_tanks(book: Book) -> list[str] | None:
    """The tank group a book's forms pick from, or None when the book has no fixed list."""
    if book is Book.ORB_PART_I:
        return list(MACHINERY_TANKS)
    if book in (Book.ORB_PART_II, Book.CARGO_RECORD):
        return list(CARGO_TANKS)
    return None
