# Ship deployment (Docker + Caddy, LAN HTTPS)

```bash
cd deploy
cp .env.example .env        # vessel IMO, station token, PELORUS_HOSTS
docker compose up -d --build
```

Only Caddy's 443 is published. `backend` (ship server) and `frontend` (bridge UI)
sit on an internal network with no route out. Caddy issues the certificate from its
own CA (`tls internal`); the CA and the ship database live in named volumes, so
rebuilding the containers keeps the same root certificate.

Root CA to the host:

```bash
docker compose cp caddy:/data/caddy/pki/authorities/local/root.crt ./pelorus-root-ca.crt
```

Windows clients (as administrator):

```bat
certutil -addstore -f Root pelorus-root-ca.crt
```

`PELORUS_NMEA` needs the backend on the LAN: add `lan` to the backend's networks
(and `ports: ["10110:10110/udp"]` for a UDP feed) when a feed is configured.

## After a power cut

The ship server comes back by itself when the PC powers on again; nobody needs to log in. Three things make that
true, and `./check-autostart.sh` tells you which one is missing:

1. The PC powers on by itself when power returns: BIOS/UEFI "Restore on AC power loss" (or "After power failure")
   set to *Power On*. This is a firmware setting no software can change.
2. Docker starts at boot: `sudo systemctl enable docker` (Docker's installer normally does this).
3. The containers carry `restart: always`, so Docker starts them with the daemon. Caddy waits for the backend and
   the bridge UI to report healthy. This also holds after a container is stopped by hand: it comes back at the next boot.

The ship database is written with `synchronous=FULL` in WAL mode: a cut loses at most the entry being written
at that instant, never earlier entries, and the record chain stays verifiable.

## Licence

The ship server needs a signed `license.key` for the vessel's IMO and this machine. Without a valid one (or after
the validity and grace period) it runs **read-only**: new entries and signatures answer `403 license_read_only`,
and inspector PDFs carry an "UNLICENSED COPY" watermark. History stays readable and PDFs stay downloadable; data
is never deleted. See "Licence and read-only mode" in `core/README.md`.

**Hardware id.** The backend reads the host's `/etc/machine-id`, `/sys/class/dmi/id/board_serial` and the primary
physical NIC address through the read-only mounts in `docker-compose.yml` (`PELORUS_HOST_ROOT=/host`). Take the id
with the same code in the same container, so the licensor and the server see the same machine:

    docker compose run --rm --no-deps backend python -m pelorus_core.license_validator hwid

Send that 64-hex string (not the license) to the licensor. Install the returned file next to the database; it is
picked up without a restart:

    docker compose cp license.key backend:/data/license.key

The board serial is usually root-only; the container (non-root) then leaves it out, in the id and in every later
check alike. Replacing the mainboard or the NIC, or reinstalling the OS (new machine-id), needs a new licence.

**No bypass on a ship.** `PELORUS_BYPASS_LICENSE=true` only works together with `PELORUS_ENV=development`. The
image and `docker-compose.yml` default to `PELORUS_ENV=production`, so the variable is ignored and a warning is
logged. A test installation turns it on deliberately in `.env` (see `.env.example`); never in a ship's `.env`. For development you can also run `uvicorn` directly with both variables set; the bridge then shows a "LICENCE
BYPASS (dev)" banner and PDFs carry a "DEV - LICENCE BYPASSED" stamp.
