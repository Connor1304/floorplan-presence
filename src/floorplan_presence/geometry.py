"""Coordinate maths: turning what a sensor sees into a spot on the floorplan.

The LD2450 reports each person as (x, y) in millimetres from its own point of
view: y is how far in front of the sensor, x is how far to the side.
"""

from __future__ import annotations

import math

from .models import Point, Sensor


def _axes(sensor: Sensor) -> tuple[Point, Point]:
    """The sensor's 'forward' and 'sideways' directions, on the plan."""
    a = math.radians(sensor.angle_deg)
    forward = (math.cos(a), math.sin(a))
    side = (-math.sin(a), math.cos(a))
    return forward, side


def sensor_to_plan(sensor: Sensor, x_mm: float, y_mm: float) -> Point:
    """Sensor reading (mm, sensor's view) -> floorplan position (m)."""
    forward, side = _axes(sensor)
    x = (-x_mm if sensor.flipped else x_mm) / 1000
    y = y_mm / 1000
    return (
        sensor.x + y * forward[0] + x * side[0],
        sensor.y + y * forward[1] + x * side[1],
    )


def plan_to_sensor(sensor: Sensor, p: Point) -> tuple[float, float]:
    """Floorplan position (m) -> what the sensor would report (mm)."""
    forward, side = _axes(sensor)
    dx, dy = p[0] - sensor.x, p[1] - sensor.y
    y = dx * forward[0] + dy * forward[1]
    x = dx * side[0] + dy * side[1]
    if sensor.flipped:
        x = -x
    return x * 1000, y * 1000


def can_see(sensor: Sensor, p: Point) -> bool:
    """Is this point inside the sensor's field of view and range?"""
    x_mm, y_mm = plan_to_sensor(sensor, p)
    if y_mm <= 0:
        return False
    if math.hypot(x_mm, y_mm) > sensor.range_m * 1000:
        return False
    return abs(math.degrees(math.atan2(x_mm, y_mm))) <= sensor.fov_deg / 2


def point_in_polygon(p: Point, polygon: list[Point]) -> bool:
    """Ray casting: count how many edges a line going right from p crosses.

    An odd number of crossings means the point is inside.
    """
    inside = False
    n = len(polygon)
    for i in range(n):
        x1, y1 = polygon[i]
        x2, y2 = polygon[(i - 1) % n]
        if (y1 > p[1]) != (y2 > p[1]):
            x_cross = x1 + (p[1] - y1) * (x2 - x1) / (y2 - y1)
            if p[0] < x_cross:
                inside = not inside
    return inside


def centroid(polygon: list[Point]) -> Point:
    """Average of the corners: good enough for placing a label."""
    n = len(polygon) or 1
    return (sum(p[0] for p in polygon) / n, sum(p[1] for p in polygon) / n)


def snap(p: Point, grid: float = 0.25) -> Point:
    return (round(p[0] / grid) * grid, round(p[1] / grid) * grid)
