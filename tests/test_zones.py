from floorplan_presence.models import Zone
from floorplan_presence.zones import ZoneTracker

SOFA = Zone("Sofa", [(0, 0), (2, 0), (2, 1), (0, 1)], hold_s=5, id="sofa")


def test_enter_hold_and_leave():
    t = ZoneTracker()
    assert t.update([SOFA], [(1, 0.5)], now=0) == {"sofa": True}
    assert t.update([SOFA], [], now=3) == {}  # still held
    assert t.is_occupied("sofa")
    assert t.update([SOFA], [], now=5.1) == {"sofa": False}


def test_counts_people():
    t = ZoneTracker()
    t.update([SOFA], [(0.5, 0.5), (1.5, 0.5), (5, 5)], now=0)
    assert t.states["sofa"].count == 2


def test_deleted_zone_is_forgotten():
    t = ZoneTracker()
    t.update([SOFA], [(1, 0.5)], now=0)
    t.update([], [], now=1)
    assert "sofa" not in t.states
