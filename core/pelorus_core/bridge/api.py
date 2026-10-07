"""HTTP endpoints of the engine-deck bridge, as a FastAPI router.

The ship app mounts it next to the other routers and adds its own auth::

    app.include_router(create_router(bridge), dependencies=[Depends(require_officer)])

Approving and signing the drafts goes through the logbook endpoints like any
other Pending Entry; this router only shows what the bridge did and lets the
UI run a pass right after an engine line is approved.
"""

# No `from __future__ import annotations` here: FastAPI reads the route
# annotations at runtime.

from fastapi import APIRouter

from ..projection import EntryStatus
from .listener import BridgedDraft, BridgeIssue, BridgeResult, EngineDeckBridge
from .rules import BridgeConfig


def create_router(bridge: EngineDeckBridge) -> APIRouter:
    router = APIRouter(prefix="/engine-deck", tags=["engine-deck bridge"])

    @router.get("/config")
    def config() -> BridgeConfig:
        """Rules (which engine line drafts which book line) and the tank register."""
        return bridge.config

    @router.post("/process")
    def process() -> BridgeResult:
        """Run one pass now: draft from every engine approval since the last pass."""
        return bridge.process()

    @router.get("/drafts")
    def drafts(status: EntryStatus | None = None, stale: bool | None = None) -> list[BridgedDraft]:
        """Lines the bridge drafted. ``stale=true``: the engine line was corrected since."""
        return [
            d for d in bridge.drafts() if (status is None or d.status is status) and (stale is None or d.stale is stale)
        ]

    @router.get("/issues")
    def issues() -> list[BridgeIssue]:
        """Values the bridge could not carry, with the reason, since this process started."""
        return list(bridge.issues)

    return router
