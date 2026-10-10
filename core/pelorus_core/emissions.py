"""Live carbon wallet: an internal CO2 estimate of the ship's fuel use against a daily budget.

CO2 = fuel mass x carbon factor Cf. The fuel mass is the consumption the tank soundings show (the same figure as the
engine statusboard: the last two daily soundings of each fuel tank, scaled to 24 h, never across bunkering or a
transfer). The budget is a number the master types in; without one the wallet says "Quota not set".

This is an internal planning estimate. It is not an IMO DCS / EU MRV / EU ETS report and says nothing about CII or
any compliance. The factors are the IMO default carbon factors (MEPC.308(73)) for HFO and for MDO/MGO; change them
here if the company uses others.

- ``GET /v1/emissions/live-wallet``: used (last 24 h rate), budget, percent, breakdown, level
- ``PUT /v1/emissions/quota``: the master's PIN; ``daily_quota_t_co2`` null clears the budget
"""

# No `from __future__ import annotations`: FastAPI reads the annotations at runtime.

import json
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from .events import TankProduct
from .tasks_service import StatusboardService

SETTING_KEY = "carbon_quota"
LABEL = "Internal estimate"
BASIS = (
    "Fuel from the last two daily tank soundings, scaled to 24 h, times the IMO default carbon factor. "
    "Not a DCS, MRV or ETS report."
)
CF: dict[TankProduct, float] = {
    TankProduct.HFO: 3.114,
    TankProduct.MDO: 3.206,
    TankProduct.DIESEL_OIL: 3.206,
}
WARN_AT_PERCENT = 80.0

WalletLevel = Literal["no_quota", "no_data", "ok", "warn", "over"]


class WalletProduct(BaseModel):
    product: TankProduct
    fuel_t_per_24h: float
    cf: float
    co2_t_per_24h: float


class Wallet(BaseModel):
    label: str = LABEL
    basis: str = BASIS
    generated_at: datetime
    quota_t_co2_per_day: float | None
    used_t_co2_24h: float | None
    percent: float | None
    remaining_t_co2: float | None
    level: WalletLevel
    products: list[WalletProduct]
    notes: list[str]
    quota_set_by: str | None = None
    quota_set_at: datetime | None = None


class QuotaBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    officer_id: str = Field(min_length=1)
    pin: str = Field(min_length=4, max_length=6)
    daily_quota_t_co2: float | None = Field(default=None, gt=0, le=100000)


class WalletService:
    def __init__(self, board: StatusboardService, profile: Any) -> None:
        self.board = board
        self.profile = profile

    def quota(self) -> tuple[float | None, str | None, datetime | None]:
        raw = self.profile.read_setting(SETTING_KEY)
        if raw is None:
            return None, None, None
        value = json.loads(raw).get("daily_quota_t_co2")
        meta = self.profile.read_setting_meta(SETTING_KEY)
        return value, (meta[1] if meta else None), (datetime.fromisoformat(meta[0]) if meta else None)

    def set_quota(self, value: float | None, officer_name: str) -> None:
        self.profile.write_setting(SETTING_KEY, json.dumps({"daily_quota_t_co2": value}), officer_name)

    def wallet(self) -> Wallet:
        fuel, note = self.board.fuel_use()
        quota, by, at = self.quota()
        products: list[WalletProduct] = []
        notes = [note] if note else []
        for f in fuel:
            if f.per_24h_t is None:
                notes.append(f"{f.product.value.upper()}: no density, so no tonnes and no CO2 figure.")
                continue
            cf = CF[f.product]
            products.append(
                WalletProduct(
                    product=f.product, fuel_t_per_24h=f.per_24h_t, cf=cf, co2_t_per_24h=round(f.per_24h_t * cf, 2)
                )
            )
        used = round(sum(p.co2_t_per_24h for p in products), 2) if products else None
        percent = round(used / quota * 100, 1) if used is not None and quota else None
        level: WalletLevel = (
            "no_data"
            if used is None
            else "no_quota"
            if not quota
            else "over"
            if percent >= 100
            else "warn"
            if percent >= WARN_AT_PERCENT
            else "ok"  # type: ignore[operator]
        )
        return Wallet(
            generated_at=self.board.clock(),
            quota_t_co2_per_day=quota,
            used_t_co2_24h=used,
            percent=percent,
            remaining_t_co2=round(quota - used, 2) if quota and used is not None else None,
            level=level,
            products=products,
            notes=notes,
            quota_set_by=by,
            quota_set_at=at,
        )


def create_router(service: WalletService, auth: Any) -> Any:
    from fastapi import APIRouter

    from pelorus_core.auth.api import _guard

    router = APIRouter(prefix="/v1/emissions", tags=["emissions"])

    @router.get("/live-wallet", response_model=Wallet)
    def live_wallet() -> Wallet:
        return service.wallet()

    @router.put("/quota", response_model=Wallet)
    def put_quota(body: QuotaBody) -> Wallet:
        member = _guard(lambda: auth.verify_master(body.officer_id, body.pin))
        service.set_quota(body.daily_quota_t_co2, member.name)
        return service.wallet()

    return router
