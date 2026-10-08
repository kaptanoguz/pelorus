#!/usr/bin/env python3
"""Vendor's tool: sign the release manifest ships install updates from.

Run it on the vendor's own machine, never on a ship and never inside a checkout of this repository.

    sign_release.py keygen --out-dir ~/pelorus-update-keys
        -> private.pem (keep offline), public.pem (copy to core/pelorus_core/update_public_key.pem and commit
           that one only). A different key pair from the licence keys.

    sign_release.py sign --private-key ~/pelorus-update-keys/private.pem --version 1.1.0 \\
        --backend-image registry.example/pelorus/ship-server@sha256:<64 hex> \\
        --frontend-image registry.example/pelorus/bridge-ui@sha256:<64 hex> \\
        --notes "Per-port ETA and departure" [--min-from 1.0.0] --out stable.json

Publish ``stable.json`` at the ``PELORUS_UPDATE_URL`` of the ships (https). The passphrase of an encrypted private
key is read from PELORUS_UPDATE_KEY_PASSPHRASE.
"""

from __future__ import annotations

import argparse
import os
import sys
from datetime import UTC, datetime
from pathlib import Path

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa

from pelorus_core.update_manifest import UpdateManifest, sign_manifest


def _inside_git(path: Path) -> bool:
    return any((p / ".git").exists() for p in [path.resolve(), *path.resolve().parents])


def keygen(out_dir: Path, bits: int) -> None:
    if bits < 2048:
        sys.exit("RSA key of at least 2048 bits required")
    if _inside_git(out_dir):
        sys.exit(f"{out_dir} is inside a git work tree; keep the private key outside any repository")
    out_dir.mkdir(parents=True, exist_ok=True)
    key = rsa.generate_private_key(public_exponent=65537, key_size=bits)
    pw = os.environ.get("PELORUS_UPDATE_KEY_PASSPHRASE")
    enc = serialization.BestAvailableEncryption(pw.encode()) if pw else serialization.NoEncryption()
    priv = out_dir / "private.pem"
    fd = os.open(priv, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "wb") as f:
        f.write(key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, enc))
    (out_dir / "public.pem").write_bytes(
        key.public_key().public_bytes(serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo)
    )
    print(f"wrote {priv} (private, keep offline) and {out_dir / 'public.pem'}")


def sign(args: argparse.Namespace) -> None:
    pw = os.environ.get("PELORUS_UPDATE_KEY_PASSPHRASE")
    key = serialization.load_pem_private_key(args.private_key.read_bytes(), pw.encode() if pw else None)
    if not isinstance(key, rsa.RSAPrivateKey):
        sys.exit("not an RSA private key")
    manifest = UpdateManifest(
        version=args.version,
        released_at=datetime.now(UTC),
        notes=args.notes,
        backend_image=args.backend_image,
        frontend_image=args.frontend_image,
        min_from=args.min_from,
    )
    args.out.write_bytes(sign_manifest(key, manifest))
    print(f"wrote {args.out}: version {manifest.version}")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    k = sub.add_parser("keygen")
    k.add_argument("--out-dir", type=Path, required=True)
    k.add_argument("--bits", type=int, default=3072)
    s = sub.add_parser("sign")
    s.add_argument("--private-key", type=Path, required=True)
    s.add_argument("--version", required=True)
    s.add_argument("--backend-image", required=True)
    s.add_argument("--frontend-image", required=True)
    s.add_argument("--notes", default="")
    s.add_argument("--min-from")
    s.add_argument("--out", type=Path, required=True)
    args = ap.parse_args()
    keygen(args.out_dir, args.bits) if args.cmd == "keygen" else sign(args)


if __name__ == "__main__":
    main()
