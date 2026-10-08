"""The signed release manifest a ship installs updates from.

The vendor publishes ``stable.json`` at ``PELORUS_UPDATE_URL``: the version, the notes and the two container images
(by digest, never by tag), signed with RSASSA-PSS / SHA-256 like a licence but with its own key pair. The ship's
updater (``updater.py``) checks the signature itself before it pulls or restarts anything, so a manifest from a
stranger, from a hijacked DNS name or from a captive portal cannot change what runs on the ship.

Public key: ``update_public_key.pem`` inside this package, or the file named by ``PELORUS_UPDATE_PUBLIC_KEY_FILE``.
A test installation (``PELORUS_ENV=development`` and ``PELORUS_UPDATE_ALLOW_UNSIGNED=true``) may take an unsigned
manifest; the production image ignores that variable.
"""

from __future__ import annotations

import base64
import binascii
import json
import logging
import os
import re
from collections.abc import Mapping
from importlib import resources
from typing import Any

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import rsa
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, ValidationError, field_validator

from .license_validator import _PSS, MIN_KEY_BITS, canonical, load_public_key

log = logging.getLogger("pelorus.update")
FORMAT_VERSION = 1
_VERSION = re.compile(r"^\d{1,4}\.\d{1,4}\.\d{1,4}$")
# registry/path@sha256:<64 hex>: pinned by digest, so what was signed is exactly what runs.
_IMAGE = re.compile(r"^[a-z0-9][a-z0-9._/-]{0,200}(:[\w.-]{1,128})?@sha256:[0-9a-f]{64}$")


class ManifestError(Exception):
    def __init__(self, kind: str, message: str) -> None:
        super().__init__(message)
        self.kind = kind


def version_key(version: str) -> tuple[int, int, int]:
    if not _VERSION.match(version):
        raise ValueError(f"not a version: {version!r}")
    a, b, c = (int(x) for x in version.split("."))
    return a, b, c


def is_newer(candidate: str, current: str) -> bool:
    """Is ``candidate`` a later release than ``current``? A current version that is not a release (``dev``) is older."""
    try:
        cur = version_key(current)
    except ValueError:
        return True
    return version_key(candidate) > cur


class UpdateManifest(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    channel: str = Field(default="stable", pattern=r"^[a-z0-9-]{1,20}$")
    version: str
    released_at: AwareDatetime
    notes: str = Field(default="", max_length=4000)
    backend_image: str
    frontend_image: str
    # Oldest version this release can be installed over; older ships update in two steps.
    min_from: str | None = None

    @field_validator("version", "min_from")
    @classmethod
    def _release_number(cls, v: str | None) -> str | None:
        if v is not None:
            version_key(v)
        return v

    @field_validator("backend_image", "frontend_image")
    @classmethod
    def _pinned(cls, v: str) -> str:
        if not _IMAGE.match(v):
            raise ValueError("images must be pinned by digest: registry/name@sha256:<64 hex>")
        return v


def sign_manifest(private_key: rsa.RSAPrivateKey, manifest: UpdateManifest) -> bytes:
    """Vendor side (``tools/sign_release.py``): the bytes of the published manifest file."""
    if private_key.key_size < MIN_KEY_BITS:
        raise ValueError(f"RSA key of at least {MIN_KEY_BITS} bits required")
    raw = json.loads(manifest.model_dump_json())
    sig = private_key.sign(canonical(raw), _PSS, hashes.SHA256())
    doc = {"v": FORMAT_VERSION, "payload": raw, "signature": base64.b64encode(sig).decode()}
    return (json.dumps(doc, indent=2, sort_keys=True) + "\n").encode()


def unsigned_allowed(env: Mapping[str, str]) -> bool:
    asked = env.get("PELORUS_UPDATE_ALLOW_UNSIGNED", "").strip().lower() in {"1", "true", "yes"}
    if not asked:
        return False
    if env.get("PELORUS_ENV", "").strip().lower() != "development":
        log.warning("PELORUS_UPDATE_ALLOW_UNSIGNED ignored: it only works with PELORUS_ENV=development")
        return False
    log.warning("UNSIGNED UPDATES ACCEPTED (development): this copy must never run on a ship")
    return True


def public_key_pem(env: Mapping[str, str]) -> bytes | None:
    path = env.get("PELORUS_UPDATE_PUBLIC_KEY_FILE")
    try:
        if path:
            return open(path, "rb").read()  # noqa: SIM115
        return resources.files("pelorus_core").joinpath("update_public_key.pem").read_bytes()
    except (FileNotFoundError, OSError):
        return None


def verify_manifest(blob: bytes, env: Mapping[str, str] | None = None) -> UpdateManifest:
    """The manifest in ``blob`` if its signature is genuine; raises ManifestError otherwise."""
    env = os.environ if env is None else env
    try:
        doc = json.loads(blob)
        raw = doc["payload"]
        if doc.get("v") != FORMAT_VERSION or not isinstance(raw, dict):
            raise ValueError("format")
    except (ValueError, KeyError, TypeError, AttributeError) as e:
        raise ManifestError("malformed", "this is not a Pelorus release manifest") from e

    if not unsigned_allowed(env):
        pem = public_key_pem(env)
        if pem is None:
            raise ManifestError("no_public_key", "this build has no update public key, so no update can be trusted")
        try:
            key = load_public_key(pem)
            sig = base64.b64decode(doc["signature"], validate=True)
            key.verify(sig, canonical(raw), _PSS, hashes.SHA256())
        except InvalidSignature as e:
            raise ManifestError("bad_signature", "the release signature does not verify") from e
        except (KeyError, TypeError, ValueError, binascii.Error) as e:
            raise ManifestError("malformed", "the release manifest carries no valid signature") from e
    try:
        return UpdateManifest.model_validate(raw)
    except ValidationError as e:
        raise ManifestError("malformed", f"the release manifest is invalid: {e.errors()[0]['msg']}") from e


def describe(m: UpdateManifest) -> dict[str, Any]:
    return {"version": m.version, "released_at": m.released_at.isoformat(), "notes": m.notes}


__all__ = ["ManifestError", "UpdateManifest", "describe", "is_newer", "sign_manifest", "verify_manifest", "version_key"]
