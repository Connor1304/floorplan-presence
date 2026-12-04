"""Ties it together: reads targets, places them on the plan, updates zones,
records activity, sends notifications and publishes to MQTT."""

from __future__ import annotations

import asyncio
import contextlib
import copy
import logging
import random
import time
from dataclasses import dataclass
from datetime import datetime

from . import config
from .activity import Activity
from .config import Settings
from .geometry import plan_to_sensor, sensor_to_plan
from .models import Floorplan, Point
from .mqtt import ZonePublisher
from .smoothing import Smoother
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
        self.mqtt: ZonePublisher | None = None
        self.simulating = settings.simulate or not (settings.ha_ws_url and settings.ha_token)
        self.simulator = SimulatedSource()
        self.tracker = ZoneTracker()
        self.activity = Activity(settings.data_dir)
        self.smoother = Smoother()
        self.people: list[Person] = []
        self.history: list[dict] = []  # undo snapshots
        self.notify_error = ""
        self._task: asyncio.Task | None = None
        self._make_connections()

    # ---------- connections ----------

    def _make_connections(self) -> None:
        s = self.settings
        self.ha = HomeAssistantClient(s.ha_ws_url, s.ha_rest_url, s.ha_token) if s.ha_ws_url and s.ha_token else None
        self.mqtt = ZonePublisher(s.mqtt_host, s.mqtt_port, s.mqtt_user, s.mqtt_password) if s.mqtt_host else None

    @property
    def source(self) -> TargetSource:
        return self.simulator if self.simulating or not self.ha else self.ha

    async def start(self) -> None:
        await self._start_connections()
        self._task = asyncio.create_task(self._loop())

    async def _start_connections(self) -> None:
        if self.ha:
            await self.ha.start()
        if self.mqtt:
            self.mqtt.start()
            self.mqtt.sync(self.plan.zones, {})

    async def _stop_connections(self) -> None:
        if self.ha:
            await self.ha.stop()
        if self.mqtt:
            self.mqtt.stop()

    async def stop(self) -> None:
        if self._task:
            self._task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._task
        await self._stop_connections()
        self.activity.save()

    async def reconnect(self, ha_url: str, ha_token: str, mqtt_host: str, mqtt_port: int, mqtt_user: str, mqtt_password: str) -> None:
        """Called from the Setup screen when connection details change."""
        await self._stop_connections()
        config.save_connection(self.settings, ha_url, ha_token, mqtt_host, mqtt_port, mqtt_user, mqtt_password)
        self._make_connections()
        self.simulating = not self.ha
        await self._start_connections()

    def use_simulator(self, on: bool) -> None:
        self.simulating = on or not self.ha

    # ---------- the loop ----------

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
        occupied = {z.id for z in self.plan.zones if self.tracker.is_occupied(z.id)}
        self.activity.update(self.plan, [p.pos for p in people], occupied)
        for zone_id, is_on in changed.items():
            if self.mqtt:
                self.mqtt.publish(zone_id, is_on)
            self._maybe_notify(zone_id, is_on)

    # ---------- notifications ----------

    def _maybe_notify(self, zone_id: str, entered: bool) -> None:
        z = next((z for z in self.plan.zones if z.id == zone_id), None)
        if not z or not self.ha or not self.ha.connected or not self.plan.notify_service:
            return
        if not (z.notify_enter if entered else z.notify_leave):
            return
        if in_quiet_hours(self.plan.quiet_start, self.plan.quiet_end, datetime.now().hour):
            return
        msg = f"Someone's in {z.name}" if entered else f"{z.name} is clear"
        asyncio.get_running_loop().create_task(self.send_notification(msg))

    async def send_notification(self, message: str) -> bool:
        if not self.ha or not self.plan.notify_service:
            self.notify_error = "Connect Home Assistant and pick your phone first"
            return False
        try:
            await self.ha.notify(self.plan.notify_service, self.plan.name, message)
            self.notify_error = ""
            return True
        except Exception as e:
            self.notify_error = str(e) or e.__class__.__name__
            log.warning("Notification failed: %s", self.notify_error)
            return False

    # ---------- edits ----------

    def snapshot(self) -> None:
        """Remember the plan before an edit so it can be undone."""
        self.history.append(copy.deepcopy(self.plan.to_dict()))
        del self.history[:-30]

    def undo(self) -> bool:
        if not self.history:
            return False
        self.plan = Floorplan.from_dict(self.history.pop())
        self.plan_changed()
        return True

    def plan_changed(self) -> None:
        """Call after any edit: saves the plan and updates the zones in HA."""
        self.store.save(self.plan)
        if self.mqtt:
            self.mqtt.sync(self.plan.zones, {z.id: self.tracker.is_occupied(z.id) for z in self.plan.zones})

    # ---------- calibration ----------

    def reading_for(self, sensor_id: str, spot: Point) -> tuple[float, float] | None:
        """What the sensor sees of someone standing on a spot.

        With real sensors this is the target closest to where we expect them.
        In simulator mode it's made up from the spot, with a little wobble.
        """
        s = self.plan.sensor(sensor_id)
        if not s:
            return None
        if self.source is self.simulator:
            x, y = plan_to_sensor(s, spot)
            return x + random.gauss(0, 60), y + random.gauss(0, 60)
        mine = [p for p in self.people if p.sensor_id == sensor_id]
        if not mine:
            return None
        best = min(mine, key=lambda p: (p.raw[0] - spot[0]) ** 2 + (p.raw[1] - spot[1]) ** 2)
        return best.x_mm, best.y_mm


def in_quiet_hours(start: int | None, end: int | None, hour: int) -> bool:
    if start is None or end is None or start == end:
        return False
    return start <= hour < end if start < end else hour >= start or hour < end
