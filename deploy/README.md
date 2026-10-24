# Ship deployment (Docker + Caddy, LAN HTTPS)

```bash
cd deploy
cp .env.example .env        # vessel IMO, station token, PELORUS_HOSTS, PELORUS_UPDATER_TOKEN
touch .update.env           # image pins written by the updater (see "Software update")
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

## Updating from git (test machine)

```bash
cd deploy
./update.sh --office     # ship + office; plain ./update.sh for the ship only
```

The script does `git pull --ff-only` and `docker compose ... up -d --build`. If the working tree has local changes it
stops before pulling and lists them: it does not stash, reset or clean anything. Do not use `git stash -u` for this:
it moves every untracked file that is not git-ignored (a licence copy, notes, a sample database) out of the folder
into a stash that is easy to forget. `.env` and `.update.env` are git-ignored and stay where they are in any case.
Run it with both compose files (the script does), never with `--remove-orphans`.

How much is downloaded. The Dockerfiles install dependencies before the source is copied, with BuildKit cache mounts
for pip and npm:

- Source-only change (the usual update): Python images re-install only `pelorus_core` (no network); the two UIs
  re-run `npm run build` only (no network). Base images and installed packages come from the local cache.
- `package-lock.json` or `core/pyproject.toml` dependencies change: only that image re-installs, and pip/npm take the
  packages they already hold from the cache mount; only new or changed versions are downloaded.
- Base image tags (`python:3.12-slim`, `node:22-alpine`, `nginx`, `caddy`) are pulled once and reused until the tag is
  changed in a Dockerfile. `docker builder prune` or `docker system prune -a` throws the cache away: the next build
  then downloads everything again, so do not run them on a ship.
- The first build on a machine still needs internet.

## Office on the same machine (test setup)

Runs the office server and the Fleet Dashboard next to the ship server, so a test installation can see what the office
sees. The ship server pushes its chain to the office every minute (`PELORUS_OFFICE_SYNC_INTERVAL_S`, default 60) and
pulls office corrections; the Sync tile on the bridge home shows Online, Offline or Halted.

1. In `.env` set (uncomment) `PELORUS_OFFICE_URL=http://office-server:8090`, `PELORUS_OFFICE_SYNC_TOKEN`,
   `PELORUS_OFFICE_TOKEN` (16+ characters each) and `PELORUS_OFFICE_HOSTS` (the same names/IPs as `PELORUS_HOSTS`, each with
   `:8443`, a space after each comma).
2. `docker compose -f docker-compose.yml -f docker-compose.office.yml up -d --build`
   (`COMPOSE_FILE=docker-compose.yml:docker-compose.office.yml` in `.env` makes this the default for `docker compose`).
   The first `--build` needs internet.
3. Open `https://<name or ip>:8443`, type the office token (or, when `PELORUS_OFFICE_PIN` is set in `.env`, that 6-12 digit PIN; recreate the office server after editing `.env`). The ship's book appears after the first sync round
   (about a minute; `docker compose logs office-server`).

The office runs one ship, the one in `.env` (`PELORUS_VESSEL_IMO`/`PELORUS_VESSEL_NAME`); for more, set `PELORUS_FLEET_JSON`.
The browser trusts port 8443 with the same root CA as 443. Port 8443 is published only by the office file. The QR code on
inspector PDFs can point to the office verify page: `PELORUS_VERIFY_URL=https://<name or ip>:8443`. The office is
light-only and is never part of a ship installation.

**PDF and Inspection mode (office).** On the **Fleet log** tab, **Save as PDF** and **Print** give the inspector PDF of the
chosen book and dates, drawn by the office server from its mirror with the same layouts and page seals as on board. The
**Inspection mode** tab is the read-only view for an auditor: the hash-chain check of the office copy, signed pages, who
entered, approved and signed each line, correction revisions, countersignature state per day and the page seals, plus
**Inspection package**, one PDF with a cover sheet and every book that has signed entries in the period. If the hash chain
of the office copy fails, nothing is shown as record and no PDF is made. The QR codes on these PDFs use
`PELORUS_OFFICE_PUBLIC_URL` (or `PELORUS_VERIFY_URL`, or the address the browser used). The page header takes flag and call
sign from `PELORUS_FLAG`, `PELORUS_CALL_SIGN`, `PELORUS_PORT_OF_REGISTRY` and `PELORUS_MMSI` in `.env`. The office server image
now includes the PDF libraries, so rebuild it (`--build`, needs internet). Halted means the ship and office chains disagree: look at it, do not
reset it.

**Crew accounts from the office.** The **Crew** tab makes an account for a ship (name, rank, whether the person signs)
and a six-digit temporary PIN. The PIN is shown once on the dashboard; the office keeps only its hash and gives it to the
person by phone or in person. The ship adds the account at its next sync round (about a minute online) and the tab then
says "Applied". The temporary PIN cannot sign: the person opens **Account > Change PIN** and chooses their own first.
The master is enrolled on board and cannot be assigned from the office, and the office cannot change the master's
account. To mail the ship a notice (name, rank, roles; never the PIN) set the ship's address and SMTP in `.env` (they
are read by the office server, so recreate it after editing):
`PELORUS_VESSEL_EMAIL` (one-ship setup) or `"email"` in each `PELORUS_FLEET_JSON` entry, and `PELORUS_SMTP_HOST`,
`PELORUS_SMTP_PORT`, `PELORUS_SMTP_USER`, `PELORUS_SMTP_PASSWORD`, `PELORUS_SMTP_FROM`, `PELORUS_SMTP_TLS`
(`starttls` default, `ssl`, or `none`). Without them the assignment still works and the tab says no mail went.

## NMEA feed

The Master sets the feed on the bridge: **Settings > NMEA feed > Edit NMEA feed** (UDP, TCP, Signal K WebSocket or TCP,
serial port, on/off), with their PIN; **Test Connection** tries a source for a few seconds before saving. Any
officer can cut the sensor data off with one tap (**Disable Sensor Data / Force Manual Entry**); drafts then take
no NMEA value until it is restored. The ship server restarts its listener at once; the card shows whether sentences
arrive and the last few raw lines. The setting is kept in the ship database; `PELORUS_NMEA` in `.env` is only the
starting value until something is saved. The container needs a route to the sensors first:

- **Network feed (TCP / Signal K, WebSocket default port 3000):** add `lan` to the backend's `networks` in `docker-compose.yml`
  (`networks: [internal, lan]`) so it can reach the multiplexer.
- **UDP broadcast:** the same `lan` network, plus `ports: ["10110:10110/udp"]` on the backend (use the port
  chosen in Settings).
- **Serial port:** pass the device through and let the container user open it, then enter the same path in Settings
  (for example `/dev/ttyUSB0`):

  ```yaml
  backend:
    devices: ["/dev/ttyUSB0:/dev/ttyUSB0"]
    group_add: ["dialout"]   # or the numeric gid of the device's group (ls -ln /dev/ttyUSB0)
  ```

  Then `docker compose up -d backend`. A USB adapter that changes its number after a re-plug is better mapped by
  its stable name under `/dev/serial/by-id/`. Without the mapping the card shows the open error under "Source".

## Software update

The Master updates the ship from the bridge: **Settings > Software update > Check for updates**, then **Install**
with their PIN. No terminal, no GitHub.

How it works. The `updater` container fetches the release manifest from `PELORUS_UPDATE_URL`
(https, signed by the vendor). It verifies the signature itself, refuses an unsigned or older release, pulls the
two images named in the manifest (pinned by digest), swaps `backend` and `frontend`, and waits for `/health`. If
the new version does not come up healthy, it puts the previous one back. Before it starts, the ship server copies
its database to `backups/` next to it (the last five are kept). The data volume is never touched. The installed
version and image pins are kept in `.update.env`, so a later `docker compose up -d` stays on the updated version.

- `updater` is the only container with the Docker socket and the only one with a route to the internet; the ship
  server and the bridge UI stay on the internal network. It answers only the ship server, with `PELORUS_UPDATER_TOKEN`.
- Updating works on an unlicensed or lapsed copy too.
- The updater and Caddy are not replaced by an update; rebuild them with `docker compose up -d --build updater`.
- Vendor side: `core/tools/sign_release.py` makes the key pair and signs the manifest (see its docstring). Until the
  public key is committed as `core/pelorus_core/update_public_key.pem`, a build trusts no update. A test installation
  can set `PELORUS_ENV=development` and `PELORUS_UPDATE_ALLOW_UNSIGNED=true`.

## Backups and restore

The ship server copies its database every 6 hours (only when something new was written) to `/data/backups` in the
data volume, keeps the last 8, and checks each copy before it counts. `GET /v1/system/integrity` shows the last
copy and the result of the hash chain check (also run at start and every 6 hours); `/health` carries the same
word as `integrity`. A failed chain check does not stop the log, it is flagged.

That volume sits on the ship's own disk. For a copy that survives the disk, mount a USB disk or a second drive
into the backend container and set `PELORUS_BACKUP_COPY_DIR` to its path (a compose volume line such as
`- /mnt/usb/pelorus:/backup`); a failed copy shows under `backup.second_copy_error`. The office mirror is the
other copy.

**Ship disk lost, office still has the log.** Install a fresh ship (same `.env`: `PELORUS_VESSEL_IMO`,
`PELORUS_OFFICE_URL`, `PELORUS_OFFICE_SYNC_TOKEN`), stop it, then from `deploy/`:

    docker compose stop backend
    docker compose run --rm --no-deps backend python -m pelorus_core.restore
    docker compose up -d backend

It pulls the mirrored chain, checks every link and writes it into the empty ship database; it refuses a database
that already holds events. What comes back is the log. Events written after the last sync, the crew table with
PINs and the saved ship settings do not (the Master is set up again on the bridge, other crew from the office).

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
