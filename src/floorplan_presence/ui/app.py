"""The web app.

The plan fills the screen (top half on a phone); a panel with four tabs sits
beside it (below it on a phone, with the tabs along the bottom):

- Now: who's where, and for how long
- Zones: zones, presets, notifications and Home Assistant automations
- History: today's timeline and time spent per zone
- Setup: drawing, sensors, calibration, tracing, connections

Written with NiceGUI, so it's all Python. The plan is SVG (see drawing.py),
redrawn when something changes; people move on a separate layer.
"""

from __future__ import annotations

import asyncio
import base64
import inspect
import json
import math
import mimetypes
import re
import time
from datetime import datetime
from html import escape
from pathlib import Path

from nicegui import app, ui
from nicegui.events import GenericEventArguments, MouseEventArguments

from .. import automations
from ..calibration import calibrate
from ..engine import Engine
from ..geometry import point_in_polygon, snap
from ..models import Floorplan, Point, Room, Sensor, Zone
from . import drawing
from .drawing import View, to_plan
from .theme import CSS, DRAG_JS, HEAD

TABS = [("now", "home", "Now"), ("zones", "select_all", "Zones"), ("history", "history", "History"), ("setup", "tune", "Setup")]
PRESETS = {"Sofa": (2.1, 0.95), "Bed": (2.0, 1.6), "Desk": (1.4, 0.8), "Doorway": (1.0, 0.7), "Armchair": (0.9, 0.9)}
DRAW_HINTS = {
    "room": "Tap each corner of the room. Tap the first corner again to finish.",
    "zone": "Tap each corner of the zone. Tap the first corner again to finish.",
    "sensor": "Tap where the sensor is mounted on the wall.",
    "calibrate": "Tap a spot you can stand on, then go and stand there.",
}


def ago(seconds: float) -> str:
    m = int(seconds // 60)
    if m < 1:
        return "under a minute"
    if m < 60:
        return f"{m} min"
    h, m = divmod(m, 60)
    return f"{h} h {m} min" if m else f"{h} h"


def people(n: int) -> str:
    return f"{n} {'person' if n == 1 else 'people'}"


def icon(name: str):
    return ui.label(name).classes("mi")


def join(names: list[str]) -> str:
    return names[0] if len(names) == 1 else ", ".join(names[:-1]) + " and " + names[-1]


class FloorplanApp:
    def __init__(self, engine: Engine) -> None:
        self.e = engine
        self.tab = "now"
        self.page: tuple[str, str] | None = None
        self.selected: tuple[str, str] | None = None
        self.mode = ""  # "", "room", "zone", "sensor", "calibrate"
        self.draft: list[Point] = []
        self.heat_on = False
        self.history_filter = "all"
        self.calib: dict | None = None
        self.rule: dict = {}
        self.arm_delete = ""
        self.connect_status = ""
        self.notify_status = ""
        self.auto_status = ""
        self._drag: dict | None = None
        self._sig: dict[str, object] = {}
        self._bg_version = int(time.time())
        self.build()

    @property
    def plan(self):
        return self.e.plan

    # ================= layout =================

    def build(self) -> None:
        w, h = drawing.size_px(self.plan)
        with ui.element("div").classes("frame"):
            with ui.element("div").classes("planside"):
                with ui.element("div").classes("head"):
                    with ui.element("div"):
                        self.home_label = ui.label(self.plan.name).classes("home")
                        self.summary = ui.html("", sanitize=False).classes("summary")
                with ui.element("div").classes("sheet").style(f"--ratio:{w / h:.4f}"):
                    self.image = ui.interactive_image(size=(w, h), content="", on_mouse=self.on_plan_click,
                                                      events=["click"], sanitize=False).classes("fp-plan")
                    self.live = self.image.add_layer()
                    self.people_layer = self.image.add_layer()
                    self.drawbar = ui.element("div").classes("drawbar")
            with ui.element("div").classes("panel"):
                self.tabs = ui.element("div").classes("tabs")
                self.body = ui.element("div").classes("panel-body")
        ui.on("fp_drag", self.on_drag)
        self.render_tabs()
        self.render_panel()
        self.redraw()
        ui.timer(0.1, self.tick)

    # ================= navigation =================

    def go(self, tab: str, page: tuple[str, str] | None = None) -> None:
        if (tab, page) != (self.tab, self.page):
            self.arm_delete = self.auto_status = self.connect_status = self.notify_status = ""
        if self.mode == "calibrate" and page != self.page:
            self.calib, self.mode = None, ""
        self.tab, self.page = tab, page
        if page and page[0] in ("zone", "room", "sensor"):
            self.selected = page
        elif page is None:
            self.selected = None
        self.render_tabs()
        self.render_panel()
        self.redraw()

    def render_tabs(self) -> None:
        self.tabs.clear()
        with self.tabs:
            for key, ic, label in TABS:
                with ui.element("div").classes("tab" + (" on" if key == self.tab else "")).on("click", lambda k=key: self.go(k)):
                    icon(ic)
                    ui.label(label)

    # ================= plan =================

    def view(self) -> View:
        bg = f"media/{self.plan.background}?v={self._bg_version}" if self.plan.background else ""
        return View(
            selected=self.selected,
            handles=bool(self.selected) and self.tab in ("setup", "zones") and not self.mode,
            draft=self.draft,
            draft_kind=self.mode,
            heat=self.e.activity.heat if self.heat_on else None,
            spots=[s["spot"] for s in self.calib["spots"]] if self.calib else [],
            background_url=bg,
        )

    def redraw(self) -> None:
        self.image.content = drawing.draw(self.plan, self.view())
        self._sig.pop("live", None)
        self.render_drawbar()

    def render_drawbar(self) -> None:
        self.drawbar.clear()
        self.drawbar.set_visibility(bool(self.mode))
        if not self.mode:
            return
        with self.drawbar:
            ui.label(DRAW_HINTS[self.mode]).classes("grow")
            if self.mode in ("room", "zone") and len(self.draft) >= 3:
                self.btn(f"Finish ({len(self.draft)} corners)", self.finish_draft, "primary")
            self.btn("Done" if self.mode == "calibrate" else "Cancel", self.cancel_mode)

    def cancel_mode(self) -> None:
        self.mode, self.draft, self.calib = "", [], None
        self.redraw()
        self.render_panel()

    def start_mode(self, mode: str) -> None:
        self.mode, self.draft = mode, []
        if mode in ("room", "zone", "sensor"):
            self.selected = None
        self.redraw()
        self.render_panel()

    def on_plan_click(self, e: MouseEventArguments) -> None:
        p = to_plan(e.image_x, e.image_y)
        if self.mode in ("room", "zone"):
            q = snap(p)
            if len(self.draft) >= 3 and math.dist(q, self.draft[0]) < 0.35:
                self.finish_draft()
                return
            if not self.draft or q != self.draft[-1]:
                self.draft.append(q)
            self.redraw()
        elif self.mode == "sensor":
            q = snap(p, 0.05)
            cx, cy = self.plan.width / 2, self.plan.height / 2
            s = Sensor(f"Sensor {len(self.plan.sensors) + 1}", q[0], q[1],
                       angle_deg=round(math.degrees(math.atan2(cy - q[1], cx - q[0])) % 360))
            self.e.snapshot()
            self.plan.sensors.append(s)
            self.e.plan_changed()
            self.mode = ""
            self.go("setup", ("sensor", s.id))
        elif self.mode == "calibrate" and self.calib:
            spots = self.calib["spots"]
            if spots and spots[-1]["reading"] is None:
                spots[-1]["spot"] = snap(p, 0.05)
            else:
                spots.append({"spot": snap(p, 0.05), "reading": None})
            self.calib["result"] = None
            self.redraw()
            self.render_panel()
        else:
            hit = self.pick(p)
            if not hit:
                if self.selected:
                    self.selected = None
                    self.redraw()
                return
            kind, item_id = hit
            self.go("zones" if kind == "zone" else "setup", (kind, item_id))

    def pick(self, p: Point) -> tuple[str, str] | None:
        for s in self.plan.sensors:
            if math.dist(p, (s.x, s.y)) < 0.4:
                return ("sensor", s.id)
        for z in reversed(self.plan.zones):
            if point_in_polygon(p, z.points):
                return ("zone", z.id)
        for r in reversed(self.plan.rooms):
            if point_in_polygon(p, r.points):
                return ("room", r.id)
        return None

    def finish_draft(self) -> None:
        if len(self.draft) < 3:
            return
        self.e.snapshot()
        if self.mode == "room":
            item = Room(f"Room {len(self.plan.rooms) + 1}", self.draft)
            self.plan.rooms.append(item)
            dest = ("setup", ("room", item.id))
        else:
            item = Zone(f"Zone {len(self.plan.zones) + 1}", self.draft)
            self.plan.zones.append(item)
            dest = ("zones", ("zone", item.id))
        self.e.plan_changed()
        self.mode, self.draft = "", []
        self.go(*dest)

    def on_drag(self, e: GenericEventArguments) -> None:
        a = e.args
        drag_id, phase = a["id"], a["phase"]
        x, y = to_plan(a["x"], a["y"])
        if not self._drag or self._drag["id"] != drag_id:
            self.e.snapshot()
            sx, sy = to_plan(a.get("sx", a["x"]), a.get("sy", a["y"]))
            self._drag = {"id": drag_id, "orig": json.loads(json.dumps(self.plan.to_dict())), "start": (sx, sy)}
        parts = drag_id.split(":")
        kind = parts[0]
        if kind == "v" and (item := self.find(parts[1], parts[2])):
            item.points[int(parts[3])] = snap((x, y), 0.05)
        elif kind == "m" and (item := self.find(parts[1], parts[2])):
            orig = next(i for i in self._drag["orig"][parts[1] + "s"] if i["id"] == parts[2])
            dx, dy = snap((x - self._drag["start"][0], y - self._drag["start"][1]), 0.05)
            item.points = [(px + dx, py + dy) for px, py in orig["points"]]
        elif kind == "s" and (s := self.plan.sensor(parts[1])):
            s.x, s.y = snap((x, y), 0.05)
        elif kind == "r" and (s := self.plan.sensor(parts[1])):
            s.angle_deg = round(math.degrees(math.atan2(y - s.y, x - s.x)) % 360)
        self.redraw()
        if phase == "end":
            self._drag = None
            self.e.plan_changed()
            self.render_panel()

    def find(self, kind: str, item_id: str):
        items = {"zone": self.plan.zones, "room": self.plan.rooms, "sensor": self.plan.sensors}[kind]
        return next((i for i in items if i.id == item_id), None)

    # ================= live =================

    def tick(self) -> None:
        e = self.e
        occupied = tuple(sorted(z.id for z in self.plan.zones if e.tracker.is_occupied(z.id)))
        keys = tuple(p.key for p in e.people)
        old = self._sig.get("live")
        if old != (occupied, keys):
            if not old or old[1] != keys:
                self.people_layer.content = "".join(drawing.person(p.key, *p.pos) for p in e.people)
            self.live.content = drawing.draw_live(self.plan, set(occupied))
            self._sig["live"] = (occupied, keys)
        if e.people:
            moves = [[f"fp-p-{p.key}", drawing.P(p.pos[0]), drawing.P(p.pos[1])] for p in e.people]
            ui.run_javascript(f"for (const [i,x,y] of {json.dumps(moves)}) {{const el=document.getElementById(i);"
                              "if (el) el.style.transform=`translate(${x}px,${y}px)`;}")
        summary = self.summary_html()
        if self._sig.get("summary") != summary:
            self._sig["summary"] = summary
            self.summary.content = summary
        # Lists showing live state get refreshed when that state changes, or every 20 s for the durations.
        # Pages with forms are left alone so typing isn't interrupted.
        rooms = tuple(sorted((k, v.occupied) for k, v in e.activity.rooms.items()))
        sig = (self.tab, self.page, occupied, rooms, len(e.activity.events), int(time.time() // 20),
               e.source is e.ha, e.ha.connected if e.ha else None)
        prev = self._sig.get("panel")
        self._sig["panel"] = sig
        if prev and prev != sig and prev[:2] == sig[:2] and self.page is None and self.tab in ("now", "zones", "history") and not self.mode:
            self.render_panel()

    def summary_html(self) -> str:
        e = self.e
        if not self.plan.sensors:
            return "No sensors yet. Add one in Setup."
        n = len(e.people)
        if n == 0:
            return "Nobody's home right now."
        rooms = [r.name for r in self.plan.rooms if (st := e.activity.rooms.get(r.id)) and st.occupied]
        zones = [z.name for z in self.plan.zones if e.tracker.is_occupied(z.id)]
        where = f" in the {join(rooms)}" if rooms else ""
        on = f", on the {join(zones)}" if zones else ""
        return f"<b>{people(n)} home</b>{escape(where + on)}."

    # ================= panel helpers =================

    def render_panel(self) -> None:
        self.body.clear()
        with self.body:
            {"now": self.now_tab, "zones": self.zones_tab, "history": self.history_tab, "setup": self.setup_tab}[self.tab]()

    def back(self, label: str, tab: str) -> None:
        with ui.element("div").classes("back").on("click", lambda: self.go(tab)):
            icon("chevron_left")
            ui.label(label)

    def row(self, name: str, sub: str = "", end: str = "", on: bool = False, click=None):
        r = ui.element("div").classes("row" + (" link" if click else ""))
        if click:
            r.on("click", click)
        with r:
            with ui.element("div").classes("min-w-0"):
                ui.label(name).classes("rname")
                if sub:
                    ui.label(sub).classes("rsub")
            if end:
                ui.label(end).classes("rend" + (" on" if on else ""))
            if click:
                icon("chevron_right").classes("chev")
        return r

    def field_row(self, label: str):
        r = ui.element("div").classes("row")
        with r:
            ui.label(label).classes("rname")
        return r

    def btn(self, label: str, click, kind: str = "", ic: str = ""):
        b = ui.element("div").classes(f"btn {kind}").on("click", click)
        with b:
            if ic:
                icon(ic)
            ui.label(label)
        return b

    def set_attr(self, item, attr: str, value, panel: bool = True) -> None:
        if getattr(item, attr) == value:
            return
        self.e.snapshot()
        setattr(item, attr, value)
        self.e.plan_changed()
        self.redraw()
        if panel:
            self.render_panel()

    # ================= Now =================

    def now_tab(self) -> None:
        e, now = self.e, time.time()
        if e.source is not e.ha:
            ui.label("These are pretend people, so you can try things out. Connect Home Assistant in Setup to see your real sensors.").classes("note")
        if self.plan.rooms:
            ui.label("Rooms").classes("h3")
            with ui.element("div").classes("rows"):
                for r in self.plan.rooms:
                    st = e.activity.rooms.get(r.id)
                    if st and st.occupied:
                        self.row(r.name, end=f"Someone here, {ago(now - st.since)}", on=True)
                    else:
                        self.row(r.name, end=f"Empty for {ago(now - st.since)}" if st else "Empty")
        if self.plan.zones:
            ui.label("Zones").classes("h3")
            with ui.element("div").classes("rows"):
                for z in self.plan.zones:
                    st = e.activity.zones.get(z.id)
                    on = e.tracker.is_occupied(z.id)
                    end = f"Occupied, {ago(now - st.since)}" if on and st else ("Occupied" if on else "Clear")
                    self.row(z.name, end=end, on=on, click=lambda i=z.id: self.go("zones", ("zone", i)))
        ui.label("Map").classes("h3")
        with ui.element("div").classes("rows"):
            with self.field_row("Show where time is spent"):
                ui.switch(value=self.heat_on, on_change=lambda ev: self.set_heat(ev.value)).classes("sw").style("margin-left:auto")
        ui.label("Shades the plan where people spend the most time. Handy for putting zones in the right places.").classes("note")
        if self.heat_on:
            with ui.element("div").classes("btnrow"):
                self.btn("Clear the heatmap", self.clear_heat)

    def set_heat(self, on: bool) -> None:
        self.heat_on = on
        self.redraw()
        self.render_panel()

    def clear_heat(self) -> None:
        self.e.activity.clear_heat()
        self.redraw()

    # ================= Zones =================

    def zones_tab(self) -> None:
        if self.page and self.page[0] == "zone" and (z := self.find("zone", self.page[1])):
            return self.zone_page(z)
        e = self.e
        ui.label("Zones").classes("h2")
        ui.label("Areas that switch on when someone's in them. Each one shows up in Home Assistant as an occupancy sensor.").classes("note")
        if self.plan.zones:
            with ui.element("div").classes("rows").style("margin-top:14px"):
                for z in self.plan.zones:
                    on = e.tracker.is_occupied(z.id)
                    today = e.activity.zone_seconds.get(z.id, 0)
                    self.row(z.name, sub="Occupied" if on else "Clear", end=f"{ago(today)} today" if today >= 60 else "",
                             on=on, click=lambda i=z.id: self.go("zones", ("zone", i)))
        else:
            ui.label("No zones yet. Start with one of these, then drag it into place.").classes("lead muted")
        ui.label("Add a zone").classes("h3")
        with ui.element("div").classes("presets"):
            for name in PRESETS:
                self.btn(name, lambda n=name: self.add_preset(n))
            self.btn("Draw your own", lambda: self.start_mode("zone"), "primary", "draw")
        ui.label("Presets are a typical size. Drag the corners on the plan to fit your furniture.").classes("note")

    def add_preset(self, name: str) -> None:
        w, h = PRESETS[name]
        cx, cy = self.preset_spot()
        n = sum(1 for z in self.plan.zones if z.name.startswith(name))
        corners = [(cx - w / 2, cy - h / 2), (cx + w / 2, cy - h / 2), (cx + w / 2, cy + h / 2), (cx - w / 2, cy + h / 2)]
        z = Zone(name if n == 0 else f"{name} {n + 1}", [snap(p, 0.05) for p in corners])
        self.e.snapshot()
        self.plan.zones.append(z)
        self.e.plan_changed()
        self.go("zones", ("zone", z.id))

    def preset_spot(self) -> Point:
        """Somewhere sensible for a new zone: 2 m in front of the first sensor, else the middle of the plan."""
        if self.plan.sensors:
            s = self.plan.sensors[0]
            a = math.radians(s.angle_deg)
            return (min(max(s.x + 2 * math.cos(a), 1.2), self.plan.width - 1.2), min(max(s.y + 2 * math.sin(a), 1), self.plan.height - 1))
        return (self.plan.width / 2, self.plan.height / 2)

    def zone_page(self, z: Zone) -> None:
        e, now = self.e, time.time()
        self.back("Zones", "zones")
        ui.label(z.name).classes("h2")
        on = e.tracker.is_occupied(z.id)
        st = e.activity.zones.get(z.id)
        state = f"Occupied for {ago(now - st.since)}" if on and st else ("Occupied" if on else "Clear")
        today = e.activity.zone_seconds.get(z.id, 0)
        line = ui.label(f"{state}. {ago(today)} today." if today >= 60 else f"{state}.")
        line.style("color:var(--accent-ink);font-weight:600" if on else "color:var(--ink2)")
        ui.label("Drag the corners on the plan to reshape it, or the middle to move it.").classes("note")

        ui.label("Details").classes("h3")
        with ui.element("div").classes("rows"):
            with self.field_row("Name"):
                ui.input(value=z.name, on_change=lambda ev: self.set_attr(z, "name", ev.value.strip() or z.name, panel=False)
                         ).props("dense borderless").classes("field")
            with self.field_row("Stay on after they leave"):
                holds = {0: "Off", 5: "5 s", 10: "10 s", 30: "30 s", 60: "1 min", 120: "2 min", 300: "5 min"}
                ui.select(holds, value=int(z.hold_s) if int(z.hold_s) in holds else 5,
                          on_change=lambda ev: self.set_attr(z, "hold_s", float(ev.value), panel=False)).props("dense borderless").classes("field")
        ui.label("Stops the zone flicking off when someone sits very still.").classes("note")

        ui.label("Notify my phone").classes("h3")
        with ui.element("div").classes("rows"):
            with self.field_row("When someone arrives"):
                ui.switch(value=z.notify_enter, on_change=lambda ev: self.set_attr(z, "notify_enter", ev.value, panel=False)).classes("sw").style("margin-left:auto")
            with self.field_row("When it's clear again"):
                ui.switch(value=z.notify_leave, on_change=lambda ev: self.set_attr(z, "notify_leave", ev.value, panel=False)).classes("sw").style("margin-left:auto")
        if not self.plan.notify_service:
            ui.label("Pick your phone in Setup › Notifications first. Alerts go through the Home Assistant app.").classes("note")

        ui.label("Automation").classes("h3")
        self.automation_builder(z)

        ui.label("In Home Assistant").classes("h3")
        ui.label(automations.zone_entity(z)).classes("code")
        ui.label("Use it in any automation or dashboard card. Zones are shared over MQTT, set up in Setup › Connections.").classes("note")
        self.delete_button("zone", z.id, "Delete this zone")

    def automation_builder(self, z: Zone) -> None:
        ha = self.e.ha
        if not ha or not ha.connected:
            ui.label("Connect Home Assistant in Setup to switch lights and other things from this zone.").classes("note")
            return
        r = self.rule.setdefault(z.id, {"entity": "", "enter": "turn_on", "enter_after": 10, "leave": "turn_off", "leave_after": 300, "brightness": 70})
        options = dict(ha.entities())
        with ui.element("div").classes("rows"):
            with self.field_row("Control"):
                ui.select(options, value=r["entity"] or None, with_input=True, on_change=lambda ev: self.set_rule(z, "entity", ev.value or "")
                          ).props("dense borderless options-dense placeholder='Choose a light or switch'").classes("field").style("min-width:170px")
            with self.field_row("When someone arrives"):
                ui.select({"turn_on": "Turn on", "turn_off": "Turn off", "none": "Do nothing"}, value=r["enter"],
                          on_change=lambda ev: self.set_rule(z, "enter", ev.value)).props("dense borderless").classes("field")
            if r["enter"] != "none":
                with self.field_row("After"):
                    ui.select({0: "Straight away", 5: "5 seconds", 10: "10 seconds", 30: "30 seconds", 60: "1 minute", 120: "2 minutes"},
                              value=r["enter_after"], on_change=lambda ev: self.set_rule(z, "enter_after", ev.value)).props("dense borderless").classes("field")
            if r["entity"].startswith("light.") and r["enter"] == "turn_on":
                with self.field_row("Brightness"):
                    lbl = ui.label(f"{r['brightness']}%").classes("rend")
                    ui.slider(min=5, max=100, step=5, value=r["brightness"],
                              on_change=lambda ev: (self.set_rule(z, "brightness", ev.value, rerender=False), lbl.set_text(f"{ev.value}%"))
                              ).style("max-width:150px;margin-left:12px")
            with self.field_row("When it's empty"):
                ui.select({"turn_off": "Turn off", "turn_on": "Turn on", "none": "Do nothing"}, value=r["leave"],
                          on_change=lambda ev: self.set_rule(z, "leave", ev.value)).props("dense borderless").classes("field")
            if r["leave"] != "none":
                with self.field_row("After"):
                    ui.select({30: "30 seconds", 60: "1 minute", 120: "2 minutes", 300: "5 minutes", 600: "10 minutes", 1800: "30 minutes"},
                              value=r["leave_after"], on_change=lambda ev: self.set_rule(z, "leave_after", ev.value)).props("dense borderless").classes("field")
        if r["entity"]:
            ui.label(automations.describe(z, self.make_rule(r), options.get(r["entity"], ""))).classes("sentence")
            with ui.element("div").classes("btnrow"):
                self.btn("Save to Home Assistant", lambda: self.save_automation(z), "primary")
        if self.auto_status:
            ui.label(self.auto_status).classes("status " + ("bad" if self.auto_status.startswith("Couldn't") else "ok"))

    def make_rule(self, r: dict) -> automations.ZoneRule:
        return automations.ZoneRule(r["entity"], r["enter"], int(r["enter_after"]), r["leave"], int(r["leave_after"]),
                                    int(r["brightness"]) if r["entity"].startswith("light.") else None)

    def set_rule(self, z: Zone, key: str, value, rerender: bool = True) -> None:
        self.rule[z.id][key] = value
        self.auto_status = ""
        if rerender:
            self.render_panel()

    async def save_automation(self, z: Zone) -> None:
        rule = self.make_rule(self.rule[z.id])
        name = self.e.ha.names.get(rule.entity_id, "")
        try:
            await self.e.ha.create_automation(automations.automation_id(z, rule), automations.build(z, rule, name))
            self.auto_status = "Saved. It's in Home Assistant under Settings › Automations."
        except Exception as ex:
            self.auto_status = f"Couldn't save it: {ex}"
        self.render_panel()

    def delete_button(self, kind: str, item_id: str, label: str) -> None:
        armed = self.arm_delete == f"{kind}:{item_id}"
        with ui.element("div").classes("btnrow").style("margin-top:30px"):
            self.btn("Tap again to delete" if armed else label, lambda: self.delete(kind, item_id), "danger")

    def delete(self, kind: str, item_id: str) -> None:
        key = f"{kind}:{item_id}"
        if self.arm_delete != key:
            self.arm_delete = key
            self.render_panel()
            return
        self.e.snapshot()
        items = {"zone": self.plan.zones, "room": self.plan.rooms, "sensor": self.plan.sensors}[kind]
        items[:] = [i for i in items if i.id != item_id]
        self.e.plan_changed()
        self.go("zones" if kind == "zone" else "setup")
        self.toast("Deleted. Undo is in Setup.")

    def toast(self, message: str, **kw) -> None:
        """Pop-up message. Opened from the plan, which is never rebuilt, so it
        still works when the button that asked for it has just been removed."""
        with self.image:
            ui.notify(message, **kw)

    # ================= History =================

    def history_tab(self) -> None:
        e = self.e
        ui.label("Today").classes("h2")
        secs = e.activity.zone_seconds
        if self.plan.zones:
            ui.label("Time in each zone").classes("h3")
            top = max([secs.get(z.id, 0) for z in self.plan.zones] + [60])
            with ui.element("div").classes("bars"):
                for z in sorted(self.plan.zones, key=lambda z: -secs.get(z.id, 0)):
                    v = secs.get(z.id, 0)
                    with ui.element("div").classes("bar"):
                        ui.label(z.name).classes("n")
                        with ui.element("div").classes("track"):
                            ui.element("div").classes("fill").style(f"width:{100 * v / top:.1f}%")
                        ui.label(ago(v) if v >= 60 else "<1 min" if v > 0 else "–").classes("v")
        ui.label("Comings and goings").classes("h3")
        with ui.element("div").classes("seg"):
            for key, label in (("all", "Everything"), ("zone", "Zones"), ("room", "Rooms")):
                with ui.element("div").classes("on" if self.history_filter == key else "").on("click", lambda k=key: self.set_filter(k)):
                    ui.label(label)
        events = [ev for ev in reversed(e.activity.today()) if self.history_filter in ("all", ev.kind)][:80]
        if not events:
            ui.label("Nothing yet today. Each time someone arrives in or leaves a room or zone, it's listed here.").classes("note")
            return
        with ui.element("div").classes("tl"):
            for ev in events:
                with ui.element("div").classes("ev"):
                    ui.label(datetime.fromtimestamp(ev.t).strftime("%H:%M")).classes("t")
                    with ui.element("div").classes("what" + (" in" if ev.entered else "")):
                        if ev.entered:
                            ui.html(f"Someone arrived in <b>{escape(ev.name)}</b>", sanitize=False)
                        else:
                            ui.html(f"<b>{escape(ev.name)}</b> emptied", sanitize=False)
                            if ev.stayed_s:
                                ui.label(f"after {ago(ev.stayed_s)}").classes("d")

    def set_filter(self, key: str) -> None:
        self.history_filter = key
        self.render_panel()

    # ================= Setup =================

    def setup_tab(self) -> None:
        if self.page:
            kind, item_id = self.page
            if kind == "sensor" and (s := self.plan.sensor(item_id)):
                return self.sensor_page(s)
            if kind == "room" and (r := self.find("room", item_id)):
                return self.room_page(r)
            pages = {"trace": self.trace_page, "plan": self.plan_page, "connect": self.connect_page, "notify": self.notify_page}
            if kind in pages:
                return pages[kind]()
        e = self.e
        ui.label("Setup").classes("h2")
        ui.label("Tap anything on the plan to edit it, and drag the handles to move things.").classes("note")

        ui.label("Floorplan").classes("h3")
        with ui.element("div").classes("rows"):
            self.row("Draw a room", click=lambda: self.start_mode("room"))
            self.row("Trace over a picture", sub="A photo, screenshot or estate agent's plan",
                     end="On" if self.plan.background else "", click=lambda: self.go("setup", ("trace", "")))
            self.row("Size and name", end=f"{self.plan.width:.2f} × {self.plan.height:.2f} m", click=lambda: self.go("setup", ("plan", "")))
        with ui.element("div").classes("btnrow"):
            b = self.btn(f"Undo last change ({len(e.history)})" if e.history else "Nothing to undo", self.undo, "", "undo")
            if not e.history:
                b.style("opacity:.5;pointer-events:none")

        ui.label("Sensors").classes("h3")
        with ui.element("div").classes("rows"):
            for s in self.plan.sensors:
                n = sum(1 for p in e.people if p.sensor_id == s.id)
                linked = "Pretend data" if e.source is not e.ha else (s.ha_prefix or "Not linked to Home Assistant")
                self.row(s.name, sub=linked, end=f"Sees {people(n)}" if n else "", on=bool(n), click=lambda i=s.id: self.go("setup", ("sensor", i)))
            self.row("Add a sensor", click=lambda: self.start_mode("sensor"))

        if self.plan.rooms:
            ui.label("Rooms").classes("h3")
            with ui.element("div").classes("rows"):
                for r in self.plan.rooms:
                    self.row(r.name, end=f"{drawing.area(r.points):.1f} m²", click=lambda i=r.id: self.go("setup", ("room", i)))

        ui.label("Connections").classes("h3")
        with ui.element("div").classes("rows"):
            ha_state = ("Connected" if e.ha.connected else "Can't reach it") if e.ha else "Not set up"
            self.row("Home Assistant and MQTT", end=ha_state, click=lambda: self.go("setup", ("connect", "")))
            phone = self.plan.notify_service.replace("mobile_app_", "").replace("_", " ")
            self.row("Notifications", end=phone.capitalize() if phone else "Off", click=lambda: self.go("setup", ("notify", "")))

    def undo(self) -> None:
        if self.e.undo():
            self.selected, self.page = None, None
            self.redraw()
            self.render_panel()
            self.toast("Undone")

    def sensor_page(self, s: Sensor) -> None:
        e = self.e
        self.back("Setup", "setup")
        ui.label(s.name).classes("h2")
        n = sum(1 for p in e.people if p.sensor_id == s.id)
        ui.label(f"Sees {people(n)} right now." if n else "Nobody in view.").classes("muted")
        ui.label("Drag the sensor to move it, and the orange handle to turn it.").classes("note")
        with ui.element("div").classes("rows").style("margin-top:14px"):
            with self.field_row("Name"):
                ui.input(value=s.name, on_change=lambda ev: self.set_attr(s, "name", ev.value.strip() or s.name, panel=False)).props("dense borderless").classes("field")
            with self.field_row("Facing"):
                lbl = ui.label(f"{s.angle_deg:.0f}°").classes("rend")
                ui.slider(min=0, max=359, step=1, value=s.angle_deg,
                          on_change=lambda ev: (self.set_attr(s, "angle_deg", float(ev.value), panel=False), lbl.set_text(f"{ev.value:.0f}°"))
                          ).style("max-width:170px;margin-left:12px")
            with self.field_row("Left and right swapped"):
                ui.switch(value=s.flipped, on_change=lambda ev: self.set_attr(s, "flipped", ev.value, panel=False)).classes("sw").style("margin-left:auto")
            with self.field_row("Home Assistant device"):
                devices = e.ha.ld2450_devices() if e.ha else []
                if devices:
                    opts = {"": "None", **{d: d.replace("_", " ").capitalize() for d in devices}}
                    if s.ha_prefix and s.ha_prefix not in opts:
                        opts[s.ha_prefix] = s.ha_prefix
                    ui.select(opts, value=s.ha_prefix, on_change=lambda ev: self.set_attr(s, "ha_prefix", ev.value or "", panel=False)
                              ).props("dense borderless").classes("field")
                else:
                    ui.input(value=s.ha_prefix, placeholder="living_room_radar",
                             on_change=lambda ev: self.set_attr(s, "ha_prefix", (ev.value or "").strip(), panel=False)).props("dense borderless").classes("field")
        if not devices:
            ui.label("The start of your LD2450's entity names in Home Assistant, before _target_1_x.").classes("note")
        ui.label("Calibrate").classes("h3")
        self.calibration_panel(s)
        self.delete_button("sensor", s.id, "Remove this sensor")

    def calibration_panel(self, s: Sensor) -> None:
        c = self.calib if self.calib and self.calib["sensor"] == s.id else None
        if not c:
            ui.label("Not sure exactly where the sensor is, or which way it points? Stand on 3 or 4 spots and the app works it out.").classes("note")
            with ui.element("div").classes("btnrow"):
                self.btn("Start calibrating", lambda: self.start_calibration(s), "primary")
            return
        spots = c["spots"]
        waiting = bool(spots) and spots[-1]["reading"] is None
        if waiting:
            ui.label("Now stand on that spot, sway gently so the radar notices you, and press Capture.").classes("note")
        else:
            ui.label(f"Spot {len(spots) + 1}: tap somewhere on the plan you can stand. Spread the spots out.").classes("note")
        captured = [q for q in spots if q["reading"] is not None]
        result = c.get("result")
        if spots:
            with ui.element("div").classes("rows").style("margin-top:10px"):
                k = 0
                for i, sp in enumerate(spots, 1):
                    end = "Waiting"
                    if sp["reading"] is not None:
                        end = f"Off by {result.misses_m[k] * 100:.0f} cm" if result else "Captured"
                        k += 1
                    self.row(f"Spot {i}", sub=f"{sp['spot'][0]:.2f} m across, {sp['spot'][1]:.2f} m down", end=end)
        with ui.element("div").classes("btnrow"):
            if waiting:
                self.btn("Capture", lambda: self.capture(s), "primary")
            if len(captured) >= 3 and not result:
                self.btn("Work it out", self.solve, "primary")
            self.btn("Cancel", self.cancel_mode)
        if result:
            moved = math.dist((result.x, result.y), (s.x, s.y)) * 100
            ui.label(f"The sensor is at {result.x:.2f} m across and {result.y:.2f} m down, facing {result.angle_deg:.0f}°"
                     f"{', with left and right swapped' if result.flipped else ''}. That's {moved:.0f} cm from where it's drawn, "
                     f"and the spots line up to within {result.rms_m * 100:.0f} cm on average.").classes("sentence")
            with ui.element("div").classes("btnrow"):
                self.btn("Use this position", lambda: self.apply_calibration(s), "primary")

    def start_calibration(self, s: Sensor) -> None:
        self.calib = {"sensor": s.id, "spots": [], "result": None}
        self.mode = "calibrate"
        self.redraw()
        self.render_panel()

    def capture(self, s: Sensor) -> None:
        sp = self.calib["spots"][-1]
        reading = self.e.reading_for(s.id, sp["spot"])
        if reading is None:
            self.toast("The sensor can't see anyone. Stand in front of it and move a little.")
            return
        sp["reading"] = reading
        self.render_panel()

    def solve(self) -> None:
        done = [q for q in self.calib["spots"] if q["reading"] is not None]
        self.calib["result"] = calibrate([q["spot"] for q in done], [q["reading"] for q in done])
        self.render_panel()

    def apply_calibration(self, s: Sensor) -> None:
        r = self.calib["result"]
        self.e.snapshot()
        s.x, s.y, s.angle_deg, s.flipped = round(r.x, 2), round(r.y, 2), float(round(r.angle_deg)), r.flipped
        self.e.plan_changed()
        self.calib, self.mode = None, ""
        self.redraw()
        self.render_panel()
        self.toast("Sensor moved to the calibrated position")

    def room_page(self, r: Room) -> None:
        self.back("Setup", "setup")
        ui.label(r.name).classes("h2")
        st = self.e.activity.rooms.get(r.id)
        ui.label("Someone's here." if st and st.occupied else "Empty.").classes("muted")
        ui.label("Drag the corners on the plan to reshape it, or the middle to move it.").classes("note")
        with ui.element("div").classes("rows").style("margin-top:14px"):
            with self.field_row("Name"):
                ui.input(value=r.name, on_change=lambda ev: self.set_attr(r, "name", ev.value.strip() or r.name, panel=False)).props("dense borderless").classes("field")
            with self.field_row("Floor area"):
                ui.label(f"{drawing.area(r.points):.1f} m²").classes("rend")
        self.delete_button("room", r.id, "Delete this room")

    def trace_page(self) -> None:
        self.back("Setup", "setup")
        ui.label("Trace over a picture").classes("h2")
        ui.label("Add a picture of your floorplan, then draw your rooms on top of it. It's fitted to the plan's size, "
                 "so set that to match the picture first.").classes("note")
        ui.upload(on_upload=self.on_upload, auto_upload=True, max_file_size=15_000_000).props(
            "accept='image/*' flat bordered label='Choose a picture'").classes("w-full").style("margin-top:14px")
        if self.plan.background:
            with ui.element("div").classes("rows").style("margin-top:14px"):
                with self.field_row("Picture strength"):
                    lbl = ui.label(f"{self.plan.background_opacity * 100:.0f}%").classes("rend")
                    ui.slider(min=0.1, max=1, step=0.05, value=self.plan.background_opacity,
                              on_change=lambda ev: (self.set_attr(self.plan, "background_opacity", float(ev.value), panel=False),
                                                    lbl.set_text(f"{ev.value * 100:.0f}%"))).style("max-width:160px;margin-left:12px")
            with ui.element("div").classes("btnrow"):
                self.btn("Draw a room over it", lambda: self.start_mode("room"), "primary")
                self.btn("Remove the picture", self.remove_background, "danger")

    async def on_upload(self, e) -> None:
        suffix = Path(e.file.name or "").suffix.lower()
        ext = suffix if suffix in (".png", ".jpg", ".jpeg", ".webp", ".gif") else ".png"
        dest = self.e.settings.data_dir / "media" / f"background{ext}"
        dest.parent.mkdir(parents=True, exist_ok=True)
        result = e.file.save(dest)
        if inspect.isawaitable(result):
            await result
        self.plan.background = dest.name
        self._bg_version = int(time.time())
        self.e.plan_changed()
        self.redraw()
        self.render_panel()

    def remove_background(self) -> None:
        self.plan.background = ""
        self.e.plan_changed()
        self.redraw()
        self.render_panel()

    def plan_page(self) -> None:
        self.back("Setup", "setup")
        ui.label("Size and name").classes("h2")
        ui.label("The outside size of your home: the longest wall each way.").classes("note")
        with ui.element("div").classes("rows").style("margin-top:14px"):
            with self.field_row("Home name"):
                ui.input(value=self.plan.name, on_change=lambda ev: self.rename(ev.value)).props("dense borderless").classes("field")
            with self.field_row("Width"):
                w = ui.number(value=self.plan.width, min=1, max=100, step=0.05, format="%.2f", suffix="m").props("dense borderless").classes("field").style("max-width:110px")
            with self.field_row("Depth"):
                h = ui.number(value=self.plan.height, min=1, max=100, step=0.05, format="%.2f", suffix="m").props("dense borderless").classes("field").style("max-width:110px")
        with ui.element("div").classes("btnrow"):
            self.btn("Apply size", lambda: self.resize(w.value, h.value), "primary")
        ui.label("Plan file").classes("h3")
        ui.label("Save your whole plan, picture included, as one file. Load it here or on another setup "
                 "to copy it across. Loading replaces the current plan (Undo brings it back).").classes("note")
        with ui.element("div").classes("btnrow"):
            self.btn("Download plan file", self.export_plan)
        ui.upload(on_upload=self.import_plan, auto_upload=True, max_file_size=20_000_000).props(
            "accept='.json,application/json' flat bordered label='Load a plan file'").classes("w-full").style("margin-top:10px")

    def export_plan(self) -> None:
        data = self.plan.to_dict()
        if self.plan.background:
            pic = self.e.settings.data_dir / "media" / self.plan.background
            if pic.exists():
                mime = mimetypes.guess_type(pic.name)[0] or "image/png"
                data["background_data"] = f"data:{mime};base64,{base64.b64encode(pic.read_bytes()).decode()}"
        name = re.sub(r"[^A-Za-z0-9]+", "-", self.plan.name).strip("-").lower() or "floorplan"
        ui.download(json.dumps(data, indent=1).encode(), f"{name}.json", "application/json")

    async def import_plan(self, e) -> None:
        raw = e.file.read()
        if inspect.isawaitable(raw):
            raw = await raw
        try:
            data = json.loads(raw)
            plan = Floorplan.from_dict(data)
        except (ValueError, KeyError, TypeError) as err:
            self.toast(f"That file isn't a plan file ({err}).", type="negative")
            return
        pic = data.get("background_data", "")
        if pic.startswith("data:image/") and ";base64," in pic:
            head, b64 = pic.split(";base64,", 1)
            ext = {"image/jpeg": ".jpg", "image/png": ".png", "image/webp": ".webp"}.get(head[5:], ".png")
            dest = self.e.settings.data_dir / "media" / f"background{ext}"
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(base64.b64decode(b64))
            plan.background = dest.name
        elif plan.background and not (self.e.settings.data_dir / "media" / plan.background).exists():
            plan.background = ""
        self.e.snapshot()
        self.e.plan = plan
        self.e.plan_changed()
        ui.navigate.reload()

    def rename(self, name: str) -> None:
        name = (name or "").strip()
        if name:
            self.plan.name = name
            self.e.plan_changed()
            self.home_label.text = name

    def resize(self, w, h) -> None:
        if not w or not h:
            return
        self.e.snapshot()
        self.plan.width, self.plan.height = float(w), float(h)
        self.e.plan_changed()
        ui.navigate.reload()  # the drawing area takes its size when the page loads

    def connect_page(self) -> None:
        e, s = self.e, self.e.settings
        self.back("Setup", "setup")
        ui.label("Connections").classes("h2")
        if s.addon:
            ui.label("Running inside Home Assistant, so it's connected automatically.").classes("note")
            return
        ui.label("Home Assistant").classes("h3")
        with ui.element("div").classes("rows"):
            with self.field_row("Address"):
                url = ui.input(value=s.ha_rest_url, placeholder="http://homeassistant.local").props("dense borderless").classes("field")
            with self.field_row("Access token"):
                tok = ui.input(value=s.ha_token, password=True, placeholder="Paste it here").props("dense borderless").classes("field")
        ui.label("To make a token in Home Assistant, click your name at the bottom left, open Security, "
                 "then Long-lived access tokens. It's only saved on the computer running this app.").classes("note")
        ui.label("MQTT, so zones appear in Home Assistant").classes("h3")
        with ui.element("div").classes("rows"):
            with self.field_row("Broker address"):
                mh = ui.input(value=s.mqtt_host, placeholder="homeassistant.local").props("dense borderless").classes("field")
            with self.field_row("Port"):
                mp = ui.number(value=s.mqtt_port, format="%.0f").props("dense borderless").classes("field").style("max-width:90px")
            with self.field_row("Username"):
                mu = ui.input(value=s.mqtt_user).props("dense borderless").classes("field")
            with self.field_row("Password"):
                mw = ui.input(value=s.mqtt_password, password=True).props("dense borderless").classes("field")

        async def save() -> None:
            self.connect_status = "Connecting…"
            self.render_panel()
            await e.reconnect((url.value or "").strip(), (tok.value or "").strip(), (mh.value or "").strip(),
                              int(mp.value or 1883), mu.value or "", mw.value or "")
            for _ in range(30):
                if not e.ha or e.ha.connected or e.ha.last_error:
                    break
                await asyncio.sleep(0.2)
            if e.ha and e.ha.connected:
                self.connect_status = "Connected to Home Assistant."
            elif e.ha:
                self.connect_status = f"Couldn't connect: {e.ha.last_error or 'no answer'}. Check the address and token."
            else:
                self.connect_status = "Saved. Using pretend people until Home Assistant is set up."
            self.redraw()
            self.render_panel()

        with ui.element("div").classes("btnrow"):
            self.btn("Save and connect", save, "primary")
        if self.connect_status:
            ok = self.connect_status.startswith(("Connected", "Saved", "Connecting"))
            ui.label(self.connect_status).classes("status " + ("ok" if ok else "bad"))
        if e.ha:
            ui.label("While you're setting up").classes("h3")
            with ui.element("div").classes("rows"):
                with self.field_row("Use pretend people"):
                    ui.switch(value=e.simulating, on_change=lambda ev: e.use_simulator(ev.value)).classes("sw").style("margin-left:auto")

    def notify_page(self) -> None:
        e = self.e
        self.back("Setup", "setup")
        ui.label("Notifications").classes("h2")
        ui.label("Alerts go to the Home Assistant app on your phone, so they reach you when you're out too. "
                 "Turn them on for each zone in the Zones tab.").classes("note")
        if not e.ha or not e.ha.connected:
            ui.label("Connect Home Assistant first, in Setup › Connections.").classes("status bad")
            return
        services = sorted(e.ha.notify_services, key=lambda sv: (not sv.startswith("mobile_app_"), sv))
        opts = {"": "Off", **{sv: sv.replace("mobile_app_", "").replace("_", " ").capitalize() for sv in services}}
        hours = {-1: "Off", **{h: f"{h:02d}:00" for h in range(24)}}
        with ui.element("div").classes("rows").style("margin-top:14px"):
            with self.field_row("Send to"):
                ui.select(opts, value=self.plan.notify_service if self.plan.notify_service in opts else "",
                          on_change=lambda ev: self.set_attr(self.plan, "notify_service", ev.value or "")).props("dense borderless").classes("field")
            with self.field_row("Quiet from"):
                ui.select(hours, value=-1 if self.plan.quiet_start is None else self.plan.quiet_start,
                          on_change=lambda ev: self.set_attr(self.plan, "quiet_start", None if ev.value == -1 else ev.value, panel=False)
                          ).props("dense borderless").classes("field")
            with self.field_row("Until"):
                ui.select(hours, value=-1 if self.plan.quiet_end is None else self.plan.quiet_end,
                          on_change=lambda ev: self.set_attr(self.plan, "quiet_end", None if ev.value == -1 else ev.value, panel=False)
                          ).props("dense borderless").classes("field")
        ui.label("Nothing is sent during quiet hours.").classes("note")

        async def test() -> None:
            ok = await e.send_notification("Test from Floorplan Presence. Notifications are working.")
            self.notify_status = "Sent. Check your phone." if ok else f"Couldn't send it: {e.notify_error}"
            self.render_panel()

        if self.plan.notify_service:
            with ui.element("div").classes("btnrow"):
                self.btn("Send a test", test)
        if self.notify_status:
            ui.label(self.notify_status).classes("status " + ("ok" if self.notify_status.startswith("Sent") else "bad"))


class IngressPrefix:
    """Home Assistant's sidebar (ingress) serves the app under a path prefix.

    It sends that prefix as X-Ingress-Path; NiceGUI reads X-Forwarded-Prefix.
    """

    def __init__(self, inner) -> None:
        self.inner = inner

    async def __call__(self, scope, receive, send):
        if scope["type"] in ("http", "websocket"):
            headers = dict(scope.get("headers") or [])
            if b"x-ingress-path" in headers and b"x-forwarded-prefix" not in headers:
                scope = dict(scope)
                scope["headers"] = [*scope["headers"], (b"x-forwarded-prefix", headers[b"x-ingress-path"])]
        await self.inner(scope, receive, send)


def setup(engine: Engine) -> None:
    app.add_middleware(IngressPrefix)

    @app.get("/healthz")
    async def healthz():
        # Used by Home Assistant's add-on watchdog: if the app stops answering,
        # the Supervisor restarts it. Answering at all proves the event loop runs.
        return {"ok": True, "ha": bool(engine.ha and engine.ha.connected), "people": len(engine.people)}

    app.on_startup(engine.start)
    app.on_shutdown(engine.stop)
    media = engine.settings.data_dir / "media"  # only pictures in here: never serve the data folder itself
    media.mkdir(parents=True, exist_ok=True)
    app.add_media_files("/media", media)

    @ui.page("/")
    def index() -> None:
        ui.add_head_html(HEAD)
        ui.add_css(CSS)
        ui.add_body_html(DRAG_JS)
        ui.dark_mode(None)  # follow the device's light/dark setting
        ui.colors(primary="#17191c", negative="#c0362c")
        FloorplanApp(engine)
