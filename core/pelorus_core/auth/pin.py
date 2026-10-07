"""PIN format rules and Argon2id hashing.

A 4-6 digit PIN has at most a million values, so the hash alone does not
protect it against someone holding the database file. What protects it on
board is the lockout after repeated wrong attempts (``service.AuthService``)
and Argon2id's memory cost, which makes each guess slow on a stolen copy.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError

_PIN = re.compile(r"^\d{4,6}$")


class WeakPin(ValueError):
    pass


def check_pin_format(pin: str) -> None:
    """4 to 6 digits, not one repeated digit, not a straight run like 1234 or 9876."""
    if not _PIN.match(pin):
        raise WeakPin("PIN must be 4 to 6 digits")
    if len(set(pin)) == 1:
        raise WeakPin("PIN cannot be one repeated digit")
    steps = {int(b) - int(a) for a, b in zip(pin, pin[1:], strict=False)}
    if steps in ({1}, {-1}):
        raise WeakPin("PIN cannot be a straight run of digits")


@dataclass
class PinHasher:
    """Argon2id. Defaults are RFC 9106's low-memory profile (64 MiB, t=3),
    about a tenth of a second on an ordinary bridge PC."""

    time_cost: int = 3
    memory_cost_kib: int = 65536
    parallelism: int = 4
    _ph: PasswordHasher = field(init=False, repr=False)

    def __post_init__(self) -> None:
        self._ph = PasswordHasher(
            time_cost=self.time_cost, memory_cost=self.memory_cost_kib, parallelism=self.parallelism
        )
        # Verified against when the user id is unknown, so a wrong id takes
        # as long as a wrong PIN.
        self._dummy = self._ph.hash("000000")

    def hash(self, pin: str) -> str:
        return self._ph.hash(pin)

    def verify(self, pin_hash: str | None, pin: str) -> bool:
        try:
            return self._ph.verify(pin_hash or self._dummy, pin) and pin_hash is not None
        except (VerifyMismatchError, VerificationError, InvalidHashError):
            return False

    def needs_rehash(self, pin_hash: str) -> bool:
        return self._ph.check_needs_rehash(pin_hash)
