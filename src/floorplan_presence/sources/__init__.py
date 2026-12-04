"""Where people's positions come from: a simulator, or real sensors via Home Assistant."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol

from ..models import Floorplan


@dataclass
class Target:
    """One person as reported by one sensor, in the sensor's own view (mm)."""

    sensor_id: str
    index: int
    x_mm: float
    y_mm: float


class TargetSource(Protocol):
    name: str

    @property
    def connected(self) -> bool: ...

    async def start(self) -> None: ...

    async def stop(self) -> None: ...

    def targets(self, plan: Floorplan, now: float) -> list[Target]: ...
