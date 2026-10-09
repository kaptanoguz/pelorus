"""PIN verification, lockout and crew enrolment."""

from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, datetime, timedelta

from .crew import CrewCredential, CrewDirectory, CrewMember
from .pin import PinHasher, check_pin_format
from .roles import Role


class InvalidPin(Exception):
    """Wrong PIN, or no such active user. The two are not told apart."""

    def __init__(self, attempts_left: int | None) -> None:
        super().__init__("invalid user or PIN")
        self.attempts_left = attempts_left


class AccountLocked(Exception):
    def __init__(self, until: datetime) -> None:
        super().__init__(f"locked until {until.isoformat()}")
        self.until = until


class PinChangeRequired(Exception):
    """The PIN is right, but it is the temporary one the office gave: choose a new PIN first."""

    def __init__(self) -> None:
        super().__init__("This PIN was set by the office. Change it first (Account > Change PIN).")


class NotPermitted(Exception):
    """Authenticated, but the action needs another role."""


def _utcnow() -> datetime:
    return datetime.now(UTC)


class AuthService:
    def __init__(
        self,
        directory: CrewDirectory,
        hasher: PinHasher | None = None,
        clock: Callable[[], datetime] = _utcnow,
        max_attempts: int = 5,
        lockout: timedelta = timedelta(minutes=5),
    ) -> None:
        self.directory = directory
        self.hasher = hasher or PinHasher()
        self.clock = clock
        self.max_attempts = max_attempts
        self.lockout = lockout
        # Each lockout since the last right PIN is longer, up to the last step: guessing a PIN gets slower and slower,
        # while a crew member who mistyped and then got it right starts again at the first step.
        self.lockout_steps = (lockout, lockout * 3, lockout * 12)  # 5 min, 15 min, 1 h

    # --- verification ----------------------------------------------------------

    def verify(self, user_id: str, pin: str, *, allow_temporary: bool = False) -> CrewMember:
        """Return the member if the PIN is right. Each wrong PIN counts; after
        ``max_attempts`` in a row the account is locked for ``lockout``."""
        cred = self.directory.get(user_id)
        if cred is None or not cred.member.active:
            self.hasher.verify(None, pin)  # same work as a real check
            raise InvalidPin(None)
        now = self.clock()
        if cred.locked_until and now < cred.locked_until:
            raise AccountLocked(cred.locked_until)

        if not self.hasher.verify(cred.pin_hash, pin):
            failed = cred.failed_attempts + 1
            if failed >= self.max_attempts:
                until = now + self.lockout_steps[min(cred.lock_level, len(self.lockout_steps) - 1)]
                self.directory.put(
                    cred.model_copy(
                        update={"failed_attempts": 0, "locked_until": until, "lock_level": cred.lock_level + 1}
                    )
                )
                raise AccountLocked(until)
            self.directory.put(cred.model_copy(update={"failed_attempts": failed, "locked_until": None}))
            raise InvalidPin(self.max_attempts - failed)

        update: dict[str, object] = {"failed_attempts": 0, "locked_until": None, "lock_level": 0}
        if self.hasher.needs_rehash(cred.pin_hash):
            update["pin_hash"] = self.hasher.hash(pin)
        if cred.failed_attempts or cred.locked_until or cred.lock_level or "pin_hash" in update:
            self.directory.put(cred.model_copy(update=update))
        if cred.pin_temporary and not allow_temporary:
            raise PinChangeRequired()
        return cred.member

    def verify_master(self, user_id: str, pin: str) -> CrewMember:
        member = self.verify(user_id, pin)
        if Role.MASTER not in member.roles:
            raise NotPermitted("only the master can change crew accounts")
        return member

    # --- crew accounts -----------------------------------------------------------

    def enrol(self, member: CrewMember, pin: str, authorized_by: tuple[str, str] | None) -> CrewMember:
        """Add a crew member. ``authorized_by`` is the master's (user_id, PIN).

        On a new installation the first account must be the master's, and it
        is the only one that needs no authorization.
        """
        if self.directory.is_empty():
            if Role.MASTER not in member.roles:
                raise NotPermitted("the first account on board must hold the master role")
        elif authorized_by is None:
            raise NotPermitted("the master must authorize a new account")
        else:
            self.verify_master(*authorized_by)
        check_pin_format(pin)
        self.directory.insert(member, self.hasher.hash(pin))
        return member

    def update_member(
        self,
        user_id: str,
        authorized_by: tuple[str, str],
        roles: tuple[Role, ...] | None = None,
        active: bool | None = None,
    ) -> CrewMember:
        """Change roles or sign a member off (``active=False``). Master only."""
        master = self.verify_master(*authorized_by)
        cred = self._existing(user_id)
        changes: dict[str, object] = {}
        if roles is not None:
            changes["roles"] = roles
        if active is not None:
            changes["active"] = active
        member = CrewMember.model_validate({**cred.member.model_dump(), **changes})
        if master.user_id == user_id and (Role.MASTER not in member.roles or not member.active):
            raise NotPermitted("the master cannot remove their own master role; enrol the relieving master first")
        self.directory.put(cred.model_copy(update={"member": member}))
        return member

    def rename(self, user_id: str, pin: str, name: str) -> CrewMember:
        """A member corrects the name that is printed next to their signature. Their own PIN is needed."""
        self.verify(user_id, pin)
        cred = self._existing(user_id)
        member = CrewMember.model_validate({**cred.member.model_dump(), "name": name})
        self.directory.put(cred.model_copy(update={"member": member}))
        return member

    def change_pin(
        self,
        user_id: str,
        new_pin: str,
        current_pin: str | None = None,
        authorized_by: tuple[str, str] | None = None,
    ) -> None:
        """The member changes their own PIN with the current one, or the master
        resets it (which also clears a lockout)."""
        check_pin_format(new_pin)
        if current_pin is not None:
            self.verify(user_id, current_pin, allow_temporary=True)
        elif authorized_by is not None:
            self.verify_master(*authorized_by)
        else:
            raise NotPermitted("current PIN or the master's authorization is needed")
        cred = self._existing(user_id)
        self.directory.put(
            cred.model_copy(
                update={
                    "pin_hash": self.hasher.hash(new_pin),
                    "failed_attempts": 0,
                    "locked_until": None,
                    "lock_level": 0,
                    "pin_temporary": False,
                }
            )
        )

    def apply_assignment(self, member: CrewMember, pin_hash: str, assignment_id: str) -> None:
        """An account the office made or re-issued: the member and a temporary PIN's hash (the clear PIN never
        reaches the ship). A member who exists keeps nothing of the old PIN or lockout. The office may not
        assign the master role: the master is enrolled on board. An assignment applied once is never applied
        again, so a lost ack cannot undo the PIN the person chose since."""
        if Role.MASTER in member.roles:
            raise NotPermitted("the office cannot assign the master role")
        if self.directory.is_empty():
            raise NotPermitted("enrol the master on board before the office assigns accounts")
        cred = self.directory.get(member.user_id)
        if cred is None:
            self.directory.insert(member, pin_hash)
            cred = self._existing(member.user_id)
        elif Role.MASTER in cred.member.roles:
            raise NotPermitted("the office cannot change the master's account")
        if not self.directory.mark_assignment_applied(assignment_id):
            return
        self.directory.put(
            cred.model_copy(
                update={
                    "member": member,
                    "pin_hash": pin_hash,
                    "failed_attempts": 0,
                    "locked_until": None,
                    "lock_level": 0,
                    "pin_temporary": True,
                }
            )
        )

    def _existing(self, user_id: str) -> CrewCredential:
        cred = self.directory.get(user_id)
        if cred is None:
            raise KeyError(user_id)
        return cred
