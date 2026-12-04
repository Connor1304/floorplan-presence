"""The things you draw on the floorplan, and how they are saved.

Everything on the plan is in metres. (0, 0) is the top-left corner of the
plan, x grows to the right and y grows downwards (like a screen).
"""

from __future__ import annotations

import uuid
from dataclasses import asdict, dataclass, field

Point = tuple[float, float]


def new_id() -> str:
    return uuid.uuid4().hex[:8]


@dataclass
class Room:
    name: str
    points: list[Point]
    id: str = field(default_factory=new_id)


@dataclass
class Sensor:
    """A radar sensor placed on the plan.

    angle_deg is the direction the sensor faces: 0 = right, 90 = down,
    180 = left, 270 = up (clockwise, because y points down).
    flipped is True when the sensor's left and right are mirrored, for
    example because it is mounted upside down.
    ha_prefix links it to Home Assistant: the LD2450 entities are expected
    to be sensor.<ha_prefix>_target_1_x, sensor.<ha_prefix>_target_1_y and
    so on for targets 1 to 3.
    """

    name: str
    x: float
    y: float
    angle_deg: float = 0.0
    flipped: bool = False
    kind: str = "ld2450"
    ha_prefix: str = ""
    fov_deg: float = 120.0
    range_m: float = 6.0
    id: str = field(default_factory=new_id)


@dataclass
class Zone:
    """An area that counts as occupied when a person is inside it.

    hold_s keeps the zone occupied for a few seconds after the last
    detection, so someone sitting still doesn't flicker it off.
    """

    name: str
    points: list[Point]
    hold_s: float = 5.0
    id: str = field(default_factory=new_id)
    notify_enter: bool = False
    notify_leave: bool = False


@dataclass
class Floorplan:
    name: str = "Home"
    width: float = 11.05
    height: float = 6.55
    rooms: list[Room] = field(default_factory=list)
    sensors: list[Sensor] = field(default_factory=list)
    zones: list[Zone] = field(default_factory=list)
    background: str = ""  # traced floorplan image, a file in the data folder
    background_opacity: float = 0.5
    notify_service: str = ""  # e.g. mobile_app_connors_iphone
    quiet_start: int | None = None  # hour, e.g. 23
    quiet_end: int | None = None  # hour, e.g. 7

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, d: dict) -> Floorplan:
        def pts(raw: list) -> list[Point]:
            return [(float(p[0]), float(p[1])) for p in raw]

        return cls(
            name=d.get("name", "Home"),
            width=float(d.get("width", 11.05)),
            height=float(d.get("height", 6.55)),
            rooms=[Room(r["name"], pts(r["points"]), r.get("id") or new_id()) for r in d.get("rooms", [])],
            sensors=[Sensor(**{**s, "id": s.get("id") or new_id()}) for s in d.get("sensors", [])],
            zones=[
                Zone(z["name"], pts(z["points"]), float(z.get("hold_s", 5.0)), z.get("id") or new_id(),
                     bool(z.get("notify_enter", False)), bool(z.get("notify_leave", False)))
                for z in d.get("zones", [])
            ],
            background=d.get("background", ""),
            background_opacity=float(d.get("background_opacity", 0.5)),
            notify_service=d.get("notify_service", ""),
            quiet_start=d.get("quiet_start"),
            quiet_end=d.get("quiet_end"),
        )

    def sensor(self, sensor_id: str) -> Sensor | None:
        return next((s for s in self.sensors if s.id == sensor_id), None)


def sample_floorplan() -> Floorplan:
    """A starting layout so the app isn't empty on first run."""
    return Floorplan(
        name="Sample flat",
        width=11.05,
        height=6.55,
        rooms=[
            Room("Bedroom", [(0, 0), (4, 0), (4, 3.4), (0, 3.4)]),
            Room("Spare room", [(0, 3.4), (4, 3.4), (4, 6.55), (0, 6.55)]),
            Room("Hall", [(4, 0), (5.6, 0), (5.6, 6.55), (4, 6.55)]),
            Room("Kitchen", [(5.6, 0), (11.05, 0), (11.05, 2.4), (5.6, 2.4)]),
            Room("Living room", [(5.6, 2.4), (11.05, 2.4), (11.05, 6.55), (5.6, 6.55)]),
        ],
        sensors=[Sensor("Living room radar", 11.05, 4.4, angle_deg=180)],
        zones=[
            Zone("Sofa", [(8.3, 4.9), (10.7, 4.9), (10.7, 6.35), (8.3, 6.35)]),
            Zone("Desk", [(5.7, 3.5), (7.1, 3.5), (7.1, 4.5), (5.7, 4.5)]),
        ],
    )
