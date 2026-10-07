# Pelorus core (Phase 1)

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

## Not in Phase 1

- Per-officer key signatures (`Signature.method`/`key_id` reserved).
- Inspector PDF with SHA-256 seal and verification QR, and the master's page countersignature.
- MARPOL code tables (ORB codes A–I, Garbage categories, BWRB codes) as entry templates.

The design follows the electronic record principles in MEPC.312(74). Type
approval and flag acceptance are applied for after the ship system is stable.

© 2026 Pelorus. All rights reserved.
