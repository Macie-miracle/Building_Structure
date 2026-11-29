"""New Project properties: floors, floor schedule and structural grid.

Backs the *New Project* tab. Input arrives as raw form values (strings or
numbers) in the user's length unit; :func:`preview` validates them and
returns the floor schedule and grid for the live previews, and
:func:`create_project` builds the :class:`~rcstruct.model.Project`.
"""

from __future__ import annotations

from typing import Any

from . import units as U
from .codes import CodeSet
from .model import GridSystem, Project, ProjectInfo
from .model.grid import GridLine

LENGTH_UNITS = {"m": "m", "mm": "mm", "ft": "ft"}
DESIGN_CODES = ("BS8110", "EN1992-1-1", "ACI318-19")

_ORDINALS = ["Ground", "First", "Second", "Third", "Fourth", "Fifth", "Sixth", "Seventh", "Eighth", "Ninth",
             "Tenth", "Eleventh", "Twelfth", "Thirteenth", "Fourteenth", "Fifteenth", "Sixteenth",
             "Seventeenth", "Eighteenth", "Nineteenth", "Twentieth"]

DEFAULTS: dict[str, Any] = {
    "name": "", "number": "", "location": "", "building_type": "", "description": "",
    "code": "BS8110", "length_unit": "m", "ground_elevation": 0.0,
    "floors_above": 2, "basements": 0, "ground_height": 3.5, "typical_height": 3.5,
    "floors": [],  # optional user rows: [{"key": "GF", "name": "...", "height": 3.5}]
    "x_spans": 3, "y_spans": 2, "x_span": 4.0, "y_span": 5.0,
    "x_mode": "uniform", "y_mode": "uniform", "x_custom": [], "y_custom": [],
    "x_labels": "", "y_labels": "",  # blank = letters along X, numbers along Y
    "origin_x": 0.0, "origin_y": 0.0,
}


def letters(n: int) -> list[str]:
    out = []
    for i in range(n):
        s, k = "", i + 1
        while k:
            k, r = divmod(k - 1, 26)
            s = chr(65 + r) + s
        out.append(s)
    return out


def floor_name(i: int) -> str:
    """Name of the i-th above-ground floor (0 = Ground Floor)."""
    return f"{_ORDINALS[i]} Floor" if i < len(_ORDINALS) else f"Floor {i}"


class _Parser:
    def __init__(self, raw: dict[str, Any]):
        self.raw = {**DEFAULTS, **(raw or {})}
        self.errors: dict[str, str] = {}

    def text(self, key: str) -> str:
        return str(self.raw.get(key) or "").strip()

    def count(self, key: str, minimum: int, label: str) -> int | None:
        v = self.raw.get(key)
        try:
            f = float(str(v).strip())
        except (TypeError, ValueError):
            self.errors[key] = f"{label} must be a whole number"
            return None
        if f != int(f):
            self.errors[key] = f"{label} must be a whole number"
            return None
        if int(f) < minimum:
            self.errors[key] = f"{label} must be at least {minimum}"
            return None
        if int(f) > 200:
            self.errors[key] = f"{label} must be 200 or less"
            return None
        return int(f)

    def length(self, key: str, label: str, value: Any = None, positive: bool = True) -> float | None:
        v = self.raw.get(key) if value is None else value
        try:
            f = float(str(v).strip())
        except (TypeError, ValueError):
            self.errors[key] = f"{label} must be a number"
            return None
        if positive and not f > 0:
            self.errors[key] = f"{label} must be greater than 0"
            return None
        return f


def _labels(p: _Parser, key: str, n: int, default: list[str], axis: str) -> list[str]:
    txt = p.text(key)
    if not txt:
        return default
    labels = [s.strip() for s in txt.split(",") if s.strip()]
    if len(labels) != n:
        p.errors[key] = f"Give {n} comma-separated {axis} labels (one per grid line), or leave blank"
        return default
    if len(set(labels)) != len(labels):
        p.errors[key] = f"{axis} labels must be unique"
        return default
    return labels


def _spans(p: _Parser, axis: str, n: int | None, labels: list[str]) -> list[float]:
    if n is None:
        return []
    mode = p.text(f"{axis}_mode") or "uniform"
    if mode == "custom":
        custom = list(p.raw.get(f"{axis}_custom") or [])
        spans = []
        for i in range(n):
            v = custom[i] if i < len(custom) else p.raw.get(f"{axis}_span")
            f = p.length(f"{axis}_custom.{i}", f"Span {labels[i]}–{labels[i + 1]}", value=v)
            spans.append(f if f is not None else 0.0)
        return spans
    f = p.length(f"{axis}_span", f"Typical {axis.upper()} span")
    return [f if f is not None else 0.0] * n


def preview(raw: dict[str, Any]) -> dict[str, Any]:
    """Validate the form and compute the floor schedule and grid (in the user's unit)."""
    p = _Parser(raw)
    if not p.text("name"):
        p.errors["name"] = "Project name is required"
    if (p.text("code") or "BS8110") not in DESIGN_CODES:
        p.errors["code"] = "Choose BS 8110, Eurocode 2 or ACI 318-19"
    unit = p.text("length_unit") or "m"
    if unit not in LENGTH_UNITS:
        p.errors["length_unit"] = "Choose m, mm or ft"
        unit = "m"
    g0 = p.length("ground_elevation", "Ground-floor elevation", positive=False)
    g0 = 0.0 if g0 is None else g0
    n_above = p.count("floors_above", 1, "Number of above-ground floors")
    n_base = p.count("basements", 0, "Number of basements")
    h_ground = p.length("ground_height", "Ground-floor height")
    h_typ = p.length("typical_height", "Typical upper-floor height")

    # floor schedule: basements (deepest first), ground floor, upper floors, then roof
    overrides = {str(r.get("key")): r for r in (p.raw.get("floors") or []) if isinstance(r, dict)}
    rows: list[dict[str, Any]] = []
    if n_above is not None and n_base is not None:
        keys = [(f"B{k}", f"Basement {k}", h_typ) for k in range(n_base, 0, -1)]
        keys += [("GF", floor_name(0), h_ground)]
        keys += [(f"F{i}", floor_name(i), h_typ) for i in range(1, n_above)]
        for key, default_name, default_h in keys:
            ov = overrides.get(key, {})
            name = str(ov.get("name") or "").strip() or default_name
            h_raw = ov.get("height")
            h = default_h
            if h_raw not in (None, ""):
                h = p.length(f"floors.{key}", f"Height of {name}", value=h_raw)
            rows.append({"key": key, "name": name, "height": h, "default_name": default_name,
                         "overridden": h_raw not in (None, "")})
        names = [r["name"] for r in rows] + ["Roof"]
        if len(set(names)) != len(names):
            p.errors["floors"] = "Floor names must be unique"
        # elevations
        gi = n_base
        if all(r["height"] is not None for r in rows):
            rows[gi]["elevation"] = g0
            for i in range(gi + 1, len(rows)):
                rows[i]["elevation"] = rows[i - 1]["elevation"] + rows[i - 1]["height"]
            for i in range(gi - 1, -1, -1):
                rows[i]["elevation"] = rows[i + 1]["elevation"] - rows[i]["height"]
            rows.append({"key": "ROOF", "name": "Roof", "height": None,
                         "elevation": rows[-1]["elevation"] + rows[-1]["height"]})

    # grid
    nx = p.count("x_spans", 1, "Number of spans in X")
    ny = p.count("y_spans", 1, "Number of spans in Y")
    xl = _labels(p, "x_labels", (nx or 0) + 1, letters((nx or 0) + 1), "X") if nx else []
    yl = _labels(p, "y_labels", (ny or 0) + 1, [str(i + 1) for i in range((ny or 0) + 1)], "Y") if ny else []
    xs = _spans(p, "x", nx, xl)
    ys = _spans(p, "y", ny, yl)
    ox = p.length("origin_x", "Origin X", positive=False) or 0.0
    oy = p.length("origin_y", "Origin Y", positive=False) or 0.0

    def axis(labels, spans, origin):
        pos, out = origin, []
        for i, lab in enumerate(labels):
            out.append({"label": lab, "position": pos})
            if i < len(spans):
                pos += spans[i]
        return out

    grid = {
        "x_lines": axis(xl, xs, ox), "y_lines": axis(yl, ys, oy),
        "x_spans": [{"from": xl[i], "to": xl[i + 1], "length": s} for i, s in enumerate(xs)],
        "y_spans": [{"from": yl[i], "to": yl[i + 1], "length": s} for i, s in enumerate(ys)],
        "x_total": sum(xs), "y_total": sum(ys), "origin": [ox, oy],
    }
    return {"unit": unit, "errors": p.errors, "valid": not p.errors, "floors": rows, "grid": grid}


def create_project(raw: dict[str, Any]) -> tuple[Project | None, dict[str, Any]]:
    """Build the project, or return (None, preview-with-errors)."""
    pv = preview(raw)
    if not pv["valid"]:
        return None, pv
    raw = {**DEFAULTS, **raw}
    unit = pv["unit"]
    si = lambda v: U.to_si(float(v), unit)  # noqa: E731
    p = Project(info=ProjectInfo(name=str(raw["name"]).strip(), number=str(raw.get("number") or ""),
                                 location=str(raw.get("location") or ""),
                                 building_type=str(raw.get("building_type") or ""),
                                 description=str(raw.get("description") or "")),
                unit_system="Imperial" if unit == "ft" else "SI",
                code_set=CodeSet(concrete=str(raw.get("code") or "BS8110")))
    g = pv["grid"]
    grid = GridSystem("G1", (si(g["origin"][0]), si(g["origin"][1])), 0.0,
                      [GridLine(ln["label"], si(ln["position"]) - si(g["origin"][0])) for ln in g["x_lines"]],
                      [GridLine(ln["label"], si(ln["position"]) - si(g["origin"][1])) for ln in g["y_lines"]])
    p.add_grid(grid)
    for row in pv["floors"]:
        p.add_level(row["name"], si(row["elevation"]))
    p.defaults["length_unit"] = unit
    p.defaults["new_project"] = {k: raw.get(k) for k in DEFAULTS}
    return p, pv
