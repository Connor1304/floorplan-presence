"""Smooths radar positions so people glide instead of jittering.

Uses a "One Euro" filter (Casiez et al., 2012): when someone is nearly still
it smooths heavily, which removes the radar's wobble; when they move quickly
it smooths less, so the dot doesn't lag behind them.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

from .models import Point


def _alpha(cutoff_hz: float, dt: float) -> float:
    tau = 1.0 / (2 * math.pi * cutoff_hz)
    return 1.0 / (1.0 + tau / dt)


@dataclass
class OneEuro:
    min_cutoff: float = 0.3  # Hz: lower = smoother when still
    beta: float = 0.5  # how quickly smoothing relaxes as speed rises
    d_cutoff: float = 1.0
    _x: Point | None = None
    _dx: Point = (0.0, 0.0)
    _t: float | None = None

    def __call__(self, p: Point, t: float) -> Point:
        if self._x is None or self._t is None or t <= self._t:
            self._x, self._t = p, t
            return p
        dt = t - self._t
        a_d = _alpha(self.d_cutoff, dt)
        raw_dx = ((p[0] - self._x[0]) / dt, (p[1] - self._x[1]) / dt)
        self._dx = (self._dx[0] + a_d * (raw_dx[0] - self._dx[0]), self._dx[1] + a_d * (raw_dx[1] - self._dx[1]))
        speed = math.hypot(*self._dx)
        a = _alpha(self.min_cutoff + self.beta * speed, dt)
        self._x = (self._x[0] + a * (p[0] - self._x[0]), self._x[1] + a * (p[1] - self._x[1]))
        self._t = t
        return self._x


@dataclass
class Smoother:
    """One filter per tracked person (sensor + target slot)."""

    filters: dict[tuple[str, int], OneEuro] = field(default_factory=dict)
    forget_after_s: float = 2.0
    _last_seen: dict[tuple[str, int], float] = field(default_factory=dict)

    def __call__(self, key: tuple[str, int], p: Point, t: float) -> Point:
        if t - self._last_seen.get(key, -math.inf) > self.forget_after_s:
            self.filters[key] = OneEuro()  # someone new: start fresh, don't slide in from the old spot
        self._last_seen[key] = t
        return self.filters[key](p, t)
