"""Pile group and pile-cap design (Pile tab).

Sequence (as the requirements document lays it out):

1. Inputs: support, foundation ID, governing standards, loads per combination,
   layered soil profile and design constraints (:func:`form`).
2. Trial piles: shaft resistance per layer, toe resistance, uplift, lateral
   response, settlement and downdrag for each section size and length.
3. Pile count and layout: trial patterns at real coordinates, pile-head
   reactions for every combination (rigid cap), spacing / edge / group
   checks, and a comparison table of feasible arrangements.
4. RC pile cages (with tie zones), pile cap (flexure, shear, punching) and
   pile-head connection (embedment, bar anchorage, clashes), iterated on
   the cap self-weight.
5–7. Results for the drawing sheet (:mod:`rcstruct.piledrawing`), the 3D
   model (:func:`apply_to_model`), schedules and the calculation note.

Methods are the usual hand methods (α / β, Nq, Broms, Hetényi, Tomlinson's
settlement rule, rigid-cap distribution). Every simplification is listed in
the calculation note and flagged where it needs manual verification.
"""

from __future__ import annotations

import hashlib
import json
import math
from types import SimpleNamespace
from typing import Any

from .analysis import Analysis
from .materials import MaterialLibrary, bar as _bar
from .model.elements import Pile, PileCap
from .model.grid import LevelRef, PlanPoint
from .model.sections import CircularSection, RectangularSection
from .model.soil import Borehole, SoilLayer
from . import rcdesign as rd

KPA, MPA, MM = 1e3, 1e6, 1e-3
GW = 9.81e3

# ---------------------------------------------------------------------------
# standards
# ---------------------------------------------------------------------------
STANDARDS = {
    "geotech": [
        {"id": "BS8004-1986", "label": "BS 8004:1986 Foundations – global factor of safety", "family": "BS",
         "method": "global"},
        {"id": "BS8004-2015", "label": "BS 8004:2015 + BS EN 1997-1 UK National Annex (DA1-C2, model factor)",
         "family": "BS", "method": "ec7_uk"},
        {"id": "EN1997-1", "label": "EN 1997-1:2004 Eurocode 7 – recommended values (DA1-C2)", "family": "EN",
         "method": "ec7"},
        {"id": "AASHTO-LRFD", "label": "AASHTO LRFD Bridge Design Spec. 9th ed. / FHWA GEC 10 & 12 (LRFD)",
         "family": "US", "method": "lrfd"},
        {"id": "custom", "label": "Other / Custom standard (global factor, manual verification)", "family": "custom",
         "method": "custom"},
    ],
    "structural": [
        {"id": "BS8110", "label": "BS 8110-1:1997 with BS 8004 pile detailing", "code": "BS8110"},
        {"id": "EN1992-1-1", "label": "EN 1992-1-1 (9.8.5 bored piles) with EN 1536 / EN 12699", "code": "EN1992-1-1"},
        {"id": "ACI318-19", "label": "ACI 318-19 (Ch. 13 foundations, 18.13 piles)", "code": "ACI318-19"},
        {"id": "custom", "label": "Other / Custom standard (checked with the project code, manual verification)",
         "code": None},
    ],
    "cap": [
        {"id": "BS8110", "label": "BS 8110-1:1997 3.11.4 Pile caps", "code": "BS8110"},
        {"id": "EN1992-1-1", "label": "EN 1992-1-1 6.2, 6.4, 9.8.1 Pile caps", "code": "EN1992-1-1"},
        {"id": "ACI318-19", "label": "ACI 318-19 13.4 Pile caps", "code": "ACI318-19"},
        {"id": "custom", "label": "Other / Custom standard (checked with the project code, manual verification)",
         "code": None},
    ],
}
GEO_DEFAULT = {"BS8110": "BS8004-1986", "EN1992-1-1": "EN1997-1", "ACI318-19": "AASHTO-LRFD"}

# partial factors on resistance (bored, driven, cfa) and tension
EC7 = {"ec7_uk": {"bored": (1.6, 2.0), "driven": (1.5, 1.7), "cfa": (1.6, 2.0), "tension": 2.0, "model": 1.4},
       "ec7": {"bored": (1.3, 1.6), "driven": (1.3, 1.3), "cfa": (1.3, 1.45), "tension": 1.6, "model": 1.0}}
LRFD_PHI = {"shaft_clay": 0.45, "shaft_sand": 0.55, "shaft_rock": 0.55, "toe_clay": 0.40, "toe_sand": 0.50,
            "toe_rock": 0.50, "uplift_clay": 0.35, "uplift_sand": 0.45, "lateral": 1 / 1.5}

SHAPES = {
    "circular": ["D"], "square": ["b"], "rectangular": ["b", "h", "angle"],
    "hollow_circular": ["D", "t", "toe"], "steel": ["designation", "A", "perimeter", "I", "b", "h", "angle", "toe_area"],
}
STEEL_CATALOGUE = {  # designation: A m², perimeter m, I (weak) m⁴, b, h, toe area (plugged) m²
    "HP 254x254x85": (108e-4, 1.50, 4225e-8, 0.260, 0.254, 0.066),
    "HP 305x305x110": (140e-4, 1.80, 7998e-8, 0.311, 0.308, 0.096),
    "HP 356x368x152": (194e-4, 2.13, 15880e-8, 0.371, 0.356, 0.132),
    "CHS 508x12.5": (195e-4, 1.596, 59900e-8, 0.508, 0.508, 0.203),
    "CHS 610x12.5": (235e-4, 1.916, 104000e-8, 0.610, 0.610, 0.292),
}
PATTERNS = (1, 2, 3, 4, 5, 6, 8, 9, 12, 16)


def _f(v, default=None):
    try:
        if v in (None, ""):
            return default
        return float(v)
    except (TypeError, ValueError):
        return default


# ---------------------------------------------------------------------------
# 1. form / defaults
# ---------------------------------------------------------------------------
def default_soil(p) -> dict[str, Any]:
    if p.boreholes:
        bh = p.boreholes[0]
        top = 0.0
        layers = []
        for ly in bh.layers:
            layers.append({"name": ly.name, "type": ly.soil_type, "thickness": round(ly.bottom_depth - top, 3),
                           "gamma": ly.gamma / KPA, "gamma_sat": (ly.gamma_sat or ly.gamma) / KPA,
                           "cu": (ly.cu / KPA) if ly.cu else None, "phi": ly.phi_deg, "spt_n": ly.spt_n,
                           "ucs": (ly.ucs / MPA) if ly.ucs else None, "E": (ly.E / MPA) if ly.E else None,
                           "nsf": ly.soil_type == "fill"})
            top = ly.bottom_depth
        wd = None if bh.water_level is None else round(bh.ground_level - bh.water_level, 3)
        return {"ground_level": bh.ground_level, "water_depth": wd, "investigation_depth": round(top, 3),
                "source": f"borehole {bh.name}", "layers": layers}
    return {"ground_level": 0.0, "water_depth": 2.0, "investigation_depth": 25.0, "source": "typical profile (edit)",
            "layers": [
                {"name": "Made ground", "type": "fill", "thickness": 1.0, "gamma": 17, "gamma_sat": 18, "cu": None,
                 "phi": None, "spt_n": None, "ucs": None, "E": None, "nsf": False},
                {"name": "Firm clay", "type": "clay", "thickness": 6.0, "gamma": 19, "gamma_sat": 19.5, "cu": 50,
                 "phi": None, "spt_n": 8, "ucs": None, "E": None, "nsf": False},
                {"name": "Medium dense sand", "type": "sand", "thickness": 8.0, "gamma": 18.5, "gamma_sat": 20,
                 "cu": None, "phi": 32, "spt_n": 22, "ucs": None, "E": None, "nsf": False},
                {"name": "Dense sand", "type": "sand", "thickness": 10.0, "gamma": 19.5, "gamma_sat": 21,
                 "cu": None, "phi": 36, "spt_n": 40, "ucs": None, "E": None, "nsf": False}]}


def supports(p) -> list[dict[str, Any]]:
    """Columns that can carry a pile foundation (lowest storey of each stack)."""
    an = SimpleNamespace(cols=[])
    try:
        from .analysis import FrameModel
        an = FrameModel(p)
    except Exception:  # noqa: BLE001
        pass
    out = []
    for c in an.cols:
        el, x, y, z0, z1, b, h = c
        if any(abs(o[1] - x) < 0.01 and abs(o[2] - y) < 0.01 and o[3] < z0 - 0.01 for o in an.cols):
            continue
        X, Y = p.xy(el.base)
        lab = el.base.label() if hasattr(el.base, "label") else ""
        out.append({"id": el.id, "mark": el.mark or el.id, "grid": lab, "x": X, "y": Y, "b": b, "h": h,
                    "z0": z0, "rotation": getattr(el, "rotation_deg", 0.0)})
    return out


def form(p, support: str | None = None, fid: str | None = None) -> dict[str, Any]:
    code = p.code_set.concrete
    store = p.defaults.get("pile_foundations") or {}
    sup = supports(p)
    if fid and fid in store:
        inputs = store[fid]["inputs"]
    else:
        lib = MaterialLibrary.for_code(p.concrete_code())
        conc = {"BS8110": "C35 (fcu)", "EN1992-1-1": "C30/37", "ACI318-19": "f'c 28 MPa"}.get(code)
        if conc not in lib.concretes:
            conc = next(iter(lib.concretes))
        rebar = "ASTM A615 Gr 60" if code == "ACI318-19" else "B500B"
        s = next((x for x in sup if x["id"] == support), sup[0] if sup else None)
        n = len(store) + 1
        inputs = {
            "foundation_id": fid or f"PF{n}", "support": s["id"] if s else None,
            "standards": {"geotech": GEO_DEFAULT.get(code, "BS8004-1986"), "structural": code, "cap": code,
                          "edition": "", "part": "", "annex": "", "amendments": "", "custom_fs": 2.5},
            "loads": {"extra": {}, "custom": [], "load_level": "cap top"},
            "soil": default_soil(p),
            "pile": {"material": "concrete", "installation": "bored", "shape": "circular",
                     "sizes": "450, 600, 750", "b": 0.6, "h": 0.6, "angle": 0.0, "t": 0.1, "toe": "closed",
                     "designation": "HP 305x305x110", "A": None, "perimeter": None, "I": None, "toe_area": None},
            "constraints": {"min_length": 6.0, "max_length": 30.0, "min_piles": 1, "max_piles": 16, "max_cap_L": 6.0,
                            "max_cap_B": 6.0, "settlement_limit": 25.0, "lateral_limit": 15.0,
                            "spacing_factor": 3.0, "edge": 0.15,
                            "cap_top_depth": round(max(default_soil(p)["ground_level"] - s["z0"], 0.0), 2) if s else 0.0,
                            "concrete": conc, "rebar": rebar, "pile_cover": 75.0, "cap_cover": 75.0,
                            "embedment": 75.0, "bars": "16, 20, 25, 32", "construction": ""},
            "layout": {"mode": "auto", "count": None, "rows": None, "spacing": None, "rotation": 0.0,
                       "positions": None},
            "option": None,
        }
    lib = MaterialLibrary.for_code(p.concrete_code())
    return {"inputs": inputs, "supports": sup, "standards": STANDARDS, "shapes": SHAPES,
            "steel_catalogue": list(STEEL_CATALOGUE), "concretes": list(lib.concretes), "rebars": list(lib.rebars),
            "foundations": [{"id": k, "support": v["inputs"].get("support"), "revision": v.get("revision", 0),
                             "status": v.get("status", ""), "stale": stale(p, k)} for k, v in store.items()],
            "project_code": code, "has_loads": bool(p.load_cases)}


# ---------------------------------------------------------------------------
# soil and section helpers
# ---------------------------------------------------------------------------
def borehole(soil: dict) -> tuple[Borehole, list[dict], list[str]]:
    flags = []
    gl = _f(soil.get("ground_level"), 0.0)
    wd = _f(soil.get("water_depth"))
    if wd is None:
        flags.append("Groundwater level not given: assumed below the pile toe (no buoyancy).")
    layers, top, rows = [], 0.0, []
    for i, ly in enumerate(soil.get("layers") or []):
        t = _f(ly.get("thickness"), 0.0)
        if t <= 0:
            continue
        typ = ly.get("type") or "clay"
        cu = _f(ly.get("cu"))
        phi = _f(ly.get("phi"))
        n = _f(ly.get("spt_n"))
        name = ly.get("name") or f"Layer {i + 1}"
        if typ in ("clay", "silt") and cu is None and n:
            cu = 4.5 * n  # Stroud (1974), f1 = 4.5 kPa
            flags.append(f"{name}: cu = 4.5·N = {cu:.0f} kPa from SPT (Stroud) – verify with tests.")
        if typ in ("sand", "gravel") and phi is None and n:
            phi = min(27.1 + 0.3 * n, 45)
            flags.append(f"{name}: φ' = 27.1 + 0.3·N = {phi:.1f}° from SPT (Peck et al.) – verify.")
        if typ in ("clay", "silt") and cu is None:
            flags.append(f"Missing input: {name} has no cu or SPT N – its shaft and toe resistance are taken as zero.")
        if typ in ("sand", "gravel") and phi is None:
            flags.append(f"Missing input: {name} has no φ' or SPT N – its resistance is taken as zero.")
        if typ == "rock" and _f(ly.get("ucs")) is None:
            flags.append(f"Missing input: {name} (rock) has no UCS – its resistance is taken as zero.")
        g = _f(ly.get("gamma"), 18.0) * KPA
        gs = _f(ly.get("gamma_sat"), g / KPA) * KPA
        layers.append(SoilLayer(name, top + t, typ, g, gs, phi, cu * KPA if cu else None, n, None,
                                (_f(ly.get("E")) or 0) * MPA or None, (_f(ly.get("ucs")) or 0) * MPA or None))
        rows.append({"name": name, "type": typ, "top": top, "bottom": top + t, "top_el": gl - top,
                     "bottom_el": gl - top - t, "cu": cu, "phi": phi, "spt_n": n, "ucs": _f(ly.get("ucs")),
                     "gamma": g / KPA, "gamma_sat": gs / KPA, "nsf": bool(ly.get("nsf"))})
        top += t
    if not layers:
        raise ValueError("Add at least one soil layer to the soil profile")
    bh = Borehole("profile", 0, 0, gl, None if wd is None else gl - wd, layers)
    return bh, rows, flags


def pile_geom(spec: dict, size: float | None, Ec: float) -> dict[str, Any]:
    shape = spec.get("shape", "circular")
    mat = spec.get("material", "concrete")
    E = 200e9 if mat == "steel" or shape == "steel" else Ec
    if shape == "circular":
        D = size or _f(spec.get("D"), 0.6)
        A = math.pi * D * D / 4
        g = {"A": A, "A_toe": A, "per": math.pi * D, "I": math.pi * D ** 4 / 64, "w": D, "dims": {"D": D},
             "label": f"Ø{D * 1000:.0f}"}
    elif shape == "square":
        b = size or _f(spec.get("b"), 0.35)
        g = {"A": b * b, "A_toe": b * b, "per": 4 * b, "I": b ** 4 / 12, "w": b, "dims": {"b": b},
             "label": f"{b * 1000:.0f}×{b * 1000:.0f}"}
    elif shape == "rectangular":
        b = size or _f(spec.get("b"), 0.4)
        h = _f(spec.get("h"), b * 1.5)
        g = {"A": b * h, "A_toe": b * h, "per": 2 * (b + h), "I": min(b * h ** 3, h * b ** 3) / 12, "w": min(b, h),
             "dims": {"b": b, "h": h, "angle": _f(spec.get("angle"), 0.0)}, "label": f"{b * 1000:.0f}×{h * 1000:.0f}"}
    elif shape == "hollow_circular":
        D = size or _f(spec.get("D"), 0.5)
        t = min(_f(spec.get("t"), 0.1), D / 2)
        ring = math.pi / 4 * (D ** 2 - (D - 2 * t) ** 2)
        closed = (spec.get("toe") or "closed") != "open"
        g = {"A": ring, "A_toe": math.pi * D * D / 4 if closed else ring, "per": math.pi * D,
             "I": math.pi / 64 * (D ** 4 - (D - 2 * t) ** 4), "w": D, "dims": {"D": D, "t": t, "toe": spec.get("toe")},
             "label": f"Ø{D * 1000:.0f}/{t * 1000:.0f} spun"}
    else:  # steel / custom
        des = spec.get("designation")
        if des in STEEL_CATALOGUE and not _f(spec.get("A")):
            A, per, I, b, h, toe = STEEL_CATALOGUE[des]
        else:
            A, per, I = _f(spec.get("A"), 0.014), _f(spec.get("perimeter"), 1.8), _f(spec.get("I"), 8e-5)
            b, h = _f(spec.get("b"), 0.31), _f(spec.get("h"), 0.31)
            toe = _f(spec.get("toe_area"), b * h)
            des = des or "custom section"
        g = {"A": A, "A_toe": toe, "per": per, "I": I, "w": min(b, h), "dims": {"b": b, "h": h,
             "angle": _f(spec.get("angle"), 0.0)}, "label": des}
    g.update(shape=shape, E=E, material="steel" if shape == "steel" else mat)
    g["s_eq"] = g["per"] / math.pi  # BS 8004: spacing on 3 × perimeter/π
    return g


# ---------------------------------------------------------------------------
# 2. single pile resistance
# ---------------------------------------------------------------------------
def single_pile(bh: Borehole, rows: list[dict], geo: dict, L: float, z_top: float, inst: str) -> dict[str, Any]:
    """Ultimate shaft (per layer) and toe resistance of one pile from depth z_top to z_top + L."""
    z_toe = z_top + L
    per, At = geo["per"], geo["A_toe"]
    driven = inst == "driven"
    table, Rs_clay, Rs_sand, Rs_rock, Qn = [], 0.0, 0.0, 0.0, 0.0
    for r in rows:
        a, b = max(r["top"], z_top), min(r["bottom"], z_toe)
        if b <= a:
            continue
        n = max(int((b - a) / 0.25), 1)
        dz = (b - a) / n
        R = 0.0
        qs_avg = 0.0
        for k in range(n):
            z = a + (k + 0.5) * dz
            sv = bh.vertical_effective_stress(z)
            if r["type"] in ("clay", "silt") and r["cu"]:
                cu = r["cu"] * KPA
                if driven:  # API RP2A α
                    psi = cu / max(sv, 1.0)
                    alpha = min(0.5 * psi ** -0.5 if psi <= 1 else 0.5 * psi ** -0.25, 1.0)
                else:
                    alpha = 0.5  # Skempton / BS 8004, bored
                qs = min(alpha * cu, 110 * KPA if not driven else 150 * KPA)
            elif r["type"] in ("sand", "gravel") and r["phi"]:
                ph = math.radians(r["phi"])
                K, delta = (1.0, 0.8 * ph) if driven else (0.7, ph)
                qs = min(K * sv * math.tan(delta), (150 if driven else 100) * KPA)
            elif r["type"] == "rock" and r["ucs"]:
                qu = r["ucs"] * MPA
                qs = min(0.65 * 101.3e3 * math.sqrt(qu / 101.3e3), 7.8 * MPA)  # FHWA GEC 10 (Horvath & Kenney)
            else:
                qs = 0.0
            R += qs * per * dz
            qs_avg += qs / n
        nsf = r["nsf"]
        if nsf:
            Qn += R
        elif r["type"] in ("clay", "silt"):
            Rs_clay += R
        elif r["type"] == "rock":
            Rs_rock += R
        else:
            Rs_sand += R
        table.append({"layer": r["name"], "type": r["type"], "from": a, "to": b, "length": b - a,
                      "qs": qs_avg / KPA, "Rs": R / 1e3, "nsf": nsf})
    # toe
    toe_layer = next((r for r in rows if r["top"] <= z_toe <= r["bottom"] + 1e-9), rows[-1])
    sv = bh.vertical_effective_stress(min(z_toe, rows[-1]["bottom"]))
    if toe_layer["type"] in ("clay", "silt") and toe_layer["cu"]:
        qb, tt = 9 * toe_layer["cu"] * KPA, "9·cu"
    elif toe_layer["type"] in ("sand", "gravel") and toe_layer["phi"]:
        ph = math.radians(toe_layer["phi"])
        Nq = math.exp(math.pi * math.tan(ph)) * math.tan(math.pi / 4 + ph / 2) ** 2
        qb = (Nq if driven else 0.5 * Nq) * sv
        qb = min(qb, (11 if driven else 5) * MPA)
        tt = f"{'' if driven else '0.5·'}Nq·σ'v, Nq = {Nq:.0f}"
    elif toe_layer["type"] == "rock" and toe_layer["ucs"]:
        qb, tt = min(2.5 * toe_layer["ucs"] * MPA, 15 * MPA), "2.5·qu (FHWA)"
    else:
        qb, tt = 0.0, "no data"
    Rb = qb * At
    return {"L": L, "z_toe": z_toe, "table": table, "Rs_clay": Rs_clay, "Rs_sand": Rs_sand, "Rs_rock": Rs_rock,
            "Rs": Rs_clay + Rs_sand + Rs_rock, "Rb": Rb, "qb": qb, "toe_layer": toe_layer["name"],
            "toe_type": toe_layer["type"], "toe_formula": tt, "Qn": Qn, "sv_toe": sv}


def design_resistance(sp: dict, method: str, inst: str, W: float, custom_fs: float = 2.5) -> dict[str, Any]:
    """Compression and tension resistance to compare with the demand (service for global methods)."""
    Rs, Rb = sp["Rs"], sp["Rb"]
    if method in ("global", "custom"):
        fs = custom_fs if method == "custom" else 2.5
        Rc = min((Rs + Rb) / fs, Rs / 1.5 + Rb / 3.0) if method == "global" else (Rs + Rb) / fs
        Rt = sp["Rs"] * 0.8 / 3.0 + W * 0.9 if method == "global" else 0.8 * Rs / fs + 0.9 * W
        txt = ("Qa = min((Qs + Qb)/2.5, Qs/1.5 + Qb/3) (Tomlinson, BS 8004:1986 7.3.4); tension 0.8·Qs/3 + 0.9·W"
               if method == "global" else f"Qa = (Qs + Qb)/{fs:g} (custom global factor)")
        return {"Rc": Rc, "Rt": Rt, "basis": "service", "text": txt}
    if method in ("ec7_uk", "ec7"):
        t = EC7[method]
        gs, gb = t.get(inst, t["bored"])
        g_rd = t["model"]
        Rc = (Rb / gb + Rs / gs) / g_rd
        Rt = Rs / (t["tension"] * g_rd) + 0.9 * W
        txt = (f"Rc,d = (Rb,k/γb + Rs,k/γs)/γRd, γs = {gs}, γb = {gb}, γRd = {g_rd} "
               f"(EN 1997-1 7.6.2.3, {'UK NA' if method == 'ec7_uk' else 'recommended'} R4); "
               f"Rt,d = Rs,k/(γs,t·γRd) + 0.9W, γs,t = {t['tension']}")
        return {"Rc": Rc, "Rt": Rt, "basis": "factored", "text": txt}
    # LRFD
    P = LRFD_PHI
    tb = {"clay": "toe_clay", "silt": "toe_clay", "rock": "toe_rock"}.get(sp["toe_type"], "toe_sand")
    Rc = P["shaft_clay"] * sp["Rs_clay"] + P["shaft_sand"] * sp["Rs_sand"] + P["shaft_rock"] * sp["Rs_rock"] + \
        P[tb] * Rb
    Rt = P["uplift_clay"] * sp["Rs_clay"] + P["uplift_sand"] * (sp["Rs_sand"] + sp["Rs_rock"]) + 0.9 * W
    txt = ("φRn = Σφs·Rs + φb·Rb, φs = 0.45 (α, clay) / 0.55 (β, sand) / 0.55 (rock), φb = 0.40 / 0.50 "
           "(AASHTO Table 10.5.5.2.4-1); uplift φ = 0.35 / 0.45")
    return {"Rc": Rc, "Rt": Rt, "basis": "factored", "text": txt}


def lateral(bh: Borehole, rows: list[dict], geo: dict, z_top: float, H: float, My_pile: float,
            above_water: bool) -> dict[str, Any]:
    """Fixed-head lateral response: Broms ultimate load and Hetényi beam-on-elastic-foundation deflection."""
    d, EI = geo["w"], geo["E"] * geo["I"]
    top = next((r for r in rows if r["bottom"] > z_top), rows[-1])
    if top["type"] in ("clay", "silt") and top["cu"]:
        cu = top["cu"] * KPA
        ks = 67 * cu  # Davisson: k = 67·cu (per unit length of pile, independent of d)
        # Broms long fixed-head pile in clay: Hu = 2My/(1.5d + 0.5f), f = Hu/(9cu·d)
        Hu = 0.0
        for _ in range(60):
            f = Hu / (9 * cu * d)
            Hu = 2 * My_pile / (1.5 * d + 0.5 * f)
        lam = (ks / (4 * EI)) ** 0.25
        txt = "Broms (1964) long fixed-head pile, cohesive; k = 67·cu (Davisson)"
    else:
        ph = math.radians(top["phi"] or 30)
        Kp = (1 + math.sin(ph)) / (1 - math.sin(ph))
        g = (top["gamma"] if above_water else top["gamma_sat"] - 9.81) * KPA
        Hu = 0.0
        for _ in range(60):
            f = 0.82 * math.sqrt(max(Hu, 1) / (d * g * Kp))
            Hu = 2 * My_pile / (0.67 * f)
        phi_d = top["phi"] or 30
        nh = (2.2 if phi_d < 30 else 6.6 if phi_d < 36 else 17.6) if above_water else \
            (1.3 if phi_d < 30 else 4.4 if phi_d < 36 else 10.7)
        nh *= 1e6
        lam = 1.0
        for _ in range(8):  # equivalent constant modulus at depth 1/λ
            ks = nh * (1 / lam)
            lam = (ks / (4 * EI)) ** 0.25
        txt = f"Broms (1964) long fixed-head pile, cohesionless; nh = {nh / 1e6:.1f} MN/m³ (Terzaghi)"
    y0 = H * lam / ks if ks else math.inf
    M0 = H / (2 * lam)
    return {"Hu": Hu, "lam": lam, "ks": ks, "y0": y0, "M0": M0, "text": txt, "layer": top["name"]}


def moment_at(M0: float, lam: float, z: float) -> float:
    """Guided-head semi-infinite beam: M(z) = M0·e^(−λz)·(cos λz − sin λz)."""
    return M0 * math.exp(-lam * z) * (math.cos(lam * z) - math.sin(lam * z))


# ---------------------------------------------------------------------------
# 3. layout and reactions
# ---------------------------------------------------------------------------
def pattern(n: int, s: float, rotation: float = 0.0, rows: int | None = None) -> list[tuple[float, float]]:
    if rows and n % rows == 0 and rows > 0:
        cols = n // rows
        pts = [((i - (cols - 1) / 2) * s, (j - (rows - 1) / 2) * s) for j in range(rows) for i in range(cols)]
    elif n == 1:
        pts = [(0.0, 0.0)]
    elif n == 2:
        pts = [(-s / 2, 0.0), (s / 2, 0.0)]
    elif n == 3:
        h = s * math.sqrt(3) / 2
        pts = [(-s / 2, -h / 3), (s / 2, -h / 3), (0.0, 2 * h / 3)]
    elif n == 5:
        a = s / math.sqrt(2)
        pts = [(-a, -a), (a, -a), (-a, a), (a, a), (0.0, 0.0)]
    else:
        cols = {4: 2, 6: 3, 8: 4, 9: 3, 12: 4, 16: 4}.get(n, math.ceil(math.sqrt(n)))
        rws = math.ceil(n / cols)
        pts = [((i - (cols - 1) / 2) * s, (j - (rws - 1) / 2) * s) for j in range(rws) for i in range(cols)][:n]
    if rotation:
        c, si = math.cos(math.radians(rotation)), math.sin(math.radians(rotation))
        pts = [(x * c - y * si, x * si + y * c) for x, y in pts]
    return [(round(x, 4), round(y, 4)) for x, y in pts]


def cap_outline(pts, geo, edge, col_b, col_h):
    r = geo["w"] / 2 if geo["shape"] in ("circular", "hollow_circular") else max(geo["dims"].get("b", 0),
                                                                                 geo["dims"].get("h", 0)) / 2
    xs, ys = [x for x, _ in pts], [y for _, y in pts]
    hx = max(max(abs(min(xs)), abs(max(xs))) + r + edge, col_b / 2 + 0.15)
    hy = max(max(abs(min(ys)), abs(max(ys))) + r + edge, col_h / 2 + 0.15)
    return 2 * hx, 2 * hy


def combos_for(p, a: Analysis, support_id: str, extra: dict, custom: list) -> list[dict[str, Any]]:
    out = []
    combos = [(c.name, c.limit_state.value, c.factors, c.describe()) for c in p.combinations]
    if not any(k == "SLS" for _, k, _, _ in combos):
        # characteristic (service) combinations derived from the ULS ones: every factor set to ±1.0
        seen = set()
        for name, k, fac, _ in list(combos):
            if k != "ULS":
                continue
            sf = {case: math.copysign(1.0, v) for case, v in fac.items() if v}
            key = tuple(sorted(sf.items()))
            if key in seen:
                continue
            seen.add(key)
            desc = " + ".join(("−" if v < 0 else "") + case for case, v in sf.items())
            combos.append((f"SLS{len(seen):03d}", "SLS", sf, f"{desc} (characteristic, from {name})"))
    for name, kind, factors, describe in combos:
        if kind not in ("ULS", "SLS"):
            continue
        r = a.combine(factors).reactions.get(support_id)
        if r is None:
            continue
        ex = extra.get(name) or {}
        out.append({"name": name, "kind": kind, "basis": "factored" if kind == "ULS" else "service",
                    "N": r[2] + _f(ex.get("N"), 0) * 1e3, "Hx": r[0] + _f(ex.get("Hx"), 0) * 1e3,
                    "Hy": r[1] + _f(ex.get("Hy"), 0) * 1e3, "Mx": r[3] + _f(ex.get("Mx"), 0) * 1e3,
                    "My": r[4] + _f(ex.get("My"), 0) * 1e3, "T": _f(ex.get("T"), 0) * 1e3,
                    "gG": factors.get("DL", 1.0) or 1.0, "describe": describe})
    for i, cu in enumerate(custom or []):
        kind = "SLS" if (cu.get("kind") or "ULS").upper().startswith("S") else "ULS"
        out.append({"name": cu.get("name") or f"USER{i + 1}", "kind": kind,
                    "basis": "factored" if kind == "ULS" else "service",
                    **{k: _f(cu.get(k), 0) * 1e3 for k in ("N", "Hx", "Hy", "Mx", "My", "T")},
                    "gG": _f(cu.get("gG"), 1.0 if kind == "SLS" else 1.4), "describe": "user-defined"})
    return out


def reactions(pts, combo, W_cap, h_cap, ex=0.0, ey=0.0) -> dict[str, Any]:
    """Rigid cap, identical vertical piles: P_i = N/n + Mx·y_i/Σy² + My·x_i/Σx² (positive = compression)."""
    n = len(pts)
    cx, cy = sum(x for x, _ in pts) / n, sum(y for _, y in pts) / n
    rel = [(x - cx, y - cy) for x, y in pts]
    sx2, sy2 = sum(x * x for x, _ in rel), sum(y * y for _, y in rel)
    N = combo["N"] + combo["gG"] * W_cap
    Mx = combo["Mx"] + combo["N"] * (ey - cy) + combo["Hy"] * h_cap
    My = combo["My"] + combo["N"] * (ex - cx) + combo["Hx"] * h_cap
    P = [N / n + (Mx * y / sy2 if sy2 > 1e-9 else 0) + (My * x / sx2 if sx2 > 1e-9 else 0) for x, y in rel]
    r2 = sx2 + sy2
    H = []
    for x, y in rel:
        hx = combo["Hx"] / n - (combo["T"] * y / r2 if r2 > 1e-9 else 0)
        hy = combo["Hy"] / n + (combo["T"] * x / r2 if r2 > 1e-9 else 0)
        H.append(math.hypot(hx, hy))
    return {"P": P, "H": H, "N": N, "Mx": Mx, "My": My}


def group_factor(sp: dict, geo: dict, n: int, s: float, pts, inst: str, rows: list[dict], z_top: float) -> dict:
    """Group efficiency: block failure (clay) or FHWA efficiency (sand); lateral p-multiplier."""
    if n == 1:
        return {"eta": 1.0, "text": "single pile", "pm": 1.0}
    ratio = s / geo["s_eq"]
    clay_share = sp["Rs_clay"] / max(sp["Rs"], 1.0)
    xs, ys = [x for x, _ in pts], [y for _, y in pts]
    Bg, Lg = max(xs) - min(xs) + geo["w"], max(ys) - min(ys) + geo["w"]
    if clay_share > 0.5:
        # block: perimeter × length × average cu + 9·cu,base × base area
        cus = [(t["length"], next((r["cu"] for r in rows if r["name"] == t["layer"]), 0) or 0) for t in sp["table"]
               if t["type"] in ("clay", "silt")]
        Ltot = sum(lh for lh, _ in cus) or 1
        cu_avg = sum(lh * c for lh, c in cus) / Ltot * KPA
        toe = next((r for r in rows if r["name"] == sp["toe_layer"]), {})
        cub = (toe.get("cu") or 0) * KPA if toe.get("type") in ("clay", "silt") else 0
        Qb = 2 * (Bg + Lg) * Ltot * cu_avg + 9 * cub * Bg * Lg
        eta = min(1.0, Qb / max(n * (sp["Rs"] + sp["Rb"]), 1))
        txt = f"block failure (Terzaghi & Peck): Q_block = 2(B+L)·L·c̄u + 9·cu,b·B·L = {Qb / 1e3:.0f} kN"
    elif inst == "driven":
        eta, txt = 1.0, "driven piles in sand: η = 1.0 (FHWA GEC 12)"
    else:
        eta = min(1.0, max(0.67, 0.67 + (ratio - 2.5) / 3.5 * 0.33))
        txt = f"bored piles in sand: η = {eta:.2f} at s/d = {ratio:.1f} (FHWA GEC 10, 0.67 at 2.5d to 1.0 at 6d)"
    nrows = max(len({round(y, 3) for _, y in pts}), len({round(x, 3) for x, _ in pts}))
    pms = [0.8, 0.4] + [0.3] * max(nrows - 2, 0)
    pm = sum(pms[:nrows]) / nrows if s / geo["w"] < 5 else 1.0
    return {"eta": eta, "text": txt, "pm": pm, "Bg": Bg, "Lg": Lg}


# ---------------------------------------------------------------------------
# main design
# ---------------------------------------------------------------------------
class Inputs:
    def __init__(self, p, inputs: dict):
        self.raw = inputs
        self.p = p
        st = inputs.get("standards") or {}
        self.geo_std = next((s for s in STANDARDS["geotech"] if s["id"] == st.get("geotech")), STANDARDS["geotech"][0])
        self.str_std = next((s for s in STANDARDS["structural"] if s["id"] == st.get("structural")),
                            STANDARDS["structural"][0])
        self.cap_std = next((s for s in STANDARDS["cap"] if s["id"] == st.get("cap")), STANDARDS["cap"][0])
        self.method = self.geo_std["method"]
        self.custom_fs = _f(st.get("custom_fs"), 2.5)
        self.code_str = self.str_std["code"] or p.code_set.concrete
        self.code_cap = self.cap_std["code"] or p.code_set.concrete
        self.pile = inputs.get("pile") or {}
        self.c = inputs.get("constraints") or {}
        self.inst = (self.pile.get("installation") or "bored").lower()
        sizes = str(self.pile.get("sizes") or "").replace(";", ",")
        self.sizes = [v / 1000 if v > 5 else v for v in (_f(x) for x in sizes.split(",")) if v] or [None]
        if self.pile.get("shape") in ("rectangular", "steel"):
            self.sizes = [None]


def _ctx(p, code, conc, rebar, kind, exposure=None):
    el = SimpleNamespace(kind=kind, concrete=conc, rebar=rebar, exposure=exposure, code_overrides={})
    return rd.Ctx(p, el, code)


def design(p, inputs: dict) -> dict[str, Any]:
    I = Inputs(p, inputs)
    flags: list[str] = []
    sup = next((s for s in supports(p) if s["id"] == inputs.get("support")), None)
    if sup is None:
        raise ValueError("Select a column to support (generate the frame or open the sample building first)")
    if not p.load_cases:
        raise ValueError("No loads yet: apply loads on the Loads tab first")
    if I.geo_std["method"] == "custom":
        flags.append("Custom geotechnical standard: resistance uses a global factor; manual verification required.")
    if I.str_std["code"] is None:
        flags.append("Custom structural standard: piles checked with the project code; manual verification required.")
    if I.cap_std["code"] is None:
        flags.append("Custom cap standard: cap checked with the project code; manual verification required.")
    bh, rows, sflags = borehole(inputs.get("soil") or {})
    flags += sflags
    a = Analysis(p)
    loads = inputs.get("loads") or {}
    combos = combos_for(p, a, sup["id"], loads.get("extra") or {}, loads.get("custom") or [])
    if not combos:
        raise ValueError("No combinations with a reaction at this column: apply loads on the Loads tab first")
    sls = [c for c in combos if c["kind"] == "SLS"]
    if not sls:
        flags.append("No SLS combinations: service loads taken as ULS/1.45 for settlement and global-factor checks.")
        sls = [{**c, "kind": "SLS", "basis": "service", "gG": 1.0,
                **{k: c[k] / 1.45 for k in ("N", "Hx", "Hy", "Mx", "My", "T")}} for c in combos if c["kind"] == "ULS"]
    uls = [c for c in combos if c["kind"] == "ULS"]
    check_combos = sls if I.method in ("global", "custom") else uls
    # materials
    sctx = _ctx(p, I.code_str, I.c.get("concrete"), I.c.get("rebar"), "pile")
    cctx = _ctx(p, I.code_cap, I.c.get("concrete"), I.c.get("rebar"), "pile_cap")
    gl = bh.ground_level
    cap_top = gl - _f(I.c.get("cap_top_depth"), 0.0)
    embed = _f(I.c.get("embedment"), 75) * MM
    edge = _f(I.c.get("edge"), 0.15)
    sf = _f(I.c.get("spacing_factor"), 3.0)
    Lmin, Lmax = _f(I.c.get("min_length"), 6.0), _f(I.c.get("max_length"), 30.0)
    inv = _f((inputs.get("soil") or {}).get("investigation_depth"), rows[-1]["bottom"])
    s_lim = _f(I.c.get("settlement_limit"))
    y_lim = _f(I.c.get("lateral_limit"), 15.0)
    if s_lim is None:
        flags.append("Missing input: settlement limit – settlement is reported but not checked.")
    max_n = int(_f(I.c.get("max_piles"), 16))
    min_n = int(_f(I.c.get("min_piles"), 1))
    maxL, maxB = _f(I.c.get("max_cap_L"), 99), _f(I.c.get("max_cap_B"), 99)
    gamma_c = sctx.gamma_c
    lay = inputs.get("layout") or {}
    manual = (lay.get("mode") or "auto") != "auto"

    def h_cap_rule(w):
        return max(2 * w + 0.1 if w <= 0.55 else (8 * w + 0.6) / 3, 0.6)

    def evaluate(size, n, pts=None, h_cap=None, spacing=None):
        geo = pile_geom(I.pile, size, sctx.Ec)
        s = spacing or max(sf * geo["s_eq"], 2 * geo["w"])
        pts = pts or pattern(n, s, _f(lay.get("rotation"), 0.0), lay.get("rows"))
        n = len(pts)
        Lc, Bc = cap_outline(pts, geo, edge, sup["b"], sup["h"])
        h = h_cap or h_cap_rule(geo["w"])
        W_cap = gamma_c * Lc * Bc * h
        cut_el = cap_top - h + embed
        z_top = max(gl - cut_el, 0.0)
        res = {"size": size, "n": n, "pts": pts, "geo": geo, "s": s, "Lc": Lc, "Bc": Bc, "h": h, "W_cap": W_cap,
               "cut_el": cut_el, "z_top": z_top}
        R = {c["name"]: reactions(pts, c, W_cap, h) for c in combos}
        Pmax = max(max(R[c["name"]]["P"]) for c in check_combos)
        Pmin = min(min(R[c["name"]]["P"]) for c in check_combos)
        Hmax = max(max(R[c["name"]]["H"]) for c in check_combos)
        Hs = max(max(R[c["name"]]["H"]) for c in sls)
        Psls = max(max(R[c["name"]]["P"]) for c in sls)
        res.update(R=R, Pmax=Pmax, Pmin=Pmin, Hmax=Hmax)
        found = None
        L = Lmin
        while L <= Lmax + 1e-9:
            if z_top + L > inv + 1e-9:
                break
            sp = single_pile(bh, rows, geo, L, z_top, I.inst)
            Wp = (gamma_c if geo["material"] == "concrete" else 77e3) * geo["A"] * L
            Wp_b = Wp - GW * geo["A"] * max(0.0, z_top + L - (gl - bh.water_level if bh.water_level is not None
                                                           else 1e9))
            dr = design_resistance(sp, I.method, I.inst, Wp_b, I.custom_fs)
            gf = group_factor(sp, geo, n, s, pts, I.inst, rows, z_top)
            fac = 1.0 if dr["basis"] == "service" else max(c["gG"] for c in check_combos)
            demand_c = Pmax + fac * sp["Qn"]
            ok_c = demand_c <= dr["Rc"] * gf["eta"] + 1e-6
            ok_t = Pmin >= -dr["Rt"] - 1e-6
            if ok_c and ok_t:
                found = (sp, dr, gf, demand_c, Wp)
                break
            L += 0.5
        if not found:
            res.update(ok=False, govern="no pile length within the limits carries the load", L=None)
            return res
        sp, dr, gf, demand_c, Wp = found
        # settlement (Tomlinson: 1 % of width at FS ≥ 2.5, plus elastic shortening) and group (Vesić √(B/d))
        s1 = geo["w"] / 100 + (Psls + sp["Qn"]) * L / (geo["A"] * geo["E"])
        sg = s1 * math.sqrt(max(gf.get("Bg", geo["w"]), geo["w"]) / geo["w"]) if n > 1 else s1
        # lateral (yield moment estimate from minimum steel; refined after cage design)
        My_est = 0.003 * geo["A"] * sctx.fyd * 0.6 * geo["w"] if geo["material"] == "concrete" else \
            geo["I"] / (geo["w"] / 2) * 275e6
        above = bh.water_level is None or (gl - bh.water_level) > z_top + 2 * geo["w"]
        lt = lateral(bh, rows, geo, z_top, Hs, My_est, above)
        lt_u = lateral(bh, rows, geo, z_top, Hmax, My_est, above)
        Hcap = lt["Hu"] * gf["pm"] / (2.5 if dr["basis"] == "service" else 1.5)
        res.update(ok=True, L=L, sp=sp, dr=dr, gf=gf, demand_c=demand_c, Wp=Wp, s1=s1, sg=sg, lt=lt, lt_u=lt_u,
                   Hcap=Hcap, toe_el=cut_el - L, My_est=My_est)
        checks = []
        checks.append(rd.chk("Pile compression P + Qn ≤ resistance × η", demand_c / 1e3, dr["Rc"] * gf["eta"] / 1e3,
                             "kN", I.geo_std["label"].split(" –")[0]))
        if Pmin < 0:
            checks.append(rd.chk("Pile uplift T ≤ tension resistance", -Pmin / 1e3, dr["Rt"] / 1e3, "kN",
                                 "tension"))
        checks.append(rd.chk("Pile spacing ≥ minimum", s * 1000, max(sf * geo["s_eq"], 2 * geo["w"]) * 1000
                             if n > 1 else 0, "mm", "BS 8004 (3 × perimeter/π)", mode="ge") if n > 1 else None)
        checks.append(rd.chk("Lateral H per pile ≤ capacity", (Hs if dr["basis"] == "service" else Hmax) / 1e3,
                             Hcap / 1e3, "kN", "Broms, p-multiplier " + f"{gf['pm']:.2f}"))
        checks.append(rd.chk("Lateral head deflection (SLS) ≤ limit", lt["y0"] * 1000, y_lim, "mm",
                             "Hetényi beam on elastic foundation"))
        if s_lim is not None:
            checks.append(rd.chk("Group settlement (SLS) ≤ limit", sg * 1000, s_lim, "mm",
                                 "Tomlinson 1 %·d + PL/AE; Vesić √(B/d)"))
        checks.append(rd.chk("Cap length ≤ available footprint", Lc, maxL, "m", "constraint"))
        checks.append(rd.chk("Cap width ≤ available footprint", Bc, maxB, "m", "constraint"))
        checks = [c for c in checks if c]
        res["checks"] = checks
        res["ok"] = all(c["ok"] for c in checks)
        bad = [c for c in checks if not c["ok"]]
        perf = [c for c in checks if "spacing" not in c["name"] and "footprint" not in c["name"]] or checks
        res["govern"] = bad[0]["name"] if bad else max(perf, key=lambda c: c["util"])["name"]
        res["util"] = max(c["util"] for c in (bad or perf))
        res["volume"] = n * geo["A"] * L + Lc * Bc * h
        return res

    options = []
    if manual and lay.get("positions"):
        pts = [(float(a_[0]), float(a_[1])) for a_ in lay["positions"]]
        options.append(evaluate(I.sizes[0], len(pts), pts=pts, spacing=_f(lay.get("spacing"))))
    elif manual and lay.get("count"):
        for size in I.sizes:
            options.append(evaluate(size, int(lay["count"]), spacing=_f(lay.get("spacing"))))
    else:
        for size in I.sizes:
            for n in PATTERNS:
                if n > max_n:
                    break
                if n < min_n:
                    continue
                o = evaluate(size, n)
                options.append(o)
                if o.get("ok") and n >= 4:
                    break
    feas = [o for o in options if o.get("ok")]
    feas.sort(key=lambda o: o["volume"])
    table = []
    for i, o in enumerate(sorted(options, key=lambda o: (not o.get("ok"), o.get("volume", 1e9)))):
        o["key"] = f"{o['geo']['label']} × {o['n']}"
        table.append({"key": o["key"], "section": o["geo"]["label"], "n": o["n"],
                      "length": o.get("L"), "cap": f"{o['Lc']:.2f} × {o['Bc']:.2f} × {o['h']:.2f}",
                      "settlement": round(o["sg"] * 1000, 1) if o.get("sg") is not None else None,
                      "govern": o.get("govern"), "util": round(o.get("util", 0), 2) if o.get("L") else None,
                      "ok": bool(o.get("ok")), "volume": round(o.get("volume", 0), 2) if o.get("L") else None})
    pick = None
    want = inputs.get("option")
    if want:
        pick = next((o for o in options if o.get("key") == want and o.get("L")), None)
    if pick is None:
        pick = feas[0] if feas else next((o for o in sorted(options, key=lambda o: o.get("util", 9))
                                          if o.get("L")), None)
    if pick is None:
        raise ValueError("No pile length within the limits carries the load. Increase the maximum length, "
                         "the pile size or the number of piles, or check the soil profile.")
    # ------------------------------------------------------------------ iterate cap / reactions / piles
    log = []
    h = pick["h"]
    for it in range(8):
        o = evaluate(pick["size"], pick["n"], pts=pick["pts"], h_cap=h, spacing=pick["s"])
        if not o.get("L"):
            o = pick
            break
        cap = design_cap(p, cctx, o, sup, combos, I, embed)
        log.append(f"Iteration {it + 1}: cap {o['Lc']:.2f} × {o['Bc']:.2f} × {o['h']:.2f} m, self-weight "
                   f"{o['W_cap'] / 1e3:.0f} kN, max pile reaction {o['Pmax'] / 1e3:.0f} kN, pile length "
                   f"{o['L']:.1f} m → cap needs h = {cap['h_req']:.2f} m")
        if cap["h_req"] <= h + 1e-6:
            break
        h = cap["h_req"]
    o["cap"] = cap
    o["key"] = pick["key"]
    for row in table:  # the comparison shows the selected option after the cap iteration
        if row["key"] == o["key"]:
            row.update(length=o["L"], cap=f"{o['Lc']:.2f} × {o['Bc']:.2f} × {o['h']:.2f}",
                       settlement=round(o["sg"] * 1000, 1), govern=o["govern"], util=round(o["util"], 2),
                       ok=bool(o["ok"]), volume=round(o["volume"], 2))
    # ------------------------------------------------------------------ piles: cages, connection
    piles = []
    ids = [f"P{i + 1}" for i in range(o["n"])]
    for i, (x, y) in enumerate(o["pts"]):
        Pc = max(o["R"][c["name"]]["P"][i] for c in uls)
        Pt = min(o["R"][c["name"]]["P"][i] for c in uls)
        Hu_ = max(o["R"][c["name"]]["H"][i] for c in uls)
        piles.append({"id": ids[i], "x": x, "y": y, "Pc": Pc, "Pt": Pt, "H": Hu_,
                      "P_sls": max(o["R"][c["name"]]["P"][i] for c in sls)})
    cages = design_cages(sctx, o, piles, I, uls)
    conn = design_connection(sctx, cctx, o, cap, cages, sup, embed, I)
    # final checks list
    checks = [dict(c, group="Piles (geotechnical)") for c in o["checks"]]
    for cg in cages["groups"]:
        checks += [dict(c, group=f"Pile cage {cg['ref']}") for c in cg["checks"]]
    checks += [dict(c, group="Pile cap") for c in cap["checks"]]
    checks += [dict(c, group="Pile-head connection") for c in conn["checks"]]
    flags += cages["flags"] + cap["flags"] + conn["flags"]
    if o["toe_el"] < gl - inv + 3 * o["geo"]["w"]:
        flags.append("Pile toe is within 3 pile widths of the end of the investigation – extend the investigation.")
    if o["geo"]["material"] == "steel":
        flags.append("Steel pile: structural check N ≤ A·fy (simplified); verify to the steel design code.")
    if o["geo"]["shape"] == "hollow_circular":
        flags.append("Hollow spun piles are usually prestressed: the RC check here is indicative only – verify "
                     "with the manufacturer's capacity tables.")
    if o["sp"]["Qn"] > 0:
        flags.append(f"Downdrag: negative skin friction {o['sp']['Qn'] / 1e3:.0f} kN per pile from layers marked "
                     "NSF is added to the load and excluded from the resistance (BS 8004 7.3.9).")
    if o["n"] == 1:
        flags.append("Single pile: column moments, horizontal loads and an accidental pile position tolerance of "
                     "75 mm must be resisted by ground beams tied to the cap in both directions – design the "
                     "ground beams for this.")
    elif o["n"] == 2:
        flags.append("Two-pile cap: moments about the line of the piles must be resisted by a ground beam "
                     "perpendicular to that line.")
    missing = [f for f in flags if f.startswith("Missing input") or "manual verification" in f]
    status = "FAIL" if not all(c["ok"] for c in checks) else ("INCOMPLETE" if missing else "PASS")
    gov_pile = max(piles, key=lambda q: q["Pc"])
    gov_combo = max(check_combos, key=lambda c: max(o["R"][c["name"]]["P"]))
    result = {
        "foundation_id": inputs.get("foundation_id") or "PF1", "support": sup, "status": status, "flags": flags,
        "standards": {"geotech": I.geo_std["label"], "structural": I.str_std["label"], "cap": I.cap_std["label"],
                      "edition": (inputs.get("standards") or {}).get("edition", ""),
                      "part": (inputs.get("standards") or {}).get("part", ""),
                      "annex": (inputs.get("standards") or {}).get("annex", ""),
                      "amendments": (inputs.get("standards") or {}).get("amendments", ""),
                      "method": I.method, "code_str": I.code_str, "code_cap": I.code_cap},
        "soil": {"ground_level": gl, "water_level": bh.water_level, "layers": rows, "investigation_depth": inv},
        "pile": {"geo": o["geo"], "L": o["L"], "cut_el": o["cut_el"], "toe_el": o["toe_el"], "z_top": o["z_top"],
                 "table": o["sp"]["table"], "Rs": o["sp"]["Rs"], "Rb": o["sp"]["Rb"], "qb": o["sp"]["qb"],
                 "toe_formula": o["sp"]["toe_formula"], "toe_layer": o["sp"]["toe_layer"], "Qn": o["sp"]["Qn"],
                 "Rc": o["dr"]["Rc"], "Rt": o["dr"]["Rt"], "basis": o["dr"]["basis"], "res_text": o["dr"]["text"],
                 "eta": o["gf"]["eta"], "group_text": o["gf"]["text"], "pm": o["gf"]["pm"],
                 "lat": o["lt"], "s1": o["s1"], "sg": o["sg"], "Wp": o["Wp"], "installation": I.inst,
                 "material": o["geo"]["material"]},
        "layout": {"n": o["n"], "spacing": o["s"], "piles": piles, "Lc": o["Lc"], "Bc": o["Bc"], "h": o["h"],
                   "cap_top": cap_top, "cap_bottom": cap_top - o["h"], "embed": embed, "edge": edge,
                   "W_cap": o["W_cap"], "mode": "manual" if manual else "auto"},
        "combos": [{"name": c["name"], "kind": c["kind"], "basis": c["basis"], "describe": c["describe"],
                    "N": c["N"], "Hx": c["Hx"], "Hy": c["Hy"], "Mx": c["Mx"], "My": c["My"], "T": c["T"],
                    "P": o["R"][c["name"]]["P"], "H": o["R"][c["name"]]["H"]} for c in combos],
        "governing": {"pile": gov_pile["id"], "combo": gov_combo["name"], "check": o["govern"]},
        "options": table, "selected": o["key"], "iterations": log, "checks": checks,
        "cap": cap, "cages": cages, "connection": conn,
        "code_label": cctx.label, "concrete": cctx.conc_name, "rebar": cctx.rebar_name,
    }
    result["schedule_piles"] = [{"foundation": result["foundation_id"], "id": q["id"],
                                 "type": f"{I.inst} {o['geo']['material']}", "section": o["geo"]["label"],
                                 "x": sup["x"] + q["x"], "y": sup["y"] + q["y"], "cutoff": o["cut_el"],
                                 "toe": o["toe_el"], "length": o["L"],
                                 "cage": next((g["ref"] for g in cages["groups"] if q["id"] in g["piles"]), "–")}
                                for q in piles]
    result["bbs"] = cages["bbs"] + cap["bbs"]
    remap = {}
    for i, r in enumerate(result["bbs"]):
        remap[(r["member"], r["mark"])] = f"{i + 1:02d}"
        r["mark"] = f"{i + 1:02d}"
    for g in cages["groups"]:  # drawings use the same marks as the schedule
        for k in [k for k in g if k.startswith("mark_")]:
            g[k] = remap.get((g["ref"], g[k]), g[k])
    for b in cap["layout"]["bars"].values():
        b["mark"] = remap.get(("Cap", b["mark"]), b["mark"])
    result["note"] = calc_note(result, combos, I)
    result["input_hash"] = input_hash(p, inputs)
    return result


# ---------------------------------------------------------------------------
# 4. cap, cages and connection
# ---------------------------------------------------------------------------
def _sched(ctx, member, n_mbr=1):
    return rd.Schedule(ctx, member, n_mbr)


def _bars(ctx, allowed: str):
    want = [_f(x) for x in str(allowed or "").split(",") if _f(x)]
    out = [b for b in ctx.main if not want or any(abs(b.diameter * 1000 - w) < 1.5 for w in want)]
    return out or ctx.main


def design_cap(p, ctx, o, sup, combos, I, embed) -> dict[str, Any]:
    flags, checks, trace = [], [], []
    Lc, Bc, h = o["Lc"], o["Bc"], o["h"]
    geo = o["geo"]
    cb, ch = sup["b"], sup["h"]
    pts = o["pts"]
    cov_b = max(_f(I.c.get("cap_cover"), 75) * MM, embed + 0.025)
    cov_t = max(ctx.cover("pile_cap", 0.016), 0.040)
    uls = [c for c in combos if c["kind"] == "ULS"]
    Pmax_i = [max(o["R"][c["name"]]["P"][i] for c in uls) for i in range(len(pts))]
    Pmin_i = [min(o["R"][c["name"]]["P"][i] for c in uls) for i in range(len(pts))]
    Nmax = max(c["N"] for c in uls)
    bars = _bars(ctx, I.c.get("bars"))
    dia0 = 0.020
    res = {}
    h_req = h
    for dirn, span, width, cdim, layer in (("x", Lc, Bc, cb, 0), ("y", Bc, Lc, ch, 1)):
        d = h - cov_b - dia0 / 2 - layer * dia0
        k = 0 if dirn == "x" else 1
        face = cdim / 2
        M = max(sum(P * (abs(pt[k]) - face) for P, pt in zip(Pmax_i, pts) if pt[k] * sgn > face)
                for sgn in (1, -1)) if len(pts) > 1 else 0.0
        As, _, txt = rd.flexure(ctx, M, width, d, cov_t)
        As_min, _ = ctx.limits("pile_cap", width, h, d)
        req = max(As, As_min)
        best = None
        for b in bars:
            s = (width - 2 * cov_b) / max(math.ceil(req / b.area) - 1, 1)
            s = min(s, 0.25 if ctx.code != "BS8110" else 0.30)
            s = max(math.floor(s / 0.025) * 0.025, 0.075)
            n = math.floor((width - 2 * 0.075) / s) + 1
            if n * b.area >= req and s >= 0.1:
                key = (n * b.area, -b.diameter)
                if best is None or key < best[0]:
                    best = (key, (b, s, n))
        if best is None:
            b = bars[-1]
            n = math.ceil(req / b.area)
            s = max((width - 0.15) / max(n - 1, 1), 0.075)
            best = (None, (b, s, n))
            flags.append(f"Cap bottom bars in {dirn} are closer than 100 mm – increase the cap depth.")
        b, s, n = best[1]
        prov = n * b.area
        trace.append(f"Bending at the column face ({dirn}): M = Σ P·(x − c/2) = {M / 1e3:.0f} kNm on b = "
                     f"{width:.2f} m, d = {d * 1000:.0f} mm. {txt}. As,req = {req / MM ** 2:.0f} mm² → "
                     f"{n} {b.name} @ {s * 1000:.0f} = {prov / MM ** 2:.0f} mm².")
        checks.append(rd.chk(f"Bottom steel {dirn} provided ≥ required", prov / MM ** 2, req / MM ** 2, "mm²",
                             "flexure", mode="ge"))
        # one-way shear: section 20 % of pile width inside the pile face (BS 3.11.4.3) / d from face (ACI)
        V, vcap = 0.0, 0.0
        if len(pts) > 1:
            if ctx.code == "ACI318-19":
                xs = face + d
                V = max(sum(P * min(max((abs(pt[k]) - xs + geo["w"] / 2) / geo["w"], 0.0), 1.0)
                            for P, pt in zip(Pmax_i, pts) if pt[k] * sgn > 0) for sgn in (1, -1))
                sh = rd.shear(ctx, V, width, d, prov, member="slab")
                vcap = sh["cap"]
                enh = 1.0
                txt2 = "ACI 13.4.2.5: section at d from the face, pile reactions prorated"
            else:
                far = max(abs(pt[k]) for pt in pts)
                av = max(far - geo["w"] / 2 + 0.2 * geo["w"] - face, 0.05)
                V = max(sum(P for P, pt in zip(Pmax_i, pts) if pt[k] * sgn > face) for sgn in (1, -1))
                sh = rd.shear(ctx, V, width, d, prov, member="slab")
                enh = min(2 * d / av, 5.0 if ctx.code == "BS8110" else 4.0)
                vcap = sh["cap"] * enh
                txt2 = (f"av = {av * 1000:.0f} mm, enhancement 2d/av = {enh:.2f} "
                        f"({'BS 8110 3.11.4.3' if ctx.code == 'BS8110' else 'EC2 6.2.2(6) β = av/2d'})")
            ok = V <= vcap
            checks.append(rd.chk(f"Shear across the cap ({dirn}) ≤ capacity", V / 1e3, vcap / 1e3, "kN", txt2))
            trace.append(f"Shear ({dirn}): V = {V / 1e3:.0f} kN, capacity {vcap / 1e3:.0f} kN – {txt2}.")
            if not ok:
                h_req = max(h_req, h * min((V / max(vcap, 1)) ** 0.5, 1.5) + 0.05)
        res[dirn] = {"bar": b, "s": s, "n": n, "d": d, "M": M, "As": As, "req": req, "V": V, "vcap": vcap}
    # punching at the column face and at the critical perimeter
    d = (res["x"]["d"] + res["y"]["d"]) / 2
    u0 = 2 * (cb + ch)
    v0 = Nmax / (u0 * d)
    fc = ctx.fc / MPA
    if ctx.code == "BS8110":
        vmax, cl0 = min(0.8 * math.sqrt(fc), 5.0) * MPA, "BS 8110 3.11.4.5 / 3.7.7.2"
        kd = 1.5
    elif ctx.code == "EN1992-1-1":
        vmax, cl0 = 0.4 * 0.6 * (1 - fc / 250) * ctx.fc / 1.5, "EC2 6.4.5(3)"
        kd = 2.0
    else:
        vmax, cl0 = 0.75 * 0.33 * math.sqrt(fc) * MPA * 2, "ACI 22.6.6.1 (upper limit)"
        kd = 0.5
    checks.append(rd.chk("Punching at the column face v ≤ vmax", v0 / MPA, vmax / MPA, "MPa", cl0))
    if v0 > vmax:
        h_req = max(h_req, h * v0 / vmax + 0.05)
    outside = [P for P, pt in zip(Pmax_i, pts) if abs(pt[0]) > cb / 2 + kd * d or abs(pt[1]) > ch / 2 + kd * d]
    if outside and len(pts) > 1:
        Vp = sum(outside)
        u = 2 * (cb + ch) + (8 * kd * d if ctx.code != "EN1992-1-1" else 2 * math.pi * kd * d)
        if ctx.code == "ACI318-19":
            cap_p = 0.75 * 0.33 * math.sqrt(fc) * MPA * u * d
        else:
            As_avg = (res["x"]["n"] * res["x"]["bar"].area / Bc + res["y"]["n"] * res["y"]["bar"].area / Lc) / 2
            cap_p = rd.shear(ctx, 1.0, 1.0, d, As_avg, member="slab")["cap"] / d * u * d
        checks.append(rd.chk(f"Punching at {kd:g}d from the column", Vp / 1e3, cap_p / 1e3, "kN",
                             "critical perimeter, piles outside it"))
        if Vp > cap_p:
            h_req = max(h_req, h * (Vp / cap_p) ** 0.5 + 0.05)
    else:
        trace.append(f"Punching at {kd:g}d: all piles lie within the perimeter, so only the face check applies.")
    # punching around the most loaded pile (corner pile: quarter perimeter + edges)
    if len(pts) > 1:
        i = max(range(len(pts)), key=lambda j: Pmax_i[j])
        e_c = min(Lc / 2 - abs(pts[i][0]), Bc / 2 - abs(pts[i][1]))
        up = math.pi * (geo["w"] + d) / 4 + 2 * e_c
        As_avg = (res["x"]["n"] * res["x"]["bar"].area / Bc + res["y"]["n"] * res["y"]["bar"].area / Lc) / 2
        vcp = (0.75 * 0.33 * math.sqrt(fc) * MPA if ctx.code == "ACI318-19" else
               rd.shear(ctx, 1.0, 1.0, d, As_avg, member="slab")["cap"] / d)
        checks.append(rd.chk("Punching around the corner pile", Pmax_i[i] / 1e3, vcp * up * d / 1e3, "kN",
                             "perimeter at d/2 around the pile, truncated by the cap edges"))
        if Pmax_i[i] > vcp * up * d:
            h_req = max(h_req, h * 1.1)
    # hogging (uplift) top steel
    Tmax = max([-P for P in Pmin_i if P < 0], default=0.0)
    top_req = 0.0
    if Tmax > 0:
        lever = max(abs(pt[0]) for pt in pts) - cb / 2
        Mh = Tmax * max(lever, 0.0) * sum(1 for P in Pmin_i if P < 0)
        top_req, _, _ = rd.flexure(ctx, Mh, Bc, h - cov_t - 0.01, cov_b)
        trace.append(f"Uplift: hogging M = {Mh / 1e3:.0f} kNm → top As,req = {top_req / MM ** 2:.0f} mm².")
    As_top_min = 0.5 * ctx.limits("pile_cap", Bc, h, h - cov_t)[0]
    tb = next((b for b in bars if b.diameter >= 0.016 - 1e-6), bars[0])
    st = max(math.floor(min(tb.area / max(top_req, As_top_min) * Bc, 0.25) / 0.025) * 0.025, 0.1)
    trace.append(f"Top bars: {tb.name} @ {st * 1000:.0f} each way (≥ 50 % of minimum steel"
                 + (", and the uplift hogging steel" if top_req else "") + ").")
    side = h > 0.75
    h_req = math.ceil(h_req / 0.05) * 0.05 if h_req > h + 1e-6 else h
    # schedule
    sch = _sched(ctx, "cap")
    lay = {"Lc": Lc, "Bc": Bc, "h": h, "cov_b": cov_b, "cov_t": cov_t, "bars": {}}
    for dirn, span in (("x", Lc), ("y", Bc)):
        r_ = res[dirn]
        leg = h - cov_b - cov_t - 0.02
        mk = sch.add(r_["bar"], r_["n"], "21", {"A": leg, "B": span - 2 * 0.075, "C": leg},
                     f"Cap bottom bars, {dirn}-direction, ends turned up")
        lay["bars"][f"B{dirn}"] = {"mark": mk, "bar": r_["bar"].name, "dia": r_["bar"].diameter, "s": r_["s"],
                                   "n": r_["n"]}
    for dirn, span, other in (("x", Lc, Bc), ("y", Bc, Lc)):
        n = math.floor((other - 0.15) / st) + 1
        mk = sch.add(tb, n, "00", {"A": span - 2 * 0.075}, f"Cap top bars, {dirn}-direction")
        lay["bars"][f"T{dirn}"] = {"mark": mk, "bar": tb.name, "dia": tb.diameter, "s": st, "n": n}
    if side:
        sb = next((b for b in bars if b.diameter >= 0.012 - 1e-6), bars[0])
        nside = max(math.ceil((h - cov_b - cov_t) / 0.25) - 1, 1)
        for dirn, span in (("x", Lc), ("y", Bc)):
            mk = sch.add(sb, 2 * nside, "21", {"A": 0.3, "B": span - 2 * 0.075, "C": 0.3},
                         f"Side U-bars along {dirn} faces (h > 750 mm)")
            lay["bars"][f"S{dirn}"] = {"mark": mk, "bar": sb.name, "n": nside}
        trace.append(f"Side bars: {sb.name} U-bars at ≤ 250 mm on each face (BS 8110 3.12.11.2.6).")
    return {"h_req": h_req, "checks": checks, "flags": flags, "trace": trace, "res": {
        k: {"bar": v["bar"].name, "dia": v["bar"].diameter, "s": v["s"], "n": v["n"], "d": v["d"], "M": v["M"],
            "req": v["req"], "V": v["V"], "vcap": v["vcap"]} for k, v in res.items()},
        "top": {"bar": tb.name, "dia": tb.diameter, "s": st}, "layout": lay, "bbs": [dict(r, member="Cap")
                                                                                    for r in sch.rows],
        "Nmax": Nmax, "Pmax": Pmax_i, "Pmin": Pmin_i}


def design_cages(ctx, o, piles, I, uls) -> dict[str, Any]:
    geo = o["geo"]
    flags, groups, bbs = [], [], []
    if geo["material"] == "steel":
        fy = 275e6
        Nmax = max(q["Pc"] for q in piles)
        chk = rd.chk("Steel pile axial N ≤ A·fy/γM0", Nmax / 1e3, geo["A"] * fy / 1e3, "kN", "EN 1993-5 (simplified)")
        groups.append({"ref": "S1", "piles": [q["id"] for q in piles], "checks": [chk], "steel": True,
                       "label": geo["label"]})
        return {"groups": groups, "flags": flags, "bbs": bbs, "trace": []}
    cov = _f(I.c.get("pile_cover"), 75) * MM
    w = geo["w"]
    L = o["L"]
    lt = o["lt_u"]
    lam = lt["lam"]
    shape = geo["shape"]
    A = geo["A"]
    fc, fy = ctx.fc, ctx.fy
    bars = [b for b in _bars(ctx, I.c.get("bars")) if b.diameter >= 0.016 - 1e-6] or ctx.main
    lk0 = ctx.links[0]
    # minimum steel for piles
    if ctx.code == "EN1992-1-1":
        As_min = 0.005 * A if A <= 0.5 else (25e-4 if A <= 1.0 else 0.0025 * A)
        min_txt = "EC2 9.8.5 Table 9.6N"
    elif ctx.code == "ACI318-19":
        As_min = 0.0025 * A
        min_txt = "ACI 318-19 / ACI 543R: 0.25 % of Ag (min. 4 bars)"
    else:
        As_min = 0.004 * A
        min_txt = "BS 8004 / ICE SPERW: 0.4 % of Ac"
    r_s = w / 2 - cov - lk0.diameter - 0.01

    def need(q):
        N, T, H = q["Pc"], max(-q["Pt"], 0.0), q["H"]
        M0 = H / (2 * lam)
        if ctx.code == "ACI318-19":
            NRc = 0.80 * 0.65 * 0.85 * fc * A
            As_N = max((N - NRc) / (0.80 * 0.65 * (fy - 0.85 * fc)), 0.0)
        elif ctx.code == "EN1992-1-1":
            fcd = ctx.cc.p("alpha_cc") * fc / ctx.cc.p("gamma_c") / 1.1  # 2.4.2.5: kf = 1.1 for cast in place
            As_N = max((N - fcd * A) / (ctx.fyd - fcd), 0.0)
        else:
            As_N = max((N - 0.4 * fc * A) / (0.75 * fy - 0.4 * fc), 0.0)
        lever = (2 * r_s / math.pi) if shape in ("circular", "hollow_circular") else (w - 2 * cov) / 2
        As_M = M0 / (ctx.fyd * lever) if M0 else 0.0
        As_T = T / ctx.fyd
        return max(As_N + As_M, As_T, As_min), M0, T, As_N, As_M, As_T

    designs = []
    for q in piles:
        req, M0, T, As_N, As_M, As_T = need(q)
        best = None
        nmin = 6 if shape in ("circular", "hollow_circular") else 4
        for b in bars:
            n = max(nmin, math.ceil(req / b.area))
            if shape not in ("circular", "hollow_circular"):
                n += (-n) % 4 if n > 4 else 0
            circ = 2 * math.pi * r_s if shape in ("circular", "hollow_circular") else 4 * (w - 2 * cov)
            clear = circ / n - b.diameter
            s_min = max(ctx.s_min(b.diameter), 0.1 if I.inst != "driven" else 0.04)
            if clear < s_min:
                continue
            if circ / n > 0.2 + 1e-9 and ctx.code == "EN1992-1-1":
                n = math.ceil(circ / 0.2)
            key = (n * b.area, n)
            if best is None or key < best[0]:
                best = (key, (n, b))
        if best is None:
            b = bars[-1]
            best = (None, (max(nmin, math.ceil(req / b.area)), b))
            flags.append(f"{q['id']}: longitudinal bars do not fit with the minimum clear spacing.")
        n, b = best[1]
        # cage length: full length for tension or driven piles, else to where |M| falls below the larger of
        # 10 % M0 and the plain-concrete cracking moment (fct = 0.3·fck^(2/3)/1.5) plus anchorage
        Mcr = 0.3 * (fc / 1e6) ** (2 / 3) / 1.5 * 1e6 * geo["I"] / (w / 2)
        zM = 0.0
        z = 0.0
        while z < L:
            if M0 and abs(moment_at(M0, lam, z)) >= max(0.1 * M0, Mcr):
                zM = z
            z += 0.1
        full = T > 0 or I.inst == "driven"
        cage = L if full else min(L, max(zM + ctx.lap(b.diameter), L / 3, 6.0))
        cage = math.ceil(cage * 2) / 2 if cage < L else L
        # ties / spiral
        dl = max(b.diameter / 4, lk0.diameter)
        lk = next((x for x in ctx.links if x.diameter >= dl - 1e-6), ctx.links[-1])
        if ctx.code == "ACI318-19":
            s_t = min(16 * b.diameter, 48 * lk.diameter, w, 0.3)
        elif ctx.code == "EN1992-1-1":
            s_t = min(20 * b.diameter, w, 0.4)
        else:
            s_t = min(12 * b.diameter, 0.3)
        s_t = max(math.floor(s_t / 0.025) * 0.025, 0.075)
        z_head = max(3 * w, 1.5, zM if M0 > 0 else 0)
        z_head = min(math.ceil(z_head * 4) / 4, cage)
        s_h = max(math.floor(min(s_t / 2, 0.15) / 0.025) * 0.025, 0.075)
        # shear at the head
        bw, dv = (0.9 * w, 0.8 * w)
        sh = rd.shear(ctx, q["H"], bw, dv, n * b.area / 2, member="slab")
        if q["H"] > sh["cap"]:
            req_v = (q["H"] - sh["cap"]) / (ctx.fyd * dv)
            s_v = max(math.floor(min(2 * lk.area / req_v, s_h) / 0.025) * 0.025, 0.075)
            if s_v < s_h:
                s_h = s_v
        designs.append({"pile": q["id"], "n": n, "bar": b, "lk": lk, "cage": cage, "z_head": z_head, "s_h": s_h,
                        "s_t": s_t, "full": full, "req": req, "M0": M0, "T": T, "N": q["Pc"], "H": q["H"],
                        "As_N": As_N, "As_M": As_M, "As_T": As_T, "sh": sh})
    # group identical cages
    for dsg in designs:
        key = (dsg["n"], dsg["bar"].name, dsg["lk"].name, dsg["cage"], dsg["z_head"], dsg["s_h"], dsg["s_t"])
        g = next((g for g in groups if g["key"] == key), None)
        if g is None:
            g = {"key": key, "ref": f"CG{len(groups) + 1}", "piles": [], "d": dsg}
            groups.append(g)
        g["piles"].append(dsg["pile"])
        if dsg["N"] > g["d"]["N"] or dsg["H"] > g["d"]["H"] or dsg["T"] > g["d"]["T"]:
            g["d"] = {**dsg, "pile": g["d"]["pile"]}
    trace = []
    for g in groups:
        d_ = g["d"]
        b, lk = d_["bar"], d_["lk"]
        prov = d_["n"] * b.area
        g["checks"] = [rd.chk("Pile longitudinal steel provided ≥ required", prov / MM ** 2, d_["req"] / MM ** 2,
                              "mm²", min_txt + " / axial + bending + tension", mode="ge"),
                       rd.chk("Pile shear at the head V ≤ capacity (with ties)", d_["H"] / 1e3,
                              max(d_["sh"]["cap"] + 2 * lk.area / d_["s_h"] * ctx.fyd * 0.8 * w, 1) / 1e3, "kN",
                              "shear at pile head")]
        proj = None  # filled by the connection design
        stock = 12.0
        bar_len = d_["cage"]
        n_spl = max(math.ceil(bar_len / (stock - ctx.lap(b.diameter))) - 1, 0) if bar_len > stock else 0
        g.update(n=d_["n"], bar=b.name, dia=b.diameter, link=lk.name, link_dia=lk.diameter, cage=d_["cage"],
                 z_head=d_["z_head"], s_head=d_["s_h"], s_typ=d_["s_t"], full=d_["full"], splices=n_spl,
                 lap=ctx.lap(b.diameter), r_s=r_s, cover=cov, proj=proj, M0=d_["M0"], N=d_["N"], H=d_["H"],
                 T=d_["T"], req=d_["req"], As_N=d_["As_N"], As_M=d_["As_M"], As_T=d_["As_T"],
                 spiral=shape in ("circular", "hollow_circular"))
        trace.append(f"Cage {g['ref']} (piles {', '.join(g['piles'])}): N = {d_['N'] / 1e3:.0f} kN, H = "
                     f"{d_['H'] / 1e3:.1f} kN → M0 = H/(2λ) = {d_['M0'] / 1e3:.1f} kNm, T = {d_['T'] / 1e3:.0f} kN. "
                     f"As,req = max(As,N {d_['As_N'] / MM ** 2:.0f} + As,M {d_['As_M'] / MM ** 2:.0f}, As,T "
                     f"{d_['As_T'] / MM ** 2:.0f}, As,min {As_min / MM ** 2:.0f}) = {d_['req'] / MM ** 2:.0f} mm² → "
                     f"{d_['n']} {b.name}. Cage {d_['cage']:.1f} m ({'full length' if d_['full'] else 'partial'}), "
                     f"{lk.name} {'spiral' if g['spiral'] else 'ties'} @ {d_['s_h'] * 1000:.0f} over the top "
                     f"{d_['z_head']:.2f} m, @ {d_['s_t'] * 1000:.0f} below.")
        del g["d"], g["key"]
    return {"groups": groups, "flags": flags, "bbs": bbs, "trace": trace, "As_min": As_min, "min_txt": min_txt}


def design_connection(sctx, cctx, o, cap, cages, sup, embed, I) -> dict[str, Any]:
    checks, flags, trace = [], [], []
    h = o["h"]
    cov_t = cap["layout"]["cov_t"]
    top_d = cap["top"]["dia"]
    avail = h - embed - cov_t - 2 * top_d - 0.01
    out = {"embed": embed, "groups": {}}
    bbs = []
    for g in cages["groups"]:
        if g.get("steel"):
            trace.append(f"{g['ref']}: steel pile embedded {max(embed, 0.15) * 1000:.0f} mm with a welded cap plate "
                         "(detail by the steel designer).")
            continue
        b = _bar(g["bar"])
        tension = g["T"] > 0
        try:
            ld = sctx.cc.development_length(b.diameter, sctx.fc, sctx.fy, compression=not tension).value("l_d")
        except Exception:  # noqa: BLE001
            ld = sctx.ld(b.diameter)
        if not tension and sctx.code != "BS8110":
            ld *= 0.7  # compression anchorage (simplified)
        bent = ld > avail
        if bent:
            vert = avail
            leg = max(ld - avail, 12 * b.diameter)
            shape = "11"
            flags.append(f"{g['ref']}: straight projection {ld * 1000:.0f} mm does not fit in the cap "
                         f"({avail * 1000:.0f} mm available) – bars bent outwards with a {leg * 1000:.0f} mm leg.")
        else:
            vert, leg, shape = ld, 0.0, "00"
        g["proj"] = vert
        g["proj_leg"] = leg
        checks.append(rd.chk(f"{g['ref']}: projection fits in the cap", vert * 1000, avail * 1000, "mm",
                             "cap depth − embedment − top cover − top mat"))
        # clash checks: cap bottom mat gaps, column starter bars
        mat_s = min(cap["res"]["x"]["s"], cap["res"]["y"]["s"])
        mat_d = max(cap["res"]["x"]["dia"], cap["res"]["y"]["dia"])
        gap = mat_s - mat_d
        need = b.diameter + 0.02
        checks.append(rd.chk(f"{g['ref']}: pile bars pass the cap bottom mat (clear gap)", gap * 1000, need * 1000,
                             "mm", "bar + 20 mm aggregate", mode="ge"))
        under_col = [q for q in o["pts"] if abs(q[0]) < sup["b"] / 2 + g["r_s"] and abs(q[1]) < sup["h"] / 2 + g["r_s"]]
        if under_col:
            cxs = sup["b"] / 2 - 0.05
            dmin = min(abs(math.hypot(px, py) - g["r_s"]) for px, py in [(cxs, cxs), (-cxs, cxs)]) if under_col else 1
            if dmin < sctx.s_min(b.diameter):
                flags.append(f"{g['ref']}: pile projection bars clash with the column starter bars (clear "
                             f"{dmin * 1000:.0f} mm) – stagger or crank the starters.")
        trace.append(f"{g['ref']}: pile embedded {embed * 1000:.0f} mm into the cap; {g['n']} {g['bar']} project "
                     f"{vert * 1000:.0f} mm" + (f" then bend out {leg * 1000:.0f} mm" if bent else " straight") +
                     f" (anchorage {'tension' if tension else 'compression'} l = {ld * 1000:.0f} mm, available "
                     f"{avail * 1000:.0f} mm). Bottom mat clear gap {gap * 1000:.0f} mm.")
        out["groups"][g["ref"]] = {"proj": vert, "leg": leg, "ld": ld, "avail": avail, "shape": shape}
    # BBS for cages (per group, count of matching piles)
    for g in cages["groups"]:
        if g.get("steel"):
            continue
        ctx = sctx
        b = _bar(g["bar"])
        lk = _bar(g["link"])
        sch = _sched(ctx, g["ref"], len(g["piles"]))
        Lb = g["cage"] + g["proj"]
        if g["splices"]:
            seg = Lb / (g["splices"] + 1) + g["lap"]
            mk = sch.add(b, g["n"] * (g["splices"] + 1), "00", {"A": seg}, f"Pile main bars ({g['splices']} laps)")
        elif g["proj_leg"]:
            mk = sch.add(b, g["n"], "11", {"A": Lb, "B": g["proj_leg"]}, "Pile main bars, bent into cap")
        else:
            mk = sch.add(b, g["n"], "00", {"A": Lb}, "Pile main bars incl. projection into cap")
        g["mark_main"] = mk
        D_hoop = 2 * (g["r_s"] + b.diameter / 2 + lk.diameter / 2)
        n_head = math.floor(g["z_head"] / g["s_head"]) + 1
        n_typ = max(math.floor((g["cage"] - g["z_head"]) / g["s_typ"]), 0)
        if g["spiral"]:
            for zone, n_, s_ in (("head", n_head, g["s_head"]), ("shaft", n_typ, g["s_typ"])):
                if not n_:
                    continue
                turns_len = math.hypot(math.pi * D_hoop, s_) * n_
                mk2 = sch.add(lk, 1, "00", {"A": turns_len + 2 * math.pi * D_hoop},
                              f"Spiral {zone} zone, Ø{D_hoop * 1000:.0f} mm, pitch {s_ * 1000:.0f} ({n_} turns)",
                              note="BS 8666 shape 77 (helix); length shown")
                g[f"mark_sp_{zone}"] = mk2
        else:
            side = 2 * (g["r_s"] + b.diameter / 2 + lk.diameter / 2)
            mk2 = sch.add(lk, n_head + n_typ, "51", {"A": side, "B": side, "C": sctx.hook_ext(lk.diameter, True)},
                          f"Pile ties, {n_head} @ {g['s_head'] * 1000:.0f} head zone, {n_typ} @ {g['s_typ'] * 1000:.0f}")
            g["mark_sp_head"] = g["mark_sp_shaft"] = mk2
        # stiffener rings for long cages
        nr = max(math.floor(g["cage"] / 3.0), 1)
        hb = next((x for x in sctx.main if x.diameter >= 0.016 - 1e-6), sctx.main[0])
        mk3 = sch.add(hb, nr, "00", {"A": math.pi * (2 * g["r_s"] - hb.diameter) + 0.3},
                      "Cage stiffener rings @ 3 m (lapped 300 mm)")
        g["mark_ring"] = mk3
        bbs += [dict(r, member=g["ref"]) for r in sch.rows]
    cages["bbs"] = bbs
    return {"checks": checks, "flags": flags, "trace": trace, **out}


# ---------------------------------------------------------------------------
# 7. calculation note, revisions, model
# ---------------------------------------------------------------------------
def calc_note(r: dict, combos, I) -> list[dict[str, Any]]:
    k = 1e3
    pl, lay, st = r["pile"], r["layout"], r["standards"]
    sec = []
    sec.append({"title": "1. Design basis", "lines": [
        f"Foundation {r['foundation_id']} under column {r['support']['mark']} ({r['support']['grid']}).",
        f"Geotechnical resistance: {st['geotech']}.", f"Structural pile design: {st['structural']}.",
        f"Pile cap design: {st['cap']}.",
        *(f"{lab}: {st[key]}" for lab, key in (("Edition", "edition"), ("Part", "part"), ("National annex", "annex"),
                                              ("Local amendments", "amendments")) if st.get(key)),
        f"Concrete {r['concrete']}, reinforcement {r['rebar']}. Units: kN, kNm, m, mm, kPa.",
        f"Pile: {pl['installation']} {pl['material']}, {pl['geo']['label']}, perimeter {pl['geo']['per']:.3f} m, "
        f"toe area {pl['geo']['A_toe']:.4f} m².",
        "Loads: column reactions from the frame analysis for each combination, forces acting together; "
        "ULS = factored, SLS = service. Resistance basis: " + pl["basis"] + " loads."]})
    sec.append({"title": "2. Soil profile", "lines": [
        f"Ground level {r['soil']['ground_level']:+.2f} m; groundwater "
        + (f"{r['soil']['water_level']:+.2f} m" if r['soil']['water_level'] is not None else "not given")
        + f"; investigation to {r['soil']['investigation_depth']:.1f} m depth."] + [
        f"{x['name']} ({x['type']}): {x['top_el']:+.2f} to {x['bottom_el']:+.2f} m, γ = {x['gamma']:.1f} kN/m³"
        + (f", cu = {x['cu']:.0f} kPa" if x['cu'] else "") + (f", φ' = {x['phi']:.0f}°" if x['phi'] else "")
        + (f", N = {x['spt_n']:.0f}" if x['spt_n'] else "") + (f", qu = {x['ucs']:.1f} MPa" if x['ucs'] else "")
        + (" – negative skin friction" if x['nsf'] else "") for x in r["soil"]["layers"]]})
    sec.append({"title": "3. Load combinations at the column", "lines": [
        f"{c['name']} ({c['kind']}, {c['basis']}): N = {c['N'] / k:.0f}, Hx = {c['Hx'] / k:.1f}, Hy = {c['Hy'] / k:.1f}, "
        f"Mx = {c['Mx'] / k:.1f}, My = {c['My'] / k:.1f}, T = {c['T'] / k:.1f}" for c in r["combos"]]})
    lt = pl["lat"]
    sec.append({"title": "4. Individual pile resistance", "lines": [
        f"Cut-off {pl['cut_el']:+.2f} m, toe {pl['toe_el']:+.2f} m, length {pl['L']:.1f} m.",
        *(f"{t['layer']}: embedded {t['length']:.2f} m ({t['from']:.2f}–{t['to']:.2f} m deep), qs = {t['qs']:.0f} kPa, "
          f"Rs = {t['Rs']:.0f} kN" + (" (NSF – not counted, adds downdrag)" if t["nsf"] else "") for t in pl["table"]),
        f"Shaft: α·cu (clay, α = 0.5 bored / API driven), K·σ'v·tanδ (sand), FHWA rock socket; Rs = {pl['Rs'] / k:.0f} kN.",
        f"Toe in {pl['toe_layer']}: qb = {pl['toe_formula']} = {pl['qb'] / k:.0f} kPa, Rb = {pl['Rb'] / k:.0f} kN.",
        f"{pl['res_text']}.",
        f"Compression resistance {pl['Rc'] / k:.0f} kN, tension resistance {pl['Rt'] / k:.0f} kN, downdrag "
        f"{pl['Qn'] / k:.0f} kN.",
        f"Lateral: {lt['text']}; layer {lt['layer']}; λ = {lt['lam']:.3f} 1/m, ks = {lt['ks'] / 1e3:.0f} kN/m², "
        f"Hu = {lt['Hu'] / k:.0f} kN, head deflection {lt['y0'] * 1000:.1f} mm, head moment {lt['M0'] / k:.1f} kNm.",
        f"Settlement: single pile s = d/100 + PL/AE = {pl['s1'] * 1000:.1f} mm; group s = s·√(Bg/d) = "
        f"{pl['sg'] * 1000:.1f} mm (empirical, Tomlinson / Vesić)."]})
    lines = [f"{lay['n']} piles at {lay['spacing']:.2f} m; cap {lay['Lc']:.2f} × {lay['Bc']:.2f} × {lay['h']:.2f} m, "
             f"self-weight {lay['W_cap'] / k:.0f} kN (factored with the dead-load factor of each combination).",
             "Distribution: rigid cap, identical vertical piles, P = N/n ± Mx·y/Σy² ± My·x/Σx² about the pile "
             "group centroid; H shared equally plus torsion T·r/Σr².",
             f"Group: {pl['group_text']}; lateral p-multiplier {pl['pm']:.2f} (FHWA row factors)."]
    for c in r["combos"]:
        lines.append(f"{c['name']}: " + ", ".join(f"{q['id']} {P / k:.0f}" for q, P in zip(lay["piles"], c["P"]))
                     + " kN")
    g = r["governing"]
    lines.append(f"Governing: pile {g['pile']} under {g['combo']} ({g['check']}).")
    lines += r["iterations"]
    sec.append({"title": "5. Group reactions", "lines": lines})
    sec.append({"title": "6. Governing pile and cap checks", "lines": r["cap"]["trace"],
                "checks": [c for c in r["checks"] if c["group"] in ("Piles (geotechnical)", "Pile cap")]})
    sec.append({"title": "7. Reinforcement selection", "lines": r["cages"]["trace"],
                "checks": [c for c in r["checks"] if c["group"].startswith("Pile cage")]})
    sec.append({"title": "8. Pile-head connection checks", "lines": r["connection"]["trace"],
                "checks": [c for c in r["checks"] if c["group"] == "Pile-head connection"]})
    if r["flags"]:
        sec.append({"title": "Missing inputs, assumptions and items for manual verification", "lines": r["flags"]})
    return sec


def input_hash(p, inputs: dict) -> str:
    """Hash of the design inputs and the column reactions they depend on."""
    sup = inputs.get("support")
    try:
        a = Analysis(p)
        reac = {c.name: [round(v / 1e3, 1) for v in a.combine(c.factors).reactions.get(sup, [0] * 5)] for c in p.combinations}
    except Exception:  # noqa: BLE001
        reac = {}
    body = json.dumps({"i": {k: v for k, v in inputs.items() if k != "option"}, "r": reac}, sort_keys=True,
                      default=str)
    return hashlib.sha1(body.encode()).hexdigest()[:12]


def stale(p, fid: str) -> bool:
    rec = (p.defaults.get("pile_foundations") or {}).get(fid)
    if not rec:
        return False
    return rec.get("input_hash") != input_hash(p, rec["inputs"])


def apply_to_model(p, inputs: dict, result: dict) -> dict[str, Any]:
    """Save the design revision and put the cap and piles in the model (replacing the footing under the column)."""
    fid = result["foundation_id"]
    sup = result["support"]
    tag = f"pf:{fid}"
    col = p.elements.get(sup["id"])
    for e in list(p.elements.values()):
        if tag in e.tags:
            p.remove_element(e.id)
    for e in list(p.by_kind("footing")):
        X, Y = p.xy(e.center)
        if abs(X - sup["x"]) < 0.01 and abs(Y - sup["y"]) < 0.01:
            p.remove_element(e.id)
    lay, pl = result["layout"], result["pile"]
    geo = pl["geo"]
    if geo["shape"] in ("circular", "hollow_circular"):
        sec = CircularSection(f"PILE-{geo['label']}", geo["w"])
    else:
        sec = RectangularSection(f"PILE-{geo['label']}", geo["dims"].get("b", geo["w"]),
                                 geo["dims"].get("h", geo["dims"].get("b", geo["w"])))
    p.add_section(sec)
    base_lvl = list(p.levels)[0]
    z_base = p.levels[base_lvl].elevation
    hx, hy = lay["Lc"] / 2, lay["Bc"] / 2
    ref = col.base if col is not None else PlanPoint.xy(sup["x"], sup["y"])
    cap = PileCap(center=ref, top=LevelRef(base_lvl, lay["cap_top"] - z_base), thickness=lay["h"],
                  outline=[(-hx, -hy), (hx, -hy), (hx, hy), (-hx, hy)],
                  pile_positions=[(q["x"], q["y"]) for q in lay["piles"]], mark=fid, tags=[tag],
                  concrete=result["concrete"], rebar=result["rebar"])
    p.add_element(cap)
    for q in lay["piles"]:
        head = PlanPoint.at(ref.x_label, ref.y_label, ref.dx + q["x"], ref.dy + q["y"]) if ref.is_grid else \
            PlanPoint.xy(sup["x"] + q["x"], sup["y"] + q["y"])
        pile = Pile(head=head, cutoff=LevelRef(base_lvl, pl["cut_el"] - z_base), length=pl["L"], section=sec.name,
                    pile_type=pl["installation"], mark=f"{fid}-{q['id']}", tags=[tag],
                    concrete=result["concrete"], rebar=result["rebar"])
        p.add_element(pile)
        cap.piles.append(pile.id)
    if col is not None:  # column starts at the cap top
        col.bottom = LevelRef(base_lvl, lay["cap_top"] - z_base)
    store = p.defaults.setdefault("pile_foundations", {})
    prev = store.get(fid, {})
    rev = prev.get("revision", 0) + 1
    store[fid] = {"inputs": json.loads(json.dumps(inputs, default=str)), "revision": rev, "input_hash": result["input_hash"], "status": result["status"],
                  "selected": result["selected"]}
    return {"revision": rev, "cap": cap.id, "piles": cap.piles}


def connectivity(p) -> list[str]:
    """Piles not connected to a cap (head outside the outline or cut-off outside the cap thickness)."""
    out = []
    caps = p.by_kind("pile_cap")
    for pile in p.by_kind("pile"):
        try:
            X, Y = p.xy(pile.head)
            zc = p.z(pile.cutoff)
        except Exception:  # noqa: BLE001
            out.append(pile.mark or pile.id)
            continue
        ok = False
        for c in caps:
            cx, cy = p.xy(c.center)
            xs, ys = [cx + a for a, _ in c.outline], [cy + b for _, b in c.outline]
            top = p.z(c.top)
            if min(xs) - 1e-6 <= X <= max(xs) + 1e-6 and min(ys) - 1e-6 <= Y <= max(ys) + 1e-6 and \
                    top - c.thickness - 1e-6 <= zc <= top + 1e-6:
                ok = True
                break
        if not ok:
            out.append(pile.mark or pile.id)
    return out
