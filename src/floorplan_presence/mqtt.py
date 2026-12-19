"""Publishes each zone as an occupancy sensor over MQTT.

Uses Home Assistant's MQTT discovery, so zones appear in HA automatically
as binary_sensor.<zone name>. Any other MQTT-speaking system (Node-RED,
openHAB, ...) can read the plain ON/OFF topics too.
"""

from __future__ import annotations

import json
import logging
import re

import paho.mqtt.client as mqtt

from .models import Zone

log = logging.getLogger(__name__)

BASE = "floorplan_presence"
AVAIL = f"{BASE}/status"
DEVICE = {"identifiers": [BASE], "name": "Floorplan Presence", "manufacturer": "floorplan-presence"}


def slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", text.lower()).strip("_") or "zone"


class ZonePublisher:
    def __init__(self, host: str, port: int = 1883, username: str = "", password: str = "") -> None:
        self.client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id="floorplan-presence")
        if username:
            self.client.username_pw_set(username, password)
        self.client.will_set(AVAIL, "offline", retain=True)
        self.client.on_connect = self._on_connect
        self.client.on_message = self._on_message
        self.client.on_disconnect = self._on_disconnect
        self.host, self.port = host, port
        self.connected = False
        self._announced: set[str] = set()
        self._status_announced = False
        self._zones: list[Zone] = []
        self._states: dict[str, bool] = {}

    def start(self) -> None:
        self.client.connect_async(self.host, self.port)
        self.client.loop_start()

    def stop(self) -> None:
        if self.connected:
            self.client.publish(AVAIL, "offline", retain=True)
        self.client.loop_stop()
        self.client.disconnect()

    def _on_connect(self, client, userdata, flags, reason, properties) -> None:
        self.connected = not reason.is_failure
        if self.connected:
            log.info("Connected to MQTT at %s", self.host)
            client.publish(AVAIL, "online", retain=True)
            client.subscribe("homeassistant/status")
            self._announced.clear()
            self._status_announced = False
            self.sync(self._zones, self._states)
        else:
            log.warning("MQTT refused the connection: %s", reason)

    def _on_message(self, client, userdata, msg) -> None:
        # Home Assistant restarted: announce the zones again.
        if msg.topic == "homeassistant/status" and msg.payload == b"online":
            self.sync(self._zones, self._states)

    def _on_disconnect(self, client, userdata, flags, reason, properties) -> None:
        self.connected = False

    def sync(self, zones: list[Zone], states: dict[str, bool]) -> None:
        """Make the zones in HA match the floorplan: add new ones, remove deleted ones."""
        self._zones, self._states = list(zones), dict(states)
        if not self.connected:
            return
        current = {z.id for z in zones}
        for gone in self._announced - current:
            self.client.publish(f"homeassistant/binary_sensor/{BASE}/{gone}/config", "", retain=True)
            self.client.publish(f"{BASE}/zone/{gone}/state", "", retain=True)
        for z in zones:
            config = {
                "name": z.name,
                "unique_id": f"{BASE}_{z.id}",
                "object_id": f"{slug(z.name)}_zone",
                "device_class": "occupancy",
                "state_topic": f"{BASE}/zone/{z.id}/state",
                "availability_topic": AVAIL,
                "device": DEVICE,
            }
            self.client.publish(f"homeassistant/binary_sensor/{BASE}/{z.id}/config", json.dumps(config), retain=True)
            self.publish(z.id, states.get(z.id, False))
        self._announced = current

    def publish_status(self, people: int, attributes: dict) -> None:
        """A 'Floorplan people' sensor in HA, with the app's diagnostics as attributes."""
        if not self.connected:
            return
        if not self._status_announced:
            config = {
                "name": "People",
                "unique_id": f"{BASE}_people",
                "object_id": "floorplan_people",
                "state_topic": f"{BASE}/people",
                "json_attributes_topic": f"{BASE}/diagnostics",
                "availability_topic": AVAIL,
                "icon": "mdi:account-group",
                "device": DEVICE,
            }
            self.client.publish(f"homeassistant/sensor/{BASE}/people/config", json.dumps(config), retain=True)
            self._status_announced = True
        self.client.publish(f"{BASE}/diagnostics", json.dumps(attributes))
        self.client.publish(f"{BASE}/people", str(people))

    def publish(self, zone_id: str, occupied: bool) -> None:
        self._states[zone_id] = occupied
        if self.connected:
            self.client.publish(f"{BASE}/zone/{zone_id}/state", "ON" if occupied else "OFF", retain=True)
