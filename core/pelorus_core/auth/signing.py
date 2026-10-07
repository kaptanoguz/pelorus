"""Sign an entry with a PIN: verify the person, check the role, then write
the ordinary ``LogSigned`` event through ``Logbook.sign``.

There is no second signature path. The PIN check and role check sit in
front of the same signature event; the event records the signer
(``signer_id``, also the envelope's ``actor_id``), their rank and role, and
``method="pin+sha256-chain"``, and its ``sign_hash`` covers all of them.
"""

from __future__ import annotations

from collections.abc import Mapping
from uuid import UUID

from ..logbook import Logbook, NotAuthorized
from ..models import Book
from ..projection import EntryState
from .roles import ROLE_ORDER, ROLE_SIGNING_POLICY, Role
from .service import AuthService


class StaleRevision(Exception):
    """The entry changed after the officer opened it; they must read it again."""


class SigningService:
    def __init__(
        self,
        logbook: Logbook,
        auth: AuthService,
        policy: Mapping[Book, frozenset[Role]] = ROLE_SIGNING_POLICY,
    ) -> None:
        self.logbook = logbook
        self.auth = auth
        self.policy = policy

    def signing_roles(self, roles: tuple[Role, ...], book: Book) -> list[Role]:
        allowed = self.policy.get(book, frozenset())
        return [r for r in ROLE_ORDER if r in roles and r in allowed]

    def sign(
        self,
        entry_id: UUID,
        user_id: str,
        pin: str,
        role: Role | None = None,
        expected_revision: int | None = None,
    ) -> EntryState:
        """``expected_revision`` is the revision shown to the officer when they
        pressed Sign; if the entry has moved on since, nothing is signed."""
        member = self.auth.verify(user_id, pin)  # PIN first: nothing else is told to an unverified caller
        state = self.logbook.state(entry_id)
        if expected_revision is not None and expected_revision != state.revision:
            raise StaleRevision(f"entry is at revision {state.revision}, not {expected_revision}; read it again")
        book = state.current.book
        usable = self.signing_roles(member.roles, book)
        if role is not None:
            if role not in member.roles:
                raise NotAuthorized(f"{member.user_id} does not hold the {role} role")
            if role not in usable:
                raise NotAuthorized(f"the {role} role may not sign the {book} book")
        elif not usable:
            raise NotAuthorized(f"none of {member.user_id}'s roles may sign the {book} book")
        return self.logbook.sign(entry_id, member.officer(), signer_role=role or usable[0], method="pin+sha256-chain")
