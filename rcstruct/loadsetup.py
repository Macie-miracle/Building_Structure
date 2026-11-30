"""Floor loads defined by the selected design code (Loads & combinations tab).

The user picks the design code and gives slab thickness, superimposed dead
loads, the use of each floor and (optionally) a design wind pressure. This
module turns that into load cases, area loads on each level, wind forces at
each level and code combinations, and returns calculation notes
(:class:`~rcstruct.calc.CalcTrace`) that show every formula, value and clause.

Input values are SI display units: kN/m², kN/m³, mm.
"""

from __future__ import annotations

from typing import Any

from . import units as U
from .calc import CalcTrace
from .codes import CodeSet
from .model.loads import AreaLoad, LoadCase, PointLoad

KPA = U.to_si(1, "kPa")
KN = U.to_si(1, "kN")

DESIGN_CODES = {
    "BS8110": "BS 8110-1:1997 with BS 6399 loading",
    "EN1992-1-1": "Eurocode 2 (EN 1992-1-1) with EN 1990 / EN 1991",
    "ACI318-19": "ACI 318-19 with ASCE 7-22 loading",
}
_FAMILY = {"BS8110": "BS", "EN1992-1-1": "EC", "ACI318-19": "ACI"}

# Concrete unit weight for slab self-weight
GAMMA_C = {
    "BS": (24.0, "BS 648 / BS 6399-1 practice: reinforced concrete 24 kN/m³"),
    "EC": (25.0, "EN 1991-1-1 Table A.1: reinforced concrete 25 kN/m³"),
    "ACI": (23.6, "ASCE 7-22 Table C3.1-2: reinforced concrete 150 lb/ft³"),
}

# Partition allowance (treated as imposed load by all three codes)
PARTITIONS = {
    "BS": (1.0, "BS 6399-1 cl. 5.1.2: uniform allowance for demountable partitions, ≥ 1.0 kN/m² for offices"),
    "EC": (0.8, "EN 1991-1-1 6.3.1.2(8): movable partitions ≤ 2.0 kN/m run → qk = 0.8 kN/m²"),
    "ACI": (0.72, "ASCE 7-22 4.3.2: partition load 15 psf where Lo ≤ 80 psf"),
}

# Imposed load by floor use: (qk kN/m², clause, EN 1990 category / occupancy text)
USES: dict[str, dict[str, Any]] = {
    "residential": {"label": "Residential (dwellings)",
                    "BS": (1.5, "BS 6399-1 Table 1, A: self-contained dwelling units"),
                    "EC": (1.5, "EN 1991-1-1 Table 6.2, category A floors (1.5–2.0)"),
                    "ACI": (1.92, "ASCE 7-22 Table 4.3-1, residential: 40 psf"),
                    "category": "A", "roof": False},
    "office": {"label": "Office",
               "BS": (2.5, "BS 6399-1 Table 1, B: offices for general use"),
               "EC": (3.0, "EN 1991-1-1 Table 6.2, category B (2.0–3.0)"),
               "ACI": (2.40, "ASCE 7-22 Table 4.3-1, office: 50 psf"),
               "category": "B", "roof": False},
    "retail": {"label": "Shop / retail",
               "BS": (4.0, "BS 6399-1 Table 1, D: shop floors for the display and sale of merchandise"),
               "EC": (4.0, "EN 1991-1-1 Table 6.2, category D1 (4.0–5.0)"),
               "ACI": (4.79, "ASCE 7-22 Table 4.3-1, retail first floor: 100 psf"),
               "category": "D", "roof": False},
    "roof": {"label": "Roof, maintenance access only",
             "BS": (0.6, "BS 6399-3 cl. 4.3.1: flat roof with no access other than for maintenance"),
             "EC": (0.4, "EN 1991-1-1 Table 6.10, category H (UK NA: 0.6)"),
             "ACI": (0.96, "ASCE 7-22 Table 4.3-1, ordinary flat roof: 20 psf"),
             "category": "H", "roof": True},
    "roof_access": {"label": "Roof with access (terrace)",
                    "BS": (1.5, "BS 6399-3 cl. 4.3.1: flat roof with access"),
                    "EC": (1.5, "EN 1991-1-1 Table 6.9, category I: as category A"),
                    "ACI": (1.92, "ASCE 7-22 Table 4.3-1, occupiable roof: as the occupancy served"),
                    "category": "A", "roof": True},
    "none": {"label": "Not loaded", "BS": (0.0, ""), "EC": (0.0, ""), "ACI": (0.0, ""),
             "category": "A", "roof": False},
}

# ULS factors used only for the level summary in the notes (the combinations
# themselves come from the load code module)
_ULS = {"BS": ("1.4", "1.6", "BS 8110-1 Table 2.1"), "EC": ("1.35", "1.5", "EN 1990 Table A1.2(B), Eq. 6.10"),
        "ACI": ("1.2", "1.6", "ASCE 7-22 2.3.1 combination 2")}

OWN_CASES = ("DL", "SDL", "LL", "LR", "WX", "WY")


def _family(code: str) -> str:
    if code not in _FAMILY:
        raise ValueError(f"Choose one of {', '.join(DESIGN_CODES)}")
    return _FAMILY[code]


def default_use(p, level_name: str, index: int, n: int) -> str:
    if index == n - 1 and n > 1:
        return "roof"
    bt = (p.info.building_type or "").lower()
    if any(w in bt for w in ("office", "commercial")):
        return "office"
    if any(w in bt for w in ("shop", "retail", "mall")):
        return "retail"
    return "residential"


def code_tables(code: str) -> dict[str, Any]:
    f = _family(code)
    return {
        "code": code, "title": DESIGN_CODES[code],
        "gamma_c": GAMMA_C[f][0], "gamma_c_clause": GAMMA_C[f][1],
        "partitions": PARTITIONS[f][0], "partitions_clause": PARTITIONS[f][1],
        "uses": {k: {"label": v["label"], "qk": v[f][0], "clause": v[f][1], "roof": v["roof"]}
                 for k, v in USES.items()},
    }


def defaults(p, code: str | None = None) -> dict[str, Any]:
    """Stored load setup of the project, or code defaults for it."""
    stored = dict(p.defaults.get("load_setup") or {})
    code = code or stored.get("code") or p.code_set.concrete
    if code not in DESIGN_CODES:
        code = "BS8110"
    t = code_tables(code)
    if stored and stored.get("code") == code:
        props = stored
    else:
        names = list(p.levels)
        props = {
            "code": code, "slab_thickness": 150.0, "gamma_c": t["gamma_c"],
            "finishes": 1.2, "services": 0.5, "partitions": t["partitions"],
            "wind_q": 0.0, "wind_cp": 1.2,
            "levels": [],
        }
        # switching code keeps the project's own values; code-specific ones are reset
        for k in ("slab_thickness", "finishes", "services", "wind_q", "wind_cp"):
            if stored.get(k) not in (None, ""):
                props[k] = stored[k]
        old = {r["name"]: r for r in stored.get("levels", [])}
        for i, name in enumerate(names):
            use = old.get(name, {}).get("use") or default_use(p, name, i, len(names))
            props["levels"].append({"name": name, "use": use, "qk": t["uses"][use]["qk"]})
    # levels added or removed since the setup was saved
    have = {r["name"] for r in props["levels"]}
    names = list(p.levels)
    props["levels"] = [r for r in props["levels"] if r["name"] in p.levels]
    for i, name in enumerate(names):
        if name not in have:
            use = default_use(p, name, i, len(names))
            props["levels"].append({"name": name, "use": use, "qk": t["uses"][use]["qk"]})
    props["levels"].sort(key=lambda r: p.levels[r["name"]].elevation)
    return {"props": props, "tables": t, "codes": DESIGN_CODES}


def _num(props: dict, key: str, label: str, minimum: float = 0.0, positive: bool = False) -> float:
    try:
        v = float(props.get(key))
    except (TypeError, ValueError):
        raise ValueError(f"{label} must be a number") from None
    if v < minimum or (positive and v <= 0):
        raise ValueError(f"{label} must be {'greater than' if positive else 'at least'} {minimum:g}")
    return v


def _plan(p) -> tuple[float, float, tuple[float, float]]:
    if not p.grids:
        raise ValueError("The project has no structural grid; create it on the New Project tab")
    g = p.grid
    xs = [ln.offset for ln in g.x_lines]
    ys = [ln.offset for ln in g.y_lines]
    lx, ly = max(xs) - min(xs), max(ys) - min(ys)
    centre = g.to_global(min(xs) + lx / 2, min(ys) + ly / 2)
    return lx, ly, centre


def apply(p, props: dict[str, Any]) -> list[CalcTrace]:
    """Set the design code, create the load cases and loads, generate the
    combinations and return the calculation notes. Mutates ``p``."""
    code = str(props.get("code") or "BS8110")
    f = _family(code)
    if not p.levels:
        raise ValueError("The project has no levels; create them on the New Project tab")
    h = _num(props, "slab_thickness", "Slab thickness", positive=True)
    gc = _num(props, "gamma_c", "Concrete unit weight", positive=True)
    fin = _num(props, "finishes", "Finishes")
    srv = _num(props, "services", "Services and ceiling")
    par = _num(props, "partitions", "Partition allowance")
    wq = _num(props, "wind_q", "Design wind pressure")
    wcp = _num(props, "wind_cp", "Net pressure coefficient", positive=wq > 0)
    rows = {r["name"]: r for r in props.get("levels") or []}
    levels = list(p.levels.values())  # sorted by elevation
    for lv in levels:
        r = rows.setdefault(lv.name, {"name": lv.name, "use": "residential", "qk": None})
        if r.get("use") not in USES:
            raise ValueError(f"Unknown floor use '{r.get('use')}' for {lv.name}")
        if r.get("qk") in (None, ""):
            r["qk"] = USES[r["use"]][f][0]
        try:
            r["qk"] = float(r["qk"])
        except (TypeError, ValueError):
            raise ValueError(f"Imposed load of {lv.name} must be a number") from None
        if r["qk"] < 0:
            raise ValueError(f"Imposed load of {lv.name} must be at least 0")

    # -- design code -------------------------------------------------------------
    if p.code_set.concrete != code:
        p.code_set = CodeSet(concrete=code)
        p._manager = None
    lc = p.load_code()
    concrete = p.registry.get(code)
    notes: list[CalcTrace] = []

    t = CalcTrace("Design code and load factors", lc.code_id)
    t.add("code", 0, "text", note=DESIGN_CODES[code])
    for prm in lc.parameters():
        if isinstance(prm.value, (int, float)) and not isinstance(prm.value, bool) and prm.kind in ("ratio", None, ""):
            t.add(prm.key, float(prm.value), "ratio", clause=prm.clause, note=prm.description)
    notes.append(t)

    # -- dead loads ------------------------------------------------------------------
    t = CalcTrace("Dead load (permanent) per m² of floor", code)
    t.add("h", h / 1000, "section", clause="", note="slab thickness")
    t.add("γc", gc * KN, "unit_weight", clause=GAMMA_C[f][1] if gc == GAMMA_C[f][0] else "user value")
    g_sw = t.add("g_sw", h / 1000 * gc * KPA, "pressure", "h·γc", f"{h / 1000:g} × {gc:g}",
                 note="slab self-weight → case DL")
    t.add("g_fin", fin * KPA, "pressure", note="finishes and screed")
    t.add("g_srv", srv * KPA, "pressure", note="services and ceiling")
    g_sd = t.add("g_sd", (fin + srv) * KPA, "pressure", "g_fin + g_srv", f"{fin:g} + {srv:g}",
                 note="superimposed dead load → case SDL")
    t.add("gk", g_sw + g_sd, "pressure", "g_sw + g_sd", f"{g_sw / KPA:.2f} + {g_sd / KPA:.2f}",
          note="total characteristic dead load")
    notes.append(t)

    # -- imposed loads ----------------------------------------------------------------
    t = CalcTrace("Imposed load (variable) per m² of floor", lc.code_id)
    used: dict[str, list[str]] = {}
    for lv in levels:
        used.setdefault(rows[lv.name]["use"], []).append(lv.name)
    for use, names in used.items():
        if use == "none":
            continue
        tab_q, clause = USES[use][f]
        qs = sorted({rows[n]["qk"] for n in names})
        for q in qs:
            on = [n for n in names if rows[n]["qk"] == q]
            sym = f"q_{use}"
            t.add(sym, q * KPA, "pressure", clause=clause if abs(q - tab_q) < 1e-9 else "user value",
                  note=f"{USES[use]['label']}: {', '.join(on)}")
    if par:
        t.add("q_part", par * KPA, "pressure",
              clause=PARTITIONS[f][1] if abs(par - PARTITIONS[f][0]) < 1e-9 else "user value",
              note="partition allowance added to floor imposed load (not roofs)")
    notes.append(t)

    # -- load cases and area loads -----------------------------------------------------
    p.load_cases = {k: v for k, v in p.load_cases.items() if k not in OWN_CASES}
    p.loads = [ld for ld in p.loads if ld.case not in OWN_CASES]
    floor_use = [rows[lv.name]["use"] for lv in levels if not USES[rows[lv.name]["use"]]["roof"]
                 and rows[lv.name]["use"] != "none"]
    main_use = max(set(floor_use), key=floor_use.count) if floor_use else "residential"
    p.add_load_case(LoadCase("DL", "D", f"Slab self-weight h·γc = {g_sw / KPA:.2f} kN/m²"))
    p.add_load_case(LoadCase("SDL", "SD", f"Finishes + services = {g_sd / KPA:.2f} kN/m²"))
    has_floor = any(not USES[rows[lv.name]["use"]]["roof"] and rows[lv.name]["use"] != "none" for lv in levels)
    has_roof = any(USES[rows[lv.name]["use"]]["roof"] for lv in levels)
    if has_floor:
        occ = USES[main_use]["category"] if f == "EC" else USES[main_use]["label"].lower()
        p.add_load_case(LoadCase("LL", "L", f"Floor imposed load ({USES[main_use]['label']}) + partitions",
                                 occupancy=occ, reducible=True))
    if has_roof:
        p.add_load_case(LoadCase("LR", "Lr", "Roof imposed load",
                                 occupancy="H" if f == "EC" else "roof"))
    lx, ly, (cx, cy) = _plan(p)
    area = lx * ly
    gG, gQ, uls_clause = _ULS[f]
    s = CalcTrace(f"Loads per level (plan {lx:g} m × {ly:g} m = {area:g} m²)", code)
    total_g = total_q = 0.0
    for lv in levels:
        r = rows[lv.name]
        use = r["use"]
        if use == "none":
            continue
        roof = USES[use]["roof"]
        q = r["qk"] + (0 if roof else par)
        p.add_load(AreaLoad("DL", pressure=g_sw, level=lv.name))
        p.add_load(AreaLoad("SDL", pressure=g_sd, level=lv.name))
        if q:
            p.add_load(AreaLoad("LR" if roof else "LL", pressure=q * KPA, level=lv.name))
        G = (g_sw + g_sd) * area
        Q = q * KPA * area
        total_g += G
        total_q += Q
        s.add(f"Gk {lv.name}", G, "force", "gk·A", f"{(g_sw + g_sd) / KPA:.2f} × {area:g}")
        s.add(f"Qk {lv.name}", Q, "force", "qk·A", f"{q:g} × {area:g}",
              note=("roof" if roof else "floor incl. partitions"))
    s.add("ΣGk", total_g, "force", note="total characteristic dead load")
    s.add("ΣQk", total_q, "force", note="total characteristic imposed load")
    s.add("N_Ed", float(gG) * total_g + float(gQ) * total_q, "force", f"{gG}·ΣGk + {gQ}·ΣQk",
          f"{gG} × {total_g / KN:.1f} + {gQ} × {total_q / KN:.1f}", uls_clause,
          note="total factored gravity load at foundation level")
    notes.append(s)

    # -- wind ---------------------------------------------------------------------------
    if wq > 0:
        p.add_load_case(LoadCase("WX", "W", f"Wind +X, q = {wq:g} kN/m², Cp,net = {wcp:g}"))
        p.add_load_case(LoadCase("WY", "W", f"Wind +Y, q = {wq:g} kN/m², Cp,net = {wcp:g}"))
        wclause = {"BS": "BS 6399-2", "EC": "EN 1991-1-4 5.3", "ACI": "ASCE 7-22 Ch. 27"}[f]
        w = CalcTrace("Wind load per level (simplified)", lc.code_id)
        w.add("q", wq * KPA, "pressure", note="design (peak) dynamic pressure entered by the user")
        w.add("Cp,net", wcp, "ratio", note="windward + leeward net pressure coefficient")
        zs = [lv.elevation for lv in levels]
        for i, lv in enumerate(levels):
            if i == 0:
                continue  # lowest level: wind goes straight to the foundation
            below = (zs[i] - zs[i - 1]) / 2
            above = (zs[i + 1] - zs[i]) / 2 if i + 1 < len(zs) else 0.0
            ht = below + above
            fx = wq * KPA * wcp * ly * ht
            fy = wq * KPA * wcp * lx * ht
            p.add_load(PointLoad("WX", position=(cx, cy, lv.elevation), force=(fx, 0.0, 0.0)))
            p.add_load(PointLoad("WY", position=(cx, cy, lv.elevation), force=(0.0, fy, 0.0)))
            w.add(f"Fx {lv.name}", fx, "force", "q·Cp,net·Ly·h", f"{wq:g} × {wcp:g} × {ly:g} × {ht:.2f}", wclause)
            w.add(f"Fy {lv.name}", fy, "force", "q·Cp,net·Lx·h", f"{wq:g} × {wcp:g} × {lx:g} × {ht:.2f}", wclause)
        w.add("note", 0, "text", note="F = q·Cp,net·B·h is a simplified wind force applied at the plan centre; "
                              "the full wind calculation is planned for a later phase")
        notes.append(w)

    # -- notional horizontal load / imperfection --------------------------------------
    height = levels[-1].elevation - levels[0].elevation
    imp = concrete.geometric_imperfection(max(height, 0.1))
    if f == "BS":
        for lv in levels[1:]:
            G = (g_sw + g_sd) * area if rows[lv.name]["use"] != "none" else 0.0
            imp.add(f"Hn {lv.name}", 0.015 * G, "force", "0.015·Gk", f"0.015 × {G / KN:.1f}", "BS 8110-1 3.1.4.2",
                    note="for robustness; not combined with wind")
    elif f == "EC":
        th = imp.value("theta_i")
        for lv in levels[1:]:
            r = rows[lv.name]
            if r["use"] == "none":
                continue
            q = r["qk"] + (0 if USES[r["use"]]["roof"] else par)
            N = (1.35 * (g_sw + g_sd) + 1.5 * q * KPA) * area
            imp.add(f"Hi {lv.name}", th * N, "force", "θi·N", f"{th:.5f} × {N / KN:.1f}", "EN 1992-1-1 5.2(7)")
    notes.append(imp)

    # -- combinations -------------------------------------------------------------------
    combos = p.generate_combinations()
    c = CalcTrace(f"Load combinations ({len(combos)})", lc.code_id)
    for cb in combos:
        c.add(cb.name, 0, "text", note=f"{cb.limit_state.value}: {cb.describe()}", clause=cb.clause)
    notes.append(c)

    stored = {k: props.get(k) for k in ("slab_thickness", "gamma_c", "finishes", "services", "partitions",
                                         "wind_q", "wind_cp")}
    stored.update(code=code, levels=[rows[lv.name] for lv in levels])
    p.defaults["load_setup"] = stored
    return notes


def render_notes(notes: list[CalcTrace], system: str = "SI") -> list[dict[str, Any]]:
    out = []
    for t in notes:
        lines = []
        for ln in t.lines:
            if ln.kind == "text":
                text = (ln.symbol + ": " if ln.symbol not in ("code", "note") else "") + ln.note
                if ln.clause:
                    text += f"   [{ln.clause}]"
                lines.append(text)
            else:
                lines.append(ln.render(system))
        out.append({"title": t.title, "code": t.code_id, "lines": lines,
                    "checks": [ch.render(system) for ch in t.checks], "passed": t.passed})
    return out
