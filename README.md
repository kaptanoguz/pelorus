# Pelorus

Offline deck and engine logbook for commercial merchant ships. Drafted on the bridge or in the engine room, signed before it is official, verified by an automated rules engine, and synced to the office when the link returns.

Written from the bridge. At sea since 2002, master mariner since 2018.

## What this is

A robust ship-and-office logbook system built for merchant vessels:
* **Digital & Manual Workflows:** Supports NMEA/Signal K sensor feeds, voice notes, and a fully dynamic manual entry form system for both deck and engine operations.
* **Proactive Rule Engine (Validation Engine):** Automatically validates entries (e.g., chronological checks, MARPOL ECA sulfur limits, anchoring shackle/depth requirements) before an officer can sign, protecting the vessel from PSC detentions.
* **Multi-Book Architecture:** Deck log, engine log, Oil Record Books (ORB I/II), Cargo Record Book (CRB), Garbage, and Ballast Water Record Books (BWRB).
* **Cryptographic Integrity & Countersignatures:** Page-by-page PDF generation matching physical book layouts, sealed with SHA-256 hash chains, QR codes, and officer/master/chief engineer electronic countersignatures.
* **Asynchronous Office Sync:** Local-first architecture ensuring the ship works seamlessly offline. Fleet dashboards and missing watch alerts keep the office updated without allowing them to overwrite signed ship records.

## What it is not

Not a yacht log. Not a fleet-performance or voyage-optimisation suite. 

Type approvals and flag acceptances are applied for only after the ship system has proven stable on board. The design strictly follows the electronic record principles of IMO resolution MEPC.312(74). Until class approval is finalized, the paper book remains the official governing record where required.

A voice note, sensor feed, or typed input only opens a draft. It never becomes the official record until the responsible officer or engineer has read and signed it.

## Status

Private repository. Product code is not licensed for reuse.

## Checks

One workflow, `.github/workflows/ci.yml`, runs on every pull request: `pytest` and `ruff` for `core/` (separate jobs), and the tests plus the type-checked build for `bridge/` and `office/`.
