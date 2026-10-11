# Pelorus core

The ship-local heart of Pelorus: the event model for log entries, signatures
and corrections, the append-only store, and the checklist engine that drops
Pending Entries into the log.

Runs on any bridge or engine-room PC with Python 3.11+. No special hardware,
no network. The database is one SQLite file.

```
pip install -e ".[dev]"
pytest
python -m pelorus_core.schema_export      # regenerate schemas/ after a model change
```

## Principles in the code

| Principle | Where |
|---|---|
| Nothing is updated or deleted. Every change is a new event. | `store.py`: SQLite triggers refuse UPDATE/DELETE |
| Every event is chained to the one before it (SHA-256). | `events.EventEnvelope.prev_hash/hash`, `hashing.verify_chain` |
| A correction records who, when, why, the old value and the new value. | `models.CorrectionEvent` |
| The original value stays readable after a correction. | `projection.EntryState.revisions` |
| Sensor and voice data only fill the draft; the source is on every field. | `models.FieldValue.source/source_ref`, `models.NmeaSnapshot` |
| An entry is locked only when the responsible officer has read and signed it. | `projection.apply`: PENDING → APPROVED → SIGNED |
| On conflict the ship record wins; an office correction is a separate revision. | `projection.apply`, `EntryState.office_revisions` |
| System clock drift against GNSS UTC is on record, also when the feed is lost (last known offset and its age). | `models.NmeaSnapshot.system_clock_offset_s/offset_measured_at` |
| A replayed event is a no-op, never a duplicate. | `store.append`: `event_id` is the idempotency key |

## Event schema

JSON Schema files in `schemas/` are generated from the Pydantic models and
checked by the test suite:

- `log-entry.schema.json`: the content of one log line at one revision.
  `nmea_snapshot` is required; when no feed is available it says
  `"status": "unavailable"` with a reason. `system_clock_offset_s` is the
  system clock minus GNSS UTC.
- `signature.schema.json`: `sign_hash` = SHA-256 over the signed revision,
  signer, time and the previous signature on the same entry.
- `correction-event.schema.json`: `original_value`, `amended_value`,
  `amendment_reason`, `author_id`, `corrected_at`, `origin`.
- `event-envelope.schema.json`: the stored, chained event. Payloads:
  `LogCreated`, `LogApproved`, `LogDismissed`, `LogCorrectionRequested`,
  `LogSigned`, and the checklist run events.
- `checklist-template.schema.json`: checklist definitions
  (see `examples/pre-arrival-checklist.json`).

## Entry state machine

```
(none) ─LogCreated─▶ PENDING ─LogApproved─▶ APPROVED ─LogSigned─▶ SIGNED
                     PENDING ─LogDismissed─▶ DISMISSED (kept, with reason)
                     SIGNED  ─ship correction─▶ AMENDED ─LogSigned─▶ SIGNED
```

A pending draft cannot be signed without the officer's approval. A signed
entry cannot be dismissed, only corrected, and the correction needs a new
signature. Signing ranks per book are in `logbook.DEFAULT_SIGNING_POLICY`.

## Checklist engine

A checklist run is its own event stream:
`IN_PROGRESS → COMPLETED | ABANDONED`, each item `OPEN → DONE | NOT_APPLICABLE`.

- An item with `is_log_trigger: true` writes a Pending Entry when it is done
  (e.g. steering gear test, whistle test).
- A template with `completion_log` writes one when the run is completed
  (e.g. pre-arrival checklist).
- The checklist event and its Pending Entry are written in one transaction.
- A trigger item cannot be marked N/A; complete it or abandon the run with a reason.
- Field values come from the NMEA snapshot, the officer's note on the item,
  or a constant, and each says which.

### Ship server routes and templates

`checklist_api.py` serves the engine to the bridge (`/v1/checklists`: list,
start, read a run, complete an item with a note, N/A with a reason, complete
or abandon the run). The officer must be active crew; starting a template that
already has an open run returns that run. Templates are
`pelorus_core/checklists/*.json` plus the `*.json` files in
`PELORUS_CHECKLISTS` (same `template_id` replaces the built-in one). The ship
server refuses to start if a log template names a field its deck or engine
code does not have, since the draft would fail at approval.

Items can be `check`, `yes_no`, `text`, `number` or `choice` and are grouped
in sections; the answer is stored in the item event. `POST
/v1/checklists/runs/{id}/items/complete-many` ticks plain checks in one
transaction. Templates carry `scope` (any/sea/anchor/port), `logs_under` (deck
codes that cite the form), `form_note` and `master_verifies`. A completed run
writes one Pending deck/GMDSS entry (summary, satisfactory, exceptions); the
officer's PIN signs it at approval. Deck `WATCH_HANDOVER` and `ANCHORING` have
a `checklist_ref` field fed by `/v1/form-options` (source `checklists`), with
the default picked from the vessel status (at sea: `deck.change_of_watch_sea`,
at anchor: `deck.anchoring_watch`).

The bridge forms (`deck.*`, `gmdss.*`) are derived from the company's own
bridge checklists. They are not official IMO forms and the form content is not
printed in the inspector PDF yet.

Built-in: `deck.pre_arrival`, `deck.pre_departure`, `safety.lsa_monthly`,
`safety.ffa_monthly`. They are Pelorus's own drafts, built from the deck log
comparison table and the engine; the item lists are not checked against SOLAS
or company procedure and the company should replace them. The monthly LSA and
FFA runs write one `SAFETY_TEST` draft when completed.

The PendingLogQueue (`Logbook.pending_queue()`) is a view over the event log,
so a queue row can never drift from the record. The officer presses Approve
to put the line in the deck or engine log, and signs to lock it.

## NMEA listener

`pelorus_core.nmea` reads the ship's navigation feed and gives the checklist
engine and the draft entry their `nmea_snapshot`:

```python
from pelorus_core.nmea import NavState, NmeaListener, UdpSource

nav = NavState(feed="nmea0183://udp:10110")
NmeaListener(nav, [UdpSource(10110)]).start()
engine = ChecklistEngine(logbook, templates, snapshot_provider=nav.snapshot)
```

- Inputs: NMEA 0183 over UDP, TCP or serial (`pip install -e ".[serial]"`),
  and Signal K delta lines over TCP. Built on asyncio: `await listener.run()`
  in an async app, or `listener.start()` to run it in a background thread.
- Sentences: RMC, GGA, ZDA, VTG, HDT, THS, MWD, MWV (true), DPT, DBT, any talker.
- NMEA 2000 arrives through a gateway, not the CAN bus: either a gateway that
  converts PGNs to 0183 sentences, or a Signal K server fed by an NMEA 2000
  gateway (`--signalk host:8375`).
- Proof of absence: an old value never stands in for a missing one. Position
  is used for 5 s, other values for 10 s. Without a usable position the
  snapshot status says why: `no_feed` (nothing received, silent feed or no
  position sentence), `no_fix` (RMC V, GGA quality 0 or dead reckoning) or
  `invalid_checksum` (the latest RMC/GGA was corrupt). A corrupt sentence
  also drops every value it would have refreshed.
- Clock drift: `gps_utc` comes from RMC (status A), or ZDA / Signal K time
  while a fix is held, so `system_clock_offset_s` is measured on every
  snapshot. Without a fix the last measured offset and its time are kept.
- The lines each value came from are kept in `raw_sentences`.
- Sensor data only fills the draft. The listener never writes to the log.

To check a feed on board: `python -m pelorus_core.nmea --udp 10110` prints
the snapshot a draft would get every 5 s.

## Ship/office sync

`pelorus_core.sync` moves events both ways over a link that comes and goes
(`pip install -e ".[sync]"`). Two chains, one owner each:

- **Ship chain**: the vessel's record, and the only one an inspector reads.
  The office keeps a verbatim mirror of it, sequence for sequence, and
  accepts a batch only if it links to the mirror head and every hash checks.
- **Office chain**: only what the office wrote (correction revisions,
  `origin=office`). The ship pulls it, checks it the same way, and appends
  each office event into the ship chain under the same `event_id`.

```
ship                                  office (FastAPI, sync.office.create_app)
 │ GET  office-events?after=cursor ─▶  office chain
 │ append into ship chain (or refuse)
 │ POST office-events/ack  ─────────▶  acked through N + rejections with reason
 │ GET  ship-chain/head  ───────────▶  mirror head = push cursor
 │ POST ship-chain {after, events} ─▶  verify links + hashes, append to mirror
```

| Case | What happens |
|---|---|
| Link drops mid-batch | Next round resumes from the mirror head; nothing is lost or doubled. |
| Ack lost on the way back | The resent events are already held and match; they are skipped. |
| Office and ship correct the same field | Ship value stays; office correction is kept as an office revision. |
| Office correction the ship cannot accept (e.g. entry dismissed) | Not appended; reason goes back to the office. |
| Tampered or out-of-order batch | Refused whole (422/409). |
| Ship and mirror disagree on history (e.g. wrong backup restored) | `ChainDiverged`, never resolved automatically. |

`ShipSync.run()` is one round; `sync_until_done()` retries with backoff
while the link is down. Ship and office staff use separate bearer tokens;
TLS is the reverse proxy's job.

## Office server and fleet log

`pelorus_core.main_office` is the app run in the office: the sync service
above plus read-only fleet routes for the office dashboard (`office/`).

```
PELORUS_OFFICE_DATA=/srv/pelorus PELORUS_OFFICE_TOKEN=... PELORUS_FLEET=fleet.json \
    uvicorn --factory pelorus_core.main_office:app_from_env --port 8090
```

`fleet.json` lists the vessels: `[{"imo": "9000001", "name": "MV Example", "token": "<ship sync token>"}]`.
`PELORUS_OFFICE_CORS_ORIGINS` lists the dashboard origins (`*` is refused).

- `GET /v1/fleet/vessels`: the fleet, with each mirror head and when the
  last ship event arrived.
- `GET /v1/fleet/vessels/{vessel_id}/logbooks?book_type=&from=&to=&tz=&signed_only=`:
  one book over at most 31 ship's days, one page per day with its entries
  and the master's countersignature. `signed_only` (default true) shows only
  entries signed as they stand; the drafts on a page are still counted.
- `GET /v1/fleet/vessels/{vessel_id}/missing-watches?from=&to=&tz=&book=`:
  the Missing Watch Alerts. For each ship's day (midnight to midnight at the
  ship's `tz`, UTC offset in minutes, not office time) and each of `book`
  (default deck and engine), the watches with no entry. Expected watches are
  the six four-hour watches `validation.WATCHES` (00-04 .. 20-24), and the
  rule is `validation.find_missing_watches`, the same one the ship's
  `GET /v1/validation/missing-watches` uses. Dismissed drafts do not count;
  watches not over yet are left out. `after_last_sync` marks a watch that
  ended after the last event the ship synced: the entry may only be unsynced.

- `GET /v1/fleet/vessels/{vessel_id}/countersign-overdue?from=&to=&tz=&grace_hours=24`:
  Engine Log pages with entries and no valid countersignature (chief engineer
  or master) once `grace_hours` have passed after the ship's day ended.
  `reason`: `unsigned_entries` (officers' signatures still missing),
  `not_countersigned`, `stale`, `invalid`.
- `GET /v1/fleet/vessels/{vessel_id}/unread-orders?tz=&unread_after_min=120`:
  orders in force (standing orders not replaced; night orders of the ship's
  today and yesterday) with no `OrderAcknowledged` in the mirror
  `unread_after_min` after issue. The crew roster is not synced, so the
  office cannot say who is still pending: an order read by some officers
  raises no alert here (the ship's Orders screen lists them).
- `GET /v1/fleet/overview?vessel_tz=IMO:minutes&days=7&grace_hours=24&unread_after_min=120&sync_stale_hours=24`:
  per ship, last sync, `sync_stale`, and the counts of missing watches,
  overdue countersignatures and unread orders over the last `days` ship's days
  (the ship's clock from `vessel_tz`, default UTC), most urgent first.
  `urgent` counts only alerts whose deadline passed before the ship's last
  sync; the rest are `not_synced_yet`, because the ship may already have fixed
  them on board.
- `GET /v1/fleet/vessels/{vessel_id}/tmsa-readiness?from=&to=&tz=` and
  `.../tmsa/elements/{n}/evidence?from=&to=&tz=` (`tmsa_models.py`,
  `tmsa_router.py`): the signed records of the period mapped to the 13 TMSA 3
  elements by Pelorus's entry codes (the rules are in `EVIDENCE_RULES`), plus
  the records officers tagged on board. `coverage_pct` is the share of an
  element's recurring record types (scored rules) that have a signed record;
  event-driven types (incidents, bunkering, inspections) are listed but never
  count as a gap. It is evidence coverage (internal), not a TMSA assessment,
  stage or score, and nothing here claims TMSA compliance. At most 31 days.

All need the office token. The fleet routes open the mirror and the office
chain with SQLite `mode=ro`, so they cannot change a record. A page's
countersignature is checked the same way as on board: `valid` only if it
covers the page as it is now, `stale` after a later correction, `invalid` if
its hash chain does not check out.

## Record book code tables

The environmental books use fixed codes, not free text. `pelorus_core/marpol/`
holds one `EntryTemplate` per code: book, `entry_code`, title, the form's
code letter and item number, the IMO text it comes from, and the fields the
line needs with units and the item each one prints under.

| Book | Codes | Source |
|---|---|---|
| Oil Record Book Part I | A–I with items 1–26, e.g. `C11`, `C12.3`, `D15.1`, `H26` | MARPOL Annex I App. III (MEPC.187(59)), MEPC.1/Circ.736/Rev.2 |
| Oil Record Book Part II | A–R with items 1–85 | MARPOL Annex I App. III (MEPC.187(59) for J) |
| Cargo Record Book | A–K with items 1–37, NLS category X/Y/Z/OS | MARPOL Annex II App. II (MEPC.118(52)) |
| Garbage Record Book | `DISCHARGE_SEA`, `DISCHARGE_RECEPTION`, `INCINERATION`, `ACCIDENTAL_LOSS`, each with category A–K | MARPOL Annex V App. II (MEPC.277(70)) |
| Ballast Water Record Book | A, B, C1, C2, D–H | BWM Convention App. II (MEPC.369(80)) |
| Annex VI | ODS (reg. 12.6), fuel changeover at ECA (reg. 14.6), NOx Tier at ECA (reg. 13.5.3) | MARPOL Annex VI |

`Logbook` checks entries in these books against `MARPOL_CODES`:

- On create and on every correction: the code exists for the book, no field
  outside the template, every value has the right type and unit, positions
  are coordinates where the form needs them. A Pending Entry may still have
  empty fields.
- On approve and sign: every required field is filled, and the operation
  rules hold:
  - Garbage into the sea: the category matrix of Annex V reg. 3, 4 and 6
    (`marpol.SEA_DISCHARGE`): distance from nearest land, en route, inside
    or outside a special area, food waste comminuted.
  - Garbage incineration: no PVC without an IMO type-approved incinerator
    (Annex VI reg. 16.2.6), no e-waste (16.2.4).
  - ORB Part II dirty ballast and slop tank water into the sea: outside
    special areas, more than 50 nm from land, en route, ODMCS operating,
    oil content at most 30 l/nm (Annex I reg. 34).
  - Cargo Record Book tank washings and ballast into the sea: 7 kn (4 kn
    not self-propelled), below the waterline, 12 nm from land in 25 m of
    water, never in the Antarctic (Annex II reg. 13).
  - Ballast water exchange: 200 nm / 200 m, or 50 nm / 200 m with the reason
    in the remarks, or a designated area (BWM reg. B-4.1).

A discharge that breaks these rules is still recordable: it goes under the
book's exceptional code (Garbage `ACCIDENTAL_LOSS`, ORB `G` / Part II `N`,
Cargo Record Book `I`, BWRB `E`) with the circumstances. The deck and engine
log keep free codes.

## Deck and engine log manual entry

The deck and engine log keep free codes, but the manual entry form works from
a code table of Pelorus's own codes (`pelorus_core/logcodes/`, not IMO
codes), built on the same `EntryTemplate`:

| Book | Codes |
|---|---|
| Deck | Watch: `HOURLY_POS`, `WATCH_HANDOVER`, `WATCH_COMPOSITION`. Manoeuvring: `ANCHORING`, `POB`, `PILOT_AWAY`, `TUG_OPS`, `BERTHING`, `CANAL_TRANSIT`, `DRAFTS`. Operations: `CARGO_OPS`, `NOTICE_SENT`, `PASSAGE_PLAN`, `TIME_ZONE_CHANGE`. Safety: `DRILL`, `SAFETY_TEST`, `STEERING_GEAR_TEST`. Other: `INCIDENT`, `VISIT`, `INSPECTION`, `ECDIS_SETTINGS` |
| Engine | `ER_WATCH_HANDOVER`, `ME_OPS`, `AE_OPS`, `FO_CHANGEOVER`, `MARPOL_REF`, `ER_TESTS_DRILLS` |

- `GET /v1/log-codes?book=deck|engine`: the codes and fields the form shows
  (kind, unit, choices, mandatory, range, NMEA source).
- `POST /v1/entries/manual` `{book, entry_code, officer_id, request_id, occurred_at?, fields, remarks}`:
  a PENDING draft. A field left empty that names an NMEA value is filled
  from the snapshot of that moment, with its source; a typed value wins.
  `request_id` is the idempotency key, as for quick events.
- `validation.DeckLogValidator` / `EngineLogValidator` check entries with these
  codes at approve and sign: mandatory fields (fuel type and sulphur content
  on `FO_CHANGEOVER`), ranges, and the engine rules: ECA entry above
  0.10 % m/m sulphur refused unless the EGCS is in use (MARPOL Annex VI
  reg. 14.4), from and to fuel differ, ME "Running" needs its readings,
  bunkering, OWS and sludge point to ORB Part I (`MARPOL_REF` is a pointer;
  the record is in that book), ME/AE "Running" needs its readings, drills,
  training and tests need subject, participants or result; on the deck log
  `ANCHORING` "Let go" and "Brought up" need the cable in shackles and the
  depth, an abandon ship `DRILL` says whether a boat was lowered, a failed
  `SAFETY_TEST` names the defects, a `TIME_ZONE_CHANGE` changes the zone, an
  `INCIDENT` needs remarks. `POB` and `STEERING_GEAR_TEST` already existed (a
  quick event, a checklist line): their templates keep those drafts' field
  names and add only optional fields. None of the SOLAS, STCW or ISM basis
  of these codes is verified; they are Pelorus codes.
- Deck or engine codes not in the table (quick events, checklist lines, the
  engine noon figures) are not checked against it.
- `PELORUS_LOG_CODES`: JSON file replacing the table (deck and engine only);
  `python -m pelorus_core.logcodes` prints the default one.

The engine log page can be countersigned by the chief engineer as well as
the master (`PageCountersigned.signer_role`); one countersignature covers the
page as it stands, and the PDF prints it on the chief engineer's line.

## Engine-deck bridge

`pelorus_core.bridge` turns approved engine log figures into Pending Entries
for the deck log and the Oil Record Book, so the same number is typed once.
(This is the core package; the bridge UI in the repository's `bridge/`
directory is a separate thing.)

| Engine log line (on approval) | Draft |
|---|---|
| `NOON`: rpm, ME hours, engine distance, slip, consumption and ROB per fuel grade, cylinder oil, LO and FW | Deck log `NOON_ENGINE`, the same figures |
| `WEEKLY_SOUNDINGS`: one field per tank id, in m3 | ORB Part I `C11` per sludge tank (IOPP Supplement 3.1), and one code `I` line for the bilge water holding tanks (3.3), as in MEPC.1/Circ.736/Rev.2 |

```python
from pelorus_core.bridge import DEFAULT_RULES, BridgeConfig, EngineDeckBridge, TankRegister
from pelorus_core.bridge.api import create_router

bridge = EngineDeckBridge(logbook, BridgeConfig(rules=DEFAULT_RULES, tanks=TankRegister(tanks=...), since=commissioned))
asyncio.create_task(bridge.run())  # or bridge.process() right after an approval
app.include_router(create_router(bridge))  # GET config, drafts, issues; POST process
```

- Like the NMEA feed, it only fills drafts: every value says `source:
  engine_log` with the engine line, its revision and field in `source_ref`,
  and `origin_ref` points at the engine entry. The deck officer or engineer
  of the target book approves and signs it; the signing ranks stay as they are.
- Tank names and capacities come from the tank register, not the sounding.
- Proof of absence again: a wrong unit, a sounding above capacity or a tank
  not in the register leaves the value empty with the reason, and is listed
  under `issues`. An ORB draft with an empty quantity cannot be approved
  until it is filled in.
- It follows the event log from a cursor, so engine lines approved on
  another PC writing the same database are picked up too. A draft's id is
  derived from rule, engine line, revision and tank, so a second pass, a
  second PC or a restart never drafts the same line twice, and a dismissed
  draft does not come back. `since` keeps a new installation from drafting
  old approvals.
- An engine line corrected after its draft: the draft shows `stale` in
  `GET /engine-deck/drafts`; when the corrected line is signed again a new
  draft is made that names the one it supersedes. The bridge never dismisses
  or corrects a line itself.
- More rules (`CopyRule`) go in the config; `schemas/engine-deck-bridge.schema.json`
  describes it. The router has no auth of its own; the ship server mounts it
  behind the station token (see "Ship server").

## Roles and PIN signing

`pelorus_core/auth/` (extra `auth`: `argon2-cffi`). Approve is one tap; Sign
needs the signer's 4 to 6 digit PIN.

- `SigningService.sign` checks the PIN, then that one of the signer's roles
  may sign the entry's book, then writes the ordinary `LogSigned` event via
  `Logbook.sign`. The signature carries `signer_id`, rank, `signer_role` and
  `method="pin+sha256-chain"`, all covered by `sign_hash`. A wrong PIN writes nothing.
- Roles: Master, OOW, Chief Engineer, Duty Engineer. Each is tied to ranks
  (`roles.ROLE_RANKS`), so a role never grants what the rank policy refuses.
  Which role signs which book: `roles.ROLE_SIGNING_POLICY`.
- PINs are Argon2id hashes in a ship-local `crew_credentials` table that is
  never synced. Five wrong PINs in a row lock the account for five minutes;
  the master can reset a PIN. Repeated digits and straight runs are refused.
- The first account on a new installation is the master's; after that only
  the master enrols crew, changes roles or signs someone off. The bridge's
  sign-in screen makes that first account when nobody is enrolled yet.
- Sign-in (`auth/session.py`): every crew member opens the bridge station with
  their own PIN, `POST /v1/auth/login` (same check and lockout as signing; a
  temporary office PIN signs in but must be changed first). With
  `PELORUS_REQUIRE_LOGIN` (default on in `app_from_env`) every other `/v1` route
  needs `Authorization: Bearer <session>` or the station token, else `401
  login_required`; open are the crew list, the licence status, the login and,
  while no account exists, enrolling the master. Sessions live in memory, end
  after `PELORUS_SESSION_IDLE_MIN` (720) without a request, at sign-out, when the
  member is signed off or the server restarts.
- HTTP: `auth.api.create_router(...)` gives `POST /v1/entries/{id}/sign`
  (`{revision, signer_id, pin, role?}`) and `/v1/auth/crew`, `/v1/auth/policy`.

## Ship server

One FastAPI app for the bridge and engine-room stations, `pelorus_core/main.py`
(extra `ship`). The office sync server stays a separate app.

```
pip install -e ".[ship]"
PELORUS_VESSEL_IMO=9000001 PELORUS_STATION_TOKEN=<16+ chars> \
  uvicorn --factory pelorus_core.main:app_from_env --host 0.0.0.0 --port 8080
```

- `/v1/auth/*` and `POST /v1/entries/{id}/sign`: as above.
- `GET /v1/entries/queue` (pending and approved entries), `POST
  /v1/entries/{id}/approve`, `/send-back` and `/dismiss` (`{revision, officer_id, reason?}`).
  Reject has two exits, both with a required reason: `send-back` (`LogSentBack`) returns a pending or approved
  line to a pending draft and withdraws the approval; `dismiss` terminates it. Both stay in the chain and the
  office sync.
  No PIN, but the officer must be an active enrolled crew member and the
  revision must match (409 `stale_revision`).
- `GET /v1/quick-events` and `POST /v1/entries`
  (`{quick_event, officer_id, request_id}`): a bridge quick event opens a
  PENDING deck log draft with `NavState.snapshot()` at that moment. With no
  feed or no fix the snapshot's status and reason go on the draft and the
  fields stay empty; no last good value is carried. `request_id` is the
  idempotency key (same key: 200 with the same draft). The officer must be
  active and keep that book (403 otherwise). Codes `SBE`, `POB`, `EOSP` are
  Pelorus's own deck log codes, not IMO codes; `PELORUS_QUICK_EVENTS` points
  to a JSON file that replaces the table. Bunker operation and safety drill
  are listed but disabled.
- `GET /v1/logbooks/{book}/pages/{date}?tz=` and `POST /v1/logbooks/countersign`
  (`{book_type, date, utc_offset_min, master_id, pin, entries: [{entry_id,
  revision}]}`): the master's page countersignature (`countersign.py`). A page
  is one book's entries on one day in ship's time. Master role only, PIN
  checked by `AuthService.verify` (same lockout). Every entry on the page must
  be signed (409 `unsigned_entries` with the ids); `entries` is what the
  master saw (409 `stale_page` if the page moved on); a page countersigned as
  it stands is not countersigned again (409 `already_countersigned`). Written
  as a `PageCountersigned` event on the page's own stream, so it syncs like
  any other event. A correction afterwards is not blocked: the page shows
  `stale` until the master countersigns again, chained by `prev_sign_hash`.
- `GET /v1/orders?kind=&valid_on=`, `POST /v1/orders` (`{kind: master_standing|night,
  title, text, valid_on, supersedes, order_id, master_id, pin}`) and `POST
  /v1/orders/{id}/acknowledge` (`{officer_id, pin}`): the master's standing
  orders and night orders (`orders.py`), a flow of their own, not a log page.
  The master issues with their PIN (`OrderIssued`); each officer of the watch
  (OOW role) signs with their PIN that they have read it (`OrderAcknowledged`,
  naming the `sign_hash` of the exact text). The text never changes: a new
  text is a new order that `supersedes` the old one and has to be read again.
  A night order has `valid_on` (ship's date the night starts), a standing
  order does not. The list shows who has not signed yet (`pending`). 409
  `order_exists` / `already_acknowledged` / `superseded`. Pelorus's own
  records; the text is the master's and the SMS's, nothing is checked against
  SOLAS or STCW.
- `GET /v1/tmsa/elements`, `GET /v1/tmsa/tags?target_id=`, `POST /v1/tmsa/tags`
  (`{target_kind: entry|order, target_id, element 1-13, note, tag_id, officer_id,
  pin}`) and `POST /v1/tmsa/tags/{id}/remove` (`{reason, officer_id, pin}`)
  (`tmsa_router.py`): an officer tags a log entry or an order as evidence for
  one of the 13 TMSA 3 elements. The tag is its own event (`TmsaTagged`, later
  `TmsaTagRemoved` with a reason); the tagged record and its signature are not
  touched. 409 `already_tagged` / `tag_removed`. The activity feed lines for an
  entry or order carry `target_kind` / `target_id` for the bridge's TMSA button.
- `POST /v1/entries/{id}/validate` and `GET
  /v1/validation/missing-watches?date=&tz=&book=`: the rule check
  (`validation.py`). Approve and sign answer 422 `validation_failed` with
  `issues` on any error: a missing or unlinked item from the MARPOL code
  tables, a negative m3/t/l/nm/h value, an operation rule (garbage distance
  from land), a time in the future. Sign checks before the PIN, so a blocked
  line costs no attempt. A line older than the last approved line in its
  book is a warning, not an error: approve answers 422
  `acknowledgement_required` until `late_entry_reason` is sent, and the
  reason goes on record in `LogApproved`. Missing watches lists the 4-hour
  watches of a ship's day with no deck or engine entry.
- `PELORUS_NMEA` (`udp:10110`, `tcp:HOST:PORT`, `signalk:HOST:PORT`,
  `serial:/dev/ttyUSB0:4800`) is the starting value of the NMEA feed for those snapshots. The master changes it
  on the bridge (Settings > NMEA feed; `GET/PUT /v1/nmea`, master PIN, saved in the ship database, listener
  restarts at once) and the saved setting wins. With no feed, drafts record the snapshot as `unavailable`.
- `/engine-deck/*` needs `Authorization: Bearer $PELORUS_STATION_TOKEN`;
  without a configured token it answers 503.
- CORS: only the origins in `PELORUS_CORS_ORIGINS` (comma-separated; default
  the local Vite dev/preview addresses). `*` is refused.
- `PELORUS_DB` is the SQLite file for the event log and crew table.

What the station token does not cover: it is one shared secret per ship, not
per person, and it travels in clear unless a TLS proxy sits in front. With
sign-in on (the default), the queue, approve and dismiss routes need a
session opened with a crew member's PIN; with `PELORUS_REQUIRE_LOGIN=false`
they are open to anyone on the ship LAN. Signing is always tied to a person,
by PIN.

## Inspector export (PDF)

`pelorus_core.reports` turns one book and a period into a sealed PDF laid out
like the paper book (`pip install -e ".[reports]"`; ReportLab is pure Python
and brings its own font and QR code, so nothing else is installed on board).

```python
from datetime import date
from pelorus_core.models import Book
from pelorus_core.reports import ReportRequest, VesselParticulars, render_report

report = render_report(
    store.read_all(),  # the ship chain, from event 1
    ReportRequest(vessel_imo="9876543", book=Book.ORB_PART_I, start=date(2026, 10, 1), end=date(2026, 10, 7)),
    VesselParticulars(name="MV Example", imo="9876543", flag="Malta"),
    verify_base_url="https://office.example.com/pelorus",
)
open("orb-part-i.pdf", "wb").write(report.pdf)
```

| Book | Layout |
|---|---|
| Deck Log Book | A4 landscape, one day per page: time, event, course, speed, position, wind, sea/swell, weather, visibility, barometer, air temperature, remarks, signer. IMO prescribes no deck log form; this is the common printed layout. |
| Oil Record Book Part I | A4 portrait, the MARPOL Annex I App. III form (MEPC.187(59)): date, code letter, item number, record of operations with the officer's signature under each operation. Labels and items come from `marpol/orb.py`. |
| Oil Record Book Part II, Cargo Record Book, Ballast Water Record Book | The same coded page (`reports/coded.py`): ORB Part II after MARPOL Annex I App. III Part II, the Cargo Record Book after Annex II App. II (MEPC.118(52)), the BWRB in the coded form of MEPC.369(80), codes A to H. Codes, items and labels come from `marpol/`. |
| Garbage Record Book | A4 portrait after Annex V App. II (MEPC.277(70)): date/time, position or remarks, category, amount into sea / to reception facility / incinerated, signature. Every page is headed by the category list A to K with the sea-discharge distances from `marpol.garbage.SEA_DISCHARGE`. Part I (A to I) and Part II (cargo residues J, K) never share a page. |
| Engine Log Book | A4 landscape, one day per page like the deck log: time, event, ME rpm, running hours, engine distance, slip, consumption, remaining on board (the `NOON` figures), then every other field (pressures, temperatures, soundings) by its name and unit under "Readings". IMO prescribes no engine log form. |
| Compass Observation Book | A4 landscape after the common printed book: date and G.M.T. (always UTC), position, ship's head (gyro, standard, steering), bearing (true, gyro, standard), object, error, variation, deviation, heel, remarks, observer. |
| Radar Log Book | A4 landscape (`reports/table.py`). Part I operational log: voyage no., date, watch, hours in use, area, weather and visibility, reasons (T, P, WS ... LH, listed in the page header), state of equipment; type of equipment in the page heading and total hours run at the foot. Part II log of targets (`RADAR_TARGET` entries): nature of target, range of echo, sea state, weather, performance monitor reading. The parts never share a page. |
| GMDSS Radio Log Book | A4 landscape, Turkish and English headers: date and time, station called, calling station, events and notes, frequency or channel, operator. The header shows the MMSI (`PELORUS_MMSI`). Particulars of ship, qualified personnel and the equipment test annex are not printed: they are not in the chain. |

- **On record only when signed.** Each entry prints at its last signed
  revision. Pending, approved-but-unsigned and dismissed drafts are not
  printed; the page header counts them. A correction still waiting for its
  signature leaves the line as signed, with a note.
- **Amendments.** A value replaced by a signed correction prints struck
  through and legible, then the new value with a marker; the footnote under
  the line gives who, when, the revision and the reason. Office corrections
  print as office notes, apart from the ship record.
- **Sources.** Values filled from NMEA, Signal K, a voice note or a checklist
  carry a tag (`[N]`, `[SK]`, `[V]`, `[CL]`); the legend is in the footer.
- **Signature blocks.** Deck log: officers of the watch per 4-hour watch and
  the master, at the foot of every page. Engine log: engineers of the watch,
  then the chief engineer's and master's lines. ORB, Cargo, Garbage and BWRB:
  officers who signed on the page and the master's signature line, as the
  forms ask for each completed page. ORB Part II, BWRB and Garbage word the
  foot as their printed books do; Garbage prints landscape with record
  numbers, exceptions columns and a comments line per record.
- **Master's countersignature.** When the master countersigned a day's page
  (`PageCountersigned`, in the export's `tz`), the master's line prints the
  electronic countersignature: name, rank, time and SHA-256. If the page
  changed after it was countersigned (a correction, a later entry, a draft
  still open), it prints "NOT VALID" with the old hash and keeps the blank
  line. A day without one keeps the blank line for ink.
- **Page seal.** Every page carries a SHA-256 seal over the request, the chain
  point (event sequence and hash), the draft counts, the page number and
  count, the lines on the page, the countersignatures of the days on the page
  (when there are any) and the previous page's seal. The PDF metadata
  lists all seals.
- **Verification QR.** Each page's QR code links to the office mirror with
  the book, period, chain point, page and seal. `verify_page` rebuilds the
  pages from a copy of the ship chain (`OfficeVessel.iter_ship_events()`) at
  that chain point and compares; later events do not change an old export.
  Pages are split from the chain alone (not the vessel particulars), so the
  office needs nothing else to rebuild them.
- **Public verification page.** `GET /v1/vessels/{imo}/reports/verify` on the
  office app needs no token, because an inspector scanning a page has none.
  It answers only *match*, *no match* or *unverifiable* (office copy of the
  chain fails its hash check, or has not reached the printed chain point),
  with the vessel's IMO number, book, period and page. It never shows
  entries, names or positions. HTML for a phone, JSON otherwise; rate
  limited per client and overall (`RateLimiter`, default 20 and 120 a
  minute). Behind a reverse proxy, limit there too.
- **Download on board.** Always mounted on the ship app. The bridge uses
  `POST /v1/reports/{book}.pdf` with `{officer_id, pin, from, to, tz}`: any
  active crew member's PIN, so an operator never types a station token.
  `GET /v1/reports/{book}.pdf?from=&to=&tz=` stays behind the station token for
  scripts. The header comes from the vessel profile (below); without
  `PELORUS_VERIFY_URL` the QR code points at `https://office.invalid/pelorus`
  and reads "unverifiable" until the office address is set.
- A broken hash chain is never exported (`ChainError`).
- Times print in UTC or in ship's time (`utc_offset_min`), which also sets
  the day boundary.

## Vessel profile and manual position

- `GET/PUT /v1/vessel`: name, flag, type, call sign, port of registry, MMSI and
  ship's time, edited on the bridge (Settings) with the master's PIN. The
  environment (`PELORUS_VESSEL_NAME`, `PELORUS_FLAG`, `PELORUS_VESSEL_TYPE`,
  `PELORUS_CALL_SIGN`, `PELORUS_PORT_OF_REGISTRY`, `PELORUS_MMSI`,
  `PELORUS_UTC_OFFSET_MIN`) only gives the defaults; saved values win. The IMO
  number is the chain's identity and is never edited.
- `GET/PUT/DELETE /v1/nav/manual`: with no NMEA feed an officer types the
  position, course and speed. For 3 hours they stand in for the feed, marked
  `manual://<officer>` in the snapshot (so a draft shows its source). A working
  feed always wins.

## Licence and read-only mode

`license_validator.py` checks an offline `license.key`: JSON payload (`imo`, `hardware_id`, `not_before`,
`expires_at`, `issued_to`, optional `grace_days`) signed RSASSA-PSS / SHA-256 with an RSA key of at least 2048
bits. The public key is embedded as `pelorus_core/license_public_key.pem`; the private key is never in the repo.
`tools/issue_license.py keygen|issue` makes the key pair and the licences (run it on the licensor's machine; it
refuses to write the private key inside a git work tree). `hardware_id` = SHA-256 of machine-id, board serial and
primary physical NIC address (`python -m pelorus_core.license_validator hwid`).

States: `active`, `expiring` (30 days or fewer left), `grace` (past `expires_at`, `grace_days` default 14, set in
the signed payload), `read_only` (no or bad licence, wrong IMO or machine, not yet valid, past grace). Only the first
three accept new records. Setting the clock back does not revive an expired licence: the newest time ever seen (a
small state file (checksummed, not secret) next to the database, and the newest chain event) is a floor for "now", and the status says
`clock_rollback`.

Read-only mode (`license_api.py`): `POST`/`PUT`/`PATCH`/`DELETE` answer `403 {"detail": {"error":
"license_read_only", ...}}`, except the validation preview and crew administration. Every `GET`, the history and the
inspector PDF download stay open; PDFs get an "UNLICENSED COPY" watermark (never part of a page seal). Nothing is
deleted. `GET /v1/license` feeds the bridge banner. Office sync and the office server are not affected.

## Software update

`update_manifest.py`, `updater.py`, `update_api.py`; operator view in `deploy/README.md` ("Software update").

- The vendor signs a release manifest (version, notes, backend and frontend images **pinned by digest**) with
  `tools/sign_release.py` (RSASSA-PSS/SHA-256, own key pair, public key `pelorus_core/update_public_key.pem`) and
  publishes it at `PELORUS_UPDATE_URL`. No public key in the build means no update is trusted.
- The `updater` service (the only holder of the Docker socket, behind `PELORUS_UPDATER_TOKEN`, internal network)
  verifies the signature itself, refuses a downgrade or a release whose `min_from` is newer than what is installed,
  pulls, restarts `backend` and `frontend`, waits for `/health`, and restores the previous images if it does not come up.
  Version and pins live in `deploy/.update.env`.
- Ship server routes: `GET /v1/system/update`, `POST /v1/system/update/check` (any crew), `POST /v1/system/update/apply`
  (Master PIN; 409 if nothing newer; a database backup goes to `backups/` first, last five kept). Open to unlicensed copies.
- Development only: `PELORUS_ENV=development` with `PELORUS_UPDATE_ALLOW_UNSIGNED=true` accepts an unsigned manifest.
- Not covered: updating the updater and Caddy themselves (rebuild them), and an offline (file) update path.

## Tank ROB / soundings

`tank_soundings.py`: the ROB of the HFO, MDO, diesel oil, fresh water and ballast tanks. The tanks (name, product,
capacity, optional sounding table and density, optional low/critical thresholds in m3, optional product reserves) are
described in a JSON file, `PELORUS_ROB_TANKS` (see `examples/rob-tanks.example.json`; the figures there are made up).
An officer records a sounding (the volume comes from the tank's table by linear interpolation) or types the volume.
A reading is a `TankSounded` event on the chain: never edited, a wrong one is superseded by a new reading. The
overview (`GET /v1/tank-soundings`) gives each tank's latest reading, the change against the reading before it (used
or gained, over how many hours), product totals and alerts: `low` / `critical_low` (tank or product total at or under
its threshold), `unexplained_gain` (a rise on a daily reading), `stale_reading` (not sounded for `stale_after_hours`).
`POST /v1/tank-soundings` takes an `officer_id` like approve (no PIN); a volume above capacity, a sounding outside the
table, a future time or giving both sounding and volume answer 422. Thresholds are an aid, not a bunker plan.

`tasks_router.py` / `tasks_service.py` / `tasks_models.py`: the bridge's smart to-do and the engine statusboard. Neither stores
a record of its own. `GET /v1/todos` derives reminders from a schedule (ship's time) and the event log: a rule says when
something is due, a matching non-dismissed draft since then closes it. Defaults: daily GMDSS test 09:00, hourly position,
deck and engine watch handover every 4 h, "End of sea passage" at the ETA of the voyage plan's next port (typed by hand),
and "Tank soundings" while a tank is stale. They are the ship's working defaults, not regulatory intervals. The master
changes times or switches rules off with `PUT /v1/todos/schedule` (PIN; what a rule opens cannot be changed);
`DELETE` resets. `GET /v1/statusboard` gives running hours (engine log `ME_OPS` / `AE_OPS`, with the change since the
reading before and the state of the log line), fuel consumption per 24 h (between the last two daily soundings of a fuel
tank, never across bunkering or a transfer) and tank levels. A figure nobody entered is absent, never estimated.

## Smart hub and live carbon wallet

`GET /v1/hub` returns the three or four log actions that fit the ship's state: the newest non-dismissed deck
`VESSEL_STATUS` (At sea, At anchor, Alongside, Drifting, Canal) and an open `BUNKER_OPS` ("Bunkering commenced"
without a later "completed"). The bridge shows them as "Suggested workflows". The list is Pelorus's own selection,
not a regulation; a tap only opens a pending draft or a screen, nothing is approved or signed. With no status line
the hub asks for one.

`GET /v1/emissions/live-wallet` is an internal estimate: fuel burned per 24 h (last two daily tank soundings,
bunker and transfer readings left out, tank density needed for tonnes) times the IMO default carbon factor (HFO 3.114,
MDO/diesel 3.206 t CO2 per t fuel). The daily budget is entered by the Master (`PUT /v1/emissions/quota`, Master PIN;
`daily_quota_t_co2: null` clears it); without one the wallet says "no quota". Levels: `no_data`, `no_quota`, `ok`,
`warn` (80 %), `over` (100 %). It is not a DCS, MRV, CII or ETS report and never claims compliance. The budget is not
synced to the office yet.

## Not yet built

- Per-officer key signatures (`Signature.method`/`key_id` reserved).
- Tank names checked against the IOPP certificate (manual entry for now).
- A PDF layout for Annex VI entries.
- Check of the Cargo Record Book against the MEPC.118(52) and MEPC.315(74)
  text (it follows a printed book). ORB Part II and BWRB items were checked
  against printed books, not against the resolution text.

The design follows the electronic record principles in MEPC.312(74). Type
approval and flag acceptance are applied for after the ship system is stable.

© 2026 Pelorus. All rights reserved.
