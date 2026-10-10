"""To-do reminders and the engine statusboard, both read from the event log and never written back.

A to-do is a reminder rule plus the log: the rule says when something is due (ship's time), the log says whether
a matching draft already exists since then. Opening the draft is the officer's tap on the bridge; the draft is
PENDING and still needs approval and the PIN signature, like any other. The master changes the times, not what a
rule opens (``PUT /v1/todos/schedule``, PIN).

Defaults (the master adjusts them; none is a regulatory interval):

- Daily GMDSS test, 09:00
- Hourly position, every hour (turn it off in port)
- Deck and engine room watch handover, every 4 hours from 00:00
- Tank soundings, when a configured tank has not been sounded for the stale-reading period
- End of sea passage, at the ETA of the next port of the voyage plan (the plan's ETAs are typed in by hand)
"""

import json
from collections.abc import Callable
from datetime import UTC, datetime, timedelta

from .events import SoundingReason, TankProduct
from .logbook import Logbook
from .models import Book
from .projection import EntryState, EntryStatus
from .tank_soundings import RobOverview, TankSoundingService
from .tasks_models import (
    EngineHours,
    FuelProduct,
    FuelTankUse,
    ReminderMatch,
    ReminderRule,
    RuleOverride,
    ScheduleView,
    Statusboard,
    TankLevel,
    TodoAction,
    TodoItem,
    TodoList,
)
from .voyage import VoyageService

SETTING_KEY = "todo_schedule"
TODO_WINDOW = 800  # events looked at for 'was it done'
HOURS_WINDOW = 5000  # events looked at for the engine counters
FUELS = (TankProduct.HFO, TankProduct.MDO, TankProduct.DIESEL_OIL)

DEFAULT_RULES: tuple[ReminderRule, ...] = (
    ReminderRule(
        rule_id="gmdss_daily",
        label="Daily GMDSS test",
        detail="Radio test or check, GMDSS log",
        times=("09:00",),
        lead_min=15,
        grace_min=120,
        match=ReminderMatch(book=Book.GMDSS, entry_code="GMDSS_TEST", field="test", equals="Daily test"),
        action=TodoAction(kind="form", book=Book.GMDSS, entry_code="GMDSS_TEST", defaults={"test": "Daily test"}),
    ),
    ReminderRule(
        rule_id="hourly_position",
        label="Hourly position",
        detail="Position and weather, deck log (turn off in port)",
        every_hours=1,
        lead_min=5,
        grace_min=15,
        match=ReminderMatch(book=Book.DECK, entry_code="HOURLY_POS"),
        action=TodoAction(kind="form", book=Book.DECK, entry_code="HOURLY_POS"),
    ),
    ReminderRule(
        rule_id="watch_handover_deck",
        label="Watch handover",
        detail="Deck log",
        times=("00:00", "04:00", "08:00", "12:00", "16:00", "20:00"),
        lead_min=15,
        grace_min=30,
        match=ReminderMatch(book=Book.DECK, entry_code="WATCH_HANDOVER"),
        action=TodoAction(kind="form", book=Book.DECK, entry_code="WATCH_HANDOVER"),
    ),
    ReminderRule(
        rule_id="watch_handover_engine",
        label="Engine room watch handover",
        detail="Engine log",
        times=("00:00", "04:00", "08:00", "12:00", "16:00", "20:00"),
        lead_min=15,
        grace_min=30,
        match=ReminderMatch(book=Book.ENGINE, entry_code="ER_WATCH_HANDOVER"),
        action=TodoAction(kind="form", book=Book.ENGINE, entry_code="ER_WATCH_HANDOVER"),
    ),
)
_RULE_IDS = {r.rule_id for r in DEFAULT_RULES}


class UnknownRule(ValueError):
    pass


def _hhmm(t: str) -> tuple[int, int]:
    return int(t[:2]), int(t[3:])


def merge_rules(overrides: list[RuleOverride]) -> list[ReminderRule]:
    by_id = {o.rule_id: o for o in overrides}
    unknown = set(by_id) - _RULE_IDS
    if unknown:
        raise UnknownRule(f"no reminder rule {sorted(unknown)[0]}")
    out = []
    for r in DEFAULT_RULES:
        o = by_id.get(r.rule_id)
        if o is None:
            out.append(r)
            continue
        data = r.model_dump()
        data["enabled"] = o.enabled
        if o.times or o.every_hours is not None:
            data["times"] = o.times
            data["every_hours"] = o.every_hours
        if o.grace_min is not None:
            data["grace_min"] = o.grace_min
        out.append(ReminderRule.model_validate(data))
    return out


def recent_entries(logbook: Logbook, window: int) -> list[EntryState]:
    """Entries created in the last ``window`` events, as they stand now. Bounded, so a long-running ship stays quick."""
    seq, _ = logbook.store.head()
    ids = []
    seen = set()
    for env in logbook.store.read_all(after_sequence=max(0, seq - window)):
        if getattr(env.payload, "event_type", None) == "LogCreated" and env.stream_id not in seen:
            seen.add(env.stream_id)
            ids.append(env.stream_id)
    return [logbook.state(i) for i in ids]


def _live(states: list[EntryState]) -> list[EntryState]:
    return [s for s in states if s.status is not EntryStatus.DISMISSED]


def _matches(s: EntryState, m: ReminderMatch) -> bool:
    e = s.current
    if e.book is not m.book or e.entry_code != m.entry_code:
        return False
    if m.field is None:
        return True
    fv = e.fields.get(m.field)
    return fv is not None and str(fv.value) == m.equals


class TodoService:
    def __init__(
        self,
        logbook: Logbook,
        profile: object,
        voyage: VoyageService,
        tanks: TankSoundingService,
    ) -> None:
        self.logbook = logbook
        self.profile = profile
        self.voyage = voyage
        self.tanks = tanks

    # --- schedule ------------------------------------------------------------------------------------

    def schedule(self) -> ScheduleView:
        raw = self.profile.read_setting(SETTING_KEY)  # type: ignore[attr-defined]
        if raw is None:
            return ScheduleView(rules=list(DEFAULT_RULES), customised=False)
        meta = self.profile.read_setting_meta(SETTING_KEY)  # type: ignore[attr-defined]
        overrides = [RuleOverride.model_validate(o) for o in json.loads(raw)]
        return ScheduleView(
            rules=merge_rules(overrides),
            customised=True,
            updated_at=datetime.fromisoformat(meta[0]) if meta else None,
            updated_by=meta[1] if meta else None,
        )

    def save_schedule(self, overrides: list[RuleOverride], officer_name: str) -> ScheduleView:
        merge_rules(overrides)  # validates ids and times before anything is saved
        self.profile.write_setting(  # type: ignore[attr-defined]
            SETTING_KEY, json.dumps([o.model_dump(mode="json") for o in overrides]), officer_name
        )
        return self.schedule()

    def reset_schedule(self, officer_name: str) -> ScheduleView:
        return self.save_schedule([], officer_name)

    # --- to-do list ----------------------------------------------------------------------------------

    def _offset(self) -> int:
        return int(self.profile.profile().ship_time_offset_min)  # type: ignore[attr-defined]

    def _occurrences(self, rule: ReminderRule, now: datetime, offset_min: int) -> list[datetime]:
        """Due times (UTC) of ``rule`` for yesterday, today and tomorrow in ship's time, oldest first."""
        offset = timedelta(minutes=offset_min)
        today = (now + offset).replace(hour=0, minute=0, second=0, microsecond=0)
        clock = [f"{h:02d}:00" for h in range(0, 24, rule.every_hours)] if rule.every_hours else list(rule.times)
        out = []
        for d in (-1, 0, 1):
            for t in clock:
                h, m = _hhmm(t)
                out.append(today + timedelta(days=d, hours=h, minutes=m) - offset)
        return sorted(out)

    def todos(self) -> TodoList:
        now = self.logbook.clock().astimezone(UTC)
        offset = self._offset()
        states = _live(recent_entries(self.logbook, TODO_WINDOW))
        items: list[TodoItem] = []
        for rule in self.schedule().rules:
            if rule.enabled:
                items.extend(self._rule_items(rule, now, offset, states))
        items.extend(self._eosp(now, states))
        items.extend(self._soundings(now))
        order = {"overdue": 0, "due": 1, "upcoming": 2, "done": 3}
        items.sort(key=lambda i: (order[i.state], i.due_at))
        return TodoList(generated_at=now, ship_time_offset_min=offset, items=items)

    def _rule_items(self, rule: ReminderRule, now: datetime, offset: int, states: list[EntryState]) -> list[TodoItem]:
        lead = timedelta(minutes=rule.lead_min)
        occ = self._occurrences(rule, now, offset)
        started = [o for o in occ if o - lead <= now]
        coming = [o for o in occ if o - lead > now]
        out: list[TodoItem] = []

        def item(due: datetime, state: str, done_at: datetime | None = None) -> TodoItem:
            return TodoItem(
                todo_id=f"{rule.rule_id}@{due.strftime('%Y%m%dT%H%MZ')}",
                rule_id=rule.rule_id,
                label=rule.label,
                detail=rule.detail,
                state=state,  # type: ignore[arg-type]
                due_at=due,
                done_at=done_at,
                source="schedule",
                book=rule.match.book,
                action=rule.action,
            )

        if started:
            cur = started[-1]
            hit = sorted(
                s.current.occurred_at for s in states if _matches(s, rule.match) and s.current.occurred_at >= cur - lead
            )
            if hit:
                if now - cur <= timedelta(hours=4):
                    out.append(item(cur, "done", hit[0]))
            else:
                late = now - cur > timedelta(minutes=rule.grace_min)
                out.append(item(cur, "overdue" if late else "due"))
        if coming:
            out.append(item(coming[0], "upcoming"))
        return out

    def _eosp(self, now: datetime, states: list[EntryState]) -> list[TodoItem]:
        view = self.voyage.view()
        step = view.next
        eta = (step.eta_at if step and step.eta_at else None) or (view.plan.eta_at if view.plan else None)
        if eta is None:
            return []
        eta = eta.astimezone(UTC)
        if eta - now > timedelta(hours=6) or now - eta > timedelta(hours=12):
            return []
        done = sorted(
            s.current.occurred_at
            for s in states
            if s.current.book is Book.DECK
            and s.current.entry_code == "EOSP"
            and s.current.occurred_at >= eta - timedelta(hours=6)
        )
        port = step.port if step else "destination"
        if done:
            state = "done"
        elif now >= eta + timedelta(minutes=30):
            state = "overdue"
        elif now >= eta - timedelta(minutes=30):
            state = "due"
        else:
            state = "upcoming"
        return [
            TodoItem(
                todo_id=f"eosp@{eta.strftime('%Y%m%dT%H%MZ')}",
                label="End of sea passage",
                detail=f"ETA {port} from the voyage plan (typed in by hand)",
                state=state,  # type: ignore[arg-type]
                due_at=eta,
                done_at=done[0] if done else None,
                source="voyage",
                book=Book.DECK,
                action=TodoAction(kind="quick_event", quick_event="END_OF_SEA_PASSAGE"),
            )
        ]

    def _soundings(self, now: datetime) -> list[TodoItem]:
        stale = [a for a in self.tanks.overview().alerts if a.code == "stale_reading" and a.tank_id]
        if not stale:
            return []
        return [
            TodoItem(
                todo_id=f"tank_soundings@{now.strftime('%Y%m%d')}",
                label="Tank soundings",
                detail=f"{len(stale)} tank{'s' if len(stale) != 1 else ''} not sounded in the stale-reading period",
                state="overdue",
                due_at=now,
                source="tanks",
                book=Book.ENGINE,
                action=TodoAction(kind="view", view="tanks"),
            )
        ]


# --- statusboard -----------------------------------------------------------------------------------------

_ENTRY_STATE = {
    EntryStatus.PENDING: "pending",
    EntryStatus.APPROVED: "approved",
    EntryStatus.SIGNED: "signed",
    EntryStatus.AMENDED: "amended",
}


class StatusboardService:
    def __init__(self, logbook: Logbook, tanks: TankSoundingService, clock: Callable[[], datetime]) -> None:
        self.logbook = logbook
        self.tanks = tanks
        self.clock = clock

    def board(self) -> Statusboard:
        overview = self.tanks.overview()
        fuel, note = self._fuel(overview)
        return Statusboard(
            generated_at=self.clock().astimezone(UTC),
            running_hours=self._hours(),
            fuel=fuel,
            fuel_note=note,
            tanks=[
                TankLevel(
                    tank_id=t.tank_id,
                    name=t.name,
                    product=t.product,
                    fill_percent=t.fill_percent,
                    rob_m3=t.latest.rob_m3 if t.latest else None,
                    capacity_m3=t.capacity_m3,
                    level=t.level,
                    age_hours=t.age_hours,
                )
                for t in overview.tanks
            ],
            alerts=[a.message for a in overview.alerts],
        )

    def _hours(self) -> list[EngineHours]:
        """Latest counter per engine from the engine log (ME_OPS, AE_OPS), with the change since the reading before."""
        series: dict[str, list[tuple[datetime, float, EntryState]]] = {}
        for s in _live(recent_entries(self.logbook, HOURS_WINDOW)):
            e = s.current
            if e.book is not Book.ENGINE:
                continue
            if e.entry_code == "ME_OPS":
                unit, key = "Main engine", "me_running_h"
            elif e.entry_code == "AE_OPS":
                gen = e.fields.get("generator")
                unit, key = " ".join(str(gen.value if gen else "").split()) or "Auxiliary engine", "ae_running_h"
            else:
                continue
            h = e.fields.get(key)
            if h is None or not isinstance(h.value, (int, float)) or isinstance(h.value, bool):
                continue
            series.setdefault(unit, []).append((e.occurred_at, float(h.value), s))
        out = []
        for unit, rows in sorted(series.items()):
            rows.sort(key=lambda r: r[0])
            at, hours, s = rows[-1]
            delta = over = per24 = None
            if len(rows) > 1:
                pat, ph, _ = rows[-2]
                over = round((at - pat).total_seconds() / 3600, 2)
                delta = round(hours - ph, 1)
                if over >= 1 and delta >= 0:
                    per24 = round(delta / over * 24, 1)
            out.append(
                EngineHours(
                    unit=unit,
                    hours=hours,
                    recorded_at=at,
                    entry_id=str(s.current.entry_id),
                    entry_state=_ENTRY_STATE[s.status],  # type: ignore[arg-type]
                    delta_h=delta,
                    over_h=over,
                    per_24h=per24,
                )
            )
        return out

    def fuel_use(self) -> tuple[list[FuelProduct], str | None]:
        """Fuel consumption per 24 h by product, and why a tank is left out; shared with the carbon wallet."""
        return self._fuel(self.tanks.overview())

    def _fuel(self, overview: RobOverview) -> tuple[list[FuelProduct], str | None]:
        """Consumption between the last two readings of each fuel tank. Only when the last one is a daily reading:
        after bunkering or a transfer the difference is not consumption."""
        by: dict[TankProduct, list[FuelTankUse]] = {}
        skipped = 0
        for t in overview.tanks:
            if t.product not in FUELS or t.latest is None or t.previous is None or t.change is None:
                continue
            if t.latest.reason is not SoundingReason.DAILY or t.change.gained_m3 > 0:
                skipped += 1
                continue
            hours = t.change.since_hours
            if hours <= 0:
                continue
            tonnes = (
                round(t.previous.rob_t - t.latest.rob_t, 2)
                if t.latest.rob_t is not None and t.previous.rob_t is not None
                else None
            )
            by.setdefault(t.product, []).append(
                FuelTankUse(
                    tank_id=t.tank_id,
                    name=t.name,
                    consumed_m3=t.change.consumed_m3,
                    consumed_t=max(tonnes, 0.0) if tonnes is not None else None,
                    since_hours=hours,
                )
            )
        out = []
        for product, rows in by.items():
            m3 = sum(r.consumed_m3 / r.since_hours * 24 for r in rows)
            ts = [r.consumed_t / r.since_hours * 24 for r in rows if r.consumed_t is not None]
            out.append(
                FuelProduct(
                    product=product,
                    tanks=rows,
                    per_24h_m3=round(m3, 2),
                    per_24h_t=round(sum(ts), 2) if len(ts) == len(rows) else None,
                )
            )
        note = (
            f"{skipped} fuel tank{'s' if skipped != 1 else ''} left out: the last reading was after bunkering "
            "or a transfer, or the tank rose."
            if skipped
            else None
        )
        return out, note
