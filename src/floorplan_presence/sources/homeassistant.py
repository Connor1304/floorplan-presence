"""Live sensor data from Home Assistant, over its websocket API.

ESPHome's LD2450 component creates entities like
sensor.<device>_target_1_x and sensor.<device>_target_1_y (in mm) for up to
3 targets. Each Sensor on the floorplan has an ha_prefix that says which
device it is, for example "living_room_radar".
"""

from __future__ import annotations

import asyncio
import contextlib
import itertools
import logging
import re
import time

import aiohttp

from ..models import Floorplan
from . import Target

log = logging.getLogger(__name__)

TARGET_X = re.compile(r"^sensor\.(.+)_target_1_x$")


class HomeAssistantClient:
    name = "Home Assistant"

    def __init__(self, ws_url: str, rest_url: str, token: str) -> None:
        self.ws_url = ws_url
        self.rest_url = rest_url.rstrip("/")
        self.token = token
        self.states: dict[str, str] = {}
        self.names: dict[str, str] = {}  # entity_id -> friendly name
        self.events_seen = 0
        self.last_event: float | None = None
        self.last_refresh: float | None = None
        self.notify_services: list[str] = []
        self._connected = False
        self._task: asyncio.Task | None = None
        self._ws: aiohttp.ClientWebSocketResponse | None = None
        self._ids = itertools.count(1)
        self.last_error = ""

    @property
    def connected(self) -> bool:
        return self._connected

    async def start(self) -> None:
        if not self._task:
            self._task = asyncio.create_task(self._run())

    async def stop(self) -> None:
        if self._task:
            self._task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._task
            self._task = None

    async def _run(self) -> None:
        delay = 2
        while True:
            try:
                await self._session()
                delay = 2
            except asyncio.CancelledError:
                raise
            except Exception as e:  # keep trying, HA may be restarting
                self.last_error = str(e) or e.__class__.__name__
                log.warning("Home Assistant connection lost: %s", self.last_error)
            self._connected = False
            await asyncio.sleep(delay)
            delay = min(delay * 2, 60)

    async def _session(self) -> None:
        async with aiohttp.ClientSession() as http, http.ws_connect(self.ws_url, heartbeat=30, max_msg_size=0) as ws:
            self._ws = ws
            msg = await ws.receive_json()
            if msg.get("type") != "auth_required":
                raise RuntimeError(f"Unexpected hello from HA: {msg}")
            await ws.send_json({"type": "auth", "access_token": self.token})
            msg = await ws.receive_json()
            if msg.get("type") != "auth_ok":
                raise RuntimeError("Home Assistant rejected the access token")

            states_id = next(self._ids)
            await ws.send_json({"id": states_id, "type": "get_states"})
            await ws.send_json({"id": next(self._ids), "type": "subscribe_events", "event_type": "state_changed"})
            services_id = next(self._ids)
            await ws.send_json({"id": services_id, "type": "get_services"})
            self._connected = True
            self.last_error = ""
            log.info("Connected to Home Assistant")

            # Re-read every state now and then, so a missed event (for example
            # while a sensor reconnects) can't leave the map stuck.
            async def refresh() -> None:
                nonlocal states_id
                while True:
                    await asyncio.sleep(30)
                    states_id = next(self._ids)
                    await ws.send_json({"id": states_id, "type": "get_states"})

            refresher = asyncio.create_task(refresh())
            try:
                await self._read(ws, lambda: states_id, services_id)
            finally:
                refresher.cancel()

    async def _read(self, ws, states_id, services_id) -> None:
        async for raw in ws:
            if raw.type != aiohttp.WSMsgType.TEXT:
                break
            msg = raw.json()
            if msg.get("id") == states_id() and msg.get("type") == "result":
                result = msg.get("result") or []
                self.states = {s["entity_id"]: s["state"] for s in result}
                self.last_refresh = time.monotonic()
                self.names = {s["entity_id"]: (s.get("attributes") or {}).get("friendly_name", s["entity_id"]) for s in result}
            elif msg.get("id") == services_id and msg.get("type") == "result":
                self.notify_services = sorted((msg.get("result") or {}).get("notify", {}).keys())
            elif msg.get("type") == "event":
                data = msg["event"]["data"]
                new = data.get("new_state")
                if new is None:
                    self.states.pop(data["entity_id"], None)
                else:
                    self.states[data["entity_id"]] = new["state"]
                    self.events_seen += 1
                    self.last_event = time.monotonic()
                    if name := (new.get("attributes") or {}).get("friendly_name"):
                        self.names[data["entity_id"]] = name

    def _num(self, entity_id: str) -> float | None:
        try:
            return float(self.states[entity_id])
        except (KeyError, ValueError):
            return None

    def targets(self, plan: Floorplan, now: float) -> list[Target]:
        out = []
        for s in plan.sensors:
            if not s.ha_prefix:
                continue
            for n in (1, 2, 3):
                x = self._num(f"sensor.{s.ha_prefix}_target_{n}_x")
                y = self._num(f"sensor.{s.ha_prefix}_target_{n}_y")
                if x is None or y is None or (x == 0 and y == 0):
                    continue  # the LD2450 reports 0, 0 for "nobody"
                out.append(Target(s.id, n, x, y))
        return out

    def ld2450_devices(self) -> list[str]:
        """Prefixes of every LD2450 that HA knows about."""
        return sorted({m.group(1) for e in self.states if (m := TARGET_X.match(e))})

    def entities(self, domains: tuple[str, ...] = ("light", "switch", "scene", "fan", "media_player", "script")) -> list[tuple[str, str]]:
        """Things an automation could control, as (entity_id, friendly name), sorted by name."""
        found = [(e, self.names.get(e, e)) for e in self.states if e.split(".", 1)[0] in domains]
        return sorted(found, key=lambda x: x[1].lower())

    async def notify(self, service: str, title: str, message: str) -> None:
        """Send a notification, e.g. to the Home Assistant app on a phone."""
        headers = {"Authorization": f"Bearer {self.token}"}
        async with aiohttp.ClientSession(headers=headers) as http:
            url = f"{self.rest_url}/api/services/notify/{service}"
            async with http.post(url, json={"title": title, "message": message}) as r:
                r.raise_for_status()

    async def create_automation(self, automation_id: str, config: dict) -> None:
        """Create or replace an automation, the same way HA's own editor does."""
        headers = {"Authorization": f"Bearer {self.token}"}
        async with aiohttp.ClientSession(headers=headers) as http:
            url = f"{self.rest_url}/api/config/automation/config/{automation_id}"
            async with http.post(url, json=config) as r:
                r.raise_for_status()
            async with http.post(f"{self.rest_url}/api/services/automation/reload", json={}) as r:
                r.raise_for_status()
