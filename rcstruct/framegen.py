"""Generate a regular RC frame from the project's grid and levels.

Columns at every grid intersection (from the footing to the top level),
beams along every grid line and a slab panel in every bay on each level
above the lowest one, and a pad footing under every column. Generated
elements carry the tag ``frame`` so they can be regenerated.
"""

from __future__ import annotations

from typing import Any

from .materials import MaterialLibrary
from .model.elements import Footing
from .model.grid import LevelRef, PlanPoint
from .model.sections import RectangularSection
from .modeller import Modeller

TAG = "frame"

# concrete grade, rebar, interior exposure, footing exposure per design code
MATERIALS = {
    "BS8110": ("C30 (fcu)", "B500B", "mild", "against_blinding"),
    "EN1992-1-1": ("C30/37", "B500B", "XC1", "XC2"),
    "ACI318-19": ("f'c 28 MPa", "ASTM A615 Gr 60", "not_exposed", "cast_against_earth"),
}

DEFAULTS = {"column_b": 300, "column_h": 300, "beam_b": 250, "beam_h": 450, "slab_t": None,
            "footing_size": 1.5, "footing_t": 500, "footing_depth": 1.0, "ground_beams": False}


def _num(props: dict, key: str, label: str, lo: float, hi: float) -> float:
    try:
        v = float(props.get(key, DEFAULTS[key]))
    except (TypeError, ValueError):
        raise ValueError(f"{label} must be a number") from None
    if not lo <= v <= hi:
        raise ValueError(f"{label} must be between {lo:g} and {hi:g}")
    return v


def form(p) -> dict[str, Any]:
    stored = dict(p.defaults.get("frame") or {})
    out = {**DEFAULTS, **stored}
    if out.get("slab_t") in (None, ""):
        out["slab_t"] = float((p.defaults.get("load_setup") or {}).get("slab_thickness") or 150)
    code = p.code_set.concrete
    lib = MaterialLibrary.for_code(p.concrete_code())
    d = MATERIALS.get(code, MATERIALS["BS8110"])
    star = p.defaults.get("*", {})
    out.setdefault("concrete", star.get("concrete") or d[0])
    out.setdefault("rebar", star.get("rebar") or d[1])
    out.setdefault("exposure", star.get("exposure") or d[2])
    if out["concrete"] not in lib.concretes:
        out["concrete"] = d[0]
    if out["exposure"] not in p.concrete_code().exposure_classes():
        out["exposure"] = d[2]
    out["options"] = {"concrete": list(lib.concretes), "rebar": list(lib.rebars),
                      "exposure": p.concrete_code().exposure_classes()}
    out["code"] = code
    out["existing"] = sum(1 for e in p.elements.values() if TAG in e.tags)
    out["other"] = sum(1 for e in p.elements.values() if TAG not in e.tags)
    return out


def generate(p, props: dict[str, Any]) -> dict[str, int]:
    if not p.grids or not p.levels or len(p.levels) < 2:
        raise ValueError("The project needs a grid and at least two levels (New Project tab)")
    base_vals = form(p)
    props = {**{k: base_vals[k] for k in (*DEFAULTS, "concrete", "rebar", "exposure")},
             **{k: v for k, v in (props or {}).items() if v not in (None, "")}}
    cb = _num(props, "column_b", "Column width", 150, 2000) / 1000
    ch = _num(props, "column_h", "Column depth", 150, 2000) / 1000
    bb = _num(props, "beam_b", "Beam width", 150, 1500) / 1000
    bh = _num(props, "beam_h", "Beam depth", 200, 3000) / 1000
    st = _num(props, "slab_t", "Slab thickness", 75, 1000) / 1000
    fs = _num(props, "footing_size", "Footing size", 0.5, 10)
    ft = _num(props, "footing_t", "Footing thickness", 200, 3000) / 1000
    fd = _num(props, "footing_depth", "Depth to top of footing", 0, 10)
    if bh <= st:
        raise ValueError("Beam depth must be greater than the slab thickness")

    code = p.code_set.concrete
    lib = MaterialLibrary.for_code(p.concrete_code())
    d = MATERIALS.get(code, MATERIALS["BS8110"])
    conc = props.get("concrete") or d[0]
    rebar = props.get("rebar") or d[1]
    expo = props.get("exposure") or d[2]
    if conc not in lib.concretes:
        raise ValueError(f"Concrete grade {conc} is not in the {code} library")
    if expo not in p.concrete_code().exposure_classes():
        raise ValueError(f"Exposure {expo} is not a {code} exposure class")
    for name, mat in list(lib.concretes.items()) + list(lib.rebars.items()):
        if name in (conc, rebar):
            p.materials.add(mat)
    p.defaults["*"] = {**p.defaults.get("*", {}), "concrete": conc, "rebar": rebar, "exposure": expo}
    p.defaults["footing"] = {**p.defaults.get("footing", {}), "exposure": d[3]}
    for eid in [e.id for e in p.elements.values() if TAG in e.tags]:
        p.remove_element(eid)
    col = p.add_section(RectangularSection(f"C{cb * 1000:.0f}x{ch * 1000:.0f}", cb, ch))
    beam = p.add_section(RectangularSection(f"B{bb * 1000:.0f}x{bh * 1000:.0f}", bb, bh))
    m = Modeller(p)
    levels = list(p.levels)
    base, upper = levels[0], levels[1:]
    count = {"column": 0, "beam": 0, "slab": 0, "footing": 0}
    g = p.grid
    for x, y in g.intersections():
        p.add_element(Footing(center=PlanPoint.at(x, y), top=LevelRef(base, -fd), length=fs, width=fs,
                              thickness=ft, tags=[TAG]))
        count["footing"] += 1
        bottom = LevelRef(base, -fd)
        for i, top in enumerate(upper):
            c = m.column(x, y, base, top, col.name, tags=[TAG])
            c.bottom = bottom if i == 0 else LevelRef(upper[i - 1])
            count["column"] += 1
    beam_levels = levels if props.get("ground_beams") else upper
    for lv in beam_levels:
        for b in m.beams_on_grid(lv, beam.name, tags=[TAG]):
            count["beam"] += 1
        if lv in upper:
            for s in m.slab_panels(lv, st, tags=[TAG]):
                count["slab"] += 1
    p.defaults["frame"] = {k: props.get(k, DEFAULTS[k]) for k in DEFAULTS} | {
        "concrete": conc, "rebar": rebar, "exposure": expo}
    return count
