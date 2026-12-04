"""Works out which zones are occupied from people's positions on the plan."""

from __future__ import annotations

from dataclasses import dataclass, field

from .geometry import point_in_polygon
from .models import Point, Zone


@dataclass
class ZoneState:
    occupied: bool = False
    count: int = 0
    last_seen: float = float("-inf")


@dataclass
class ZoneTracker:
    states: dict[str, ZoneState] = field(default_factory=dict)

    def update(self, zones: list[Zone], people: list[Point], now: float) -> dict[str, bool]:
        """Feed in everyone's current position. Returns zones whose occupied state changed."""
        changed: dict[str, bool] = {}
        for zone in zones:
            st = self.states.setdefault(zone.id, ZoneState())
            st.count = sum(1 for p in people if point_in_polygon(p, zone.points))
            if st.count:
                st.last_seen = now
            occupied = st.count > 0 or (now - st.last_seen) < zone.hold_s
            if occupied != st.occupied:
                st.occupied = occupied
                changed[zone.id] = occupied
        for gone in set(self.states) - {z.id for z in zones}:
            del self.states[gone]
        return changed

    def is_occupied(self, zone_id: str) -> bool:
        st = self.states.get(zone_id)
        return bool(st and st.occupied)
