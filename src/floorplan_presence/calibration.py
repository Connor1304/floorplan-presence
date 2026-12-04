"""Calibration: work out where a sensor is by standing on known spots.

You stand on a few spots you've tapped on the floorplan. For each one the
sensor reports where it thinks you are, from its own point of view. We then
find the one position and facing angle that lines the two sets of points up
best (a "rigid transform fit", also known as Procrustes / Kabsch in 2D).

See docs/calibration.md for the picture version.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from .models import Point


@dataclass
class CalibrationResult:
    x: float
    y: float
    angle_deg: float
    flipped: bool
    rms_m: float
    misses_m: list[float]


def _mean(points: list[Point]) -> Point:
    n = len(points)
    return (sum(p[0] for p in points) / n, sum(p[1] for p in points) / n)


def _rotate(p: Point, a: float) -> Point:
    c, s = math.cos(a), math.sin(a)
    return (p[0] * c - p[1] * s, p[0] * s + p[1] * c)


def _fit(plan: list[Point], seen: list[Point], flipped: bool) -> CalibrationResult:
    # The sensor's view drawn on paper: sensor at (0, 0) pointing up the page.
    # Up the page is -y on screen, so forward distance becomes -y here.
    view = [((-x if flipped else x) / 1000, -y / 1000) for x, y in seen]

    plan_mid, view_mid = _mean(plan), _mean(view)

    # Average turn between "direction from the middle" on the paper and on the plan
    dot = cross = 0.0
    for p, v in zip(plan, view):
        a = (v[0] - view_mid[0], v[1] - view_mid[1])
        b = (p[0] - plan_mid[0], p[1] - plan_mid[1])
        dot += a[0] * b[0] + a[1] * b[1]
        cross += a[0] * b[1] - a[1] * b[0]
    turn = math.atan2(cross, dot)

    # Slide so the middles line up. The sensor is where the paper's (0, 0) lands.
    r = _rotate(view_mid, turn)
    pos = (plan_mid[0] - r[0], plan_mid[1] - r[1])

    misses = []
    for p, v in zip(plan, view):
        w = _rotate(v, turn)
        misses.append(math.hypot(w[0] + pos[0] - p[0], w[1] + pos[1] - p[1]))
    rms = math.sqrt(sum(m * m for m in misses) / len(misses))

    facing = _rotate((0.0, -1.0), turn)
    angle = math.degrees(math.atan2(facing[1], facing[0])) % 360
    return CalibrationResult(pos[0], pos[1], angle, flipped, rms, misses)


def calibrate(plan_points: list[Point], readings_mm: list[Point]) -> CalibrationResult:
    """Find a sensor's position, facing and flip from 2 or more spots.

    plan_points: where each spot is on the floorplan, in metres.
    readings_mm: what the sensor reported at each spot, (x, y) in mm.
    3 or 4 spots, spread out, give a much better answer than 2.
    """
    if len(plan_points) != len(readings_mm):
        raise ValueError("Need one reading for every spot")
    if len(plan_points) < 2:
        raise ValueError("Need at least 2 spots")
    normal = _fit(plan_points, readings_mm, flipped=False)
    if len(plan_points) < 3:
        return normal  # with 2 spots a flip can't be told apart
    mirrored = _fit(plan_points, readings_mm, flipped=True)
    return mirrored if mirrored.rms_m < normal.rms_m else normal
