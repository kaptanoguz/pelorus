"""Signing roles and which role may sign which book.

A role is the capacity an officer signs in (Master, Officer of the Watch,
Chief Engineer, Duty Engineer). It sits on top of the rank: a role can only
be held by the ranks in ``ROLE_RANKS``, so a role assignment can never give
a signature to someone the rank policy in ``logbook.DEFAULT_SIGNING_POLICY``
would refuse.

``ROLE_SIGNING_POLICY`` follows who the regulations say signs each entry:

- Deck log: the officer of the watch; the master.
- Engine log: the engineer of the watch; the chief engineer. The master does
  not enter or sign engine-side lines: the master's part is the final
  approve or reject (page countersignature, reject / send back).
- Oil Record Book Part I (MARPOL Annex I reg. 17.4): the officer in charge
  of the machinery space operation. The master signs each completed page
  (countersign, not an entry signature).
- Oil Record Book Part II (Annex I reg. 36.5): the officer in charge of the
  cargo/ballast operation, a deck officer. Master likewise.
- Garbage Record Book (Annex V reg. 10.3.1): the officer in charge of the
  discharge or incineration, deck or engine. Master likewise.
- Ballast Water Record Book (BWM Convention reg. B-2.5): the officer in
  charge of the ballast operation, deck or engine. Master likewise.
- Annex VI records (fuel changeover, ODS, NOx tier): the engineer in charge.
- Cargo Record Book (Annex II reg. 15.3): the officer in charge of the cargo
  operation, a deck officer. Master likewise.

The master's countersignature of a completed page is a page-level event
(``countersign.py``), master role only. A company SMS can narrow this table per
vessel by passing its own mapping to ``SigningService``.
"""

from __future__ import annotations

from collections.abc import Mapping

from ..models import Book, Rank, SignerRole

Role = SignerRole

ROLE_RANKS: Mapping[Role, frozenset[Rank]] = {
    Role.MASTER: frozenset({Rank.MASTER}),
    Role.OOW: frozenset({Rank.CHIEF_OFFICER, Rank.SECOND_OFFICER, Rank.THIRD_OFFICER}),
    Role.CHIEF_ENGINEER: frozenset({Rank.CHIEF_ENGINEER}),
    Role.DUTY_ENGINEER: frozenset({Rank.SECOND_ENGINEER, Rank.THIRD_ENGINEER, Rank.FOURTH_ENGINEER}),
}

_DECK = frozenset({Role.OOW, Role.MASTER})
_ENGINE = frozenset({Role.DUTY_ENGINEER, Role.CHIEF_ENGINEER})

ROLE_SIGNING_POLICY: Mapping[Book, frozenset[Role]] = {
    Book.DECK: _DECK,
    Book.ENGINE: _ENGINE,
    Book.ORB_PART_I: _ENGINE,
    Book.ORB_PART_II: _DECK,
    Book.GARBAGE: _DECK | _ENGINE,
    Book.BALLAST_WATER: _DECK | _ENGINE,
    Book.ANNEX_VI: _ENGINE,
    Book.CARGO_RECORD: _DECK,
    Book.COMPASS: _DECK,
    Book.RADAR: _DECK,
    Book.GMDSS: _DECK,
}

# Order used when a crew member holds several roles that may sign the same
# book and the request does not say which one they sign in.
ROLE_ORDER: tuple[Role, ...] = (Role.OOW, Role.DUTY_ENGINEER, Role.CHIEF_ENGINEER, Role.MASTER)
