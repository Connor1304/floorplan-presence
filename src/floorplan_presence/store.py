"""Saves and loads the floorplan as a JSON file."""

from __future__ import annotations

import json
import logging
from pathlib import Path

from .models import Floorplan, sample_floorplan

log = logging.getLogger(__name__)


class Store:
    def __init__(self, data_dir: Path) -> None:
        self.path = data_dir / "floorplan.json"

    def load(self) -> Floorplan:
        if self.path.exists():
            try:
                return Floorplan.from_dict(json.loads(self.path.read_text()))
            except (ValueError, KeyError, TypeError) as e:
                backup = self.path.with_suffix(".broken.json")
                self.path.replace(backup)
                log.error("Couldn't read %s (%s). Moved it to %s and started fresh.", self.path, e, backup)
        return sample_floorplan()

    def save(self, plan: Floorplan) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(plan.to_dict(), indent=2))
        tmp.replace(self.path)  # write-then-rename so a crash can't leave half a file
