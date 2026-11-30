"""Diagram data for the 3D view: loads, internal forces, deflection and
support reactions for one load case or combination, in global coordinates."""

from __future__ import annotations

from typing import Any

from .analysis import Analysis
from .model.loads import AreaLoad, PointLoad


def frame_form_needed(p) -> bool:
    return not p.by_kind("beam") and not p.by_kind("column")


def diagrams(p, result: str | None = None) -> dict[str, Any]:
    a = Analysis(p)
    names = {"cases": list(p.load_cases), "combinations": [c.name for c in p.combinations]}
    descr = {c.name: c.describe() for c in p.combinations}
    descr.update({c.name: c.description for c in p.load_cases.values()})
    if not result:
        lateral = {n for n, c in p.load_cases.items() if c.category.is_lateral}
        uls = [c for c in p.combinations if c.limit_state.value == "ULS"]
        grav = [c for c in uls if not lateral & {k for k, v in c.factors.items() if v}]
        best = max(grav or uls, key=lambda c: (len([v for v in c.factors.values() if v]), sum(c.factors.values())),
                   default=None)
        result = best.name if best else (names["cases"][0] if names["cases"] else None)
    out: dict[str, Any] = {**names, "result": result, "describe": descr.get(result or "", ""),
                           "beams": [], "columns": [], "reactions": [], "area_loads": [], "point_loads": [],
                           "max": {}}
    if result is None:
        return out
    r = a.result(result)
    m = a.model
    g = m.g
    for bm in m.beams:
        el, z, axis, c, x0, x1, bw, bh = bm
        res = r.beams.get(el.id)
        if axis == "x":
            pa, pb = g.to_global(x0, c), g.to_global(x1, c)
        else:
            pa, pb = g.to_global(c, x0), g.to_global(c, x1)
        zc = z - bh / 2
        item = {"id": el.id, "mark": el.mark, "a": [pa[0], pa[1], zc], "b": [pb[0], pb[1], zc],
                "w": r.beam_w.get(el.id, 0.0)}
        if res:
            item.update(M=res["M"], V=res["V"], d=res["d"])
        out["beams"].append(item)
    for col in m.cols:
        el, x, y, z0, z1, b, h = col
        res = r.columns.get(el.id)
        X, Y = g.to_global(x, y)
        item = {"id": el.id, "mark": el.mark, "a": [X, Y, z0], "b": [X, Y, z1]}
        if res:
            item.update(N=[res["N_bot"], res["N_top"]], Vx=res["Vx"], Vy=res["Vy"],
                        Mx=[res["Mx_b"], res["Mx_t"]], My=[res["My_b"], res["My_t"]])
        out["columns"].append(item)
        if el.id in r.reactions:
            out["reactions"].append({"id": el.id, "mark": el.mark, "pos": [X, Y, z0], "F": r.reactions[el.id]})
    # applied loads of a single case (or every case in a combination, factored)
    factors = {result: 1.0} if result in p.load_cases else next(
        (c.factors for c in p.combinations if c.name == result), {})
    slab_q: dict[str, float] = {}
    for ld in p.loads:
        f = factors.get(ld.case)
        if not f:
            continue
        if isinstance(ld, AreaLoad):
            for s in m.slabs:
                if ld.element == s[0].id or (ld.element is None and ld.level is not None
                                             and abs(p.levels[ld.level].elevation - s[1]) < m.tol):
                    slab_q[s[0].id] = slab_q.get(s[0].id, 0.0) + f * ld.pressure
        elif isinstance(ld, PointLoad) and ld.position:
            out["point_loads"].append({"pos": list(ld.position), "F": [f * v for v in ld.force]})
    for s in m.slabs:
        if slab_q.get(s[0].id):
            el, z, x0, x1, y0, y1, t = s
            out["area_loads"].append({"id": el.id, "z": z, "q": slab_q[el.id],
                                      "outline": [list(g.to_global(x, y)) for x, y in
                                                  ((x0, y0), (x1, y0), (x1, y1), (x0, y1))]})

    def mx(vals):
        return max((abs(v) for v in vals), default=0.0)

    out["max"] = {
        "M": mx(v for b in out["beams"] for v in b.get("M", [])),
        "V": mx(v for b in out["beams"] for v in b.get("V", [])),
        "d": mx(v for b in out["beams"] for v in b.get("d", [])),
        "N": mx(v for c in out["columns"] for v in c.get("N", [])),
        "Mc": mx(v for c in out["columns"] for v in c.get("Mx", []) + c.get("My", [])),
        "Vc": mx(abs(c.get("Vx", 0)) + abs(c.get("Vy", 0)) for c in out["columns"]),
        "R": mx(abs(rx["F"][2]) for rx in out["reactions"]),
        "Rh": mx(max(abs(rx["F"][0]), abs(rx["F"][1])) for rx in out["reactions"]),
        "w": mx(b["w"] for b in out["beams"]),
        "q": mx(al["q"] for al in out["area_loads"]),
        "P": mx(max(abs(v) for v in pl["F"]) for pl in out["point_loads"]),
    }
    out["sum_reactions"] = [sum(rx["F"][i] for rx in out["reactions"]) for i in range(3)]
    return out
