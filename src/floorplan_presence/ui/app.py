"""The web app: floorplan editor with live people and zones.

Written with NiceGUI, so the whole interface is Python. The floorplan is an
SVG drawing, rebuilt from the Floorplan data whenever something changes,
with a second layer on top for the live dots (redrawn 5 times a second).
"""

from __future__ import annotations

import math
from html import escape

from nicegui import app, ui
from nicegui.events import MouseEventArguments

from ..engine import Engine
from ..geometry import centroid, point_in_polygon, snap
from ..models import Point, Room, Sensor, Zone
from ..mqtt import slug

PX = 100  # drawing pixels per metre
M = 0.5  # margin around the plan, in metres, so sensors on outside walls aren't cut off


def P(v: float) -> str:
    """Metres on the plan -> pixels in the drawing."""
    return f"{(v + M) * PX:.1f}"


def pts(points: list[Point]) -> str:
    return " ".join(f"{P(x)},{P(y)}" for x, y in points)

MODES = {"select": "Select", "room": "Draw room", "zone": "Draw zone", "sensor": "Add sensor"}
HINTS = {
    "select": "Click a room, zone or sensor to edit it.",
    "room": "Click to place corners (they snap to a 25 cm grid). Click the first corner again, or press Finish, to close the room.",
    "zone": "Click to place the zone's corners. Click the first corner again, or press Finish, to close it.",
    "sensor": "Click where the sensor is mounted. You can set which way it faces afterwards.",
}

CSS = """
:root{--fp-bg:#f2f2f7;--fp-card:#fff;--fp-ink:#1d1d1f;--fp-sub:#6e6e73;--fp-line:#d8d8dc;--fp-room:#fbfbfd;
--fp-wall:#3a3a3c;--fp-blue:#007aff;--fp-orange:#ff9500;--fp-green:#248a3d}
body.body--dark{--fp-bg:#000;--fp-card:#1c1c1e;--fp-ink:#f5f5f7;--fp-sub:#98989d;--fp-line:#38383a;--fp-room:#232325;
--fp-wall:#d1d1d6;--fp-blue:#0a84ff;--fp-orange:#ff9f0a;--fp-green:#30d158}
body{background:var(--fp-bg);color:var(--fp-ink);font-family:-apple-system,BlinkMacSystemFont,"SF Pro Text",Inter,system-ui,sans-serif}
.fp-card{background:var(--fp-card);border:1px solid var(--fp-line);border-radius:18px;box-shadow:none}
.fp-sub{color:var(--fp-sub);font-size:14px}
.fp-plan svg text{paint-order:stroke;stroke:var(--fp-card);stroke-width:4px}
.fp-zone{display:flex;align-items:center;gap:8px;padding:6px 0;width:100%}
.fp-dot{width:10px;height:10px;border-radius:50%;background:var(--fp-line)}
.fp-on .fp-dot{background:var(--fp-blue);box-shadow:0 0 0 4px color-mix(in srgb,var(--fp-blue) 25%,transparent)}
.fp-on .fp-state{color:var(--fp-blue);font-weight:600}
"""


class Editor:
    def __init__(self, engine: Engine) -> None:
        self.engine = engine
        self.mode = "select"
        self.draft: list[Point] = []
        self.selected: tuple[str, str] | None = None  # (kind, id)
        self._shown_zones: tuple | None = None
        self.build()

    @property
    def plan(self):
        return self.engine.plan

    # ---------- layout ----------

    def build(self) -> None:
        with ui.row().classes("w-full items-center justify-between px-6 pt-5 pb-2"):
            with ui.column().classes("gap-0"):
                ui.label("Floorplan Presence").classes("text-3xl font-bold")
                self.status = ui.label().classes("fp-sub")
            with ui.row().classes("items-center gap-2"):
                if self.engine.ha:
                    ui.switch("Simulate people", value=self.engine.source is not self.engine.ha,
                              on_change=lambda e: self.engine.use_simulator(e.value))
                ui.button(icon="straighten", on_click=self.size_dialog).props("flat round").tooltip("Plan size")

        with ui.row().classes("w-full px-6 pb-6 gap-4 items-start no-wrap max-lg:flex-wrap"):
            with ui.column().classes("fp-card p-3 grow gap-2 min-w-0"):
                with ui.row().classes("items-center gap-3 w-full"):
                    self.mode_toggle = ui.toggle(MODES, value="select", on_change=lambda e: self.set_mode(e.value)).props("rounded unelevated no-caps")
                    self.finish_btn = ui.button("Finish", on_click=self.finish_draft).props("unelevated no-caps")
                    self.cancel_btn = ui.button("Cancel", on_click=lambda: self.set_mode(self.mode)).props("flat no-caps")
                self.hint = ui.label().classes("fp-sub")
                self.image = ui.interactive_image(
                    size=self.size_px(), content="", on_mouse=self.on_click, events=["click"], sanitize=False
                ).classes("w-full fp-plan")
                self.live = self.image.add_layer()
            with ui.column().classes("fp-card p-4 gap-3 w-[340px] max-lg:w-full"):
                self.side = ui.column().classes("w-full gap-3")
                ui.separator()
                ui.label("Zones").classes("font-semibold")
                self.zone_list = ui.column().classes("w-full gap-0")

        self.redraw()
        ui.timer(0.2, self.update_live)

    def size_px(self) -> tuple[int, int]:
        return (round((self.plan.width + 2 * M) * PX), round((self.plan.height + 2 * M) * PX))

    # ---------- interaction ----------

    def set_mode(self, mode: str) -> None:
        self.mode = mode
        self.draft = []
        if mode != "select":
            self.selected = None
        self.redraw()

    def on_click(self, e: MouseEventArguments) -> None:
        p = (e.image_x / PX - M, e.image_y / PX - M)
        if self.mode in ("room", "zone"):
            q = snap(p)
            if len(self.draft) >= 3 and math.dist(q, self.draft[0]) < 0.3:
                self.finish_draft()
                return
            if not self.draft or q != self.draft[-1]:
                self.draft.append(q)
        elif self.mode == "sensor":
            q = snap(p, 0.05)
            cx, cy = self.plan.width / 2, self.plan.height / 2
            angle = math.degrees(math.atan2(cy - q[1], cx - q[0])) % 360
            s = Sensor(f"Sensor {len(self.plan.sensors) + 1}", q[0], q[1], angle_deg=round(angle))
            self.plan.sensors.append(s)
            self.changed()
            self.mode_toggle.set_value("select")
            self.selected = ("sensor", s.id)
        else:
            self.selected = self.pick(p)
        self.redraw()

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
        if self.mode == "room":
            item = Room(f"Room {len(self.plan.rooms) + 1}", self.draft)
            self.plan.rooms.append(item)
        else:
            item = Zone(f"Zone {len(self.plan.zones) + 1}", self.draft)
            self.plan.zones.append(item)
        kind = self.mode
        self.changed()
        self.mode_toggle.set_value("select")  # also clears the draft
        self.selected = (kind, item.id)
        self.redraw()

    def changed(self) -> None:
        self.engine.plan_changed()

    def find(self, kind: str, item_id: str):
        items = {"room": self.plan.rooms, "zone": self.plan.zones, "sensor": self.plan.sensors}[kind]
        return next((i for i in items if i.id == item_id), None)

    def delete(self, kind: str, item_id: str) -> None:
        items = {"room": self.plan.rooms, "zone": self.plan.zones, "sensor": self.plan.sensors}[kind]
        items[:] = [i for i in items if i.id != item_id]
        self.selected = None
        self.changed()
        self.redraw()

    def edit(self, item, attr: str, value, cast=None) -> None:
        if value is None:
            return
        setattr(item, attr, cast(value) if cast else value)
        self.changed()
        self.draw_plan()

    def size_dialog(self) -> None:
        with ui.dialog() as dlg, ui.card().classes("p-5 gap-3"):
            ui.label("Plan size").classes("text-lg font-semibold")
            ui.label("The outside size of your home, in metres.").classes("fp-sub")
            w = ui.number("Width (m)", value=self.plan.width, min=1, max=100, step=0.05)
            h = ui.number("Height (m)", value=self.plan.height, min=1, max=100, step=0.05)

            def save() -> None:
                self.plan.width, self.plan.height = float(w.value), float(h.value)
                self.changed()
                dlg.close()
                ui.navigate.reload()  # the drawing area takes its size when the page loads

            with ui.row().classes("justify-end w-full"):
                ui.button("Cancel", on_click=dlg.close).props("flat no-caps")
                ui.button("Save", on_click=save).props("unelevated no-caps")
        dlg.open()

    # ---------- drawing ----------

    def redraw(self) -> None:
        drafting = self.mode in ("room", "zone")
        self.finish_btn.set_visibility(drafting)
        self.cancel_btn.set_visibility(drafting or self.mode == "sensor")
        self.hint.text = HINTS[self.mode]
        self.draw_plan()
        self.draw_side()

    def draw_plan(self) -> None:
        W, H = self.plan.width, self.plan.height
        sel = self.selected[1] if self.selected else None
        out = [
            f'<rect width="{P(W + M)}" height="{P(H + M)}" fill="var(--fp-card)"/>',
            f'<clipPath id="fp-inside"><rect x="{P(0)}" y="{P(0)}" width="{W * PX:.1f}" height="{H * PX:.1f}"/></clipPath>',
        ]
        g = 0.0
        while g <= W + 1e-6:
            out.append(f'<line x1="{P(g)}" y1="{P(0)}" x2="{P(g)}" y2="{P(H)}" stroke="var(--fp-line)" stroke-width=".6"/>')
            g += 0.5
        g = 0.0
        while g <= H + 1e-6:
            out.append(f'<line x1="{P(0)}" y1="{P(g)}" x2="{P(W)}" y2="{P(g)}" stroke="var(--fp-line)" stroke-width=".6"/>')
            g += 0.5
        for r in self.plan.rooms:
            w = 5 if r.id == sel else 3
            out.append(f'<polygon points="{pts(r.points)}" fill="var(--fp-room)" fill-opacity=".85" stroke="var(--fp-wall)" stroke-width="{w}" stroke-linejoin="round"/>')
        for r in self.plan.rooms:  # room names in the top-left corner, out of the way of zones
            x0, y0 = min(p[0] for p in r.points), min(p[1] for p in r.points)
            out.append(f'<text x="{P(x0 + 0.12)}" y="{P(y0 + 0.25)}" font-size="15" fill="var(--fp-sub)">{escape(r.name)}</text>')
        for s in self.plan.sensors:
            a, h, R = math.radians(s.angle_deg), math.radians(s.fov_deg / 2), s.range_m
            x1, y1 = s.x + R * math.cos(a - h), s.y + R * math.sin(a - h)
            x2, y2 = s.x + R * math.cos(a + h), s.y + R * math.sin(a + h)
            out.append(
                f'<path clip-path="url(#fp-inside)" d="M{P(s.x)},{P(s.y)} L{P(x1)},{P(y1)} A{R * PX:.1f},{R * PX:.1f} 0 0 1 {P(x2)},{P(y2)} Z" '
                f'fill="var(--fp-orange)" fill-opacity=".07" stroke="var(--fp-orange)" stroke-opacity=".5" stroke-dasharray="6 6"/>'
            )
        for z in self.plan.zones:
            w = 3.5 if z.id == sel else 2
            out.append(f'<polygon points="{pts(z.points)}" fill="none" stroke="var(--fp-blue)" stroke-width="{w}" stroke-dasharray="{"" if z.id == sel else "7 5"}"/>')
            cx, cy = centroid(z.points)
            out.append(f'<text x="{P(cx)}" y="{P(cy)}" text-anchor="middle" font-size="15" font-weight="600" fill="var(--fp-blue)">{escape(z.name)}</text>')
        for s in self.plan.sensors:
            a = math.radians(s.angle_deg)
            r = 13 if s.id == sel else 10
            out.append(
                f'<circle cx="{P(s.x)}" cy="{P(s.y)}" r="{r}" fill="var(--fp-ink)"/>'
                f'<line x1="{P(s.x)}" y1="{P(s.y)}" x2="{P(s.x + 0.4 * math.cos(a))}" y2="{P(s.y + 0.4 * math.sin(a))}" stroke="var(--fp-ink)" stroke-width="4" stroke-linecap="round"/>'
                f'<text x="{P(s.x)}" y="{P(s.y + 0.3)}" text-anchor="middle" font-size="13" fill="var(--fp-sub)">{escape(s.name)}</text>'
            )
        if self.draft:
            color = "var(--fp-wall)" if self.mode == "room" else "var(--fp-blue)"
            out.append(f'<polyline points="{pts(self.draft)}" fill="none" stroke="{color}" stroke-width="3"/>')
            for i, (x, y) in enumerate(self.draft):
                out.append(f'<circle cx="{P(x)}" cy="{P(y)}" r="{9 if i == 0 else 6}" fill="var(--fp-card)" stroke="{color}" stroke-width="3"/>')
        self.image.content = "".join(out)

    def update_live(self) -> None:
        out = []
        for z in self.plan.zones:
            if self.engine.tracker.is_occupied(z.id):
                out.append(f'<polygon points="{pts(z.points)}" fill="var(--fp-blue)" fill-opacity=".18"/>')
        for person in self.engine.people:
            x, y = person.pos
            out.append(f'<circle cx="{P(x)}" cy="{P(y)}" r="11" fill="var(--fp-orange)" stroke="var(--fp-card)" stroke-width="3"/>')
        self.live.content = "".join(out)
        self.draw_zone_list()
        self.status.text = self.status_text()

    def status_text(self) -> str:
        e = self.engine
        if e.source is e.ha:
            src = "Home Assistant connected" if e.ha.connected else f"Connecting to Home Assistant… {e.ha.last_error}".strip()
        else:
            src = "Simulated people"
        mq = "" if not e.mqtt else (" · Zones published to MQTT" if e.mqtt.connected else " · MQTT not connected")
        n = len(e.people)
        return f"{src}{mq} · {n} {'person' if n == 1 else 'people'} detected"

    def draw_zone_list(self) -> None:
        shown = tuple((z.id, z.name, self.engine.tracker.is_occupied(z.id)) for z in self.plan.zones)
        if shown == self._shown_zones:
            return  # nothing changed, don't resend the list
        self._shown_zones = shown
        self.zone_list.clear()
        with self.zone_list:
            if not self.plan.zones:
                ui.label("No zones yet. Choose Draw zone above.").classes("fp-sub")
            for z in self.plan.zones:
                st = self.engine.tracker.states.get(z.id)
                on = bool(st and st.occupied)
                with ui.element("div").classes("fp-zone" + (" fp-on" if on else "")):
                    ui.element("span").classes("fp-dot")
                    ui.label(z.name)
                    ui.label("Occupied" if on else "Clear").classes("fp-state fp-sub ml-auto")

    def draw_side(self) -> None:
        self.side.clear()
        with self.side:
            item = self.find(*self.selected) if self.selected else None
            if not item:
                ui.label("Nothing selected").classes("font-semibold")
                ui.label("Click something on the plan to edit it, or pick a tool above to add rooms, zones and sensors.").classes("fp-sub")
                return
            kind = self.selected[0]
            ui.label({"room": "Room", "zone": "Zone", "sensor": "Sensor"}[kind]).classes("font-semibold")
            ui.input("Name", value=item.name, on_change=lambda e: self.edit(item, "name", e.value)).classes("w-full")
            if kind == "zone":
                ui.number("Hold (seconds)", value=item.hold_s, min=0, max=600, step=1,
                          on_change=lambda e: self.edit(item, "hold_s", e.value, float)).classes("w-full")
                ui.label("Stays occupied this long after the last detection, so sitting still doesn't switch it off.").classes("fp-sub")
                if self.engine.mqtt:
                    ui.label(f"In Home Assistant: binary_sensor.{slug(item.name)}_zone").classes("fp-sub")
            if kind == "sensor":
                self.sensor_fields(item)
            ui.button("Delete", icon="delete", on_click=lambda: self.delete(kind, item.id)).props("flat color=negative no-caps")

    def sensor_fields(self, s: Sensor) -> None:
        with ui.row().classes("w-full no-wrap gap-2"):
            ui.number("x (m)", value=s.x, step=0.05, format="%.2f", on_change=lambda e: self.edit(s, "x", e.value, float))
            ui.number("y (m)", value=s.y, step=0.05, format="%.2f", on_change=lambda e: self.edit(s, "y", e.value, float))
        ui.label("Facing").classes("fp-sub")
        ui.slider(min=0, max=359, step=1, value=s.angle_deg, on_change=lambda e: self.edit(s, "angle_deg", e.value, float)).props("label-always").classes("mt-6")
        ui.label("0° = right, 90° = down, 180° = left, 270° = up").classes("fp-sub")
        ui.switch("Left and right flipped", value=s.flipped, on_change=lambda e: self.edit(s, "flipped", e.value, bool))
        devices = self.engine.ha.ld2450_devices() if self.engine.ha else []
        if devices:
            opts = {"": "Not linked", **{d: d for d in devices}}
            if s.ha_prefix and s.ha_prefix not in opts:
                opts[s.ha_prefix] = s.ha_prefix
            ui.select(opts, label="Home Assistant device", value=s.ha_prefix,
                      on_change=lambda e: self.edit(s, "ha_prefix", e.value or "")).classes("w-full")
        else:
            ui.input("Home Assistant device", value=s.ha_prefix, placeholder="e.g. living_room_radar",
                     on_change=lambda e: self.edit(s, "ha_prefix", e.value or "", str.strip)).classes("w-full")
            ui.label("The part before _target_1_x in the LD2450's entity ids.").classes("fp-sub")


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
        ui.add_css(CSS)
        ui.dark_mode(None)  # follow the device's light/dark setting
        ui.colors(primary="#007aff")
        Editor(engine)
