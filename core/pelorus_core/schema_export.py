"""Write the JSON Schema files in ``core/schemas`` from the Pydantic models.

python -m pelorus_core.schema_export            # write
python -m pelorus_core.schema_export --check    # fail if files are stale
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

from pydantic import BaseModel

from .bridge import BridgeConfig
from .checklist import ChecklistTemplate
from .events import EventEnvelope
from .marpol import EntryTemplate
from .models import CorrectionEvent, LogEntry, Signature

SCHEMAS: dict[str, type[BaseModel]] = {
    "log-entry": LogEntry,
    "signature": Signature,
    "correction-event": CorrectionEvent,
    "event-envelope": EventEnvelope,
    "checklist-template": ChecklistTemplate,
    "entry-template": EntryTemplate,
    "engine-deck-bridge": BridgeConfig,
}

SCHEMA_DIR = Path(__file__).resolve().parent.parent / "schemas"


def render(model: type[BaseModel], name: str) -> str:
    schema = {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        "$id": f"https://esoramaritime.com/pelorus/schemas/{name}.schema.json",
        **model.model_json_schema(mode="validation"),
    }
    return json.dumps(schema, indent=2, ensure_ascii=False) + "\n"


def main(argv: list[str]) -> int:
    check = "--check" in argv
    stale = []
    SCHEMA_DIR.mkdir(exist_ok=True)
    for name, model in SCHEMAS.items():
        path = SCHEMA_DIR / f"{name}.schema.json"
        text = render(model, name)
        if check:
            if not path.exists() or path.read_text() != text:
                stale.append(path.name)
        else:
            path.write_text(text)
    if stale:
        print("stale schemas: " + ", ".join(stale), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
