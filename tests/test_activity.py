from floorplan_presence.activity import Activity
from floorplan_presence.automations import ZoneRule, build, describe, zone_entity
from floorplan_presence.engine import in_quiet_hours
from floorplan_presence.models import Floorplan, Room, Zone


def _plan():
    return Floorplan(rooms=[Room("Lounge", [(0, 0), (4, 0), (4, 4), (0, 4)])],
                     zones=[Zone("Sofa", [(1, 1), (2, 1), (2, 2), (1, 2)])])


def test_activity_records_enter_and_leave(tmp_path):
    plan = _plan()
    zid = plan.zones[0].id
    a = Activity(tmp_path)
    a.update(plan, [], set(), now=1000)
    a.update(plan, [(1.5, 1.5)], {zid}, now=1001)
    a.update(plan, [(1.5, 1.5)], {zid}, now=1002)
    a.update(plan, [], set(), now=1003)
    kinds = [(e.kind, e.entered) for e in a.events]
    assert kinds.count(("zone", True)) == 1 and kinds.count(("zone", False)) == 1
    left = [e for e in a.events if e.kind == "zone" and not e.entered][0]
    assert left.stayed_s == 2
    assert a.zone_seconds[zid] == 2
    assert sum(a.heat.values()) == 2


def test_activity_saves_and_loads(tmp_path):
    plan = _plan()
    a = Activity(tmp_path)
    a.update(plan, [], set(), now=1000)
    a.update(plan, [(1.5, 1.5)], set(), now=1001)
    a.save()
    b = Activity(tmp_path)
    assert len(b.events) == len(a.events)
    assert b.heat == a.heat


def test_automation_build_and_describe():
    z = Zone("Sofa", [])
    r = ZoneRule("light.lamp", enter_after_s=30, leave_after_s=300, brightness_pct=40)
    auto = build(z, r, "Lamp")
    assert zone_entity(z) == "binary_sensor.sofa_zone"
    assert [t["id"] for t in auto["triggers"]] == ["enter", "leave"]
    on = auto["actions"][0]["choose"][0]["sequence"][0]
    assert on["action"] == "light.turn_on" and on["data"]["brightness_pct"] == 40
    text = describe(z, r, "Lamp")
    assert "30 seconds" in text and "5 minutes" in text and "40%" in text


def test_automation_enter_only():
    auto = build(Zone("Desk", []), ZoneRule("switch.fan", on_leave="none"))
    assert len(auto["triggers"]) == 1


def test_quiet_hours():
    assert not in_quiet_hours(None, 7, 3)
    assert in_quiet_hours(22, 7, 23) and in_quiet_hours(22, 7, 2)
    assert not in_quiet_hours(22, 7, 12)
    assert in_quiet_hours(9, 17, 10) and not in_quiet_hours(9, 17, 17)


def test_engine_hides_ghosts_and_outside_points(tmp_path):
    from floorplan_presence.config import Settings
    from floorplan_presence.engine import Engine
    from floorplan_presence.models import Sensor
    from floorplan_presence.sources import Target

    class Fake:
        def __init__(self):
            self.out = []

        def targets(self, plan, now):
            return self.out

    e = Engine(Settings(data_dir=tmp_path, simulate=True))
    e.plan = Floorplan(width=4, height=4, rooms=[Room("R", [(0, 0), (4, 0), (4, 4), (0, 4)])],
                       sensors=[Sensor("s", 4, 2, angle_deg=180, id="s1")])
    fake = Fake()
    e.simulator = fake  # used as the source while simulating
    fake.out = [Target("s1", 1, 0, 2000), Target("s1", 2, 0, 9000)]  # second one is 9 m away: outside
    e.tick(0.0)
    assert e.people == []  # too new to show
    e.tick(1.0)
    assert len(e.people) == 1 and abs(e.people[0].raw[0] - 2) < 0.01
    assert len(e.raw_targets) == 2
    fake.out = []
    e.tick(1.5)
    assert len(e.people) == 1  # missed briefly: kept
    e.tick(3.0)
    assert e.people == []
    # Someone walks back in minutes later: they must show again.
    fake.out = [Target("s1", 1, 0, 2000)]
    e.tick(300.0)
    assert e.people == []  # too new to show
    e.tick(300.5)
    e.tick(301.0)
    assert len(e.people) == 1
