import math
import random

from floorplan_presence.smoothing import OneEuro, Smoother


def test_still_person_wobble_is_reduced():
    rng = random.Random(3)
    f = OneEuro()
    out = [f((2 + rng.gauss(0, 0.08), 3 + rng.gauss(0, 0.08)), i * 0.1) for i in range(100)]
    raw_spread = 0.08
    settled = out[30:]
    spread = math.sqrt(sum((x - 2) ** 2 + (y - 3) ** 2 for x, y in settled) / len(settled) / 2)
    assert spread < raw_spread * 0.45


def test_walking_person_is_followed_closely():
    f = OneEuro()
    p = (0.0, 0.0)
    for i in range(40):  # walking at 1.2 m/s
        p = f((i * 0.12, 0.0), i * 0.1)
    assert abs(p[0] - 39 * 0.12) < 0.25


def test_new_person_does_not_slide_from_old_spot():
    s = Smoother()
    s(("a", 1), (0, 0), 0)
    assert s(("a", 1), (5, 5), 10) == (5, 5)
