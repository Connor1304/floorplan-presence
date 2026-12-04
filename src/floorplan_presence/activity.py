"""Remembers what happened: zone and room comings and goings, time spent in
each zone today, and a heatmap of where people spend their time."""

from __future__ import annotations

import json
import logging
import time
from collections import deque
from dataclasses import asdict, dataclass, field
from datetime import date, datetime
from pathlib import Path

from .geometry import point_in_polygon
from .models import Floorplan, Point

log = logging.getLogger(__name__)

CELL = 0.25  # heatmap cell size in metres


@dataclass
class Event:
    t: float  # unix time
    kind: str  # "zone" or "room"
    item_id: str
    name: str
    entered: bool
    stayed_s: float | None = None  # on leaving: how long they were there


@dataclass
class Presence:
    occupied: bool = False
    since: float = field(default_factory=time.time)


class Activity:
    def __init__(self, data_dir: Path | None = None, max_events: int = 500) -> None:
        self.path = data_dir / "activity.json" if data_dir else None
        self.events: deque[Event] = deque(maxlen=max_events)
        self.zone_seconds: dict[str, float] = {}  # today only
        self.day = date.today().isoformat()
        self.heat: dict[tuple[int, int], float] = {}  # cell -> person-seconds
        self.rooms: dict[str, Presence] = {}
        self.zones: dict[str, Presence] = {}
        self._last_t: float | None = None
        self._last_save = 0.0
        self.load()

    # ---- recording ----

    def update(self, plan: Floorplan, people: list[Point], occupied_zones: set[str], now: float | None = None) -> None:
        now = time.time() if now is None else now
        dt = 0.0 if self._last_t is None else min(now - self._last_t, 2.0)
        self._last_t = now
        self._roll_day(now)

        for z in plan.zones:
            self._track(self.zones, "zone", z.id, z.name, z.id in occupied_zones, now)
            if z.id in occupied_zones:
                self.zone_seconds[z.id] = self.zone_seconds.get(z.id, 0.0) + dt
        for r in plan.rooms:
            inside = any(point_in_polygon(p, r.points) for p in people)
            self._track(self.rooms, "room", r.id, r.name, inside, now)
        for p in people:
            cell = (int(p[0] // CELL), int(p[1] // CELL))
            self.heat[cell] = self.heat.get(cell, 0.0) + dt

        for store, items in ((self.zones, plan.zones), (self.rooms, plan.rooms)):
            for gone in set(store) - {i.id for i in items}:
                del store[gone]

        if self.path and now - self._last_save > 60:
            self.save()
            self._last_save = now

    def _track(self, store: dict[str, Presence], kind: str, item_id: str, name: str, occupied: bool, now: float) -> None:
        st = store.get(item_id)
        if st is None:
            store[item_id] = Presence(occupied, now)
            return
        if st.occupied != occupied:
            stayed = now - st.since if not occupied else None
            self.events.append(Event(now, kind, item_id, name, occupied, stayed))
            st.occupied, st.since = occupied, now

    def _roll_day(self, now: float) -> None:
        today = datetime.fromtimestamp(now).date().isoformat()
        if today != self.day:
            self.day = today
            self.zone_seconds = {}

    # ---- reading ----

    def today(self, now: float | None = None) -> list[Event]:
        now = time.time() if now is None else now
        start = datetime.fromtimestamp(now).replace(hour=0, minute=0, second=0, microsecond=0).timestamp()
        return [e for e in self.events if e.t >= start]

    def clear_heat(self) -> None:
        self.heat = {}

    # ---- saving ----

    def save(self) -> None:
        if not self.path:
            return
        data = {
            "day": self.day,
            "zone_seconds": self.zone_seconds,
            "events": [asdict(e) for e in self.events],
            "heat": [[x, y, round(v, 1)] for (x, y), v in self.heat.items()],
        }
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(data))
        tmp.replace(self.path)

    def load(self) -> None:
        if not self.path or not self.path.exists():
            return
        try:
            data = json.loads(self.path.read_text())
            self.events.extend(Event(**e) for e in data.get("events", []))
            if data.get("day") == self.day:
                self.zone_seconds = {k: float(v) for k, v in data.get("zone_seconds", {}).items()}
            self.heat = {(int(x), int(y)): float(v) for x, y, v in data.get("heat", [])}
        except (ValueError, TypeError, KeyError) as e:
            log.warning("Couldn't read activity history: %s", e)
