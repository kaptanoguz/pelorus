"""Roles, PINs and signing on board.

``SigningService.sign`` verifies the signer's PIN (Argon2id, with lockout),
checks that one of their roles may sign the entry's book, and writes the
ordinary signature event with the signer, rank, role and
``method="pin+sha256-chain"``. ``api.create_router`` exposes it over HTTP.

Needs the ``auth`` extra (``argon2-cffi``); the routes also need FastAPI.
"""

from .crew import CrewDirectory, CrewMember
from .pin import PinHasher, WeakPin, check_pin_format
from .roles import ROLE_RANKS, ROLE_SIGNING_POLICY, Role
from .service import AccountLocked, AuthService, InvalidPin, NotPermitted, PinChangeRequired
from .signing import SigningService, StaleRevision

__all__ = [
    "ROLE_RANKS",
    "ROLE_SIGNING_POLICY",
    "AccountLocked",
    "AuthService",
    "CrewDirectory",
    "CrewMember",
    "InvalidPin",
    "NotPermitted",
    "PinChangeRequired",
    "PinHasher",
    "Role",
    "SigningService",
    "StaleRevision",
    "WeakPin",
    "check_pin_format",
]
