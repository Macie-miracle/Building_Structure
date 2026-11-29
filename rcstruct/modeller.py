"""Grid-based modeller operations: placement, copy, mirror, array, copy to
levels and parametric editing.

These are the commands the 3D modeller UI will call when the user clicks;
they are plain Python so they are also the scripting API.
"""

from __future__ import annotations

import copy as _copy
import dataclasses
import math
from typing import Any, Iterable

from .model.elements import Beam, Column, Element, Footing, Pile, PileCap, Slab, Wall
from .model.grid import LevelRef, PlanPoint
from .model.project import Project


class Modeller:
    def __init__(self, project: Project):
        self.p = project

    # -- placement ------------------------------------------------------------
    def column(self, x: str, y: str, bottom: str, top: str, section: str, **kw) -> Column:
        return self.p.add_element(Column(base=PlanPoint.at(x, y), bottom=LevelRef(bottom), top=LevelRef(top),
                                         section=section, **kw))

    def columns_at_all_intersections(self, bottom: str, top: str, section: str, **kw) -> list[Column]:
        return [self.column(x, y, bottom, top, section, **kw) for x, y in self.p.grid.intersections()]

    def beam(self, a: tuple[str, str], b: tuple[str, str], level: str, section: str, **kw) -> Beam:
        return self.p.add_element(Beam(start=PlanPoint.at(*a), end=PlanPoint.at(*b), level=LevelRef(level),
                                       section=section, **kw))

    def beams_on_grid(self, level: str, section: str, **kw) -> list[Beam]:
        """Beams along every grid line between adjacent intersections."""
        g = self.p.grid
        out = []
        xs, ys = [ln.label for ln in g.x_lines], [ln.label for ln in g.y_lines]
        for y in ys:
            for x0, x1 in zip(xs, xs[1:]):
                out.append(self.beam((x0, y), (x1, y), level, section, **kw))
        for x in xs:
            for y0, y1 in zip(ys, ys[1:]):
                out.append(self.beam((x, y0), (x, y1), level, section, **kw))
        return out

    def slab_panel(self, x0: str, x1: str, y0: str, y1: str, level: str, thickness: float, **kw) -> Slab:
        pts = [PlanPoint.at(x0, y0), PlanPoint.at(x1, y0), PlanPoint.at(x1, y1), PlanPoint.at(x0, y1)]
        return self.p.add_element(Slab(boundary=pts, level=LevelRef(level), thickness=thickness, **kw))

    def slab_panels(self, level: str, thickness: float, **kw) -> list[Slab]:
        g = self.p.grid
        xs, ys = [ln.label for ln in g.x_lines], [ln.label for ln in g.y_lines]
        return [self.slab_panel(a, b, c, d, level, thickness, **kw)
                for c, d in zip(ys, ys[1:]) for a, b in zip(xs, xs[1:])]

    def slab_over_grid(self, level: str, thickness: float, **kw) -> Slab:
        g = self.p.grid
        return self.slab_panel(g.x_lines[0].label, g.x_lines[-1].label, g.y_lines[0].label, g.y_lines[-1].label,
                               level, thickness, **kw)

    def wall(self, a: tuple[str, str], b: tuple[str, str], bottom: str, top: str, thickness: float, **kw) -> Wall:
        return self.p.add_element(Wall(start=PlanPoint.at(*a), end=PlanPoint.at(*b), bottom=LevelRef(bottom),
                                       top=LevelRef(top), thickness=thickness, **kw))

    def footing(self, x: str, y: str, top: str, length: float, width: float, thickness: float, **kw) -> Footing:
        return self.p.add_element(Footing(center=PlanPoint.at(x, y), top=LevelRef(top), length=length,
                                          width=width, thickness=thickness, **kw))

    def pile_group(self, x: str, y: str, cap_top: str, n_x: int, n_y: int, spacing: float, pile_section: str,
                   pile_length: float, cap_thickness: float, edge: float = 0.5, **kw) -> PileCap:
        """Rectangular pile cap with an n_x × n_y group of piles at ``spacing``."""
        positions = [((i - (n_x - 1) / 2) * spacing, (j - (n_y - 1) / 2) * spacing)
                     for j in range(n_y) for i in range(n_x)]
        hx = (n_x - 1) * spacing / 2 + edge
        hy = (n_y - 1) * spacing / 2 + edge
        cap = PileCap(center=PlanPoint.at(x, y), top=LevelRef(cap_top), thickness=cap_thickness,
                      outline=[(-hx, -hy), (hx, -hy), (hx, hy), (-hx, hy)], pile_positions=positions, **kw)
        self.p.add_element(cap)
        pkw = {k: v for k, v in kw.items() if k in ("concrete", "rebar", "exposure")}
        for px, py in positions:
            pile = Pile(head=PlanPoint.at(x, y, px, py), cutoff=LevelRef(cap_top, -cap_thickness + 0.075),
                        length=pile_length, section=pile_section, **pkw)
            self.p.add_element(pile)
            cap.piles.append(pile.id)
        return cap

    # -- transforms -------------------------------------------------------------
    def _transform_points(self, el: Element, fn) -> None:
        """Apply ``fn(x, y) -> (x, y)`` to every plan point of ``el``, snapping
        results back onto grid intersections where they land on one."""
        g = self.p.grid
        for f in dataclasses.fields(el):
            v = getattr(el, f.name)
            if isinstance(v, PlanPoint):
                setattr(el, f.name, self._map_point(v, fn, g))
            elif isinstance(v, list) and v and isinstance(v[0], PlanPoint):
                setattr(el, f.name, [self._map_point(p, fn, g) for p in v])
            elif isinstance(v, list) and v and isinstance(v[0], list) and v[0] and isinstance(v[0][0], PlanPoint):
                setattr(el, f.name, [[self._map_point(p, fn, g) for p in poly] for poly in v])

    def _map_point(self, p: PlanPoint, fn, g) -> PlanPoint:
        x, y = fn(*self.p.xy(p))
        snapped = g.snap(x, y)
        if snapped:
            return PlanPoint.at(*snapped)
        if p.is_grid:
            # keep the parametric link: nearest original grid point + offset in grid-local axes
            lx, ly = g.to_local(x, y)
            ox, oy = g.x_line(p.x_label).offset, g.y_line(p.y_label).offset
            return PlanPoint.at(p.x_label, p.y_label, lx - ox, ly - oy)
        return PlanPoint.xy(x, y)

    def _clone(self, el: Element) -> Element:
        new = _copy.deepcopy(el)
        new.id = ""
        new.mark = ""
        return new

    def copy(self, ids: Iterable[str], dx: float = 0.0, dy: float = 0.0, dz_levels: int = 0) -> list[Element]:
        out = []
        for i in ids:
            new = self._clone(self.p.elements[i])
            if dx or dy:
                self._transform_points(new, lambda x, y: (x + dx, y + dy))
            if dz_levels:
                self._shift_levels(new, dz_levels)
            out.append(self.p.add_element(new))
        self._relink_piles(out)
        return out

    def move(self, ids: Iterable[str], dx: float, dy: float) -> None:
        for i in ids:
            self._transform_points(self.p.elements[i], lambda x, y: (x + dx, y + dy))

    def mirror(self, ids: Iterable[str], *, x_line: str | None = None, y_line: str | None = None,
               keep_original: bool = True) -> list[Element]:
        """Mirror about a grid line (x_line: line of constant local x)."""
        g = self.p.grid
        if (x_line is None) == (y_line is None):
            raise ValueError("give exactly one of x_line / y_line")

        def fn(x, y):
            lx, ly = g.to_local(x, y)
            if x_line is not None:
                lx = 2 * g.x_line(x_line).offset - lx
            else:
                ly = 2 * g.y_line(y_line).offset - ly
            return g.to_global(lx, ly)

        out = []
        for i in list(ids):
            el = self._clone(self.p.elements[i]) if keep_original else self.p.elements[i]
            self._transform_points(el, fn)
            if hasattr(el, "pile_positions"):
                if x_line is not None:
                    el.pile_positions = [(-a, b) for a, b in el.pile_positions]
                    el.outline = [(-a, b) for a, b in el.outline]
                else:
                    el.pile_positions = [(a, -b) for a, b in el.pile_positions]
                    el.outline = [(a, -b) for a, b in el.outline]
            if keep_original:
                self.p.add_element(el)
            out.append(el)
        if keep_original:
            self._relink_piles(out)
        return out

    def array(self, ids: Iterable[str], count: int, dx: float = 0.0, dy: float = 0.0,
              dz_levels: int = 0) -> list[Element]:
        """Linear array: ``count`` additional copies, each offset by (dx, dy, dz_levels) from the last."""
        ids = list(ids)
        out = []
        for k in range(1, count + 1):
            out += self.copy(ids, dx * k, dy * k, dz_levels * k)
        return out

    def copy_to_levels(self, ids: Iterable[str], targets: Iterable[str]) -> list[Element]:
        """Copy elements to other storeys. Level references keep their offsets
        and shift by the storey difference between source and target level."""
        ids = list(ids)
        names = self.p.level_names()
        out = []
        for target in targets:
            for i in ids:
                el = self.p.elements[i]
                ref = self._reference_level(el)
                delta = names.index(target) - names.index(ref)
                if delta == 0:
                    continue
                new = self._clone(el)
                self._shift_levels(new, delta)
                out.append(self.p.add_element(new))
        return out

    def _reference_level(self, el: Element) -> str:
        refs = [r for r in el.level_refs() if r.level is not None]
        if not refs:
            raise ValueError(f"{el.id} has no level reference")
        # top level for vertical elements, otherwise the single level
        for attr in ("top", "level"):
            r = getattr(el, attr, None)
            if isinstance(r, LevelRef) and r.level is not None:
                return r.level
        return refs[0].level

    def _shift_levels(self, el: Element, delta: int) -> None:
        names = self.p.level_names()
        for f in dataclasses.fields(el):
            v = getattr(el, f.name)
            if isinstance(v, LevelRef) and v.level is not None:
                idx = names.index(v.level) + delta
                if not 0 <= idx < len(names):
                    raise ValueError(f"{el.id or el.kind}: no level {delta:+d} from {v.level}")
                setattr(el, f.name, LevelRef(names[idx], v.offset))

    def _relink_piles(self, new_elements: list[Element]) -> None:
        """Copied pile caps get the copied piles, not the originals."""
        caps = [e for e in new_elements if isinstance(e, PileCap)]
        piles = [e for e in new_elements if isinstance(e, Pile)]
        for cap in caps:
            cx, cy = self.p.xy(cap.center)
            cap.piles = []
            for pile in piles:
                hx, hy = self.p.xy(pile.head)
                if any(math.hypot(cx + a - hx, cy + b - hy) < 1e-3 for a, b in self._rotated(cap)):
                    cap.piles.append(pile.id)

    @staticmethod
    def _rotated(cap: PileCap) -> list[tuple[float, float]]:
        a = math.radians(cap.rotation_deg)
        c, s = math.cos(a), math.sin(a)
        return [(x * c - y * s, x * s + y * c) for x, y in cap.pile_positions]

    # -- parametric editing --------------------------------------------------------
    def edit(self, ids: Iterable[str], **changes: Any) -> None:
        for i in ids:
            el = self.p.elements[i]
            names = {f.name for f in dataclasses.fields(el)}
            for k, v in changes.items():
                if k not in names:
                    raise AttributeError(f"{el.kind} has no property '{k}'")
                if k == "id":
                    raise AttributeError("use rename() to change ids")
                setattr(el, k, v)

    def rename(self, old: str, new: str) -> None:
        if new in self.p.elements:
            raise ValueError(f"{new} already exists")
        el = self.p.elements.pop(old)
        el.id = new
        self.p.elements[new] = el
        for ld in self.p.loads:
            if ld.element == old:
                ld.element = new
        for cap in self.p.by_kind("pile_cap"):
            cap.piles = [new if x == old else x for x in cap.piles]

    def set_storey_height(self, level: str, height: float) -> None:
        """Change the height of the storey below ``level``; levels above move with it."""
        names = self.p.level_names()
        i = names.index(level)
        if i == 0:
            raise ValueError("lowest level has no storey below it")
        delta = height - (self.p.levels[level].elevation - self.p.levels[names[i - 1]].elevation)
        for n in names[i:]:
            self.p.levels[n].elevation += delta

    def select(self, kind: str | None = None, level: str | None = None, tag: str | None = None) -> list[str]:
        out = []
        for e in self.p.elements.values():
            if kind and e.kind != kind:
                continue
            if tag and tag not in e.tags:
                continue
            if level and level not in {r.level for r in e.level_refs()}:
                continue
            out.append(e.id)
        return out
