# Pelorus architecture

For the next engineer, reviewer or surveyor. It records how the system works and why, and where the open
decisions are. Pelorus is a draft aid and record keeper: the official record closes only with the signature of
the authorised officer. The design follows the electronic record principles of MEPC.312(74); type approval and
flag acceptance are applied for after the ship system is stable.

## Parts

| Part | Where | What |
| --- | --- | --- |
| Ship server | `core/pelorus_core/main.py` | FastAPI + SQLite, runs offline on the ship. The only writer of the ship chain. |
| Bridge UI | `bridge/` | Vite/React/TS PWA, talks to the ship server only. |
| Office server | `core/pelorus_core/main_office.py`, `sync/office.py` | Mirror of each ship's chain, office corrections, fleet views, inspector verify page. |
| Office UI | `office/` | Shore dashboard. |
| Deploy | `deploy/` | Docker Compose + Caddy (LAN HTTPS), updater service. Hardware independent. |
| Site | `index.html` etc. | Static marketing site and simulation pages, no backend. |

## Data: one append-only hash chain

Everything is an event in `events` (SQLite, `store.py`). Each event carries `sequence`, `prev_hash` (genesis is 64
zeros) and `hash` over its content (`hashing.py`). UPDATE and DELETE are refused by triggers, which a person with
file access can still drop, so the chain is the real protection: `verify_chain` shows any edit, removal or reorder.

- A log entry is a stream of events: created, approved, signed, corrected (new revision), countersigned. A
  correction is always a new revision; the earlier one stays.
- Sensor values (NMEA) only fill a draft and keep their source on the line. A sensor is never the record.
- Signature today: the officer's PIN (Argon2id) at signing, bound into the chain (`pin+sha256-chain`).
- Roles (`auth/roles.py`): which role may sign which book. The server checks the role on approve, reject,
  send back, sensor field fill and signing; the UI only follows. The Master does final countersign and reject.
- Validation (`validation.py`) blocks approve/sign with 422; a chronological violation can pass with justification.

Checked in three places: when a report or audit package is built (a broken chain exports nothing), by the
integrity monitor at start and every 6 hours (`maintenance.py`), and by the office on every push.

## Sync: the ship wins

Ship to office: the ship pushes new events in order; the office refuses a gap or a diverged chain
(`ChainDiverged`, sync halts and says so). Office to ship: only well-formed corrections of existing entries,
appended to the ship chain as separate revisions after the ship checks them. The ship may refuse; the ship record
stands. The office never edits a ship entry. The mirror lets a lost ship be rebuilt (`restore.py`); crew
accounts are made at the office and applied on the ship with a one-time temporary PIN.

## Trust boundaries

- Bridge UI to ship server: every `/v1` route needs a crew session (PIN) or the station token. Login can only be
  disabled with `PELORUS_ENV=development`.
- Ship to office: per-ship bearer token. Office staff: office PIN (lockout 5 min / 15 min / 1 h) or office token.
- Updates: the ship server never touches Docker; it asks the updater (internal network, shared token), which
  checks a signed manifest. The licence is a signed offline file; a read-only mode applies without it.
- The LAN is trusted at the network edge (Caddy TLS with a ship CA). Nothing is exposed publicly.
- Not protected against: someone with root on the ship PC who rewrites the whole database and every backup
  consistently (the office mirror is the check on that), and a PIN shared between officers.

## Safety copies

Database copies every 6 hours to the data volume, optional second directory (USB), verified before they count.
The office mirror is the off-ship copy. Restore procedure: `deploy/README.md`.

## Decisions on record

- Office sign-in is one office PIN, not per-person accounts (revisit if an audit trail of office users is wanted).
- A failed chain check flags but does not stop the log: stopping entries is worse than a flagged chain.
- Machine books: Master does not author or sign entries, only final countersign / reject.
- Tank soundings: engineers for all tanks, Chief Officer also for fresh water.

## Open

- **Per-officer signing keys.** Today a signature is PIN plus the chain. A stronger form: each officer holds an
  Ed25519 key (private key encrypted by the PIN, or on a hardware token), the signature covers the entry hash and is
  verifiable offline without trusting the ship server. It changes the signed event format and the PDF seal, so
  it needs a decision on key custody (server-held and PIN-wrapped, or on the officer's own device) before any code.
- Direct NMEA 2000, voice-note drafts, engine hours from Signal K, auto-derived vessel status.
- Independent security and architecture review by a human engineer before a real vessel.
- Real-sensor NMEA test; real-vessel switch (fleet JSON, test data reset).
