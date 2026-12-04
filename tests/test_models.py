import json

from floorplan_presence.models import Floorplan, sample_floorplan
from floorplan_presence.store import Store


def test_save_and_load(tmp_path):
    plan = sample_floorplan()
    store = Store(tmp_path)
    store.save(plan)
    loaded = store.load()
    assert loaded == Floorplan.from_dict(json.loads(json.dumps(plan.to_dict())))
    assert [z.name for z in loaded.zones] == ["Sofa", "Desk"]


def test_broken_file_is_kept_aside(tmp_path):
    (tmp_path / "floorplan.json").write_text("{not json")
    plan = Store(tmp_path).load()
    assert plan.rooms  # sample plan
    assert (tmp_path / "floorplan.broken.json").exists()
