# ruff: noqa: F811  (fixtures imported from test_ship_app are used as arguments)
import json
import threading
import urllib.error
import urllib.request
from datetime import UTC, datetime
from http.server import ThreadingHTTPServer

import pytest
from cryptography.hazmat.primitives.asymmetric import rsa

from pelorus_core.store import SqliteEventStore
from pelorus_core.update_api import UpdaterUnavailable, UpdateService
from pelorus_core.update_manifest import (
    ManifestError,
    UpdateManifest,
    is_newer,
    sign_manifest,
    verify_manifest,
)
from pelorus_core.updater import Updater, make_handler

from .test_auth import MASTER, OOW, PINS
from .test_ship_app import client, services  # noqa: F401

DIGEST = "sha256:" + "a" * 64
KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)


def manifest(version="1.1.0", **kw):
    return UpdateManifest(
        version=version,
        released_at=datetime(2026, 10, 8, tzinfo=UTC),
        notes="Per-port ETA",
        backend_image=f"registry.example/pelorus/ship-server@{DIGEST}",
        frontend_image=f"registry.example/pelorus/bridge-ui@{DIGEST}",
        **kw,
    )


@pytest.fixture
def pubkey(tmp_path):
    from cryptography.hazmat.primitives import serialization

    f = tmp_path / "update_public.pem"
    f.write_bytes(
        KEY.public_key().public_bytes(serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo)
    )
    return {"PELORUS_UPDATE_PUBLIC_KEY_FILE": str(f)}


# --- manifest --------------------------------------------------------------------------------


def test_a_signed_manifest_verifies_and_a_tampered_one_does_not(pubkey):
    blob = sign_manifest(KEY, manifest())
    assert verify_manifest(blob, pubkey).version == "1.1.0"
    doc = json.loads(blob)
    doc["payload"]["backend_image"] = "evil.example/x@sha256:" + "b" * 64
    with pytest.raises(ManifestError) as e:
        verify_manifest(json.dumps(doc).encode(), pubkey)
    assert e.value.kind == "bad_signature"
    other = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    with pytest.raises(ManifestError) as e:
        verify_manifest(sign_manifest(other, manifest()), pubkey)
    assert e.value.kind == "bad_signature"


def test_without_a_public_key_nothing_is_trusted(monkeypatch):
    monkeypatch.setattr("pelorus_core.update_manifest.public_key_pem", lambda env: None)
    with pytest.raises(ManifestError) as e:
        verify_manifest(sign_manifest(KEY, manifest()), {})
    assert e.value.kind == "no_public_key"


def test_unsigned_manifests_only_in_development():
    unsigned = json.dumps({"v": 1, "payload": json.loads(manifest().model_dump_json())}).encode()
    with pytest.raises(ManifestError):
        verify_manifest(unsigned, {"PELORUS_UPDATE_ALLOW_UNSIGNED": "true", "PELORUS_ENV": "production"})
    ok = verify_manifest(unsigned, {"PELORUS_UPDATE_ALLOW_UNSIGNED": "true", "PELORUS_ENV": "development"})
    assert ok.version == "1.1.0"


def test_images_must_be_pinned_by_digest():
    with pytest.raises(ValueError):
        UpdateManifest(
            version="1.1.0", released_at=datetime(2026, 10, 8, tzinfo=UTC),
            backend_image="registry.example/pelorus/ship-server:latest", frontend_image=f"r/x@{DIGEST}",
        )  # fmt: skip


def test_version_order():
    assert is_newer("1.10.0", "1.9.9") and not is_newer("1.0.0", "1.0.0") and is_newer("0.1.1", "dev")


# --- updater ---------------------------------------------------------------------------------


class Box:
    """An updater with a fake registry, fake docker and a fake health check."""

    def __init__(self, tmp_path, pubkey, current="1.0.0", healthy=(True,), pull_ok=True):
        self.deploy, self.state = tmp_path / "deploy", tmp_path / "state"
        self.deploy.mkdir()
        (self.deploy / ".update.env").write_text(f"PELORUS_VERSION={current}\n")
        self.served = sign_manifest(KEY, manifest())
        self.commands: list[list[str]] = []
        self.health = list(healthy)
        self.pull_ok = pull_ok
        env = {**pubkey, "PELORUS_UPDATE_URL": "https://updates.example/stable.json"}
        self.u = Updater(env, self.deploy, self.state, fetch=lambda url: self.served, run=self.run,
                         healthy=lambda: self.health.pop(0) if len(self.health) > 1 else self.health[0],
                         sleep=lambda s: None, health_wait_s=1)  # fmt: skip

    def run(self, cmd, timeout):
        self.commands.append(list(cmd))
        return (0, "") if self.pull_ok or "pull" not in cmd else (1, "denied")

    def wait(self):
        for _ in range(200):
            if not self.u._busy:
                return self.u.status()
            threading.Event().wait(0.01)
        raise AssertionError("update still running")


def test_check_finds_a_newer_release(tmp_path, pubkey):
    b = Box(tmp_path, pubkey)
    s = b.u.check()
    assert s["state"] == "available" and s["available"]["version"] == "1.1.0" and s["current"] == "1.0.0"
    b.served = sign_manifest(KEY, manifest("1.0.0"))
    assert b.u.check()["state"] == "up_to_date"
    b.served = b"<html>captive portal</html>"
    s = b.u.check()
    assert s["state"] == "check_failed" and s["error"] == "malformed"


def test_install_pulls_restarts_and_records_the_version(tmp_path, pubkey):
    b = Box(tmp_path, pubkey)
    b.u.check()
    b.u.apply()
    s = b.wait()
    assert s["state"] == "done" and s["current"] == "1.1.0"
    env = (b.deploy / ".update.env").read_text()
    assert f"PELORUS_BACKEND_IMAGE=registry.example/pelorus/ship-server@{DIGEST}" in env
    verbs = [next(a for a in c if a in {"pull", "up"}) for c in b.commands]
    assert verbs == ["pull", "up"]
    assert all("pelorus" in c[c.index("--project-name") + 1] for c in b.commands)


def test_a_release_that_does_not_start_is_rolled_back(tmp_path, pubkey):
    b = Box(tmp_path, pubkey, healthy=(False, False, False, True))
    b.u._health_wait = 0  # the new version never answers within the wait; the old one does afterwards
    b.u.apply()
    s = b.wait()
    assert s["state"] == "rolled_back" and s["current"] == "1.0.0"
    assert "PELORUS_BACKEND_IMAGE" not in (b.deploy / ".update.env").read_text()
    assert [next(a for a in c if a in {"pull", "up"}) for c in b.commands] == ["pull", "up", "up"]


def test_a_failed_download_changes_nothing(tmp_path, pubkey):
    b = Box(tmp_path, pubkey, pull_ok=False)
    b.u.apply()
    s = b.wait()
    assert s["state"] == "failed" and s["error"] == "pull_failed" and s["current"] == "1.0.0"
    assert len(b.commands) == 1


def test_no_downgrade_and_no_skipping_a_required_step(tmp_path, pubkey):
    b = Box(tmp_path, pubkey, current="2.0.0")
    assert b.u.apply()["state"] == "up_to_date" and not b.commands
    b = Box(tmp_path / "x", pubkey) if (tmp_path / "x").mkdir() is None else None
    b.served = sign_manifest(KEY, manifest("1.5.0", min_from="1.2.0"))
    s = b.u.apply()
    assert s["state"] == "failed" and s["error"] == "too_old" and not b.commands


def test_apply_ignores_a_forged_manifest(tmp_path, pubkey):
    b = Box(tmp_path, pubkey)
    b.served = sign_manifest(rsa.generate_private_key(public_exponent=65537, key_size=2048), manifest())
    assert b.u.apply()["error"] == "bad_signature" and not b.commands


def test_the_updater_answers_only_with_its_token(tmp_path, pubkey):
    b = Box(tmp_path, pubkey)
    srv = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(b.u, "t" * 20))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{srv.server_address[1]}"
    try:
        with pytest.raises(urllib.error.HTTPError) as e:
            urllib.request.urlopen(f"{base}/status", timeout=3)
        assert e.value.code == 401
        req = urllib.request.Request(
            f"{base}/check", method="POST", data=b"", headers={"Authorization": "Bearer " + "t" * 20}
        )
        assert json.loads(urllib.request.urlopen(req, timeout=3).read())["state"] == "available"
    finally:
        srv.shutdown()


# --- ship server routes -----------------------------------------------------------------------


class FakeUpdater:
    def __init__(self):
        self.state = {"state": "available", "available": {"version": "1.1.0", "notes": "n", "blocked": None}}
        self.calls = []
        self.down = False

    def __call__(self, method, path):
        if self.down:
            raise UpdaterUnavailable("refused")
        self.calls.append((method, path))
        if path == "/apply":
            self.state = {"state": "applying", "phase": "Downloading", "target": "1.1.0"}
        return {**self.state, "current": "1.0.0", "configured": True, "updated_at": "x"}


@pytest.fixture
def upd(services, tmp_path):
    db = SqliteEventStore(str(tmp_path / "ev.sqlite"))
    fake = FakeUpdater()
    services.updates = UpdateService(db, services.auth, "1.0.0", fake, tmp_path / "backups")
    yield fake
    db.close()


def test_status_and_check(upd, client):
    r = client.get("/v1/system/update").json()
    assert r["version"] == "1.0.0" and r["state"] == "available" and r["available"]["version"] == "1.1.0"
    assert client.post("/v1/system/update/check").status_code == 200 and ("POST", "/check") in upd.calls


def test_install_needs_the_master_and_backs_up_first(upd, client, tmp_path):
    body = {"officer_id": OOW.user_id, "pin": PINS[OOW.user_id]}
    assert client.post("/v1/system/update/apply", json=body).status_code == 403
    bad = {"officer_id": MASTER.user_id, "pin": "0000"}
    assert client.post("/v1/system/update/apply", json=bad).status_code == 401
    assert ("POST", "/apply") not in upd.calls
    ok = {"officer_id": MASTER.user_id, "pin": PINS[MASTER.user_id]}
    r = client.post("/v1/system/update/apply", json=ok)
    assert r.status_code == 202 and r.json()["state"] == "applying"
    assert len(list((tmp_path / "backups").glob("pelorus-*-v1.0.0.sqlite"))) == 1
    assert client.post("/v1/system/update/apply", json=ok).status_code == 202  # already running: no second backup
    assert len(list((tmp_path / "backups").glob("*.sqlite"))) == 1


def test_nothing_to_install_and_updater_down(upd, client):
    ok = {"officer_id": MASTER.user_id, "pin": PINS[MASTER.user_id]}
    upd.state = {"state": "up_to_date"}
    assert client.post("/v1/system/update/apply", json=ok).status_code == 409
    upd.down = True
    r = client.get("/v1/system/update").json()
    assert r["state"] == "unavailable" and "updater" in r["message"]


def test_updates_work_on_a_read_only_copy():
    from pelorus_core.license_api import OPEN_WRITES

    assert any(p.match("/v1/system/update/apply") for p in OPEN_WRITES)


def test_without_an_updater_the_routes_say_so(client):
    r = client.get("/v1/system/update").json()
    assert r["state"] == "unavailable" and r["configured"] is False


def test_a_backup_is_a_whole_copy(tmp_path):
    import sqlite3

    db = SqliteEventStore(str(tmp_path / "a.sqlite"))
    db.backup(str(tmp_path / "b.sqlite"))
    assert sqlite3.connect(tmp_path / "b.sqlite").execute("select count(*) from sqlite_master").fetchone()[0] > 0
    db.close()
