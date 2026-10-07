"""Engine-deck bridge: approved engine log figures become Pending Entries in
the deck log and the Oil Record Book, so nobody types the same number twice.

Like the NMEA feed, it only fills drafts. The source is on every value, and
nothing joins a book until its officer approves and signs it.

This is the ``pelorus_core.bridge`` package; the bridge UI in the repository's
``bridge/`` directory is a separate thing. The HTTP router is in
``pelorus_core.bridge.api`` (needs FastAPI).
"""

from .listener import BRIDGE_ACTOR, BridgedDraft, BridgeIssue, BridgeResult, EngineDeckBridge
from .rules import (
    DEFAULT_RULES,
    NOON_FIELDS,
    BridgeConfig,
    BridgeRule,
    CopyRule,
    Derivation,
    DraftLine,
    FieldMap,
    InventoryRule,
    Tank,
    TankKind,
    TankRegister,
    derive,
    draft_id,
)

__all__ = [
    "BRIDGE_ACTOR",
    "DEFAULT_RULES",
    "NOON_FIELDS",
    "BridgeConfig",
    "BridgeIssue",
    "BridgeResult",
    "BridgeRule",
    "BridgedDraft",
    "CopyRule",
    "Derivation",
    "DraftLine",
    "EngineDeckBridge",
    "FieldMap",
    "InventoryRule",
    "Tank",
    "TankKind",
    "TankRegister",
    "derive",
    "draft_id",
]
