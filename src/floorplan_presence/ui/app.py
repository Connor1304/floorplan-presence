"""The web app, styled after Apple's Home app.

Written with NiceGUI, so the interface is Python. The floorplan is an SVG
drawing rebuilt from the Floorplan data when something changes, with a
second layer on top for the live people (redrawn 5 times a second).

View mode shows the home; Edit mode adds a grid and a floating toolbar for
drawing rooms and zones and placing sensors. Tapping anything opens an
inspector card with iOS-style grouped settings.
"""

from __future__ import annotations

import json
import math
from html import escape

from nicegui import app, ui
from nicegui.events import MouseEventArguments

from ..engine import Engine
from ..geometry import centroid, point_in_polygon, snap
from ..models import Point, Room, Sensor, Zone
from ..mqtt import slug
from .style import CSS, HEAD

PX = 100  # drawing pixels per metre
M = 0.5  # margin around the plan in metres, so sensors on outside walls aren't cut off
ROOM_TINTS = ["--r1", "--r2", "--r3", "--r4", "--r5", "--r6"]

TOOLS = [("select", "arrow_selector_tool", "Select"), ("room", "floor", "Room"), ("zone", "highlight_alt", "Zone"), ("sensor", "sensors", "Sensor")]
HINTS = {
    "room": "Tap to add corners · tap the first corner to finish",
    "zone": "Tap to add corners · tap the first corner to finish",
    "sensor": "Tap where the sensor is mounted",
}


def P(v: float) -> str:
    """Metres on the plan -> pixels in the drawing."""
    return f"{(v + M) * PX:.1f}"


def pts(points: list[Point]) -> str:
    return " ".join(f"{P(x)},{P(y)}" for x, y in points)


def icon_for(name: str, kind: str) -> str:
    n = name.lower()
    table = [
        (("bed", "sleep"), "bed"), (("sofa", "couch", "lounge", "living"), "weekend"), (("desk", "office", "study"), "desk"),
        (("kitchen", "cook", "oven"), "countertops"), (("bath", "shower"), "bathtub"), (("toilet", "wc", "loo"), "wc"),
        (("hall", "door", "entrance"), "door_front"), (("dining", "table"), "table_restaurant"), (("tv", "telly"), "tv"),
        (("spare", "guest"), "chair"), (("garage", "car"), "garage_home"), (("garden",), "yard"),
    ]
    for words, icon in table:
        if any(w in n for w in words):
            return icon
    return {"room": "meeting_room", "zone": "highlight_alt", "sensor": "sensors"}[kind]


def ms(name: str, size: int | None = None):
    """A Material Symbols Rounded icon (the closest free match to SF Symbols)."""
    lbl = ui.label(name).classes("ms")
    if size:
        lbl.style(f"font-size:{size}px")
    return lbl


def people_text(n: int) -> str:
    return "Empty" if n == 0 else f"{n} {'person' if n == 1 else 'people'}"


class HomeView:
    def __init__(self, engine: Engine) -> None:
        self.engine = engine
        self.editing = False
        self.tool = "select"
        self.draft: list[Point] = []
        self.selected: tuple[str, str] | None = None
        self._sig: dict[str, object] = {}
        self._plan_version = 0
        self.build()

    @property
    def plan(self):
        return self.engine.plan

    # ---------------- layout ----------------

    def build(self) -> None:
        with ui.element("div").classes("shell"):
            self.sidebar = ui.element("div").classes("sidebar")
            self.main = ui.element("div").classes("main")
            with self.main:
                with ui.element("div").classes("titlebar"):
                    with ui.element("div"):
                        self.title = ui.label(self.plan.name).classes("title")
                        self.subtitle = ui.label().classes("subtitle")
                    with ui.row().classes("items-center gap-2"):
                        self.edit_btn = ui.element("div").classes("pill").on("click", self.toggle_edit)
                        with ui.element("div").classes("pill round"):
                            ms("more_horiz")
                            with ui.menu().props("anchor='bottom right' self='top right'"):
                                ui.menu_item("Plan size…", on_click=self.size_dialog)
                                ui.menu_item("Rename home…", on_click=self.rename_dialog)
                                if self.engine.ha:
                                    ui.menu_item("Use simulated people", on_click=lambda: self.set_sim(True))
                                    ui.menu_item("Use real sensors", on_click=lambda: self.set_sim(False))
                ui.label("Zones").classes("sec").style("margin:26px 0 -8px;padding:0")
                self.tiles = ui.element("div").classes("tiles")
                with ui.element("div").classes("stage"):
                    self.toast = ui.label().classes("toast")
                    w, h = self.size_px()
                    self.image = (
                        ui.interactive_image(size=(w, h), content="", on_mouse=self.on_click, events=["click"], sanitize=False)
                        .classes("fp-plan")
                        .style(f"width:min(100%, calc((100vh - 360px) * {w / h:.4f}));min-width:min(100%, 320px)")
                    )
                    self.live = self.image.add_layer()
        self.dock = ui.element("div").classes("dock")
        self.inspector = ui.element("div").classes("inspector")
        self.render_all()
        ui.timer(0.1, self.tick)

    def size_px(self) -> tuple[int, int]:
        return (round((self.plan.width + 2 * M) * PX), round((self.plan.height + 2 * M) * PX))

    def render_all(self) -> None:
        self._sig.clear()
        self.render_edit_button()
        self.render_dock()
        self.render_inspector()
        self.draw_plan()
        self.tick()

    # ---------------- state changes ----------------

    def toggle_edit(self) -> None:
        self.editing = not self.editing
        self.tool, self.draft = "select", []
        self.render_all()

    def set_tool(self, tool: str) -> None:
        self.tool, self.draft = tool, []
        if tool != "select":
            self.selected = None
            self.render_inspector()
        self.render_dock()
        self.draw_plan()

    def select(self, kind: str | None, item_id: str | None = None) -> None:
        self.selected = (kind, item_id) if kind and item_id else None
        self._sig.pop("tiles", None)
        self._sig.pop("sidebar", None)
        self.render_inspector()
        self.draw_plan()
        self.tick()

    def set_sim(self, on: bool) -> None:
        self.engine.use_simulator(on)
        ui.notify("Using simulated people" if on else "Using your real sensors")

    def changed(self) -> None:
        self.engine.plan_changed()
        self._sig.clear()

    def on_click(self, e: MouseEventArguments) -> None:
        p = (e.image_x / PX - M, e.image_y / PX - M)
        if self.editing and self.tool in ("room", "zone"):
            q = snap(p)
            if len(self.draft) >= 3 and math.dist(q, self.draft[0]) < 0.3:
                self.finish_draft()
                return
            if not self.draft or q != self.draft[-1]:
                self.draft.append(q)
            self.render_dock()
            self.draw_plan()
        elif self.editing and self.tool == "sensor":
            q = snap(p, 0.05)
            cx, cy = self.plan.width / 2, self.plan.height / 2
            angle = round(math.degrees(math.atan2(cy - q[1], cx - q[0])) % 360)
            s = Sensor(f"Sensor {len(self.plan.sensors) + 1}", q[0], q[1], angle_deg=angle)
            self.plan.sensors.append(s)
            self.changed()
            self.tool = "select"
            self.render_dock()
            self.select("sensor", s.id)
        else:
            hit = self.pick(p)
            self.select(*(hit or (None, None)))

    def pick(self, p: Point) -> tuple[str, str] | None:
        for s in self.plan.sensors:
            if math.dist(p, (s.x, s.y)) < 0.35:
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
            ui.notify("A shape needs at least 3 corners")
            return
        kind = self.tool
        if kind == "room":
            item = Room(f"Room {len(self.plan.rooms) + 1}", self.draft)
            self.plan.rooms.append(item)
        else:
            item = Zone(f"Zone {len(self.plan.zones) + 1}", self.draft)
            self.plan.zones.append(item)
        self.draft, self.tool = [], "select"
        self.changed()
        self.render_dock()
        self.select(kind, item.id)

    def items(self, kind: str) -> list:
        return {"room": self.plan.rooms, "zone": self.plan.zones, "sensor": self.plan.sensors}[kind]

    def find(self, kind: str, item_id: str):
        return next((i for i in self.items(kind) if i.id == item_id), None)

    def delete(self, kind: str, item_id: str) -> None:
        self.items(kind)[:] = [i for i in self.items(kind) if i.id != item_id]
        self.changed()
        self.select(None)

    def edit(self, item, attr: str, value, cast=None) -> None:
        if value is None:
            return
        setattr(item, attr, cast(value) if cast else value)
        self.changed()
        self.draw_plan()
        if attr == "name":
            self.ins_name.text = item.name or "Untitled"

    # ---------------- live updates ----------------

    def room_counts(self) -> dict[str, int]:
        return {r.id: sum(1 for p in self.engine.people if point_in_polygon(p.pos, r.points)) for r in self.plan.rooms}

    def tick(self) -> None:
        tr = self.engine.tracker
        people = self.engine.people
        occupied = tuple(z.id for z in self.plan.zones if tr.is_occupied(z.id))
        layer_sig = (occupied, tuple(p.key for p in people), self._plan_version)
        if self._sig.get("live") != layer_sig:
            # Something appeared or disappeared: rebuild the layer
            self._sig["live"] = layer_sig
            out = []
            for z in self.plan.zones:
                if z.id in occupied:
                    out.append(f'<polygon points="{pts(z.points)}" fill="var(--orange)" fill-opacity=".2" stroke="var(--orange)" stroke-width="2.5" stroke-linejoin="round"/>')
            for person in people:
                out.append(
                    f'<g id="fp-p-{escape(person.key)}" class="fp-person" style="transform:translate({P(person.pos[0])}px,{P(person.pos[1])}px)">'
                    '<circle r="16" fill="var(--orange)" opacity=".25">'
                    '<animate attributeName="r" values="14;26;14" dur="2.4s" repeatCount="indefinite"/>'
                    '<animate attributeName="opacity" values=".35;0;.35" dur="2.4s" repeatCount="indefinite"/></circle>'
                    '<circle r="14" fill="var(--orange)" stroke="#fff" stroke-width="3" filter="url(#fp-shadow)"/>'
                    '<g fill="#fff"><circle cy="-4.5" r="4"/><path d="M-7,8 a7,6.5 0 0 1 14,0 z"/></g></g>'
                )
            self.live.content = "".join(out)
        elif people:
            # Same people as before: just move them, and the browser glides them there
            moves = [[f"fp-p-{p.key}", P(p.pos[0]), P(p.pos[1])] for p in people]
            ui.run_javascript(
                f"for (const [id, x, y] of {json.dumps(moves)}) {{"
                "const el = document.getElementById(id); if (el) el.style.transform = `translate(${x}px,${y}px)`; }"
            )

        n = len(self.engine.people)
        counts = self.room_counts()
        busy = [r.name for r in self.plan.rooms if counts.get(r.id)]
        where = f" · {', '.join(busy)}" if busy else ""
        self.subtitle.text = f"{people_text(n) if n else 'Nobody'} home{where}"
        self.toast.text = HINTS.get(self.tool, "") if self.editing else ""
        self.toast.set_visibility(bool(self.toast.text))

        occ = tuple((z.id, z.name, tr.is_occupied(z.id), bool(tr.states.get(z.id) and tr.states[z.id].count)) for z in self.plan.zones)
        sel = self.selected
        if self._sig.get("tiles") != (occ, sel):
            self._sig["tiles"] = (occ, sel)
            self.render_tiles()
        e = self.engine
        sig_side = (occ, tuple(sorted(counts.items())), sel, tuple((s.id, s.name) for s in self.plan.sensors),
                    tuple((r.id, r.name) for r in self.plan.rooms), self.plan.name, e.source is e.ha,
                    e.ha.connected if e.ha else None, e.mqtt.connected if e.mqtt else None)
        if self._sig.get("sidebar") != sig_side:
            self._sig["sidebar"] = sig_side
            self.render_sidebar(counts)
        if sel and getattr(self, "ins_status", None) is not None:
            self.ins_status.text = self.status_of(*sel)
            self.ins_icon.classes(replace="big on" if self.is_active(*sel) else "big")

    def is_active(self, kind: str, item_id: str) -> bool:
        if kind == "zone":
            return self.engine.tracker.is_occupied(item_id)
        if kind == "room":
            return self.room_counts().get(item_id, 0) > 0
        return any(p.sensor_id == item_id for p in self.engine.people)

    def status_of(self, kind: str, item_id: str) -> str:
        if kind == "zone":
            st = self.engine.tracker.states.get(item_id)
            if st and st.count:
                return f"Occupied · {people_text(st.count)}"
            return "Occupied · holding" if st and st.occupied else "Clear"
        if kind == "room":
            return people_text(self.room_counts().get(item_id, 0))
        s = self.find("sensor", item_id)
        e = self.engine
        n = sum(1 for p in e.people if p.sensor_id == item_id)
        if e.source is not e.ha:
            return f"Simulated · {people_text(n).lower()}"
        if not s or not s.ha_prefix:
            return "Not linked to Home Assistant"
        return f"Live · {people_text(n).lower()}" if e.ha.connected else "Waiting for Home Assistant"

    # ---------------- pieces ----------------

    def render_edit_button(self) -> None:
        self.edit_btn.clear()
        self.edit_btn.classes(replace="pill solid" if self.editing else "pill")
        with self.edit_btn:
            ui.label("Done" if self.editing else "Edit")

    def render_sidebar(self, counts: dict[str, int]) -> None:
        tr, sel, e = self.engine.tracker, self.selected, self.engine
        self.sidebar.clear()
        with self.sidebar:
            with ui.element("div").classes("brand"):
                ms("home")
                ui.label(self.plan.name)
            sections = (
                ("Rooms", "room", [(r, people_text(counts[r.id]) if counts.get(r.id) else "", bool(counts.get(r.id))) for r in self.plan.rooms]),
                ("Zones", "zone", [(z, "Occupied" if tr.is_occupied(z.id) else "", tr.is_occupied(z.id)) for z in self.plan.zones]),
                ("Sensors", "sensor", [(s, "", False) for s in self.plan.sensors]),
            )
            for title, kind, rows in sections:
                if not rows:
                    continue
                ui.label(title).classes("sec")
                with ui.element("div").classes("nav"):
                    for item, meta, on in rows:
                        row = ui.element("div").classes("nav-row" + (" sel" if sel == (kind, item.id) else ""))
                        row.on("click", lambda k=kind, i=item.id: self.select(k, i))
                        with row:
                            with ui.element("div").classes("ic"):
                                ms(icon_for(item.name, kind))
                            ui.label(item.name)
                            if meta:
                                ui.label(meta).classes("meta" + (" on" if on else ""))
            with ui.element("div").classes("foot"):
                if e.source is e.ha:
                    ok = e.ha.connected
                    with ui.row().classes("items-center gap-0"):
                        ui.element("span").classes("dot " + ("ok" if ok else "warn"))
                        ui.label("Home Assistant" if ok else "Connecting to Home Assistant…")
                else:
                    with ui.row().classes("items-center gap-0"):
                        ui.element("span").classes("dot warn")
                        ui.label("Simulated people")
                if e.mqtt:
                    with ui.row().classes("items-center gap-0"):
                        ui.element("span").classes("dot " + ("ok" if e.mqtt.connected else "warn"))
                        ui.label("Zones shared over MQTT" if e.mqtt.connected else "MQTT not connected")

    def render_tiles(self) -> None:
        tr = self.engine.tracker
        self.tiles.clear()
        with self.tiles:
            for z in self.plan.zones:
                st = tr.states.get(z.id)
                on = bool(st and st.occupied)
                cls = "tile" + (" on" if on else "") + (" sel" if self.selected == ("zone", z.id) else "")
                with ui.element("div").classes(cls).on("click", lambda i=z.id: self.select("zone", i)):
                    with ui.element("div").classes("ti"):
                        ms(icon_for(z.name, "zone"), 20)
                    with ui.element("div"):
                        ui.label(z.name).classes("tn")
                        ui.label(("Occupied" if st and st.count else "Holding") if on else "Clear").classes("ts")
            with ui.element("div").classes("tile add").on("click", self.start_zone):
                ms("add_circle")
                ui.label("Add Zone")

    def start_zone(self) -> None:
        if not self.editing:
            self.editing = True
            self.render_edit_button()
        self.set_tool("zone")
        self.tick()

    def render_dock(self) -> None:
        self.dock.clear()
        self.dock.set_visibility(self.editing)
        if not self.editing:
            return
        with self.dock:
            if self.draft:
                with ui.element("div").classes("tool").on("click", lambda: self.set_tool(self.tool)):
                    ms("close")
                    ui.label("Cancel")
                with ui.element("div").classes("tool on").on("click", self.finish_draft):
                    ms("check")
                    ui.label(f"Finish ({len(self.draft)})")
                return
            for key, icon, label in TOOLS:
                with ui.element("div").classes("tool" + (" on" if self.tool == key else "")).on("click", lambda k=key: self.set_tool(k)):
                    ms(icon)
                    ui.label(label)
            with ui.element("div").classes("tool done").on("click", self.toggle_edit):
                ms("check_circle")
                ui.label("Done")

    def render_inspector(self) -> None:
        self.inspector.clear()
        self.ins_status = None
        item = self.find(*self.selected) if self.selected else None
        self.inspector.set_visibility(bool(item))
        if item:
            self.main.classes(add="with-ins")
        else:
            self.main.classes(remove="with-ins")
        if not item:
            return
        kind = self.selected[0]
        with self.inspector:
            with ui.element("div").classes("ins-head"):
                self.ins_icon = ui.element("div").classes("big")
                with self.ins_icon:
                    ms(icon_for(item.name, kind), 26)
                with ui.element("div").classes("min-w-0"):
                    self.ins_name = ui.label(item.name or "Untitled").classes("nm")
                    self.ins_status = ui.label(self.status_of(kind, item.id)).classes("st")
                with ui.element("div").classes("close").on("click", lambda: self.select(None)):
                    ms("close")

            with ui.element("div").classes("group"):
                with ui.element("div").classes("grow"):
                    ui.label("Name").classes("lbl")
                    ui.input(value=item.name, on_change=lambda e: self.edit(item, "name", e.value)).props("borderless dense").classes("grow-1")

            if kind == "zone":
                self.zone_fields(item)
            elif kind == "sensor":
                self.sensor_fields(item)
            else:
                ring = item.points + item.points[:1]
                area = abs(sum(x1 * y2 - x2 * y1 for (x1, y1), (x2, y2) in zip(ring, ring[1:]))) / 2
                with ui.element("div").classes("group").style("margin-top:14px"):
                    with ui.element("div").classes("grow"):
                        ui.label("Floor area").classes("lbl")
                        ui.label(f"{area:.1f} m²").classes("val")

            label = {"room": "Room", "zone": "Zone", "sensor": "Sensor"}[kind]
            with ui.element("div").classes("group").style("margin-top:22px"):
                with ui.element("div").classes("grow danger").on("click", lambda: self.delete(kind, item.id)):
                    ui.label(f"Remove {label}")

    def zone_fields(self, z: Zone) -> None:
        ui.label("Presence").classes("group-title")
        with ui.element("div").classes("group"):
            with ui.element("div").classes("grow"):
                ui.label("Stay on for").classes("lbl")
                ui.number(value=z.hold_s, min=0, max=600, step=1, suffix="s", format="%.0f",
                          on_change=lambda e: self.edit(z, "hold_s", e.value, float)).props("borderless dense").style("width:90px;margin-left:auto")
        ui.label("Keeps the zone on for a moment after the last movement, so sitting still doesn't switch it off.").classes("foot-note")
        if self.engine.mqtt:
            ui.label("Home Assistant").classes("group-title")
            with ui.element("div").classes("group"):
                with ui.element("div").classes("grow"):
                    ui.label("Entity").classes("lbl")
                    ui.label(f"binary_sensor.{slug(z.name)}_zone").classes("val code")

    def sensor_fields(self, s: Sensor) -> None:
        ui.label("Position").classes("group-title")
        with ui.element("div").classes("group"):
            for lbl, attr in (("Across", "x"), ("Down", "y")):
                with ui.element("div").classes("grow"):
                    ui.label(lbl).classes("lbl")
                    ui.number(value=getattr(s, attr), step=0.05, format="%.2f", suffix="m",
                              on_change=lambda e, a=attr: self.edit(s, a, e.value, float)).props("borderless dense").style("width:110px;margin-left:auto")
        ui.label("Facing").classes("group-title")
        with ui.element("div").classes("group"):
            with ui.element("div").classes("grow"):
                ms("explore", 22).style("color:var(--sub)")
                slider = ui.slider(min=0, max=359, step=1, value=s.angle_deg).classes("ios-slider").style("flex:1")
                facing = ui.label(f"{s.angle_deg:.0f}°").classes("val").style("width:44px;flex:none")
                slider.on_value_change(lambda e: (self.edit(s, "angle_deg", e.value, float), facing.set_text(f"{e.value:.0f}°")))
            with ui.element("div").classes("grow"):
                ui.label("Mirrored").classes("lbl")
                ui.switch(value=s.flipped, on_change=lambda e: self.edit(s, "flipped", e.value, bool)).classes("ios").style("margin-left:auto")
        ui.label("Turn on if left and right come out swapped, for example when the sensor is mounted upside down.").classes("foot-note")

        ui.label("Home Assistant").classes("group-title")
        with ui.element("div").classes("group"):
            with ui.element("div").classes("grow"):
                ui.label("Device").classes("lbl")
                devices = self.engine.ha.ld2450_devices() if self.engine.ha else []
                if devices:
                    opts = {"": "None", **{d: d.replace("_", " ").title() for d in devices}}
                    if s.ha_prefix and s.ha_prefix not in opts:
                        opts[s.ha_prefix] = s.ha_prefix
                    ui.select(opts, value=s.ha_prefix, on_change=lambda e: self.edit(s, "ha_prefix", e.value or "")
                              ).props("borderless dense options-dense").style("margin-left:auto;min-width:140px")
                else:
                    ui.input(value=s.ha_prefix, placeholder="living_room_radar",
                             on_change=lambda e: self.edit(s, "ha_prefix", e.value or "", str.strip)).props("borderless dense").classes("grow-1")
        if not self.engine.ha:
            ui.label("The part before _target_1_x in your LD2450's entity IDs.").classes("foot-note")

    # ---------------- dialogs ----------------

    def size_dialog(self) -> None:
        self.simple_dialog("Plan size", [("Width", self.plan.width, "m"), ("Height", self.plan.height, "m")], self.save_size)

    def rename_dialog(self) -> None:
        self.simple_dialog("Home name", [("Name", self.plan.name, "")], self.save_name)

    def save_size(self, values: list) -> None:
        self.plan.width, self.plan.height = float(values[0]), float(values[1])
        self.changed()
        ui.navigate.reload()  # the drawing area takes its size when the page loads

    def save_name(self, values: list) -> None:
        self.plan.name = (values[0] or "Home").strip()
        self.changed()
        self.title.text = self.plan.name

    def simple_dialog(self, title: str, fields: list[tuple[str, float | str, str]], save) -> None:
        with ui.dialog() as dlg, ui.element("div").classes("inspector").style("position:static;width:340px;max-width:92vw;max-height:none"):
            ui.label(title).style("font-size:20px;font-weight:700;margin-bottom:12px")
            inputs = []
            with ui.element("div").classes("group"):
                for label, value, suffix in fields:
                    with ui.element("div").classes("grow"):
                        ui.label(label).classes("lbl")
                        if isinstance(value, str):
                            inputs.append(ui.input(value=value).props("borderless dense").classes("grow-1"))
                        else:
                            inputs.append(ui.number(value=value, min=1, max=100, step=0.05, suffix=suffix, format="%.2f")
                                          .props("borderless dense").style("width:110px;margin-left:auto"))

            def do_save() -> None:
                if any(i.value in (None, "") for i in inputs):
                    return
                save([i.value for i in inputs])
                dlg.close()

            with ui.row().classes("w-full justify-end gap-2").style("margin-top:16px"):
                with ui.element("div").classes("pill").on("click", dlg.close):
                    ui.label("Cancel")
                with ui.element("div").classes("pill solid").on("click", do_save):
                    ui.label("Save")
        dlg.open()

    # ---------------- drawing ----------------

    def draw_plan(self) -> None:
        W, H = self.plan.width, self.plan.height
        sel = self.selected[1] if self.selected else None
        out = [
            "<defs>"
            '<filter id="fp-shadow" x="-50%" y="-50%" width="200%" height="200%"><feDropShadow dx="0" dy="2" stdDeviation="3" flood-opacity=".25"/></filter>'
            f'<clipPath id="fp-inside"><rect x="{P(0)}" y="{P(0)}" width="{W * PX:.1f}" height="{H * PX:.1f}"/></clipPath>'
            '<pattern id="fp-dots" width="25" height="25" patternUnits="userSpaceOnUse">'
            '<circle cx="1.5" cy="1.5" r="1.5" fill="var(--sub)" opacity=".35"/></pattern>'
        ]
        for i, s in enumerate(self.plan.sensors):
            out.append(
                f'<radialGradient id="fp-cone{i}" gradientUnits="userSpaceOnUse" cx="{P(s.x)}" cy="{P(s.y)}" r="{s.range_m * PX:.1f}">'
                f'<stop offset="0" stop-color="var(--blue)" stop-opacity="{.22 if self.editing or s.id == sel else .12}"/>'
                '<stop offset="1" stop-color="var(--blue)" stop-opacity="0"/></radialGradient>'
            )
        out.append("</defs>")

        for i, r in enumerate(self.plan.rooms):
            tint = ROOM_TINTS[i % len(ROOM_TINTS)]
            out.append(f'<polygon points="{pts(r.points)}" fill="var({tint})"/>')
        if self.editing:
            out.append(f'<rect x="{P(0)}" y="{P(0)}" width="{W * PX:.1f}" height="{H * PX:.1f}" fill="url(#fp-dots)"/>')
        for i, s in enumerate(self.plan.sensors):
            a, h, R = math.radians(s.angle_deg), math.radians(s.fov_deg / 2), s.range_m
            x1, y1 = s.x + R * math.cos(a - h), s.y + R * math.sin(a - h)
            x2, y2 = s.x + R * math.cos(a + h), s.y + R * math.sin(a + h)
            out.append(f'<path clip-path="url(#fp-inside)" d="M{P(s.x)},{P(s.y)} L{P(x1)},{P(y1)} A{R * PX:.1f},{R * PX:.1f} 0 0 1 {P(x2)},{P(y2)} Z" fill="url(#fp-cone{i})"/>')
        for r in self.plan.rooms:
            out.append(f'<polygon points="{pts(r.points)}" fill="none" stroke="var(--wall)" stroke-width="5" stroke-linejoin="round"/>')
        for r in self.plan.rooms:
            if r.id == sel:
                out.append(f'<polygon points="{pts(r.points)}" fill="var(--blue)" fill-opacity=".06" stroke="var(--blue)" stroke-width="4" stroke-linejoin="round"/>')

        for z in self.plan.zones:
            chosen = z.id == sel
            dash = "" if chosen else ' stroke-dasharray="1 9" stroke-linecap="round"'
            out.append(f'<polygon points="{pts(z.points)}" fill="var(--orange)" fill-opacity="{.1 if chosen else .05}" stroke="var(--orange)" '
                       f'stroke-width="{3 if chosen else 3.5}" stroke-linejoin="round"{dash}/>')
        for z in self.plan.zones:
            cx, cy = centroid(z.points)
            out.append(f'<text x="{P(cx)}" y="{P(cy)}" dy="8" text-anchor="middle" font-size="22" font-weight="600" fill="var(--ink)" opacity=".7">{escape(z.name)}</text>')

        for r in self.plan.rooms:
            x0, y0 = min(p[0] for p in r.points), min(p[1] for p in r.points)
            out.append(f'<text x="{P(x0 + 0.2)}" y="{P(y0 + 0.45)}" font-size="25" font-weight="650" fill="var(--ink)">{escape(r.name)}</text>')

        for s in self.plan.sensors:
            a = math.radians(s.angle_deg)
            chosen = s.id == sel
            tx, ty = s.x + 0.32 * math.cos(a), s.y + 0.32 * math.sin(a)
            out.append(
                f'<line x1="{P(s.x)}" y1="{P(s.y)}" x2="{P(tx)}" y2="{P(ty)}" stroke="var(--blue)" stroke-width="4" stroke-linecap="round"/>'
                f'<circle cx="{P(s.x)}" cy="{P(s.y)}" r="{14 if chosen else 12}" fill="#fff" stroke="{"var(--blue)" if chosen else "rgba(0,0,0,.08)"}" '
                f'stroke-width="{3 if chosen else 1}" filter="url(#fp-shadow)"/>'
                f'<circle cx="{P(s.x)}" cy="{P(s.y)}" r="5" fill="var(--blue)"/>'
            )

        if self.draft:
            color = "var(--wall)" if self.tool == "room" else "var(--orange)"
            out.append(f'<polyline points="{pts(self.draft)}" fill="none" stroke="{color}" stroke-width="4" stroke-linejoin="round" stroke-linecap="round"/>')
            for i, (x, y) in enumerate(self.draft):
                out.append(f'<circle cx="{P(x)}" cy="{P(y)}" r="{10 if i == 0 else 7}" fill="#fff" stroke="{color}" stroke-width="3" filter="url(#fp-shadow)"/>')
        self.image.content = "".join(out)
        self._plan_version += 1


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
    app.on_startup(engine.start)
    app.on_shutdown(engine.stop)

    @ui.page("/")
    def index() -> None:
        ui.add_head_html(HEAD)
        ui.add_css(CSS)
        ui.dark_mode(None)  # follow the device's light/dark setting
        ui.colors(primary="#007aff", positive="#34c759", negative="#ff3b30")
        HomeView(engine)
