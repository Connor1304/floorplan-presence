"""A pretend person for each sensor, so you can build and test with no hardware."""

from __future__ import annotations

import math

from ..geometry import plan_to_sensor
from ..models import Floorplan
from . import Target


class SimulatedSource:
    name = "Simulator"

    def __init__(self, wobble_mm: float = 40.0) -> None:
        self.wobble_mm = wobble_mm

    @property
    def connected(self) -> bool:
        return True

    async def start(self) -> None:
        pass

    async def stop(self) -> None:
        pass

    def targets(self, plan: Floorplan, now: float) -> list[Target]:
        out = []
        for i, s in enumerate(plan.sensors):
            # Wander in a slow figure of eight in front of the sensor,
            # worked out in the sensor's view so it always stays visible.
            t = now * 0.25 + i * 1.7
            dist = 1.0 + (s.range_m * 0.45) * (0.5 + 0.5 * math.sin(t * 0.7))
            ang = math.radians(s.fov_deg * 0.35) * math.sin(t)
            x = dist * math.sin(ang) * 1000 + self.wobble_mm * math.sin(now * 7.3 + i)
            y = dist * math.cos(ang) * 1000 + self.wobble_mm * math.cos(now * 5.1 + i)
            if s.flipped:
                x = -x
            out.append(Target(s.id, 1, x, y))
        return out


def reading_at(plan: Floorplan, sensor_id: str, p: tuple[float, float]) -> tuple[float, float] | None:
    """What a sensor would report for someone standing at p. Handy for tests."""
    s = plan.sensor(sensor_id)
    return plan_to_sensor(s, p) if s else None
