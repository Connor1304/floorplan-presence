"""Ties it together: reads targets, places them on the plan, updates zones, publishes."""

from __future__ import annotations

import asyncio
import contextlib
import logging
import time
from dataclasses import dataclass

from .config import Settings
from .geometry import sensor_to_plan
from .models import Floorplan, Point
from .smoothing import Smoother
from .mqtt import ZonePublisher
from .sources import TargetSource
from .sources.homeassistant import HomeAssistantClient
from .sources.simulator import SimulatedSource
from .store import Store
from .zones import ZoneTracker

log = logging.getLogger(__name__)


@dataclass
class Person:
    sensor_id: str
    index: int
    x_mm: float
    y_mm: float
    pos: Point  # smoothed position on the plan, in metres
    raw: Point  # unsmoothed, straight from the sensor

    @property
    def key(self) -> str:
        return f"{self.sensor_id}-{self.index}"


class Engine:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.store = Store(settings.data_dir)
        self.plan: Floorplan = self.store.load()
        self.ha: HomeAssistantClient | None = None
        if settings.ha_ws_url and settings.ha_token:
            self.ha = HomeAssistantClient(settings.ha_ws_url, settings.ha_rest_url, settings.ha_token)
        self.source: TargetSource = self.ha if settings.use_ha and self.ha else SimulatedSource()
        self.mqtt = ZonePublisher(settings.mqtt_host, settings.mqtt_port, settings.mqtt_user, settings.mqtt_password) if settings.mqtt_host else None
        self.tracker = ZoneTracker()
        self.people: list[Person] = []
        self.smoother = Smoother()
        self._task: asyncio.Task | None = None

    async def start(self) -> None:
        if self.ha:
            await self.ha.start()  # also used for listing devices while simulating
        if self.source is not self.ha:
            await self.source.start()
        if self.mqtt:
            self.mqtt.start()
            self.mqtt.sync(self.plan.zones, {})
        self._task = asyncio.create_task(self._loop())
        log.info("Using %s for sensor data", self.source.name)

    async def stop(self) -> None:
        if self._task:
            self._task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._task
        if self.ha:
            await self.ha.stop()
        if self.mqtt:
            self.mqtt.stop()

    async def _loop(self) -> None:
        while True:
            try:
                self.tick(time.monotonic())
            except Exception:
                log.exception("Update failed")
            await asyncio.sleep(0.1)  # 10 updates a second, the LD2450's usual rate

    def tick(self, now: float) -> None:
        people = []
        for t in self.source.targets(self.plan, now):
            s = self.plan.sensor(t.sensor_id)
            if s:
                raw = sensor_to_plan(s, t.x_mm, t.y_mm)
                pos = self.smoother((t.sensor_id, t.index), raw, now)
                people.append(Person(t.sensor_id, t.index, t.x_mm, t.y_mm, pos, raw))
        self.people = people
        changed = self.tracker.update(self.plan.zones, [p.pos for p in people], now)
        if self.mqtt:
            for zone_id, occupied in changed.items():
                self.mqtt.publish(zone_id, occupied)

    def plan_changed(self) -> None:
        """Call after any edit: saves the plan and updates the zones in HA."""
        self.store.save(self.plan)
        if self.mqtt:
            self.mqtt.sync(self.plan.zones, {z.id: self.tracker.is_occupied(z.id) for z in self.plan.zones})

    def use_simulator(self, on: bool) -> None:
        if on:
            self.source = SimulatedSource()
        elif self.ha:
            self.source = self.ha
