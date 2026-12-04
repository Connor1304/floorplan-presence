import math

import pytest

from floorplan_presence.geometry import can_see, plan_to_sensor, point_in_polygon, sensor_to_plan
from floorplan_presence.models import Sensor


def test_example_from_the_plan_page():
    # Sensor on the right-hand wall facing left. Someone 2.31 m in front, 0.42 m to the side.
    s = Sensor("living", 11.05, 4.4, angle_deg=180)
    x, y = sensor_to_plan(s, -420, 2310)
    assert x == pytest.approx(8.74)
    assert y == pytest.approx(4.82)


@pytest.mark.parametrize("angle", [0, 37, 90, 180, 271.5])
@pytest.mark.parametrize("flipped", [False, True])
def test_round_trip(angle, flipped):
    s = Sensor("s", 3.0, 2.0, angle_deg=angle, flipped=flipped)
    p = (4.2, 3.7)
    assert sensor_to_plan(s, *plan_to_sensor(s, p)) == pytest.approx(p)


def test_straight_ahead_is_positive_y():
    s = Sensor("s", 0, 0, angle_deg=90)  # facing down the plan
    x, y = plan_to_sensor(s, (0, 2))
    assert (x, y) == pytest.approx((0, 2000))


def test_field_of_view():
    s = Sensor("s", 0, 0, angle_deg=0)  # facing right
    assert can_see(s, (3, 0))
    assert can_see(s, (3, 3 * math.tan(math.radians(55))))
    assert not can_see(s, (3, 3 * math.tan(math.radians(65))))
    assert not can_see(s, (-1, 0))  # behind
    assert not can_see(s, (7, 0))  # too far


def test_point_in_polygon():
    square = [(0, 0), (2, 0), (2, 2), (0, 2)]
    assert point_in_polygon((1, 1), square)
    assert not point_in_polygon((3, 1), square)
    l_shape = [(0, 0), (2, 0), (2, 1), (1, 1), (1, 2), (0, 2)]
    assert point_in_polygon((0.5, 1.5), l_shape)
    assert not point_in_polygon((1.5, 1.5), l_shape)
