"""Rebuild a ship's event log from the office mirror, after the ship's own database was lost.

    python -m pelorus_core.restore            (reads the same PELORUS_* variables as the ship server)

The office keeps every ship event it received (``sync.office``). This pulls that chain, checks it link by link
and writes it into a NEW, empty ship database. It refuses a database that already holds events, and never
touches an existing file's records. What comes back is the log: entries, signatures, countersignatures, orders,
office corrections. What does not: events the ship wrote after its last sync (the office never saw them), the
crew table and PINs, and the saved ship settings. Crew accounts are made again (the Master on the bridge, the
rest from the office) and the settings entered again.

Stop the ship server before running it, point it at the new empty ``PELORUS_DB``, and start the server after.
"""

from __future__ import annotations

import os
import sys
from collections.abc import Mapping
from typing import Any

from .events import EventEnvelope
from .hashing import ChainError
from .store import SqliteEventStore
from .sync.protocol import MAX_BATCH, ChainHead, verify_segment


class RestoreError(Exception):
    pass


def restore_from_office(store: SqliteEventStore, http: Any, imo: str, token: str) -> ChainHead:
    """Pull the whole mirrored chain through ``http`` (an httpx client on the office) into an empty ``store``."""
    if store.head()[0]:
        raise RestoreError("this ship database already holds events; restore needs a new, empty one")
    prefix = f"/v1/vessels/{imo}"
    auth = {"Authorization": f"Bearer {token}"}
    head = ChainHead.genesis()
    events: list[EventEnvelope] = []
    while True:
        resp = http.get(f"{prefix}/ship-chain", params={"after": head.sequence, "limit": MAX_BATCH}, headers=auth)
        if resp.status_code != 200:
            raise RestoreError(f"office refused the chain request: {resp.status_code} {resp.text}")
        page = [EventEnvelope.model_validate(e) for e in resp.json()]
        if not page:
            break
        try:
            head = verify_segment(page, head)
        except ChainError as e:
            raise RestoreError(f"the office copy of the chain is broken: {e}") from e
        events.extend(page)
    resp = http.get(f"{prefix}/ship-chain/head", headers=auth)
    office_head = ChainHead.model_validate(resp.json()) if resp.status_code == 200 else None
    if office_head is not None and office_head != head:
        raise RestoreError(f"office reports head {office_head.sequence} but the chain read ends at {head.sequence}")
    if any(e.vessel_imo != imo for e in events):
        raise RestoreError(f"the chain holds events of another vessel than {imo}")
    store.restore(events)
    return head


def main(env: Mapping[str, str] | None = None) -> int:
    import httpx

    env = os.environ if env is None else env
    missing = [
        k
        for k in ("PELORUS_DB", "PELORUS_OFFICE_URL", "PELORUS_OFFICE_SYNC_TOKEN", "PELORUS_VESSEL_IMO")
        if not env.get(k)
    ]
    if missing:
        print(f"missing: {', '.join(missing)}", file=sys.stderr)
        return 2
    store = SqliteEventStore(env["PELORUS_DB"])
    try:
        with httpx.Client(base_url=env["PELORUS_OFFICE_URL"].rstrip("/"), timeout=30.0) as http:
            head = restore_from_office(store, http, env["PELORUS_VESSEL_IMO"], env["PELORUS_OFFICE_SYNC_TOKEN"])
    except (RestoreError, httpx.HTTPError) as e:
        print(f"restore failed: {e}", file=sys.stderr)
        return 1
    finally:
        store.close()
    print(f"restored {head.sequence} events, head {head.hash[:12]}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
