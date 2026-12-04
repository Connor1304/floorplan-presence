"""Draws the floorplan as SVG, in the style of an architect's drawing:
solid walls, dimension lines, floor areas, hatched zones when occupied."""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from html import escape

from ..geometry import centroid
from ..models import Floorplan, Point

PX = 100  # drawing pixels per metre
M = 0.9  # margin around the plan in metres (room for dimension lines and wall-mounted sensors)


def P(v: float) -> str:
    """Metres on the plan -> pixels in the drawing."""
    return f"{(v + M) * PX:.1f}"


def pts(points: list[Point]) -> str:
    return " ".join(f"{P(x)},{P(y)}" for x, y in points)


def size_px(plan: Floorplan) -> tuple[int, int]:
    return round((plan.width + 2 * M) * PX), round((plan.height + 2 * M) * PX)


def to_plan(image_x: float, image_y: float) -> Point:
    return image_x / PX - M, image_y / PX - M


def area(points: list[Point]) -> float:
    ring = points + points[:1]
    return abs(sum(x1 * y2 - x2 * y1 for (x1, y1), (x2, y2) in zip(ring, ring[1:]))) / 2


@dataclass
class View:
    """What to show besides the plan itself."""

    selected: tuple[str, str] | None = None
    handles: bool = False  # draggable corners / sensor handles for the selection
    draft: list[Point] = field(default_factory=list)
    draft_kind: str = ""
    heat: dict[tuple[int, int], float] | None = None
    heat_cell: float = 0.25
    spots: list[Point] = field(default_factory=list)  # calibration spots
    background_url: str = ""


def _handle(drag_id: str, x: float, y: float, r: int = 11, fill: str = "var(--plan)") -> str:
    return (f'<circle data-drag="{escape(drag_id)}" cx="{P(x)}" cy="{P(y)}" r="{r}" fill="{fill}" stroke="var(--ink)" '
            f'stroke-width="2.5" pointer-events="all" class="fp-handle"/>')


def draw(plan: Floorplan, v: View) -> str:
    W, H = plan.width, plan.height
    sel_kind, sel_id = v.selected or ("", "")
    o: list[str] = [
        "<defs>"
        '<pattern id="fp-hatch" width="12" height="12" patternUnits="userSpaceOnUse" patternTransform="rotate(45)">'
        '<line x1="0" y1="0" x2="0" y2="12" stroke="var(--accent)" stroke-width="3"/></pattern>'
        '<pattern id="fp-grid" width="25" height="25" patternUnits="userSpaceOnUse">'
        '<path d="M25 0H0V25" fill="none" stroke="var(--rule)" stroke-width="1"/></pattern>'
        "</defs>"
    ]
    # paper
    o.append(f'<rect x="{P(0)}" y="{P(0)}" width="{W * PX:.1f}" height="{H * PX:.1f}" fill="{"url(#fp-grid)" if v.handles or v.draft else "none"}"/>')
    if v.background_url:
        o.append(f'<image href="{escape(v.background_url)}" x="{P(0)}" y="{P(0)}" width="{W * PX:.1f}" height="{H * PX:.1f}" '
                 f'preserveAspectRatio="xMidYMid meet" opacity="{plan.background_opacity:.2f}"/>')

    # dimension lines, top and left
    y = -0.45
    o.append(f'<g stroke="var(--ink2)" stroke-width="1.5">'
             f'<line x1="{P(0)}" y1="{P(y)}" x2="{P(W)}" y2="{P(y)}"/>'
             f'<line x1="{P(0)}" y1="{P(y - .12)}" x2="{P(0)}" y2="{P(y + .12)}"/><line x1="{P(W)}" y1="{P(y - .12)}" x2="{P(W)}" y2="{P(y + .12)}"/>'
             f'<line x1="{P(y)}" y1="{P(0)}" x2="{P(y)}" y2="{P(H)}"/>'
             f'<line x1="{P(y - .12)}" y1="{P(0)}" x2="{P(y + .12)}" y2="{P(0)}"/><line x1="{P(y - .12)}" y1="{P(H)}" x2="{P(y + .12)}" y2="{P(H)}"/></g>')
    o.append(f'<text x="{P(W / 2)}" y="{P(y)}" dy="-10" text-anchor="middle" class="dim">{W:.2f} m</text>')
    o.append(f'<text x="{P(y)}" y="{P(H / 2)}" dy="-10" text-anchor="middle" class="dim" transform="rotate(-90 {P(y)} {P(H / 2)})">{H:.2f} m</text>')

    # heatmap
    if v.heat:
        top = max(v.heat.values()) or 1
        c = v.heat_cell * PX
        for (cx, cy), val in v.heat.items():
            a = math.sqrt(val / top) * 0.75
            if a > 0.03:
                o.append(f'<rect x="{P(cx * v.heat_cell)}" y="{P(cy * v.heat_cell)}" width="{c:.1f}" height="{c:.1f}" fill="var(--accent)" opacity="{a:.2f}"/>')

    # sensor fields of view, drawn like a door swing
    for s in plan.sensors:
        a, h, R = math.radians(s.angle_deg), math.radians(s.fov_deg / 2), s.range_m
        x1, y1 = s.x + R * math.cos(a - h), s.y + R * math.sin(a - h)
        x2, y2 = s.x + R * math.cos(a + h), s.y + R * math.sin(a + h)
        chosen = sel_kind == "sensor" and sel_id == s.id
        o.append(f'<path d="M{P(s.x)},{P(s.y)} L{P(x1)},{P(y1)} A{R * PX:.1f},{R * PX:.1f} 0 0 1 {P(x2)},{P(y2)} Z" '
                 f'fill="var(--ink)" fill-opacity="{.05 if chosen else .025}" stroke="var(--ink2)" stroke-width="1.2" '
                 f'stroke-dasharray="2 7" stroke-linecap="round" clip-path="url(#fp-clip)"/>')
    o.insert(1, f'<defs><clipPath id="fp-clip"><rect x="{P(0)}" y="{P(0)}" width="{W * PX:.1f}" height="{H * PX:.1f}"/></clipPath></defs>')

    # zones (outline; the live layer hatches the occupied ones)
    for z in plan.zones:
        chosen = sel_kind == "zone" and sel_id == z.id
        o.append(f'<polygon points="{pts(z.points)}" fill="var(--accent)" fill-opacity="{.08 if chosen else 0}" stroke="var(--accent)" '
                 f'stroke-width="{3 if chosen else 2}" {"" if chosen else "stroke-dasharray=\"9 6\""} stroke-linejoin="round"/>')

    # walls
    for r in plan.rooms:
        o.append(f'<polygon points="{pts(r.points)}" fill="none" stroke="var(--wall)" stroke-width="8" stroke-linejoin="miter"/>')
    for r in plan.rooms:
        if sel_kind == "room" and sel_id == r.id:
            o.append(f'<polygon points="{pts(r.points)}" fill="var(--ink)" fill-opacity=".05" stroke="var(--accent)" stroke-width="3"/>')

    # labels
    for r in plan.rooms:
        x0, y0 = min(p[0] for p in r.points), min(p[1] for p in r.points)
        o.append(f'<text x="{P(x0 + .22)}" y="{P(y0 + .5)}" class="room">{escape(r.name)}</text>'
                 f'<text x="{P(x0 + .22)}" y="{P(y0 + .5)}" dy="26" class="area">{area(r.points):.1f} m²</text>')
    for z in plan.zones:
        cx, cy = centroid(z.points)
        o.append(f'<text x="{P(cx)}" y="{P(cy)}" dy="7" text-anchor="middle" class="zone">{escape(z.name)}</text>')

    # sensors: a small wall-mounted box with its facing marked
    for s in plan.sensors:
        a = math.radians(s.angle_deg)
        tx, ty = s.x + .38 * math.cos(a), s.y + .38 * math.sin(a)
        o.append(f'<g><line x1="{P(s.x)}" y1="{P(s.y)}" x2="{P(tx)}" y2="{P(ty)}" stroke="var(--ink)" stroke-width="3" stroke-linecap="round"/>'
                 f'<rect x="{float(P(s.x)) - 11:.1f}" y="{float(P(s.y)) - 11:.1f}" width="22" height="22" rx="4" fill="var(--ink)" '
                 f'transform="rotate({s.angle_deg:.1f} {P(s.x)} {P(s.y)})"/>'
                 f'<circle cx="{P(s.x)}" cy="{P(s.y)}" r="4" fill="var(--plan)"/></g>')

    # calibration spots
    for i, (x, y) in enumerate(v.spots, 1):
        o.append(f'<circle cx="{P(x)}" cy="{P(y)}" r="15" fill="var(--ink)"/>'
                 f'<text x="{P(x)}" y="{P(y)}" dy="6" text-anchor="middle" class="spot">{i}</text>')

    # handles for dragging the selection
    if v.handles and v.selected:
        if sel_kind in ("zone", "room"):
            item = next((i for i in (plan.zones if sel_kind == "zone" else plan.rooms) if i.id == sel_id), None)
            if item:
                cx, cy = centroid(item.points)
                o.append(f'<g data-drag="m:{sel_kind}:{item.id}" pointer-events="all" class="fp-handle">'
                         f'<circle cx="{P(cx)}" cy="{P(cy) }" r="20" fill="var(--ink)" opacity=".9"/>'
                         f'<path d="M{float(P(cx)) - 9},{P(cy)}h18M{P(cx)},{float(P(cy)) - 9}v18" stroke="var(--plan)" stroke-width="3" stroke-linecap="round"/></g>')
                for i, (x, y) in enumerate(item.points):
                    o.append(_handle(f"v:{sel_kind}:{item.id}:{i}", x, y))
        elif sel_kind == "sensor":
            s = plan.sensor(sel_id)
            if s:
                a = math.radians(s.angle_deg)
                rx, ry = s.x + 1.0 * math.cos(a), s.y + 1.0 * math.sin(a)
                o.append(f'<line x1="{P(s.x)}" y1="{P(s.y)}" x2="{P(rx)}" y2="{P(ry)}" stroke="var(--ink)" stroke-width="1.5" stroke-dasharray="3 4"/>')
                o.append(_handle(f"r:{s.id}", rx, ry, 12, "var(--accent)"))
                o.append(_handle(f"s:{s.id}", s.x, s.y, 17, "transparent"))

    # shape being drawn
    if v.draft:
        color = "var(--wall)" if v.draft_kind == "room" else "var(--accent)"
        o.append(f'<polyline points="{pts(v.draft)}" fill="none" stroke="{color}" stroke-width="{8 if v.draft_kind == "room" else 3}" stroke-linejoin="round"/>')
        for i, (x, y) in enumerate(v.draft):
            o.append(f'<circle cx="{P(x)}" cy="{P(y)}" r="{12 if i == 0 else 7}" fill="var(--plan)" stroke="{color}" stroke-width="3"/>')
    return "".join(o)


def draw_live(plan: Floorplan, occupied: set[str]) -> str:
    """The layer that changes: hatching on occupied zones."""
    return "".join(
        f'<polygon points="{pts(z.points)}" fill="url(#fp-hatch)" fill-opacity=".55" stroke="var(--accent)" stroke-width="3" stroke-linejoin="round"/>'
        for z in plan.zones if z.id in occupied
    )


def person(key: str, x: float, y: float) -> str:
    return (f'<g id="fp-p-{escape(key)}" class="fp-person" style="transform:translate({P(x)}px,{P(y)}px)">'
            '<circle r="22" fill="var(--accent)" opacity=".16"/>'
            '<circle r="12" fill="var(--accent)" stroke="var(--plan)" stroke-width="3.5"/></g>')
