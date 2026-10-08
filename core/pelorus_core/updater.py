"""The ship's updater: a small service next to the ship server that checks for and installs signed releases.

It is a separate container because the ship server must not be able to restart itself or touch Docker; this one is
the only piece that holds the Docker socket, and it listens on the internal network only, behind a shared token
(``PELORUS_UPDATER_TOKEN``). The ship server asks; the updater decides:

- ``POST /check``: fetch ``PELORUS_UPDATE_URL``, verify the signature (``update_manifest``), compare versions.
- ``POST /apply``: fetch and verify *again* (the caller names no images and no version), refuse a downgrade, pull
  the pinned images, restart ``backend`` and ``frontend``, wait for ``/health``. If the new version does not come up
  healthy, put the previous images back. The ship's data volume is never touched.
- ``GET /status``: what the last check or install did.

The installed version and image pins live in ``.update.env`` next to ``docker-compose.yml`` (read by compose, so a
later ``docker compose up -d`` keeps the updated version). The ship server takes a database backup before it
asks for ``/apply`` (``update_api``).

Run: ``python -m pelorus_core.updater``
"""

from __future__ import annotations

import hmac
import json
import logging
import os
import subprocess
import threading
import time
import urllib.request
from collections.abc import Callable, Mapping, Sequence
from datetime import UTC, datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

from .update_manifest import ManifestError, UpdateManifest, describe, is_newer, verify_manifest, version_key

log = logging.getLogger("pelorus.updater")
MANIFEST_MAX_BYTES = 256 * 1024

Runner = Callable[[Sequence[str], int], tuple[int, str]]


def run_command(cmd: Sequence[str], timeout: int) -> tuple[int, str]:
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, check=False)  # noqa: S603
    except (OSError, subprocess.TimeoutExpired) as e:
        return 1, str(e)
    return p.returncode, (p.stdout + p.stderr).strip()[-2000:]


def fetch_url(url: str) -> bytes:
    if not url.startswith("https://"):
        raise ManifestError("unreachable", "PELORUS_UPDATE_URL must be an https:// address")
    req = urllib.request.Request(url, headers={"User-Agent": "pelorus-updater", "Cache-Control": "no-cache"})  # noqa: S310
    try:
        with urllib.request.urlopen(req, timeout=20) as r:  # noqa: S310
            data: bytes = r.read(MANIFEST_MAX_BYTES + 1)
    except OSError as e:
        raise ManifestError("unreachable", f"the update server cannot be reached: {e}") from e
    if len(data) > MANIFEST_MAX_BYTES:
        raise ManifestError("malformed", "the release manifest is too large")
    return data


def backend_healthy(url: str) -> bool:
    try:
        with urllib.request.urlopen(url, timeout=3) as r:  # noqa: S310
            return bool(r.status == 200)
    except OSError:
        return False


class Updater:
    def __init__(
        self,
        env: Mapping[str, str],
        deploy_dir: Path,
        state_dir: Path,
        fetch: Callable[[str], bytes] = fetch_url,
        run: Runner = run_command,
        healthy: Callable[[], bool] | None = None,
        sleep: Callable[[float], None] = time.sleep,
        health_wait_s: int = 180,
    ) -> None:
        self.env = dict(env)
        self.url = env.get("PELORUS_UPDATE_URL", "")
        self.deploy = deploy_dir
        self.state_file = state_dir / "update-status.json"
        self._fetch, self._run, self._sleep = fetch, run, sleep
        self._healthy = healthy or (
            lambda: backend_healthy(env.get("PELORUS_HEALTH_URL", "http://backend:8080/health"))
        )
        self._health_wait = health_wait_s
        self._lock = threading.Lock()
        self._busy = False

    # --- state ------------------------------------------------------------------------------------

    @property
    def update_env(self) -> Path:
        return self.deploy / ".update.env"

    def current_version(self) -> str:
        try:
            for line in self.update_env.read_text().splitlines():
                if line.startswith("PELORUS_VERSION="):
                    return line.split("=", 1)[1].strip() or "dev"
        except OSError:
            pass
        return self.env.get("PELORUS_VERSION", "dev")

    def status(self) -> dict[str, Any]:
        try:
            saved: dict[str, Any] = json.loads(self.state_file.read_text())
        except (OSError, ValueError):
            saved = {"state": "idle"}
        saved["current"] = self.current_version()
        saved["configured"] = bool(self.url)
        return saved

    def _save(self, **fields: Any) -> dict[str, Any]:
        with self._lock:
            old = self.status() if self.state_file.exists() else {"state": "idle"}
            new = {k: v for k, v in {**old, **fields}.items() if k not in {"current", "configured"}}
            new["updated_at"] = datetime.now(UTC).isoformat()
            try:
                self.state_file.parent.mkdir(parents=True, exist_ok=True)
                self.state_file.write_text(json.dumps(new))
            except OSError:
                log.exception("cannot save the update status")
        return self.status()

    # --- check ------------------------------------------------------------------------------------

    def _manifest(self) -> UpdateManifest:
        if not self.url:
            raise ManifestError("not_configured", "PELORUS_UPDATE_URL is not set on this installation")
        return verify_manifest(self._fetch(self.url), self.env)

    def check(self) -> dict[str, Any]:
        if self._busy:
            return self.status()
        checked = datetime.now(UTC).isoformat()
        try:
            m = self._manifest()
        except ManifestError as e:
            return self._save(state="check_failed", error=e.kind, message=str(e), checked_at=checked, available=None)
        current = self.current_version()
        if is_newer(m.version, current):
            blocked = m.min_from is not None and not _at_least(current, m.min_from)
            return self._save(
                state="available",
                available={**describe(m), "blocked": f"update to {m.min_from} first" if blocked else None},
                checked_at=checked,
                error=None,
                message=None,
            )
        return self._save(state="up_to_date", available=None, checked_at=checked, error=None, message=None)

    # --- apply ------------------------------------------------------------------------------------

    def apply(self) -> dict[str, Any]:
        """Start the install in the background. Returns at once; poll ``status``."""
        with self._lock:
            if self._busy:
                return self.status()
            self._busy = True
        try:
            m = self._manifest()
            current = self.current_version()
            if not is_newer(m.version, current):
                self._busy = False
                return self._save(state="up_to_date", available=None, error=None, message=None)
            if m.min_from is not None and not _at_least(current, m.min_from):
                self._busy = False
                return self._save(state="failed", error="too_old", message=f"update to {m.min_from} first")
        except ManifestError as e:
            self._busy = False
            return self._save(state="failed", error=e.kind, message=str(e))
        self._save(state="applying", phase="Downloading", target=m.version, error=None, message=None)
        threading.Thread(target=self._install, args=(m,), daemon=True).start()
        return self.status()

    def _compose(self, *args: str) -> list[str]:
        d = str(self.deploy)
        return [
            "docker", "compose", "--project-name", "pelorus", "--project-directory", d,
            "-f", f"{d}/docker-compose.yml", "--env-file", f"{d}/.env", "--env-file", f"{d}/.update.env", *args,
        ]  # fmt: skip

    def _write_env(self, text: str) -> None:
        self.update_env.write_text(text)  # in place: the file is a single-file bind mount

    def _wait_healthy(self) -> bool:
        deadline = time.monotonic() + self._health_wait
        self._sleep(3)
        while time.monotonic() < deadline:
            if self._healthy():
                return True
            self._sleep(3)
        return False

    def _install(self, m: UpdateManifest) -> None:
        try:
            try:
                previous = self.update_env.read_text()
            except OSError:
                previous = ""
            new = (
                f"PELORUS_VERSION={m.version}\n"
                f"PELORUS_BACKEND_IMAGE={m.backend_image}\n"
                f"PELORUS_FRONTEND_IMAGE={m.frontend_image}\n"
            )
            self._write_env(new)
            rc, out = self._run(self._compose("pull", "backend", "frontend"), 1800)
            if rc != 0:
                self._write_env(previous)
                self._save(state="failed", error="pull_failed", message=f"the images could not be downloaded: {out}")
                return
            self._save(phase="Restarting")
            rc, out = self._run(self._compose("up", "-d", "--no-build", "--no-deps", "backend", "frontend"), 600)
            self._save(phase="Checking")
            if rc == 0 and self._wait_healthy():
                self._save(state="done", phase=None, available=None, error=None, message=f"Updated to {m.version}")
                return
            # The new version did not come up: back to the one that ran.
            self._write_env(previous)
            self._run(self._compose("up", "-d", "--no-build", "--no-deps", "backend", "frontend"), 600)
            back = self._wait_healthy()
            self._save(
                state="rolled_back",
                phase=None,
                error="unhealthy",
                message=f"{m.version} did not start; the previous version was put back"
                + ("" if back else ", but it is not answering either: restart the server PC"),
            )
        except Exception as e:  # never leave the status on "applying"
            log.exception("update failed")
            self._save(state="failed", phase=None, error="internal", message=str(e))
        finally:
            self._busy = False


def _at_least(current: str, minimum: str) -> bool:
    try:
        return version_key(current) >= version_key(minimum)
    except ValueError:
        return False


# --- HTTP -----------------------------------------------------------------------------------------


def make_handler(updater: Updater, token: str) -> type[BaseHTTPRequestHandler]:
    class Handler(BaseHTTPRequestHandler):
        server_version = "pelorus-updater"

        def _authorised(self) -> bool:
            sent = self.headers.get("Authorization", "")
            return hmac.compare_digest(sent.encode(), f"Bearer {token}".encode())

        def _send(self, code: int, body: dict[str, Any]) -> None:
            data = json.dumps(body).encode()
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def _route(self, method: str) -> None:
            if not self._authorised():
                return self._send(401, {"error": "unauthorised"})
            routes: dict[tuple[str, str], Callable[[], dict[str, Any]]] = {
                ("GET", "/status"): updater.status,
                ("POST", "/check"): updater.check,
                ("POST", "/apply"): updater.apply,
            }
            fn = routes.get((method, self.path))
            if fn is None:
                return self._send(404, {"error": "not_found"})
            self._send(200, fn())

        def do_GET(self) -> None:  # noqa: N802
            self._route("GET")

        def do_POST(self) -> None:  # noqa: N802
            self._route("POST")

        def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
            log.info("%s %s", self.address_string(), format % args)

    return Handler


def main() -> None:
    logging.basicConfig(level=logging.INFO)
    token = os.environ.get("PELORUS_UPDATER_TOKEN", "")
    if len(token) < 16:
        raise SystemExit("PELORUS_UPDATER_TOKEN (16+ characters) is required")
    updater = Updater(
        os.environ,
        Path(os.environ.get("PELORUS_DEPLOY_DIR", "/deploy")),
        Path(os.environ.get("PELORUS_UPDATER_STATE", "/state")),
    )
    port = int(os.environ.get("PELORUS_UPDATER_PORT", "8081"))
    ThreadingHTTPServer(("0.0.0.0", port), make_handler(updater, token)).serve_forever()  # noqa: S104


if __name__ == "__main__":
    main()
