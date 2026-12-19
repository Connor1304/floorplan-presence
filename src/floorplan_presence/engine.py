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

SHOW_AFTER_S = 0.8  # a new target must last this long before it is shown (hides ghosts)
KEEP_FOR_S = 1.5  # keep a person this long when the sensor misses them for a moment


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
        self.raw_targets: list[Person] = []  # everything the sensors report, unfiltered (for calibration)
        self._first_seen: dict = {}
        self._last_seen: dict = {}
        self._last_sighting: dict = {}  # last time the sensor reported this target at all
        self._last_people: dict = {}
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
        next_report = 0.0
        while True:
            now = time.monotonic()
            try:
                self.tick(now)
            except Exception:
                log.exception("Update failed")
            if now >= next_report:
                next_report = now + 30
                try:
                    self.report(now)
                except Exception:
                    log.exception("Status report failed")
            await asyncio.sleep(0.1)  # 10 updates a second, the LD2450's usual rate

    def status(self, now: float) -> dict:
        """What the app sees right now, for the log and the diagnostics sensor in HA."""
        ha = self.ha
        age = (lambda t: None if t is None else round(now - t, 1))
        return {
            "source": "home_assistant" if self.source is ha else "simulator",
            "ha_connected": bool(ha and ha.connected),
            "ha_error": (ha.last_error if ha else "") or "",
            "ha_events": ha.events_seen if ha else 0,
            "ha_last_event_s": age(ha.last_event) if ha else None,
            "ha_last_refresh_s": age(ha.last_refresh) if ha else None,
            "sensors": [{"name": s.name, "ha": s.ha_prefix, "x": s.x, "y": s.y, "angle": s.angle_deg,
                         "flipped": s.flipped} for s in self.plan.sensors],
            "raw": [[p.index, round(p.x_mm), round(p.y_mm), round(p.raw[0], 2), round(p.raw[1], 2)] for p in self.raw_targets],
            "people": [[round(p.pos[0], 2), round(p.pos[1], 2)] for p in self.people],
        }

    def report(self, now: float) -> None:
        st = self.status(now)
        log.info("Status: %s, HA %s (events %s, last %ss ago), radar sees %d, showing %d",
                 st["source"], "connected" if st["ha_connected"] else f"NOT connected ({st['ha_error']})",
                 st["ha_events"], st["ha_last_event_s"], len(st["raw"]), len(st["people"]))
        if self.mqtt:
            self.mqtt.publish_status(len(st["people"]), st)

    def tick(self, now: float) -> None:
        seen = {}
        self.raw_targets = []
        for t in self.source.targets(self.plan, now):
            s = self.plan.sensor(t.sensor_id)
            if not s:
                continue
            raw = sensor_to_plan(s, t.x_mm, t.y_mm)
            self.raw_targets.append(Person(t.sensor_id, t.index, t.x_mm, t.y_mm, raw, raw))
            if not self._inside_home(raw):
                continue  # reflections off walls and windows land outside the home
            key = (t.sensor_id, t.index)
            self._last_sighting[key] = now
            self._first_seen.setdefault(key, now)
            if now - self._first_seen[key] < SHOW_AFTER_S:
                continue  # ghosts flicker in and out; real people stay
            pos = self.smoother(key, raw, now)
            seen[key] = Person(t.sensor_id, t.index, t.x_mm, t.y_mm, pos, raw)
        # Forget a target once the sensor hasn't reported it for a while, so it has
        # to prove itself again. (This used to compare against the last time it was
        # *shown*, which after someone left and came back was minutes old, so new
        # sightings were thrown away every tick and nobody ever showed again.)
        for key in list(self._first_seen):
            if now - self._last_sighting.get(key, now) > KEEP_FOR_S:
                del self._first_seen[key]
                self._last_sighting.pop(key, None)
        for key, p in seen.items():
            self._last_seen[key] = now
            self._last_people[key] = p
        # A person the sensor misses for a moment stays where they were.
        for key, p in list(self._last_people.items()):
            if key not in seen:
                if now - self._last_seen.get(key, 0) <= KEEP_FOR_S:
                    seen[key] = p
                else:
                    del self._last_people[key]
        people = list(seen.values())
        self.people = people
        changed = self.tracker.update(self.plan.zones, [p.pos for p in people], now)
        occupied = {z.id for z in self.plan.zones if self.tracker.is_occupied(z.id)}
        self.activity.update(self.plan, [p.pos for p in people], occupied)
        for zone_id, is_on in changed.items():
            if self.mqtt:
                self.mqtt.publish(zone_id, is_on)
            self._maybe_notify(zone_id, is_on)

    def _inside_home(self, p: Point) -> bool:
        # Only drop points well outside the home. Until a sensor is placed and
        # calibrated, real people can land a little outside the walls, and
        # hiding them would make it look like the sensor sees no one.
        m = 1.0
        return -m <= p[0] <= self.plan.width + m and -m <= p[1] <= self.plan.height + m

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
        # Unfiltered: before calibration the sensor's position on the plan may be
        # wrong, so real people can appear to be outside the home.
        mine = [p for p in self.raw_targets if p.sensor_id == sensor_id]
        if not mine:
            return None
        best = min(mine, key=lambda p: (p.raw[0] - spot[0]) ** 2 + (p.raw[1] - spot[1]) ** 2)
        return best.x_mm, best.y_mm


def in_quiet_hours(start: int | None, end: int | None, hour: int) -> bool:
    if start is None or end is None or start == end:
        return False
    return start <= hour < end if start < end else hour >= start or hour < end
