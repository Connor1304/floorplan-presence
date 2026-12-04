"""Builds Home Assistant automations from a zone, e.g. "when someone's on the
sofa for 30 seconds, turn the lamp on; when they've left for 5 minutes, turn it off"."""

from __future__ import annotations

from dataclasses import dataclass

from .models import Zone
from .mqtt import slug


@dataclass
class ZoneRule:
    entity_id: str  # what to control, e.g. light.living_room_lamp
    on_enter: str = "turn_on"  # turn_on / turn_off / none
    enter_after_s: int = 10
    on_leave: str = "turn_off"  # turn_on / turn_off / none
    leave_after_s: int = 300
    brightness_pct: int | None = None  # lights only


def automation_id(zone: Zone, rule: ZoneRule) -> str:
    return f"floorplan_{zone.id}_{slug(rule.entity_id)}"


def zone_entity(zone: Zone) -> str:
    return f"binary_sensor.{slug(zone.name)}_zone"


def _action(rule: ZoneRule, what: str) -> dict:
    domain = rule.entity_id.split(".", 1)[0]
    if domain == "scene":
        return {"action": "scene.turn_on", "target": {"entity_id": rule.entity_id}}
    if domain == "script":
        return {"action": "script.turn_on", "target": {"entity_id": rule.entity_id}}
    step = {"action": f"homeassistant.{what}", "target": {"entity_id": rule.entity_id}}
    if domain == "light" and what == "turn_on" and rule.brightness_pct:
        step = {"action": "light.turn_on", "target": {"entity_id": rule.entity_id}, "data": {"brightness_pct": rule.brightness_pct}}
    return step


def build(zone: Zone, rule: ZoneRule, entity_name: str = "") -> dict:
    """The automation as Home Assistant stores it (same shape as its editor saves)."""
    sensor = zone_entity(zone)
    triggers, branches = [], []
    if rule.on_enter != "none":
        triggers.append({"trigger": "state", "entity_id": sensor, "to": "on", "for": {"seconds": rule.enter_after_s}, "id": "enter"})
        branches.append({"conditions": [{"condition": "trigger", "id": "enter"}], "sequence": [_action(rule, rule.on_enter)]})
    if rule.on_leave != "none":
        triggers.append({"trigger": "state", "entity_id": sensor, "to": "off", "for": {"seconds": rule.leave_after_s}, "id": "leave"})
        branches.append({"conditions": [{"condition": "trigger", "id": "leave"}], "sequence": [_action(rule, rule.on_leave)]})
    target = entity_name or rule.entity_id
    return {
        "alias": f"{zone.name} zone: {target}",
        "description": "Made with Floorplan Presence",
        "mode": "restart",
        "triggers": triggers,
        "conditions": [],
        "actions": [{"choose": branches}],
    }


def describe(zone: Zone, rule: ZoneRule, entity_name: str = "") -> str:
    """Plain-English summary shown before saving."""
    name = entity_name or rule.entity_id
    verbs = {"turn_on": "turn on", "turn_off": "turn off"}
    parts = []
    if rule.on_enter != "none":
        extra = f" at {rule.brightness_pct}%" if rule.brightness_pct and rule.on_enter == "turn_on" and rule.entity_id.startswith("light.") else ""
        parts.append(f"When someone's been in {zone.name} for {_dur(rule.enter_after_s)}, {verbs.get(rule.on_enter, rule.on_enter)} {name}{extra}.")
    if rule.on_leave != "none":
        parts.append(f"When {zone.name} has been empty for {_dur(rule.leave_after_s)}, {verbs.get(rule.on_leave, rule.on_leave)} {name}.")
    return " ".join(parts)


def _dur(s: int) -> str:
    if s < 60:
        return f"{s} second{'s' if s != 1 else ''}"
    m = round(s / 60)
    return f"{m} minute{'s' if m != 1 else ''}"
