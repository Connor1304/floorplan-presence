import random

import pytest

from floorplan_presence.calibration import calibrate
from floorplan_presence.geometry import plan_to_sensor
from floorplan_presence.models import Sensor

SPOTS = [(7.0, 3.2), (9.8, 3.0), (9.9, 5.9), (6.8, 5.7)]


@pytest.mark.parametrize("angle", [180, 0, 90, 213])
@pytest.mark.parametrize("flipped", [False, True])
def test_finds_the_sensor_exactly(angle, flipped):
    real = Sensor("r", 8.5, 4.5, angle_deg=angle, flipped=flipped)
    readings = [plan_to_sensor(real, p) for p in SPOTS]
    r = calibrate(SPOTS, readings)
    assert (r.x, r.y) == pytest.approx((8.5, 4.5), abs=1e-9)
    diff = (r.angle_deg - angle + 180) % 360 - 180  # 359.99 and 0 are the same direction
    assert diff == pytest.approx(0, abs=1e-6)
    assert r.flipped == flipped
    assert r.rms_m == pytest.approx(0, abs=1e-9)


def test_copes_with_radar_wobble():
    rng = random.Random(1)
    real = Sensor("r", 11.05, 4.4, angle_deg=180)
    readings = [(x + rng.gauss(0, 100), y + rng.gauss(0, 100)) for x, y in (plan_to_sensor(real, p) for p in SPOTS)]
    r = calibrate(SPOTS, readings)
    assert abs(r.x - 11.05) < 0.25 and abs(r.y - 4.4) < 0.25
    assert abs(r.angle_deg - 180) < 5
    assert not r.flipped
    assert 0 < r.rms_m < 0.3


def test_needs_two_spots():
    with pytest.raises(ValueError):
        calibrate([(0, 0)], [(0, 1000)])
