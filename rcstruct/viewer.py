"""Resolve a project's parametric elements into simple 3D primitives for viewers."""

from __future__ import annotations

import math
from typing import Any

from .model.project import Project


def _poly(p: Project, pts) -> list[list[float]]:
    return [list(p.xy(q)) for q in pts]


def geometry(p: Project) -> dict[str, Any]:
    """Primitives in metres, Z up. Each item: kind, id, mark and shape data."""
    out: list[dict[str, Any]] = []
    loose: set[str] = set()
    if p.by_kind("pile"):
        from .piles import connectivity
        loose = set(connectivity(p))
    for e in p.elements.values():
        try:
            item: dict[str, Any] = {"id": e.id, "kind": e.kind, "mark": e.mark}
            if e.kind == "column":
                sec = p.sections.get(e.section)
                x, y = p.xy(e.base)
                item.update(shape="box", center=[x, y, (p.z(e.bottom) + p.z(e.top)) / 2],
                            size=[sec.width if sec else 0.4, sec.depth if sec else 0.4, p.z(e.top) - p.z(e.bottom)],
                            rotation=e.rotation_deg)
                if sec is not None and sec.shape == "circular":
                    item.update(shape="cylinder", radius=sec.width / 2)
            elif e.kind == "beam":
                sec = p.sections.get(e.section)
                (x0, y0), (x1, y1) = p.xy(e.start), p.xy(e.end)
                h = sec.depth if sec else 0.5
                z = p.z(e.level) - h / 2
                item.update(shape="segment", a=[x0, y0, z], b=[x1, y1, z], width=sec.width if sec else 0.3, depth=h)
            elif e.kind in ("slab", "raft"):
                ref = e.level if e.kind == "slab" else e.top
                item.update(shape="prism", outline=_poly(p, e.boundary), top=p.z(ref), thickness=e.thickness)
            elif e.kind == "wall":
                (x0, y0), (x1, y1) = p.xy(e.start), p.xy(e.end)
                z0, z1 = p.z(e.bottom), p.z(e.top)
                item.update(shape="segment", a=[x0, y0, (z0 + z1) / 2], b=[x1, y1, (z0 + z1) / 2],
                            width=e.thickness, depth=z1 - z0)
            elif e.kind == "retaining_wall":
                (x0, y0), (x1, y1) = p.xy(e.start), p.xy(e.end)
                z0, z1 = p.z(e.base), p.z(e.top)
                item.update(shape="segment", a=[x0, y0, (z0 + z1) / 2], b=[x1, y1, (z0 + z1) / 2],
                            width=e.stem_thickness, depth=z1 - z0)
            elif e.kind == "footing":
                x, y = p.xy(e.center)
                item.update(shape="box", center=[x, y, p.z(e.top) - e.thickness / 2],
                            size=[e.length, e.width, e.thickness], rotation=e.rotation_deg)
            elif e.kind == "pile_cap":
                cx, cy = p.xy(e.center)
                item.update(shape="prism", outline=[[cx + a, cy + b] for a, b in e.outline], top=p.z(e.top),
                            thickness=e.thickness)
            elif e.kind == "pile":
                sec = p.sections.get(e.section)
                x, y = p.xy(e.head)
                zt = p.z(e.cutoff)
                if sec is not None and sec.shape != "circular":  # square / rectangular piles as boxes
                    item.update(shape="box", center=[x, y, zt - e.length / 2], size=[sec.width, sec.depth, e.length],
                                rotation=0.0)
                else:
                    item.update(shape="cylinder", center=[x, y, zt - e.length / 2],
                                radius=(sec.width / 2) if sec else 0.3, size=[0, 0, e.length])
                item["disconnected"] = (e.mark or e.id) in loose
            elif e.kind == "water_tank":
                item.update(shape="tank", outline=_poly(p, e.boundary), bottom=p.z(e.base), top=p.z(e.top),
                            wall=e.wall_thickness, base=e.base_thickness, water=e.water_depth)
            elif e.kind == "stair":
                (x0, y0), (x1, y1) = p.xy(e.start), p.xy(e.end)
                item.update(shape="ramp", a=[x0, y0, p.z(e.bottom)], b=[x1, y1, p.z(e.top)], width=e.width,
                            depth=e.waist)
            else:
                continue
            out.append(item)
        except (KeyError, ValueError, AttributeError):
            continue
    xs = [it.get("center", it.get("a", [0, 0, 0]))[0] for it in out] or [0.0]
    ys = [it.get("center", it.get("a", [0, 0, 0]))[1] for it in out] or [0.0]
    grid = []
    for g in p.grids.values():
        for ln in g.x_lines:
            a = g.to_global(ln.offset, g.y_lines[0].offset - 2 if g.y_lines else -2)
            b = g.to_global(ln.offset, g.y_lines[-1].offset + 2 if g.y_lines else 2)
            grid.append({"label": ln.label, "a": list(a), "b": list(b)})
        for ln in g.y_lines:
            a = g.to_global(g.x_lines[0].offset - 2 if g.x_lines else -2, ln.offset)
            b = g.to_global(g.x_lines[-1].offset + 2 if g.x_lines else 2, ln.offset)
            grid.append({"label": ln.label, "a": list(a), "b": list(b)})
    return {
        "elements": out,
        "grid": grid,
        "levels": [{"name": lv.name, "z": lv.elevation} for lv in p.levels.values()],
        "center": [(min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2],
        "extent": max(max(xs) - min(xs), max(ys) - min(ys), 1.0) if out else 10.0,
        "span": math.hypot(max(xs) - min(xs), max(ys) - min(ys)),
    }
