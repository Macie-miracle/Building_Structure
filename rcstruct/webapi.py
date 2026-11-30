"""JSON-in / JSON-out functions used by the web app (run in the browser via
Pyodide, or by tests). Projects travel as their file JSON (a dict), so the
browser can store them anywhere (GitHub repo, browser storage, download)."""

from __future__ import annotations

from collections import Counter

from . import DISCLAIMER, __version__, units as U
from .codes import default_registry
from .model.project import Project
from .viewer import geometry


def _trace(t, system: str) -> dict:
    return {"title": t.title, "code": t.code_id, "lines": [ln.render(system) for ln in t.lines],
            "checks": [c.render(system) for c in t.checks], "passed": t.passed}


def info() -> dict:
    return {"version": __version__, "disclaimer": DISCLAIMER}


def codes() -> dict:
    reg = default_registry()
    conc = reg.available("concrete")
    return {"catalogue": reg.catalogue(),
            "grades": {c: [g for g, _ in reg.get(c).concrete_grades()] for c in conc},
            "exposures": {c: reg.get(c).exposure_classes() for c in conc}}


def material(code: str, fc: float, fy: float | None = None, units: str = "SI") -> list[dict]:
    m = default_registry().get(code)
    out = [_trace(m.concrete_properties(U.to_si(float(fc), "MPa")), units)]
    if fy:
        out.append(_trace(m.rebar_properties(U.to_si(float(fy), "MPa")), units))
    return out


def detailing(code: str, element: str, exposure: str, fc: float, fy: float, bar: float,
              units: str = "SI") -> list[dict]:
    m = default_registry().get(code)
    fc_si, fy_si, d = U.to_si(float(fc), "MPa"), U.to_si(float(fy), "MPa"), float(bar) / 1000
    return [_trace(m.min_cover(element, exposure, d, fck=fc_si, fcu=fc_si), units),
            _trace(m.min_clear_spacing(d), units),
            _trace(m.development_length(d, fc_si, fy_si), units),
            _trace(m.lap_length(d, fc_si, fy_si), units)]


def sample(code: str = "BS") -> dict:
    from .samples import build_sample_project
    return build_sample_project(code).to_dict()


def new_project_preview(props: dict) -> dict:
    from .newproject import preview
    return preview(props)


def new_project_create(props: dict) -> dict:
    from .newproject import create_project
    p, pv = create_project(props)
    return {"preview": pv, "project": p.to_dict() if p else None}


def summary(project: dict) -> dict:
    p = Project.from_dict(project)
    unit = p.defaults.get("length_unit")
    issues = p.validate()
    return {
        "info": dict(p.info.__dict__),
        "units": p.unit_system,
        "codes": p.code_set.to_dict(),
        "levels": [{"name": lv.name, "elevation": (_elev(U.from_si(lv.elevation, unit), unit) if unit
                                                  else U.fmt(lv.elevation, "length", p.unit_system))}
                   for lv in p.levels.values()],
        "grid": [{"name": g.name, "x": [ln.label for ln in g.x_lines], "y": [ln.label for ln in g.y_lines]}
                 for g in p.grids.values()],
        "elements": dict(Counter(e.kind for e in p.elements.values())),
        "load_cases": [{"name": c.name, "category": c.category.value, "description": c.description}
                       for c in p.load_cases.values()],
        "combinations": [{"name": c.name, "limit_state": c.limit_state.value, "clause": c.clause,
                          "text": c.describe()} for c in p.combinations],
        "issues": [{"severity": i.severity, "element": i.element, "message": i.message} for i in issues],
        "geometry": geometry(p),
    }


def set_units(project: dict, system: str) -> dict:
    p = Project.from_dict(project)
    p.unit_system = system
    return p.to_dict()


def regenerate(project: dict) -> dict:
    p = Project.from_dict(project)
    p.generate_combinations()
    return p.to_dict()


def loads_form(project: dict, code: str | None = None) -> dict:
    """Load setup (stored, or the code's defaults) for the Loads tab."""
    from . import loadsetup
    p = Project.from_dict(project)
    out = loadsetup.defaults(p, code)
    if p.defaults.get("load_setup") and (code is None or code == p.defaults["load_setup"].get("code")):
        try:
            out["notes"] = loadsetup.render_notes(loadsetup.apply(p, out["props"]), p.unit_system)
        except ValueError:
            out["notes"] = []
    else:
        out["notes"] = []
    return out


def loads_apply(project: dict, props: dict) -> dict:
    """Apply the load setup: set the code, create load cases/loads, generate combinations."""
    from . import loadsetup
    p = Project.from_dict(project)
    notes = loadsetup.apply(p, props)
    return {"project": p.to_dict(), "notes": loadsetup.render_notes(notes, p.unit_system)}


def frame_form(project: dict) -> dict:
    from . import framegen
    return framegen.form(Project.from_dict(project))


def frame_generate(project: dict, props: dict) -> dict:
    from . import framegen
    p = Project.from_dict(project)
    count = framegen.generate(p, props)
    return {"project": p.to_dict(), "count": count}


def diagrams(project: dict, result: str | None = None) -> dict:
    from .diagrams import diagrams as _d
    return _d(Project.from_dict(project), result)


def _finite(o):
    import math
    if isinstance(o, float):
        return o if math.isfinite(o) else None
    if isinstance(o, dict):
        return {k: _finite(v) for k, v in o.items()}
    if isinstance(o, (list, tuple)):
        return [_finite(v) for v in o]
    return o


def detail_elements(project: dict) -> list[dict]:
    from . import rcdesign
    return rcdesign.elements(Project.from_dict(project))


def detail(project: dict, element: str) -> dict:
    """Design one element and draw its A3 reinforcement detail sheet."""
    from . import drawing, rcdesign
    d = rcdesign.design(Project.from_dict(project), element)
    return {"design": _finite(d), "svg": drawing.detail_sheet(d).svg()}


def detail_dxf(project: dict, element: str) -> dict:
    from . import drawing, rcdesign
    d = rcdesign.design(Project.from_dict(project), element)
    return {"name": f"{d['kind']}-{d['mark']}.dxf", "dxf": drawing.detail_sheet(d).dxf()}


# -- pile foundations ---------------------------------------------------------
def _pile_info(p, fid: str) -> dict:
    rec = (p.defaults.get("pile_foundations") or {}).get(fid) or {}
    return {"project": p.info.name, "project_no": getattr(p.info, "number", ""), "revision": rec.get("revision"),
            "designer": getattr(p.info, "designer", ""), "checker": getattr(p.info, "checker", "")}


def pile_form(project: dict, support: str | None = None, fid: str | None = None) -> dict:
    from . import piledrawing, piles
    f = piles.form(Project.from_dict(project), support, fid)
    f["soil_svg"] = piledrawing.soil_column_svg(f["inputs"]["soil"])
    return _finite(f)


def pile_soil_svg(soil: dict) -> str:
    from . import piledrawing
    return piledrawing.soil_column_svg(soil)


def pile_design(project: dict, inputs: dict) -> dict:
    """Design the pile group and cap for one column and draw the A1 sheet."""
    from . import piledrawing, piles
    p = Project.from_dict(project)
    r = piles.design(p, inputs)
    fid = r["foundation_id"]
    rec = (p.defaults.get("pile_foundations") or {}).get(fid)
    saved = bool(rec) and rec.get("input_hash") == r["input_hash"]
    return {"result": _finite(r), "svg": piledrawing.pile_sheet(r, _pile_info(p, fid) if saved else
                                                                {**_pile_info(p, fid), "revision": None}).svg(),
            "saved": saved, "revision": rec.get("revision") if rec else None}


def pile_apply(project: dict, inputs: dict) -> dict:
    """Save the design as a new revision and put the cap and piles in the model."""
    from . import piles
    p = Project.from_dict(project)
    r = piles.design(p, inputs)
    info = piles.apply_to_model(p, inputs, r)
    return {"project": p.to_dict(), **info, "disconnected": piles.connectivity(p)}


def pile_dxf(project: dict, inputs: dict) -> dict:
    from . import piledrawing, piles
    p = Project.from_dict(project)
    r = piles.design(p, inputs)
    return {"name": f"pile-foundation-{r['foundation_id']}.dxf",
            "dxf": piledrawing.pile_sheet(r, _pile_info(p, r["foundation_id"])).dxf()}


def _elev(v: float, unit: str) -> str:
    """0.00 m, +3.50 m, -3.00 m (whole numbers in mm), as in the New Project previews."""
    txt = f"{v:.0f}" if unit == "mm" else f"{v:.2f}"
    if float(txt) == 0:
        return f"{txt.lstrip('-')} {unit}"
    return f"{'+' if v > 0 else ''}{txt} {unit}"


_PUBLIC = {"info", "codes", "material", "detailing", "sample", "new_project_preview", "new_project_create",
           "summary", "set_units", "regenerate", "loads_form", "loads_apply",
           "frame_form", "frame_generate", "diagrams", "detail_elements", "detail", "detail_dxf",
           "pile_form", "pile_soil_svg", "pile_design", "pile_apply", "pile_dxf"}


def call(name: str, args_json: str = "{}") -> str:
    """Single entry point for the browser: JSON string in, JSON string out."""
    import json
    if name not in _PUBLIC:
        return json.dumps({"error": f"unknown function {name}"})
    try:
        return json.dumps({"result": globals()[name](**json.loads(args_json or "{}"))})
    except Exception as exc:  # surface errors to the page
        return json.dumps({"error": f"{type(exc).__name__}: {exc}"})
