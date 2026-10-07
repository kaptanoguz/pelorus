"""Offline licence check for the ship server.

A licence is a ``license.key`` file: a JSON payload (vessel IMO, hardware id,
validity window, holder) signed with RSASSA-PSS / SHA-256 by a private key
that never leaves the issuer. The matching public key ships inside this
package (``license_public_key.pem``). Nothing here needs the internet.

The check can only ever close *new record entry*. It never deletes data, never
blocks reading, and never blocks the inspector PDF (those carry an
"UNLICENSED COPY" watermark instead; see ``license_api`` and ``reports``).

States:

- ``active``: valid and not near its end.
- ``expiring``: valid, ``warn_days`` (30) or fewer left. Still writable.
- ``grace``: past ``expires_at`` but inside the grace period. Still writable.
  A ship has to keep its legal record, so the end of a licence is not a
  cliff. The period is ``grace_days`` in the signed payload (default 14), so it
  is set per licence by the issuer and cannot be stretched on board.
- ``read_only``: no licence, wrong vessel, wrong machine, bad signature,
  not yet valid, or past the grace period. ``reason`` says which.

Clock: the largest time ever seen (a small state file, and the newest event in
the chain) is a floor for "now". Setting the system clock back does not bring an
expired licence back; ``clock_rollback`` is reported so the bridge can show it.

Hardware id: SHA-256 over the machine id, the board serial and the primary
physical NIC address read under ``root`` (the host's ``/`` or a read-only
mount of it; see ``deploy/README.md``). Always take the id with the same code
in the same place the server runs::

    python -m pelorus_core.license_validator hwid
"""

from __future__ import annotations

import base64
import binascii
import hashlib
import hmac
import json
import logging
import os
import sys
import threading
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from enum import StrEnum
from importlib import resources
from pathlib import Path
from typing import Any

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding, rsa
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, ValidationError

log = logging.getLogger("pelorus.license")
MIN_KEY_BITS = 2048
DEFAULT_GRACE_DAYS = 14
DEFAULT_WARN_DAYS = 30
CLOCK_TOLERANCE = timedelta(minutes=5)
FORMAT_VERSION = 1
_PSS = padding.PSS(mgf=padding.MGF1(hashes.SHA256()), salt_length=padding.PSS.DIGEST_LENGTH)


class LicenseState(StrEnum):
    ACTIVE = "active"
    EXPIRING = "expiring"
    GRACE = "grace"
    READ_ONLY = "read_only"
    BYPASS = "bypass"  # development only; see ``bypass_enabled``


class ReadOnlyReason(StrEnum):
    MISSING = "missing"
    UNREADABLE = "unreadable"
    MALFORMED = "malformed"
    NO_PUBLIC_KEY = "no_public_key"
    BAD_SIGNATURE = "bad_signature"
    WRONG_VESSEL = "wrong_vessel"
    HARDWARE_UNAVAILABLE = "hardware_unavailable"
    WRONG_HARDWARE = "wrong_hardware"
    NOT_YET_VALID = "not_yet_valid"
    EXPIRED = "expired"


class LicensePayload(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    imo: str = Field(pattern=r"^\d{7}$")
    hardware_id: str = Field(pattern=r"^[0-9a-f]{64}$")
    not_before: AwareDatetime
    expires_at: AwareDatetime
    issued_to: str = Field(min_length=1, max_length=200)
    grace_days: int = Field(default=DEFAULT_GRACE_DAYS, ge=0, le=90)


class LicenseStatus(BaseModel):
    model_config = ConfigDict(frozen=True)

    state: LicenseState
    writable: bool
    reason: ReadOnlyReason | None = None
    message: str
    imo: str | None = None
    issued_to: str | None = None
    expires_at: datetime | None = None
    grace_ends_at: datetime | None = None
    days_left: int | None = Field(default=None, description="Whole days to expires_at; negative once past it.")
    clock_rollback: bool = False


# --- signing format -------------------------------------------------------------------------------


def canonical(payload: dict[str, Any]) -> bytes:
    return json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode()


def load_public_key(pem: bytes) -> rsa.RSAPublicKey:
    key = serialization.load_pem_public_key(pem)
    if not isinstance(key, rsa.RSAPublicKey) or key.key_size < MIN_KEY_BITS:
        raise ValueError(f"the licence public key must be RSA of at least {MIN_KEY_BITS} bits")
    return key


def embedded_public_key() -> bytes | None:
    try:
        return resources.files("pelorus_core").joinpath("license_public_key.pem").read_bytes()
    except (FileNotFoundError, OSError):
        return None


def sign_license(private_key: rsa.RSAPrivateKey, payload: LicensePayload) -> bytes:
    """Issuer side (``tools/issue_license.py``): the bytes of a ``license.key`` file."""
    if private_key.key_size < MIN_KEY_BITS:
        raise ValueError(f"RSA key of at least {MIN_KEY_BITS} bits required")
    raw = json.loads(payload.model_dump_json())
    sig = private_key.sign(canonical(raw), _PSS, hashes.SHA256())
    doc = {"v": FORMAT_VERSION, "payload": raw, "signature": base64.b64encode(sig).decode()}
    return (json.dumps(doc, indent=2, sort_keys=True) + "\n").encode()


BYPASS_STAMP = "DEV - LICENCE BYPASSED"


def bypass_enabled(env: Mapping[str, str]) -> bool:
    """Development bypass: needs ``PELORUS_ENV=development`` AND ``PELORUS_BYPASS_LICENSE=true``.

    The production image and compose file pin ``PELORUS_ENV=production``, so a ship
    cannot switch the licence off with one variable. If the bypass is asked for
    anywhere else it is ignored and a warning is logged.
    """
    asked = env.get("PELORUS_BYPASS_LICENSE", "").strip().lower() in {"1", "true", "yes"}
    if not asked:
        return False
    if env.get("PELORUS_ENV", "").strip().lower() != "development":
        log.warning("PELORUS_BYPASS_LICENSE ignored: it only works with PELORUS_ENV=development")
        return False
    log.warning("LICENCE CHECK BYPASSED (development): this copy must never run on a ship")
    return True


class LicenseError(Exception):
    def __init__(self, reason: ReadOnlyReason, message: str) -> None:
        super().__init__(message)
        self.reason = reason


def verify_license(public_key: rsa.RSAPublicKey, blob: bytes) -> LicensePayload:
    """The payload of a genuine ``license.key``; raises LicenseError otherwise. No clock or machine checks."""
    try:
        doc = json.loads(blob)
        raw, sig = doc["payload"], base64.b64decode(doc["signature"], validate=True)
        if doc.get("v") != FORMAT_VERSION or not isinstance(raw, dict):
            raise ValueError("format")
    except (ValueError, KeyError, TypeError, binascii.Error, AttributeError) as e:
        raise LicenseError(ReadOnlyReason.MALFORMED, "licence file is not a Pelorus licence") from e
    try:
        public_key.verify(sig, canonical(raw), _PSS, hashes.SHA256())
    except InvalidSignature as e:
        raise LicenseError(ReadOnlyReason.BAD_SIGNATURE, "licence signature does not verify") from e
    try:
        return LicensePayload.model_validate(raw)
    except ValidationError as e:
        raise LicenseError(ReadOnlyReason.MALFORMED, "licence payload is invalid") from e


# --- hardware id ----------------------------------------------------------------------------------


def _read(path: Path) -> str:
    try:
        return path.read_text(errors="replace").strip()
    except OSError:
        return ""


def hardware_components(root: Path = Path("/")) -> dict[str, str]:
    """machine-id, board serial and primary physical NIC address found under ``root``; unreadable ones are empty."""
    net = root / "sys/class/net"
    mac = ""
    try:
        for nic in sorted(net.iterdir(), key=lambda p: p.name):
            try:
                if "/virtual/" in str(nic.resolve()) or nic.name == "lo":
                    continue
            except OSError:
                continue
            addr = _read(nic / "address").lower()
            if addr and addr != "00:00:00:00:00:00":
                mac = addr
                break
    except OSError:
        pass
    serial = _read(root / "sys/class/dmi/id/board_serial")
    if serial.lower() in {"none", "default string", "to be filled by o.e.m.", "not specified"}:
        serial = ""
    return {"machine_id": _read(root / "etc/machine-id"), "board_serial": serial, "mac": mac}


def hardware_id(root: Path = Path("/")) -> str | None:
    """SHA-256 hex of the machine's identifiers, or None when none could be read."""
    parts = hardware_components(root)
    if not any(parts.values()):
        return None
    text = "pelorus-hw-v1\n" + "".join(f"{k}={v}\n" for k, v in sorted(parts.items()))
    return hashlib.sha256(text.encode()).hexdigest()


# --- the guard ------------------------------------------------------------------------------------


@dataclass
class _Loaded:
    stamp: tuple[int, int] | None
    payload: LicensePayload | None
    error: LicenseError | None


class LicenseGuard:
    """Decides, from the licence file and the clock, whether new records may be written."""

    def __init__(
        self,
        vessel_imo: str,
        license_path: str | Path,
        public_key_pem: bytes | None = None,
        *,
        state_path: str | Path | None = None,
        hardware_id_provider: Callable[[], str | None] = hardware_id,
        latest_event_time: Callable[[], datetime | None] = lambda: None,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
        warn_days: int = DEFAULT_WARN_DAYS,
        cache_seconds: float = 10.0,
        bypass: bool = False,
    ) -> None:
        self.bypass = bypass
        self.vessel_imo = vessel_imo
        self.license_path = Path(license_path)
        self._key: rsa.RSAPublicKey | None = None
        self._key_error: str | None = None
        if public_key_pem is None:
            self._key_error = "no licence public key is built into this copy"
        else:
            try:
                self._key = load_public_key(public_key_pem)
            except ValueError as e:
                self._key_error = str(e)
        self.state_path = Path(state_path) if state_path else None
        self._hw_provider = hardware_id_provider
        self._latest_event_time = latest_event_time
        self._clock = clock
        self._warn = timedelta(days=warn_days)
        self._cache_seconds = cache_seconds
        self._loaded: _Loaded | None = None
        self._hw: str | None = None
        self._hw_done = False
        self._cached: tuple[float, LicenseStatus] | None = None
        self._saved: datetime | None = None
        self._lock = threading.Lock()

    # file ---------------------------------------------------------------------------------------

    def _license(self) -> _Loaded:
        try:
            st = self.license_path.stat()
            stamp: tuple[int, int] | None = (st.st_mtime_ns, st.st_size)
        except FileNotFoundError:
            return _Loaded(None, None, LicenseError(ReadOnlyReason.MISSING, "no licence file installed"))
        except OSError:
            return _Loaded(None, None, LicenseError(ReadOnlyReason.UNREADABLE, "licence file cannot be read"))
        if self._loaded is not None and self._loaded.stamp == stamp:
            return self._loaded
        if self._key is None:
            loaded = _Loaded(stamp, None, LicenseError(ReadOnlyReason.NO_PUBLIC_KEY, self._key_error or "no key"))
        else:
            try:
                loaded = _Loaded(stamp, verify_license(self._key, self.license_path.read_bytes()), None)
            except LicenseError as e:
                loaded = _Loaded(stamp, None, e)
            except OSError:
                loaded = _Loaded(stamp, None, LicenseError(ReadOnlyReason.UNREADABLE, "licence file cannot be read"))
        self._loaded = loaded
        return loaded

    def _hardware(self) -> str | None:
        if not self._hw_done:
            self._hw, self._hw_done = self._hw_provider(), True
        return self._hw

    # clock --------------------------------------------------------------------------------------

    def _state_mac(self, stamp: str) -> str:
        return hmac.new(
            hashlib.sha256(f"pelorus-clock|{self.vessel_imo}".encode()).digest(), stamp.encode(), "sha256"
        ).hexdigest()

    def _stored_time(self) -> datetime | None:
        if self.state_path is None:
            return None
        try:
            doc = json.loads(self.state_path.read_text())
            if hmac.compare_digest(doc["mac"], self._state_mac(doc["last_seen"])):
                return datetime.fromisoformat(doc["last_seen"])
        except (OSError, ValueError, KeyError, TypeError):
            pass
        return None

    def _store_time(self, t: datetime) -> None:
        if self.state_path is None or (self._saved and t - self._saved < timedelta(minutes=1)):
            return
        stamp = t.isoformat()
        tmp = self.state_path.with_name(self.state_path.name + ".tmp")
        try:
            tmp.write_text(json.dumps({"last_seen": stamp, "mac": self._state_mac(stamp)}))
            os.replace(tmp, self.state_path)
            self._saved = t
        except OSError:
            pass  # a read-only data volume must never stop the ship server

    def _now(self) -> tuple[datetime, bool]:
        wall = self._clock()
        seen = [t for t in (self._stored_time(), self._latest_event_time()) if t is not None]
        floor = max(seen) if seen else None
        rollback = floor is not None and wall < floor - CLOCK_TOLERANCE
        effective = max(wall, floor) if floor is not None else wall
        self._store_time(effective)
        return effective, rollback

    # decision -----------------------------------------------------------------------------------

    def status(self) -> LicenseStatus:
        with self._lock:
            mono = time.monotonic()
            if self._cached and mono - self._cached[0] < self._cache_seconds:
                return self._cached[1]
            result = self._evaluate()
            self._cached = (mono, result)
            return result

    def _read_only(
        self,
        reason: ReadOnlyReason,
        message: str,
        rollback: bool,
        p: LicensePayload | None = None,
        days_left: int | None = None,
    ) -> LicenseStatus:
        return LicenseStatus(
            state=LicenseState.READ_ONLY,
            writable=False,
            reason=reason,
            message=message,
            clock_rollback=rollback,
            imo=p.imo if p else None,
            issued_to=p.issued_to if p else None,
            expires_at=p.expires_at if p else None,
            days_left=days_left,
            grace_ends_at=p.expires_at + timedelta(days=p.grace_days) if p else None,
        )

    def _evaluate(self) -> LicenseStatus:
        if self.bypass:
            return LicenseStatus(
                state=LicenseState.BYPASS, writable=True, message="LICENCE BYPASS (dev): no licence is being checked."
            )
        now, rollback = self._now()
        loaded = self._license()
        if loaded.payload is None:
            err = loaded.error or LicenseError(ReadOnlyReason.MISSING, "no licence")
            return self._read_only(err.reason, f"Read-only: {err}", rollback)
        p = loaded.payload
        if p.imo != self.vessel_imo:
            return self._read_only(ReadOnlyReason.WRONG_VESSEL, "Read-only: licence is for another vessel", rollback)
        hw = self._hardware()
        if hw is None:
            return self._read_only(
                ReadOnlyReason.HARDWARE_UNAVAILABLE, "Read-only: this machine's identity cannot be read", rollback
            )
        if not hmac.compare_digest(hw, p.hardware_id):
            return self._read_only(ReadOnlyReason.WRONG_HARDWARE, "Read-only: licence is for another machine", rollback)
        days_left = (p.expires_at - now).days if now <= p.expires_at else -((now - p.expires_at).days + 1)
        if now < p.not_before:
            return self._read_only(
                ReadOnlyReason.NOT_YET_VALID, "Read-only: licence is not valid yet", rollback, p, days_left
            )
        grace_end = p.expires_at + timedelta(days=p.grace_days)
        common: dict[str, Any] = dict(
            imo=p.imo,
            issued_to=p.issued_to,
            expires_at=p.expires_at,
            grace_ends_at=grace_end,
            days_left=days_left,
            clock_rollback=rollback,
        )
        if now > grace_end:
            return self._read_only(ReadOnlyReason.EXPIRED, "Read-only: licence expired", rollback, p, days_left)
        if now > p.expires_at:
            return LicenseStatus(
                state=LicenseState.GRACE,
                writable=True,
                message=f"Licence expired; new records stop {grace_end:%Y-%m-%d}. Contact the licensor.",
                **common,
            )
        if p.expires_at - now <= self._warn:
            return LicenseStatus(
                state=LicenseState.EXPIRING,
                writable=True,
                message=f"Licence expires {p.expires_at:%Y-%m-%d} ({days_left} days).",
                **common,
            )
        return LicenseStatus(state=LicenseState.ACTIVE, writable=True, message="Licensed.", **common)

    def watermark(self) -> str | None:
        """Text for inspector PDFs: set when new records are closed, or when the licence is bypassed (dev)."""
        st = self.status()
        if st.state is LicenseState.BYPASS:
            return BYPASS_STAMP
        return None if st.writable else "UNLICENSED COPY"


def _main(argv: list[str]) -> int:
    if argv[1:] == ["hwid"]:
        root = Path(os.environ.get("PELORUS_HOST_ROOT", "/"))
        h = hardware_id(root)
        if h is None:
            print(f"no machine identifiers readable under {root}", file=sys.stderr)
            return 1
        print(h)
        return 0
    print("usage: python -m pelorus_core.license_validator hwid", file=sys.stderr)
    return 2


if __name__ == "__main__":
    raise SystemExit(_main(sys.argv))
