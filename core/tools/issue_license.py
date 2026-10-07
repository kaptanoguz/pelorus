#!/usr/bin/env python3
"""Licensor's tool: make the key pair and sign ``license.key`` files.

Run it on the licensor's own machine, never on a ship and never from a
checkout of this repository. The private key is written with mode 0600 and
the tool refuses to put it inside a git work tree.

    issue_license.py keygen --out-dir ~/pelorus-keys
        -> private.pem (keep offline), public.pem (copy to
           core/pelorus_core/license_public_key.pem and commit that one only)

    issue_license.py issue --private-key ~/pelorus-keys/private.pem \\
        --imo 9876543 --hardware-id <hex from `hwid` on the ship> \\
        --issued-to "Example Shipping Ltd" --expires 2027-10-07 [--not-before 2026-10-07] \\
        [--grace-days 14] --out license.key

The passphrase of an encrypted private key is read from PELORUS_LICENSE_KEY_PASSPHRASE.
"""

from __future__ import annotations

import argparse
import os
import sys
from datetime import UTC, datetime
from pathlib import Path

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa

from pelorus_core.license_validator import DEFAULT_GRACE_DAYS, LicensePayload, sign_license


def _inside_git(path: Path) -> bool:
    return any((p / ".git").exists() for p in [path.resolve(), *path.resolve().parents])


def _day(text: str) -> datetime:
    return datetime.fromisoformat(text).replace(tzinfo=UTC) if "T" not in text else datetime.fromisoformat(text)


def keygen(out_dir: Path, bits: int) -> None:
    if bits < 2048:
        sys.exit("RSA key of at least 2048 bits required")
    if _inside_git(out_dir):
        sys.exit(f"{out_dir} is inside a git work tree; keep the private key outside any repository")
    out_dir.mkdir(parents=True, exist_ok=True)
    key = rsa.generate_private_key(public_exponent=65537, key_size=bits)
    pw = os.environ.get("PELORUS_LICENSE_KEY_PASSPHRASE")
    enc = serialization.BestAvailableEncryption(pw.encode()) if pw else serialization.NoEncryption()
    priv = out_dir / "private.pem"
    fd = os.open(priv, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "wb") as f:
        f.write(key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, enc))
    (out_dir / "public.pem").write_bytes(
        key.public_key().public_bytes(serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo)
    )
    print(f"wrote {priv} (private, keep offline) and {out_dir / 'public.pem'}")


def issue(args: argparse.Namespace) -> None:
    pw = os.environ.get("PELORUS_LICENSE_KEY_PASSPHRASE")
    key = serialization.load_pem_private_key(args.private_key.read_bytes(), pw.encode() if pw else None)
    if not isinstance(key, rsa.RSAPrivateKey):
        sys.exit("not an RSA private key")
    payload = LicensePayload(
        imo=args.imo,
        hardware_id=args.hardware_id,
        not_before=_day(args.not_before) if args.not_before else datetime.now(UTC),
        expires_at=_day(args.expires),
        issued_to=args.issued_to,
        grace_days=args.grace_days,
    )
    args.out.write_bytes(sign_license(key, payload))
    print(
        f"wrote {args.out}: IMO {payload.imo}, valid to {payload.expires_at:%Y-%m-%d}, grace {payload.grace_days} days"
    )


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    k = sub.add_parser("keygen")
    k.add_argument("--out-dir", type=Path, required=True)
    k.add_argument("--bits", type=int, default=3072)
    i = sub.add_parser("issue")
    i.add_argument("--private-key", type=Path, required=True)
    i.add_argument("--imo", required=True)
    i.add_argument("--hardware-id", required=True)
    i.add_argument("--issued-to", required=True)
    i.add_argument("--expires", required=True, help="YYYY-MM-DD (UTC, start of that day) or full ISO time")
    i.add_argument("--not-before")
    i.add_argument("--grace-days", type=int, default=DEFAULT_GRACE_DAYS)
    i.add_argument("--out", type=Path, default=Path("license.key"))
    a = ap.parse_args()
    keygen(a.out_dir, a.bits) if a.cmd == "keygen" else issue(a)


if __name__ == "__main__":
    main()
