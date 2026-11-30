"""Member design and reinforcement detailing for the 2D Detail sheet.

Beams, columns, slabs and pad footings are designed from the simplified
analysis (:mod:`rcstruct.analysis`) with the selected concrete code:

* BS 8110-1:1997 – 3.4.4.4 (flexure), 3.4.5 (shear), 3.4.6 (span/depth),
  3.8.4.3 (short braced columns), 3.5.3.3 (two-way slabs), 3.11 (bases).
* EN 1992-1-1 – 6.1 (flexure, rectangular block), 6.2 (shear, variable
  strut), 7.4.2 (span/depth), 9.2 / 9.5 (detailing).
* ACI 318-19 – 22.2 (flexure, Whitney block), 22.5 (shear), 9.3.1.1 (min
  depth), 22.4.2 (axial), 25.3 (hooks).

Bars are scheduled with BS 8666:2005 shape codes (00, 11, 21, 51) and its
length formulas. The output is a plain dict used by :mod:`rcstruct.drawing`.
"""

from __future__ import annotations

import math
from typing import Any

from .analysis import Analysis, _panel_loads
from .materials import BAR_SETS, MaterialLibrary

MM = 1e-3
MPA = 1e6
SUPPORTED = ("beam", "column", "slab", "footing")


# ---------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------
class Ctx:
    """Code, materials, cover and bar tables for one element."""

    def __init__(self, p, el, code: str | None = None):
        self.p, self.el = p, el
        self.code = code or p.code_set.concrete
        self.cc = p.registry.get(code) if code else p.concrete_code(el)
        lib = MaterialLibrary.for_code(self.cc)
        kind = el.kind
        dflt = {**p.defaults.get("*", {}), **p.defaults.get(kind, {})}
        cname = el.concrete or dflt.get("concrete")
        rname = el.rebar or dflt.get("rebar")
        self.exposure = el.exposure or dflt.get("exposure") or ""
        conc = p.materials.concretes.get(cname) or lib.concretes.get(cname) or next(iter(lib.concretes.values()))
        reb = p.materials.rebars.get(rname) or lib.rebars.get(rname) or lib.rebars["B500B"]
        self.conc_name, self.rebar_name = conc.name, reb.name
        self.fc, self.fy = conc.fc, reb.fy
        self.fyd = self.cc.rebar_properties(self.fy).value("fyd")
        props = self.cc.concrete_properties(self.fc)
        self.Ec = next((props.value(s) for s in ("Ecm", "Ec") if _has(props, s)), 30e9)
        self.agg = getattr(conc, "max_aggregate", 0.020)
        self.astm = self.code == "ACI318-19"
        bars = BAR_SETS["ASTM" if self.astm else "metric"]
        self.bars = bars
        self.main = [b for b in bars if (0.012 if not self.astm else 0.0127) - 1e-6 <= b.diameter <= 0.0323]
        self.links = [b for b in bars if b.diameter <= 0.0128][-3:] if self.astm else \
            [b for b in bars if 0.008 - 1e-6 <= b.diameter <= 0.012 + 1e-6]
        self.warnings: list[str] = []
        self.trace: list[str] = []
        self.gamma_c = 24e3 if self.code == "BS8110" else (23.6e3 if self.astm else 25e3)

    @property
    def label(self) -> str:
        return {"BS8110": "BS 8110-1:1997", "EN1992-1-1": "EN 1992-1-1", "ACI318-19": "ACI 318-19"}.get(
            self.code, self.code)

    def cover(self, element: str, bar_dia: float, exposure: str | None = None) -> float:
        expo = exposure or self.exposure
        try:
            t = self.cc.min_cover(element, expo, bar_dia, fcu=self.fc, fck=self.fc, agg_size=self.agg)
            c = t.value("c_nom")
        except Exception as e:  # noqa: BLE001 - keep detailing going with a stated assumption
            c = {"footing": 0.075 if self.astm else 0.050}.get(element, 0.040 if element == "column" else 0.030)
            self.warnings.append(f"Cover for exposure '{expo}' could not be taken from the code ({e}); "
                                 f"{c / MM:.0f} mm assumed.")
        return math.ceil(round(c / MM, 3) / 5) * 5 * MM

    def s_min(self, dia: float) -> float:
        try:
            return self.cc.min_clear_spacing(dia, self.agg).value("s_min")
        except Exception:  # noqa: BLE001
            return max(dia, 0.025)

    def limits(self, element, b, h, d, N=0.0):
        try:
            t = self.cc.steel_limits(element, b, h, d, self.fc, self.fy, N=N)
            return t.value("As_min"), t.value("As_max")
        except Exception:  # noqa: BLE001
            return 0.0013 * b * h, 0.04 * b * h

    def ld(self, dia: float) -> float:
        try:
            return self.cc.development_length(dia, self.fc, self.fy).value("l_d")
        except Exception:  # noqa: BLE001
            return 40 * dia

    def lap(self, dia: float, top: bool = False) -> float:
        try:
            kw = {"condition": "top_or_corner"} if (top and self.code == "BS8110") else {}
            return self.cc.lap_length(dia, self.fc, self.fy, **kw).value("l_lap")
        except Exception:  # noqa: BLE001
            return 50 * dia

    def bend_radius(self, dia: float, link: bool = False) -> float:
        """Minimum internal bend radius r."""
        if self.astm:
            if link and dia <= 0.016:
                return 2 * dia  # 25.3.2: 4db inside diameter for #3–#5 ties
            return (3 if dia <= 0.0255 else 4) * dia  # 25.3.1: 6db (#3–#8), 8db (#9–#11)
        return (2 if dia <= 0.016 + 1e-9 else 3.5) * dia  # BS 8666 Table 2 / EC2 8.3 (4φ, 7φ mandrel)

    def hook_ext(self, dia: float, link: bool = False) -> float:
        """Straight extension after a bend: 90° bar anchor or 135° link hook."""
        if self.astm:
            return max(6 * dia, 0.075) if link else 12 * dia  # 25.3.2 / 25.3.1
        return max(10 * dia, 0.070) if link else max(12 * dia, 0.110)  # BS 8666 Table 2 P, EC2 Fig 8.5

    def bend_refs(self) -> dict[str, str]:
        if self.astm:
            return {"bend": "ACI 318-19 Table 25.3.1 (6db / 8db inside diameter)",
                    "hook": "ACI 318-19 25.3.2 (135° tie hook, 6db ≥ 75 mm)"}
        if self.code == "EN1992-1-1":
            return {"bend": "EN 1992-1-1 8.3 Table 8.1N (mandrel 4φ ≤ 16 mm, 7φ > 16 mm)",
                    "hook": "EN 1992-1-1 8.5 Fig 8.5 (link hook 10φ ≥ 70 mm)"}
        return {"bend": "BS 8666:2005 Table 2 (r = 2d ≤ 16 mm, 3.5d ≥ 20 mm)",
                "hook": "BS 8666:2005 shape 51 (hook C ≥ 10d, ≥ 70 mm)"}


def _has(t, s):
    try:
        t.value(s)
        return True
    except KeyError:
        return False


def _r25(x: float) -> float:
    """Round a length up to the next 25 mm (m)."""
    return math.ceil(round(x / MM, 3) / 25) * 25 * MM


def _floor25(x: float) -> float:
    return max(math.floor(round(x / MM, 3) / 25) * 25, 75) * MM


def select_bars(ctx: Ctx, As: float, width: float, n_min: int = 2, dias=None):
    """Smallest provided area in at most two layers. Returns (n, bar, layers, n_per_layer)."""
    best = None
    for b in dias or ctx.main:
        s = ctx.s_min(b.diameter)
        per = max(int((width + s) // (b.diameter + s)), 0)
        if per < 2:
            continue
        n = max(n_min, math.ceil(As / b.area - 1e-9))
        layers = 1 if n <= per else (2 if n <= 2 * per else 0)
        if not layers:
            continue
        key = (n * b.area, layers, -b.diameter)
        if best is None or key < best[0]:
            best = (key, (n, b, layers, min(n, per)))
    if best is None:
        b = (dias or ctx.main)[-1]
        n = max(n_min, math.ceil(As / b.area))
        ctx.warnings.append(f"{n} bars of {b.name} do not fit in two layers; increase the section.")
        return n, b, 3, n
    return best[1]


class Schedule:
    """Bar bending schedule rows (BS 8666:2005 shape codes)."""

    def __init__(self, ctx: Ctx, member: str, n_members: int = 1):
        self.ctx, self.member, self.nm = ctx, member, n_members
        self.rows: list[dict[str, Any]] = []

    def add(self, bar, n: int, shape: str, dims: dict[str, float], desc: str, note: str = "") -> str:
        d = bar.diameter
        r = self.ctx.bend_radius(d, link=shape == "51")
        A, B, C = dims.get("A", 0.0), dims.get("B", 0.0), dims.get("C", 0.0)
        if shape == "00":
            L = A
        elif shape == "11":
            L = A + B - 0.5 * r - d
        elif shape == "21":
            L = A + B + C - r - 2 * d
        elif shape == "51":
            L = 2 * (A + B + C) - 2.5 * r - 5 * d
        else:
            raise ValueError(shape)
        L = _r25(L)
        mark = f"{len(self.rows) + 1:02d}"
        self.rows.append({"mark": mark, "type": bar.name, "dia": round(d / MM, 1), "n_mbr": self.nm, "n_each": n,
                          "total": n * self.nm, "shape": shape, "r": round(r / MM),
                          "A": round(A / MM), "B": round(B / MM) if B else None, "C": round(C / MM) if C else None,
                          "length": round(L / MM), "mass": round(bar.mass_per_m * L * n * self.nm, 2),
                          "desc": desc, "note": note})
        return mark

    def totals(self) -> list[dict[str, Any]]:
        out: dict[str, float] = {}
        for r in self.rows:
            out[r["type"]] = out.get(r["type"], 0.0) + r["mass"]
        return [{"type": k, "mass": round(v, 1)} for k, v in out.items()]


def chk(name: str, demand: float, capacity: float, unit: str, clause: str, mode: str = "le") -> dict[str, Any]:
    if mode == "le":
        u = demand / capacity if capacity else (0.0 if not demand else math.inf)
    else:
        u = capacity / demand if demand else 0.0
    return {"name": name, "demand": demand, "capacity": capacity, "unit": unit, "util": round(u, 3),
            "ok": u <= 1.0 + 1e-9, "clause": clause, "op": "≤" if mode == "le" else "≥"}


# ---------------------------------------------------------------------------
# section design (per code)
# ---------------------------------------------------------------------------
def flexure(ctx: Ctx, M: float, b: float, d: float, d2: float) -> tuple[float, float, str]:
    """Tension and compression steel for moment M (N·m) on a b×d rectangle."""
    fc, fy, fyd = ctx.fc, ctx.fy, ctx.fyd
    M = abs(M)
    if M <= 0:
        return 0.0, 0.0, "M = 0"
    if ctx.code == "ACI318-19":
        phi = 0.9
        b1 = min(0.85, max(0.65, 0.85 - 0.05 * (fc / MPA - 28) / 7))
        rho_max = 0.85 * b1 * fc / fy * 0.003 / (0.003 + 0.005)  # tension-controlled, 21.2.2
        Rn = M / (phi * b * d * d)
        disc = 1 - 2 * Rn / (0.85 * fc)
        rho = 0.85 * fc / fy * (1 - math.sqrt(disc)) if disc > 0 else math.inf
        if rho <= rho_max:
            return rho * b * d, 0.0, (f"Rn = Mu/(φbd²) = {Rn / MPA:.2f} MPa, ρ = 0.85f'c/fy·(1−√(1−2Rn/0.85f'c)) "
                                      f"= {rho:.4f} [22.2, φ = 0.9 per 21.2.2]")
        As1 = rho_max * b * d
        a = As1 * fy / (0.85 * fc * b)
        Mn1 = As1 * fy * (d - a / 2)
        As2 = max(M / phi - Mn1, 0) / (fy * (d - d2))
        return As1 + As2, As2, "ρ > ρmax(εt = 0.005): compression steel A's = (Mu/φ − Mn1)/(fy(d − d')) [22.2]"
    if ctx.code == "EN1992-1-1":
        K = M / (b * d * d * fc)
        Kp = 0.167
        if K <= Kp:
            z = min(d / 2 * (1 + math.sqrt(1 - 3.53 * K)), 0.95 * d)
            return M / (fyd * z), 0.0, (f"K = M/(bd²fck) = {K:.3f} ≤ K' = 0.167, z = d/2(1+√(1−3.53K)) = "
                                        f"{z / MM:.0f} mm, As = M/(fyd·z) [6.1, 3.1.7]")
        z = d / 2 * (1 + math.sqrt(1 - 3.53 * Kp))
        As2 = (K - Kp) * fc * b * d * d / (fyd * (d - d2))
        return Kp * fc * b * d * d / (fyd * z) + As2, As2, f"K = {K:.3f} > 0.167: compression steel [6.1]"
    # BS 8110
    K = M / (b * d * d * fc)
    Kp = 0.156
    if K <= Kp:
        z = min(d * (0.5 + math.sqrt(0.25 - K / 0.9)), 0.95 * d)
        return M / (fyd * z), 0.0, (f"K = M/(bd²fcu) = {K:.3f} ≤ K' = 0.156, z = d(0.5+√(0.25−K/0.9)) = "
                                    f"{z / MM:.0f} mm, As = M/(0.95fy·z) [3.4.4.4]")
    z = d * (0.5 + math.sqrt(0.25 - Kp / 0.9))
    As2 = (K - Kp) * fc * b * d * d / (fyd * (d - d2))
    return Kp * fc * b * d * d / (fyd * z) + As2, As2, f"K = {K:.3f} > K' = 0.156: compression steel [3.4.4.4]"


def shear(ctx: Ctx, V: float, b: float, d: float, As: float, member: str = "beam") -> dict[str, Any]:
    """Required Asv/s (m²/m), concrete capacity and checks."""
    fc, fy = ctx.fc, ctx.fy
    V = abs(V)
    out: dict[str, Any] = {"V": V}
    if ctx.code == "ACI318-19":
        fyt = min(fy, 420 * MPA)
        phi = 0.75
        sq = math.sqrt(fc / MPA) * MPA
        Vc = 0.17 * sq * b * d  # 22.5.5.1 (simplified, λ = 1)
        Vs = max(V / phi - Vc, 0.0)
        Vs_max = 0.66 * sq * b * d
        req = Vs / (fyt * d)
        if member == "beam" and V > 0.5 * phi * Vc:
            req = max(req, max(0.062 * sq, 0.35 * MPA) * b / fyt)  # 9.6.3.4
        smax = min(d / 2, 0.6) if Vs <= 0.33 * sq * b * d else min(d / 4, 0.3)  # 9.7.6.2.2
        out.update(cap=phi * Vc, req=req, smax=smax, vmax=phi * (Vc + Vs_max),
                   text=f"φVc = 0.75·0.17√f'c·bd = {phi * Vc / 1e3:.1f} kN; Av/s = (Vu/φ − Vc)/(fyt·d) [22.5]",
                   checks=[chk("Shear Vu ≤ φ(Vc + Vs,max)", V / 1e3, phi * (Vc + Vs_max) / 1e3, "kN", "22.5.1.2")])
        return out
    if ctx.code == "EN1992-1-1":
        fck = fc / MPA
        dm = d / MM
        k = min(1 + math.sqrt(200 / dm), 2.0)
        rho = min(As / (b * d), 0.02)
        vmin = 0.035 * k ** 1.5 * math.sqrt(fck)
        vrdc = max(0.18 / 1.5 * k * (100 * rho * fck) ** (1 / 3), vmin) * MPA
        Vrdc = vrdc * b * d
        z = 0.9 * d
        nu1 = 0.6 * (1 - fck / 250)
        fcd = fc / 1.5
        cot = 2.5
        vmax25 = b * z * nu1 * fcd / (cot + 1 / cot)
        vmax45 = b * z * nu1 * fcd / 2
        if V > vmax25:
            theta = 0.5 * math.asin(min(2 * V / (b * z * nu1 * fcd), 1.0))
            cot = 1 / math.tan(theta)
        fywd = ctx.fyd
        req = V / (z * fywd * cot) if (member == "beam" or V > Vrdc) else 0.0
        if member == "beam":
            req = max(req, 0.08 * math.sqrt(fck) / (fy / MPA) * b)  # 9.2.2(5)
        out.update(cap=Vrdc, req=req, smax=min(0.75 * d, 0.6), vmax=vmax45,
                   text=(f"VRd,c = [0.12k(100ρl fck)^⅓]bd = {Vrdc / 1e3:.1f} kN (k = {k:.2f}); "
                         f"Asw/s = VEd/(0.9d·fywd·cotθ), cotθ = {cot:.2f} [6.2.2, 6.2.3]"),
                   checks=[chk("Shear VEd ≤ VRd,max", V / 1e3, vmax45 / 1e3, "kN", "6.2.3 Eq 6.9")])
        return out
    # BS 8110
    fcu = fc / MPA
    v = V / (b * d) / MPA
    rho = min(100 * As / (b * d), 3.0)
    dfac = max((400 / (d / MM)) ** 0.25, 1.0 if member == "beam" else 0.67)
    vc = 0.79 * max(rho, 0.15) ** (1 / 3) * dfac / 1.25 * (min(fcu, 40) / 25) ** (1 / 3)
    vmax = min(0.8 * math.sqrt(fcu), 5.0)
    fyv = ctx.fyd
    if member == "beam":
        req = (0.4 if v < vc + 0.4 else (v - vc)) * MPA * b / fyv
    else:
        req = 0.0 if v <= vc else (v - vc) * MPA * b / fyv
    out.update(cap=vc * MPA * b * d, req=req, smax=0.75 * d, vmax=vmax * MPA * b * d,
               text=(f"v = V/bd = {v:.2f} MPa, vc = {vc:.2f} MPa (Table 3.8); "
                     f"Asv/sv = b(v − vc)/(0.95fyv), ≥ 0.4b/(0.95fyv) [3.4.5.3 Table 3.7]"),
               checks=[chk("Shear stress v ≤ min(0.8√fcu, 5 MPa)", v, vmax, "MPa", "3.4.5.2")])
    return out


def pick_links(ctx: Ctx, req: float, smax: float, legs: int = 2):
    """Link bar and spacing for Asv/s = req (m²/m)."""
    for b in ctx.links:
        s = smax if req <= 0 else min(smax, legs * b.area / req)
        s = _floor25(s) if s >= 0.075 else 0.0
        if s >= 0.100 or (s >= 0.075 and b is ctx.links[-1]):
            return b, s
    b = ctx.links[-1]
    ctx.warnings.append("Shear reinforcement needs links closer than 75 mm; increase the section.")
    return b, 0.075


def span_depth(ctx: Ctx, L: float, d: float, b: float, As_req: float, As_prov: float, support: str,
               M: float = 0.0) -> dict[str, Any]:
    """Deflection check by span/effective depth."""
    if ctx.code == "ACI318-19" and support.startswith("two_way"):
        # Table 8.3.1.2, αfm > 2 (slab on stiff beams): h ≥ ln(0.8 + fy/1400)/(36 + 9β) ≥ 90 mm
        ln, beta = L, max(As_req, 1.0)
        h_min = max(ln * (0.8 + ctx.fy / MPA / 1400) / (36 + 9 * beta), 0.090)
        return chk("Depth h ≥ minimum (two-way slab on beams)", (d + 0.03) / MM, h_min / MM, "mm",
                   "Table 8.3.1.2", mode="ge")
    if ctx.code == "ACI318-19":
        h_min = L / {"simple": 16, "end": 18.5, "internal": 21, "slab_simple": 20, "slab_end": 24,
                     "slab_internal": 28}[support] * (0.4 + ctx.fy / MPA / 700)
        h = d + 0.06 if not support.startswith("slab") else d + 0.03
        return chk("Depth h ≥ minimum (non-prestressed)", h / MM, h_min / MM, "mm", "Table 9.3.1.1 / 7.3.1.1",
                   mode="ge")
    if ctx.code == "EN1992-1-1":
        fck = ctx.fc / MPA
        r0 = math.sqrt(fck) * 1e-3
        rho = max(As_req / (b * d), 1e-6)
        Kf = {"simple": 1.0, "end": 1.3, "internal": 1.5, "slab_simple": 1.0, "slab_end": 1.3,
              "slab_internal": 1.5}[support]
        if rho <= r0:
            ld = Kf * (11 + 1.5 * math.sqrt(fck) * r0 / rho + 3.2 * math.sqrt(fck) * (r0 / rho - 1) ** 1.5)
        else:
            ld = Kf * (11 + 1.5 * math.sqrt(fck) * r0 / rho)
        ld *= min(500 / (ctx.fy / MPA) * As_prov / max(As_req, 1e-9), 1.5)  # 7.4.2(2) Eq 7.17
        return chk("Span/depth L/d ≤ allowable", L / d, ld, "", "7.4.2 Eq 7.16")
    basic = {"simple": 20, "end": 26, "internal": 26, "slab_simple": 20, "slab_end": 26, "slab_internal": 26}[support]
    fs = 2 / 3 * ctx.fy / MPA * As_req / max(As_prov, 1e-9)
    Mbd = abs(M) / (b * d * d) / MPA if M else 1.0
    mf = min(0.55 + (477 - fs) / (120 * (0.9 + Mbd)), 2.0)
    return chk("Span/depth L/d ≤ basic × MF", L / d, basic * mf, "", "3.4.6.3 Table 3.9, 3.10")


# ---------------------------------------------------------------------------
# element design
# ---------------------------------------------------------------------------
def _env_combos(p, limit_states=("ULS",)):
    return [c for c in p.combinations if c.limit_state.value in limit_states]


def design_beam(p, el, a: Analysis) -> dict[str, Any]:
    ctx = Ctx(p, el)
    m = a.model
    bm = next((x for x in m.beams if x[0].id == el.id), None)
    if bm is None:
        raise ValueError(f"Beam {el.mark or el.id} is not on a grid line; only grid-aligned beams are designed")
    _, z, axis, c, x0, x1, bw, bh = bm
    L = x1 - x0
    run = next((r for k, r in m.beam_lines() if any(b[0].id == el.id for b in r)), [bm])
    i = [b[0].id for b in run].index(el.id)
    ends = ["internal" if i > 0 else "end", "internal" if i < len(run) - 1 else "end"]

    def support_width(pos):
        for col in m.cols:
            if (axis == "x" and abs(col[1] - pos) < m.tol and abs(col[2] - c) < m.tol) or \
               (axis == "y" and abs(col[2] - pos) < m.tol and abs(col[1] - c) < m.tol):
                if abs(col[4] - z) < m.tol or abs(col[3] - z) < m.tol or col[3] < z < col[4]:
                    return (col[5] if axis == "x" else col[6]), "column"
        for o in m.beams:
            if o[2] != axis and abs(o[1] - z) < m.tol and abs(o[3] - pos) < m.tol and o[4] - m.tol <= c <= o[5] + m.tol:
                return o[6], "beam"
        return 0.0, "none"

    (wl, tl), (wr, tr) = support_width(x0), support_width(x1)
    Ln = L - wl / 2 - wr / 2
    env = a.envelope(("ULS",))["beams"].get(el.id)
    if not env:
        raise ValueError("No ULS results for this beam: apply loads on the Loads tab first")
    Msag = max(max(env["Mmax"]), 0.0)
    Ml, Mr = max(-env["Mmin"][0], 0.0), max(-env["Mmin"][-1], 0.0)
    Vl, Vr = env["Vabs"][0], env["Vabs"][-1]
    link0 = ctx.links[0]
    cov = ctx.cover("beam", max(link0.diameter, 0.016))
    # first pass with 20 mm bars to find d
    sch = Schedule(ctx, el.mark or el.id)
    width = bw - 2 * (cov + link0.diameter)
    t_slab = max((s[6] for s in m.slabs if abs(s[1] - z) < m.tol), default=0.0)

    def design_face(M, top):
        dia = 0.020
        for _ in range(3):
            d = bh - cov - link0.diameter - dia / 2
            As, As2, txt = flexure(ctx, M, bw, d, cov + link0.diameter + 0.010)
            As_min, As_max = ctx.limits(el.role if el.role in ("beam", "tie_beam") else "beam", bw, bh, d)
            req = max(As, As_min)
            n, bar, layers, per = select_bars(ctx, req, width)
            if layers == 2:
                d -= (bar.diameter + ctx.s_min(bar.diameter)) / 2
            if abs(bar.diameter - dia) < 1e-6:
                break
            dia = bar.diameter
        return {"M": M, "d": d, "As": As, "As2": As2, "As_min": As_min, "As_max": As_max, "req": req,
                "n": n, "bar": bar, "layers": layers, "per": per, "text": txt, "top": top}

    bot = design_face(Msag, False)
    topL = design_face(Ml, True)
    topR = design_face(Mr, True)
    d = bot["d"]
    trace = ctx.trace
    trace.append(f"Section {bw / MM:.0f} × {bh / MM:.0f} mm, span {L:.2f} m c/c, clear span {Ln:.2f} m, "
                 f"cover {cov / MM:.0f} mm to links ({ctx.exposure or 'default'} exposure).")
    trace.append(f"Concrete {ctx.conc_name}, reinforcement {ctx.rebar_name} (fy = {ctx.fy / MPA:.0f} MPa, "
                 f"design strength {ctx.fyd / MPA:.0f} MPa).")
    for lbl, f in (("Midspan (bottom)", bot), ("Left support (top)", topL), ("Right support (top)", topR)):
        trace.append(f"{lbl}: M = {f['M'] / 1e3:.1f} kNm, d = {f['d'] / MM:.0f} mm. {f['text']}. "
                     f"As,req = {f['As'] / MM**2:.0f} mm², As,min = {f['As_min'] / MM**2:.0f} mm² → "
                     f"{f['n']} {f['bar'].name} = {f['n'] * f['bar'].area / MM**2:.0f} mm²"
                     + (" in 2 layers" if f["layers"] == 2 else "") + ".")
    checks = []
    for lbl, f in (("bottom", bot), ("top left", topL), ("top right", topR)):
        prov = f["n"] * f["bar"].area
        checks.append(chk(f"As,{lbl} provided ≥ required", prov / MM**2, f["req"] / MM**2, "mm²",
                          "steel area", mode="ge"))
        checks.append(chk(f"As,{lbl} ≤ As,max", prov / MM**2, f["As_max"] / MM**2, "mm²", "max steel"))
    # shear at the support faces (V at d from face would be less: conservative)
    sv = []
    for V, f in ((Vl, topL), (Vr, topR)):
        sv.append(shear(ctx, V, bw, d, f["n"] * f["bar"].area))
    s_mid = shear(ctx, max(env["Vabs"][len(env["Vabs"]) // 4], env["Vabs"][3 * len(env["Vabs"]) // 4]),
                  bw, d, bot["n"] * bot["bar"].area)
    req_end = max(s["req"] for s in sv)
    lk, s_end = pick_links(ctx, req_end, sv[0]["smax"])
    _, s_m = pick_links(ctx, s_mid["req"], s_mid["smax"])
    s_m = max(s_m, s_end)
    trace.append(f"Shear at supports: V = {Vl / 1e3:.1f} / {Vr / 1e3:.1f} kN. {sv[0]['text']}.")
    trace.append(f"Links: {lk.name} 2 legs @ {s_end / MM:.0f} mm in end zones, @ {s_m / MM:.0f} mm at midspan "
                 f"(max spacing {sv[0]['smax'] / MM:.0f} mm).")
    for s in sv:
        checks.extend(s["checks"])
    checks.append(chk("Links provided Asv/s ≥ required (end zone)", 2 * lk.area / s_end * 1e6, req_end * 1e6,
                      "mm²/m", "shear links", mode="ge"))
    checks.append(chk("Link spacing ≤ maximum", s_end / MM, sv[0]["smax"] / MM, "mm", "max spacing"))
    sup = "simple" if ends == ["end", "end"] else ("internal" if ends == ["internal", "internal"] else "end")
    checks.append(span_depth(ctx, L, d, bw, bot["As"], bot["n"] * bot["bar"].area, sup, Msag))
    # ---- detailing -------------------------------------------------------
    db = bot["bar"].diameter
    ext = 0.25 * Ln  # top support bars beyond the face
    hang = next(b for b in ctx.main if b.diameter >= (0.0127 if ctx.astm else 0.012) - 1e-6)
    inner_h = bh - 2 * cov - 2 * link0.diameter
    lay: dict[str, Any] = {"L": L, "Ln": Ln, "b": bw, "h": bh, "cover": cov, "t_slab": t_slab,
                           "supports": [{"w": wl, "type": tl, "end": ends[0]}, {"w": wr, "type": tr, "end": ends[1]}],
                           "axis": axis, "bars": {}}

    def end_ext(k, dia):
        w = (wl, wr)[k]
        if ends[k] == "end":
            return max(w - cov - link0.diameter, 0.0), True  # to the far face, then bend
        return w / 2 + max(12 * dia, ctx.lap(dia) / 2 if dia else 0), False

    eL, hL = end_ext(0, db)
    eR, hR = end_ext(1, db)
    legB = min(max(ctx.hook_ext(db), 12 * db), inner_h - db)
    A = Ln + eL + eR
    if hL and hR:
        mk_b = sch.add(bot["bar"], bot["n"], "21", {"A": legB, "B": A, "C": legB}, "Bottom bars, U-bar ends up")
    elif hL or hR:
        mk_b = sch.add(bot["bar"], bot["n"], "11", {"A": A, "B": legB}, "Bottom bars, hooked at end support")
    else:
        mk_b = sch.add(bot["bar"], bot["n"], "00", {"A": A}, "Bottom bars, lap past internal supports")
    lay["bars"]["bottom"] = {"mark": mk_b, "n": bot["n"], "bar": bot["bar"].name, "dia": db, "x0": -eL,
                             "x1": Ln + eR, "hookL": legB if hL else 0, "hookR": legB if hR else 0,
                             "layers": bot["layers"], "per": bot["per"]}
    tops = []
    for k, f in ((0, topL), (1, topR)):
        dia = f["bar"].diameter
        e = max(ext, ctx.ld(dia))
        e = min(e, Ln / 2 - 0.05) if Ln > 0.2 else e
        if ends[k] == "end":
            back = (wl, wr)[k] - cov - link0.diameter
            leg = min(max(ctx.hook_ext(dia), 12 * dia), inner_h - dia)
            mk = sch.add(f["bar"], f["n"], "11", {"A": back + e, "B": leg},
                         f"Top bars, {'left' if k == 0 else 'right'} end support, hooked down")
            x0_, x1_ = (-back, e) if k == 0 else (Ln - e, Ln + back)
            hook = leg
        else:
            w = (wl, wr)[k]
            mk = sch.add(f["bar"], f["n"], "00", {"A": w + 2 * e},
                         f"Top bars over {'left' if k == 0 else 'right'} internal support",
                         note="also shown on adjacent span" if k == 0 else "")
            x0_, x1_ = (-w - e, e) if k == 0 else (Ln - e, Ln + w + e)
            hook = 0
        tops.append({"mark": mk, "n": f["n"], "bar": f["bar"].name, "dia": dia, "x0": x0_, "x1": x1_,
                     "hookL": hook if (k == 0 and ends[0] == "end") else 0,
                     "hookR": hook if (k == 1 and ends[1] == "end") else 0, "layers": f["layers"], "per": f["per"]})
    lay["bars"]["top"] = tops
    lapH = ctx.lap(hang.diameter, top=True)
    hx0, hx1 = tops[0]["x1"] - lapH, tops[1]["x0"] + lapH
    if hx1 - hx0 > 0.3:
        mk_h = sch.add(hang, 2, "00", {"A": hx1 - hx0}, "Top hanger bars (lap with support bars)")
        lay["bars"]["hanger"] = {"mark": mk_h, "n": 2, "bar": hang.name, "dia": hang.diameter, "x0": hx0, "x1": hx1,
                                 "lap": lapH}
    else:  # short span: run support bars through
        lay["bars"]["hanger"] = None
    zone = min(max(0.25 * Ln, 2 * bh), Ln / 2)
    n_end = math.floor((zone - 0.05) / s_end) + 1
    n_mid = max(math.ceil((Ln - 2 * zone) / s_m) - 1, 0)
    nl = 2 * n_end + n_mid
    la, lb = bw - 2 * cov, bh - 2 * cov
    mk_l = sch.add(lk, nl, "51", {"A": la, "B": lb, "C": ctx.hook_ext(lk.diameter, True)},
                   f"Closed links, {n_end} @ {s_end / MM:.0f} each end, {n_mid} @ {s_m / MM:.0f} centre")
    lay["bars"]["links"] = {"mark": mk_l, "bar": lk.name, "dia": lk.diameter, "s_end": s_end, "s_mid": s_m,
                            "zone": zone, "n_end": n_end, "n_mid": n_mid, "first": 0.05}
    return _finish(ctx, el, "beam", sch, checks, lay,
                   forces={"M_sag": Msag, "M_left": Ml, "M_right": Mr, "V_left": Vl, "V_right": Vr},
                   extra_notes=[f"Top support bars extend {ext / MM:.0f} mm (0.25 × clear span) or the anchorage "
                                f"length beyond the support face, whichever is greater.",
                                f"Hanger bars lap {lapH / MM:.0f} mm with the support bars.",
                                "Internal support bars are drawn on both adjacent spans; schedule them once."])


def design_column(p, el, a: Analysis) -> dict[str, Any]:
    ctx = Ctx(p, el)
    m = a.model
    col = next((c for c in m.cols if c[0].id == el.id), None)
    if col is None:
        raise ValueError("This column is not on the grid")
    _, x, y, z0, z1, b, h = col
    H = z1 - z0
    env = a.envelope(("ULS",))["columns"].get(el.id, {"N": 0.0, "M": 0.0})
    N, Mmax = env["N"], env["M"]
    lk0 = ctx.links[0]
    cov = ctx.cover("column", 0.020)
    Ac = b * h
    hmin = min(b, h)
    e_min = min(0.05 * hmin, 0.020) if ctx.code == "BS8110" else max(hmin / 30, 0.020)
    M = max(Mmax, N * e_min)
    dp = cov + lk0.diameter + 0.010
    fc, fy = ctx.fc, ctx.fy
    trace = ctx.trace
    trace.append(f"Column {b / MM:.0f} × {h / MM:.0f} mm, storey height {H:.2f} m, cover {cov / MM:.0f} mm.")
    trace.append(f"ULS envelope: N = {N / 1e3:.0f} kN, M = {Mmax / 1e3:.1f} kNm; minimum eccentricity "
                 f"e_min = {e_min / MM:.0f} mm → design M = {M / 1e3:.1f} kNm.")
    lever = h - 2 * dp
    # slenderness (braced column, effective length 0.85 × storey height) and second-order moment
    le = 0.85 * H
    slender_checks = []
    if ctx.code == "BS8110":
        ratio = le / hmin
        if ratio > 15:
            au = (le / hmin) ** 2 / 2000 * hmin  # 3.8.3.1 Eq 32–34 with K = 1 (conservative)
            M += N * au
            trace.append(f"Slender: le/h = {ratio:.1f} > 15, additional moment Madd = N·au = N·(le/b')²/2000·h "
                         f"= {N * au / 1e3:.1f} kNm [3.8.3.1, K = 1].")
        else:
            trace.append(f"Short braced column: le/h = {ratio:.1f} ≤ 15 [3.8.1.3].")
        slender_checks.append(chk("Slenderness le/b' ≤ 60 (braced limit)", ratio, 60, "", "3.8.1.7"))
    elif ctx.code == "EN1992-1-1":
        lam = le * math.sqrt(12) / hmin
        fcd = ctx.cc.p("alpha_cc") * fc / ctx.cc.p("gamma_c")
        n_rel = max(N / (Ac * fcd), 0.05)
        lim = 20 * 0.7 * 1.1 * 0.7 / math.sqrt(n_rel)
        if lam > lim:
            e2 = ctx.fyd / 200e9 / (0.45 * (h - dp)) * le * le / 10  # 5.8.8.3, Kr = Kφ = 1
            M += N * e2
            trace.append(f"Slender: λ = {lam:.0f} > λlim = {lim:.0f}; nominal curvature e2 = (1/r)·l0²/10 "
                         f"= {e2 / MM:.0f} mm, M2 = {N * e2 / 1e3:.1f} kNm [5.8.8, Kr = Kφ = 1].")
        else:
            trace.append(f"Not slender: λ = {lam:.0f} ≤ λlim = 20ABC/√n = {lim:.0f} [5.8.3.1].")
        slender_checks.append(chk("Slenderness λ ≤ 140 (practical limit)", lam, 140, "", "5.8.3"))
    else:
        r_g = 0.3 * hmin
        kl = le / r_g
        if kl > 34:
            Ig = b * hmin ** 3 / 12
            EI = 0.4 * ctx.Ec * Ig / 1.6  # 6.6.4.4.4, βdns = 0.6
            Pc = math.pi ** 2 * EI / le ** 2
            M2min = N * (0.015 + 0.03 * hmin)
            delta = 1.0 / max(1 - N / (0.75 * Pc), 0.05)
            M = max(M, M2min) * max(delta, 1.0)
            trace.append(f"Slender: kℓu/r = {kl:.0f} > 34; δ = 1/(1 − Pu/0.75Pc) = {delta:.2f}, "
                         f"Mc = δ·max(M2, M2,min) = {M / 1e3:.1f} kNm [6.6.4.5].")
        else:
            trace.append(f"Slenderness neglected: kℓu/r = {kl:.0f} ≤ 34 [6.2.5.1].")
        slender_checks.append(chk("Slenderness kℓu/r ≤ 100", kl, 100, "", "6.2.5.1 / 6.2.6"))
    if ctx.code == "ACI318-19":
        phi = 0.65
        # 22.4.2: φPn,max = 0.80 φ [0.85 f'c (Ag − Ast) + fy Ast]
        Ast_N = max((N / (0.80 * phi) - 0.85 * fc * Ac) / (fy - 0.85 * fc), 0.0)
        cap = lambda Ast: 0.80 * phi * (0.85 * fc * (Ac - Ast) + fy * Ast)  # noqa: E731
        trace.append("φPn,max = 0.80·0.65·[0.85f'c(Ag − Ast) + fy·Ast] [22.4.2.1, Table 21.2.2]")
        clause = "22.4.2.1"
    elif ctx.code == "EN1992-1-1":
        fcd = ctx.cc.p("alpha_cc") * fc / ctx.cc.p("gamma_c")
        Ast_N = max((N - fcd * Ac) / (ctx.fyd - fcd), 0.0)
        cap = lambda Ast: fcd * (Ac - Ast) + ctx.fyd * Ast  # noqa: E731
        trace.append(f"NRd = fcd·Ac + fyd·As, fcd = αcc·fck/γc = {fcd / MPA:.1f} MPa [6.1, 3.1.6]")
        clause = "6.1 / 5.8.9"
    else:
        Ast_N = max((N - 0.4 * fc * Ac) / (0.75 * fy - 0.4 * fc), 0.0)  # Eq 38
        cap = lambda Ast: 0.4 * fc * (Ac - Ast) + 0.75 * fy * Ast  # noqa: E731
        trace.append("N = 0.4fcu·Ac + 0.75fy·Asc (short braced column, nominal eccentricity) [3.8.4.3 Eq 38]")
        clause = "3.8.4.3 Eq 38"
    # moment beyond the nominal eccentricity carried by the face steel (simplified)
    As_M = max(M - N * e_min, 0.0) / (ctx.fyd * lever) * 2
    As_min, As_max = ctx.limits("column", b, h, h - dp, N=N)
    req = max(Ast_N + As_M, As_min)
    best = None
    for bar in ctx.main:
        if bar.diameter < (0.012 if not ctx.astm else 0.0159) - 1e-6:
            continue
        n = max(4, math.ceil(req / bar.area))
        n += (-n) % 2
        s = ctx.s_min(bar.diameter)
        # bars on the b-faces (along b) and h-faces; distribute extra pairs to the longer faces
        nb = nh = 2
        extra = (n - 4) // 2
        for _ in range(extra):
            if (b - 2 * dp) / (nb - 1) >= (h - 2 * dp) / (nh - 1):
                nb += 1
            else:
                nh += 1
        fits = (b - 2 * (cov + lk0.diameter) - nb * bar.diameter) / max(nb - 1, 1) >= s and \
               (h - 2 * (cov + lk0.diameter) - nh * bar.diameter) / max(nh - 1, 1) >= s
        if not fits:
            continue
        key = (n * bar.area, n)
        if best is None or key < best[0]:
            best = (key, (n, bar, nb, nh))
    if best is None:
        ctx.warnings.append("Column steel does not fit in one layer; increase the section.")
        bar = ctx.main[-1]
        n = max(4, math.ceil(req / bar.area))
        n += (-n) % 2
        nb, nh = 2, n // 2
    else:
        n, bar, nb, nh = best[1]
    Asc = n * bar.area
    trace.append(f"Asc,req = {Ast_N / MM**2:.0f} (axial) + {As_M / MM**2:.0f} (moment) mm², "
                 f"As,min = {As_min / MM**2:.0f} mm² → {n} {bar.name} = {Asc / MM**2:.0f} mm².")
    checks = [chk("Axial load N ≤ capacity", N / 1e3, cap(Asc) / 1e3, "kN", clause),
              chk("Asc provided ≥ required", Asc / MM**2, req / MM**2, "mm²", "steel area", mode="ge"),
              chk("Asc ≤ As,max", Asc / MM**2, As_max / MM**2, "mm²", "max steel")]
    checks.extend(slender_checks)
    # links
    dl = max(bar.diameter / 4, ctx.links[0].diameter)
    lk = next((x for x in ctx.links if x.diameter >= dl - 1e-6), ctx.links[-1])
    if ctx.astm:
        lk = ctx.links[0] if bar.diameter <= 0.0323 else ctx.links[1]
        s = min(16 * bar.diameter, 48 * lk.diameter, hmin)
        sc = "25.7.2.1"
    elif ctx.code == "EN1992-1-1":
        s = min(20 * bar.diameter, hmin, 0.400)
        sc = "9.5.3(3)"
    else:
        s = 12 * bar.diameter
        sc = "3.12.7.1"
    s = _floor25(s)
    s_end = _floor25(0.6 * s) if ctx.code == "EN1992-1-1" else s
    trace.append(f"Links {lk.name} @ {s / MM:.0f} mm (max {sc})" +
                 (f", @ {s_end / MM:.0f} mm within {max(b, h) / MM:.0f} mm of beams/slabs and at laps (9.5.3(4))"
                  if s_end != s else "") + ".")
    # bars: lap above the floor unless top storey
    above = [c for c in m.cols if abs(c[1] - x) < m.tol and abs(c[2] - y) < m.tol and abs(c[3] - z1) < m.tol]
    lap = ctx.lap(bar.diameter)
    cov_t = cov + lk.diameter
    sch = Schedule(ctx, el.mark or el.id)
    if above:
        mk = sch.add(bar, n, "00", {"A": H + lap}, "Main bars, lap above floor")
        top_ext, bend = lap, 0.0
    else:
        bend = min(max(12 * bar.diameter, ctx.hook_ext(bar.diameter)), 0.5)
        mk = sch.add(bar, n, "11", {"A": H - cov_t, "B": bend}, "Main bars, bent into roof slab/beam")
        top_ext = -cov_t
    zone = max(b, h)
    n_e = math.ceil(zone / s_end) if s_end != s else 0
    nmid = max(math.ceil((H - 2 * zone * (s_end != s)) / s), 1)
    nl = nmid + 2 * n_e + 1
    mk_l = sch.add(lk, nl, "51", {"A": b - 2 * cov, "B": h - 2 * cov, "C": ctx.hook_ext(lk.diameter, True)},
                   "Closed links")
    extra_l = None
    if nb > 2 or nh > 2:
        extra_l = sch.add(lk, nl, "51", {"A": max((b - 2 * cov) / 2, 0.1), "B": h - 2 * cov,
                                         "C": ctx.hook_ext(lk.diameter, True)},
                          "Inner links restraining middle bars")
    lay = {"b": b, "h": h, "H": H, "cover": cov, "z0": z0, "z1": z1,
           "main": {"mark": mk, "n": n, "bar": bar.name, "dia": bar.diameter, "nb": nb, "nh": nh,
                    "top_ext": top_ext, "bend": bend, "lap": lap},
           "links": {"mark": mk_l, "bar": lk.name, "dia": lk.diameter, "s": s, "s_end": s_end, "zone": zone,
                     "inner": extra_l},
           "beam_depth": max((bmx[7] for bmx in m.beams if abs(bmx[1] - z1) < m.tol), default=0.0),
           "has_above": bool(above), "on_footing": not any(abs(c[1] - x) < m.tol and abs(c[2] - y) < m.tol and
                                                           abs(c[4] - z0) < m.tol for c in m.cols)}
    return _finish(ctx, el, "column", sch, checks, lay, forces={"N": N, "M": Mmax},
                   extra_notes=[f"Main bars lap {lap / MM:.0f} mm above floor level." if above else
                                "Top storey: main bars bent into the roof beam/slab.",
                                "Column starter bars are scheduled with the footing (ground storey)."
                                if lay["on_footing"] else "Bars lap with the column below."])


def design_slab(p, el, a: Analysis) -> dict[str, Any]:
    ctx = Ctx(p, el)
    m = a.model
    s = next((x for x in m.slabs if x[0].id == el.id), None)
    if s is None:
        raise ValueError("Only rectangular grid slab panels are designed")
    _, z, x0, x1, y0, y1, t = s
    lx_, ly_ = x1 - x0, y1 - y0
    lx, ly = min(lx_, ly_), max(lx_, ly_)
    short_is_x = lx_ <= ly_
    combos = _env_combos(p)
    qcase = {n: _panel_loads(p, m, n).get(el.id, 0.0) for n in p.load_cases}
    if combos:
        q = max(sum(f * qcase.get(k, 0.0) for k, f in c.factors.items()) for c in combos)
    else:
        q = sum(qcase.values())
    if q <= 0:
        raise ValueError("No area loads on this slab: apply loads on the Loads tab first")
    r = ly / lx
    if r > 2 or el.slab_type == "one_way":
        ax, ay = 1 / 8, 0.0
        kind = "one-way"
    else:  # BS 8110 3.5.3.3 Eq 13/14 (simply supported, corners free to lift)
        ax = r ** 4 / (8 * (1 + r ** 4))
        ay = r ** 2 / (8 * (1 + r ** 4))
        kind = "two-way"
    Mx, My = ax * q * lx * lx, ay * q * lx * lx
    cov = ctx.cover("slab", 0.012)
    trace = ctx.trace
    trace.append(f"Panel {lx_:.2f} × {ly_:.2f} m, thickness {t / MM:.0f} mm, cover {cov / MM:.0f} mm, "
                 f"ULS load n = {q / 1e3:.2f} kPa (from the governing combination).")
    trace.append(f"{kind.capitalize()} slab, ly/lx = {r:.2f}: αsx = {ax:.3f}, αsy = {ay:.3f} "
                 f"(simply supported coefficients, BS 8110 3.5.3.3 Eq 13/14) → Msx = {Mx / 1e3:.2f} kNm/m, "
                 f"Msy = {My / 1e3:.2f} kNm/m.")
    b = 1.0
    if ctx.code == "ACI318-19":
        smax_main, smax_dist = min(2 * t, 0.45), min(3 * t, 0.45)
        sref = "8.7.2.2 / 7.7.2.3"
    elif ctx.code == "EN1992-1-1":
        smax_main, smax_dist = min(2 * t, 0.25), min(3 * t, 0.40)
        sref = "9.3.1.1(3)"
    else:
        smax_main = smax_dist = min(3 * (t - cov - 0.006), 0.75)
        sref = "3.12.11.2.7"
    dias = [bb for bb in ctx.bars if 0.0095 - 1e-6 <= bb.diameter <= 0.0161]
    res = {}
    checks = []
    for dirn, M, layer in (("short", Mx, 0), ("long", My, 1)):
        dia0 = 0.010 if not ctx.astm else 0.0127
        d = t - cov - dia0 / 2 - layer * dia0
        As, _, txt = flexure(ctx, M, b, d, cov)
        As_min, As_max = ctx.limits("slab", b, t, d)
        req = max(As, As_min)
        smax = smax_main if dirn == "short" else smax_dist
        pick = None
        for bb in dias:
            sp = _floor25(min(bb.area / req, smax))
            if sp >= 0.125 or bb is dias[-1]:
                pick = (bb, sp)
                break
        bb, sp = pick
        prov = bb.area / sp
        res[dirn] = {"M": M, "d": d, "As": As, "req": req, "bar": bb, "s": sp, "prov": prov}
        trace.append(f"{dirn.capitalize()} span: d = {d / MM:.0f} mm. {txt}. As,req = {As / MM**2:.0f} mm²/m, "
                     f"As,min = {As_min / MM**2:.0f} mm²/m → {bb.name} @ {sp / MM:.0f} = {prov / MM**2:.0f} mm²/m.")
        checks.append(chk(f"As,{dirn} provided ≥ required", prov / MM**2, req / MM**2, "mm²/m", "steel area",
                          mode="ge"))
        checks.append(chk(f"Bar spacing ({dirn}) ≤ maximum", sp / MM, smax / MM, "mm", sref))
    V = q * lx / 2
    sh = shear(ctx, V, b, res["short"]["d"], res["short"]["prov"], member="slab")
    checks.append(chk("Shear V ≤ concrete capacity (no links)", V / 1e3, sh["cap"] / 1e3, "kN/m", "slab shear"))
    trace.append(f"Shear: V = n·lx/2 = {V / 1e3:.1f} kN/m. {sh['text']}.")
    # continuity from neighbouring panels across the short span
    def neighbour(side):
        for o in m.slabs:
            if o[0].id == el.id or abs(o[1] - z) > m.tol:
                continue
            if short_is_x and abs((o[3] if side else o[2]) - (x0 if side else x1)) < m.tol and \
                    o[4] < y1 - m.tol and o[5] > y0 + m.tol:
                return True
            if not short_is_x and abs((o[5] if side else o[4]) - (y0 if side else y1)) < m.tol and \
                    o[2] < x1 - m.tol and o[3] > x0 + m.tol:
                return True
        return False
    nc = neighbour(True) + neighbour(False)
    cont = ["slab_simple", "slab_end", "slab_internal"][nc]
    if ctx.code == "ACI318-19" and kind == "two-way":
        bw_ = 0.25
        checks.append(span_depth(ctx, ly - bw_, t - 0.03, b, (ly - bw_) / (lx - bw_), 0.0, "two_way"))
    else:
        checks.append(span_depth(ctx, lx, res["short"]["d"], b, res["short"]["As"], res["short"]["prov"],
                                 cont, Mx))
    trace.append(f"Deflection: span/depth check for a {['simply supported', 'end', 'interior'][nc]} panel "
                 f"(continuous on {nc} side(s) across the short span).")
    sch = Schedule(ctx, el.mark or el.id)
    lay = {"lx": lx_, "ly": ly_, "t": t, "cover": cov, "short_is_x": short_is_x, "kind": kind, "bars": {}}
    beam_w = 0.25
    for dirn in ("short", "long"):
        rr = res[dirn]
        along = lx if dirn == "short" else ly
        across = ly if dirn == "short" else lx
        L = along + 2 * (beam_w / 2 - cov)
        n = math.floor((across - 0.1) / rr["s"]) + 1
        mk = sch.add(rr["bar"], n, "00", {"A": L}, f"Bottom bars, {dirn} span (layer {'1' if dirn == 'short' else '2'})")
        lay["bars"][f"B_{dirn}"] = {"mark": mk, "bar": rr["bar"].name, "dia": rr["bar"].diameter, "s": rr["s"],
                                    "n": n, "L": L}
    # top edge bars over the supporting beams (nominal, 50 % of midspan steel, 0.2·lx into the panel)
    rr = res["short"]
    ts = _floor25(min(rr["s"] * 2, smax_dist))
    e = _r25(0.2 * lx)
    leg = max(t - 2 * cov, 0.05)
    for dirn, length in (("x", lx_), ("y", ly_)):
        n = 2 * (math.floor((length - 0.1) / ts) + 1)
        mk = sch.add(rr["bar"], n, "11", {"A": e + beam_w - cov, "B": leg}, f"Top edge bars along {dirn} edges",
                     note="nominal, 50 % of midspan steel")
        lay["bars"][f"T_{dirn}"] = {"mark": mk, "bar": rr["bar"].name, "dia": rr["bar"].diameter, "s": ts,
                                    "n": n, "e": e}
    return _finish(ctx, el, "slab", sch, checks, lay, forces={"q": q, "Mx": Mx, "My": My, "V": V},
                   extra_notes=["Bottom bars run onto the supporting beams to the far face less cover.",
                                f"Top edge bars extend {e / MM:.0f} mm (0.2 lx) into the panel and are hooked "
                                "down at the beam.",
                                "Moments use simply supported two-way coefficients (conservative for "
                                "continuous panels)."])


def design_footing(p, el, a: Analysis) -> dict[str, Any]:
    ctx = Ctx(p, el)
    m = a.model
    X, Y = p.xy(el.center)
    try:
        lx, ly = m.g.to_local(X, Y)
    except Exception:  # noqa: BLE001
        lx, ly = X, Y
    col = min((c for c in m.cols if abs(c[1] - lx) < m.tol and abs(c[2] - ly) < m.tol), key=lambda c: c[3],
              default=None)
    if col is None:
        raise ValueError("No column found on this footing")
    B, Lf, h = el.width, el.length, el.thickness
    cb, ch = col[5], col[6]
    combos = _env_combos(p)
    Nu = max((a.combine(c.factors).reactions.get(col[0].id, [0, 0, 0])[2] for c in combos), default=0.0)
    sls = _env_combos(p, ("SLS",))
    Ns = max((a.combine(c.factors).reactions.get(col[0].id, [0, 0, 0])[2] for c in sls), default=Nu / 1.45)
    if Nu <= 0:
        raise ValueError("No column reaction: apply loads on the Loads tab first")
    expo = (p.defaults.get("footing") or {}).get("exposure") or ctx.exposure
    cov = ctx.cover("footing", 0.016, expo)
    sw = ctx.gamma_c * B * Lf * h
    qs = (Ns + sw) / (B * Lf)
    qu = Nu / (B * Lf)
    trace = ctx.trace
    trace.append(f"Pad {Lf:.2f} × {B:.2f} × {h / MM:.0f} mm under column {col[0].mark or col[0].id} "
                 f"({cb / MM:.0f} × {ch / MM:.0f}), cover {cov / MM:.0f} mm ({expo}).")
    trace.append(f"Column reaction: ULS {Nu / 1e3:.0f} kN, SLS {Ns / 1e3:.0f} kN. Service bearing pressure "
                 f"(incl. self-weight) = {qs / 1e3:.0f} kPa: compare with the allowable bearing pressure of the soil.")
    checks = []
    sch = Schedule(ctx, el.mark or el.id)
    res = {}
    dia0 = 0.016 if not ctx.astm else 0.0159
    for dirn, span, width, c, layer in (("x", Lf, B, cb, 0), ("y", B, Lf, ch, 1)):
        a_ = (span - c) / 2
        M = qu * width * a_ * a_ / 2
        d = h - cov - dia0 / 2 - layer * dia0
        As, _, txt = flexure(ctx, M, width, d, cov)
        As_min, _ = ctx.limits("footing", width, h, d)
        req = max(As, As_min)
        n, bar, _, _ = select_bars(ctx, req, width - 2 * cov, n_min=4,
                                   dias=[x for x in ctx.main if x.diameter <= 0.0255])
        sp = (width - 2 * cov - bar.diameter) / max(n - 1, 1)
        if sp > 0.3:  # max spacing for bases
            n = math.ceil((width - 2 * cov) / 0.25) + 1
            sp = (width - 2 * cov - bar.diameter) / (n - 1)
        res[dirn] = {"M": M, "d": d, "As": As, "req": req, "n": n, "bar": bar, "s": sp}
        trace.append(f"Bending about the column face ({dirn}): M = qu·b·a²/2 = {M / 1e3:.1f} kNm, d = {d / MM:.0f} mm. "
                     f"{txt}. As,req = {req / MM**2:.0f} mm² → {n} {bar.name} @ {sp / MM:.0f} mm.")
        checks.append(chk(f"As,{dirn} provided ≥ required", n * bar.area / MM**2, req / MM**2, "mm²",
                          "steel area", mode="ge"))
        # beam shear at d (BS/ACI) or d (EC2) from the face
        xv = max(a_ - d, 0)
        V = qu * width * xv
        sh = shear(ctx, V, width, d, n * bar.area, member="slab")
        checks.append(chk(f"Beam shear ({dirn}) V ≤ concrete capacity", V / 1e3, sh["cap"] / 1e3, "kN",
                          "shear at d from the column face"))
    d = (res["x"]["d"] + res["y"]["d"]) / 2
    k = {"BS8110": 1.5, "EN1992-1-1": 2.0}.get(ctx.code, 0.5)
    u = 2 * (cb + ch) + (8 * k * d if ctx.code != "EN1992-1-1" else 2 * math.pi * k * d)
    Ain = (cb + 2 * k * d) * (ch + 2 * k * d) if ctx.code != "EN1992-1-1" else \
        cb * ch + 2 * (cb + ch) * k * d + math.pi * (k * d) ** 2
    Vp = max(Nu - qu * min(Ain, B * Lf), 0.0)
    if ctx.code == "ACI318-19":
        vcap = 0.75 * 0.33 * math.sqrt(ctx.fc / MPA) * MPA * u * d
        clause = "22.6.5.2 (b0 at d/2)"
    else:
        As_avg = (res["x"]["n"] * res["x"]["bar"].area / B + res["y"]["n"] * res["y"]["bar"].area / Lf) / 2
        sh = shear(ctx, 1.0, 1.0, d, As_avg, member="slab")
        vcap = sh["cap"] / d * u * d
        clause = "3.7.7 (perimeter at 1.5d)" if ctx.code == "BS8110" else "6.4.4 (control perimeter at 2d)"
    checks.append(chk("Punching shear at the critical perimeter", Vp / 1e3, vcap / 1e3, "kN", clause))
    trace.append(f"Punching: perimeter u = {u / MM:.0f} mm at {k:g}d, V = {Vp / 1e3:.0f} kN, capacity "
                 f"{vcap / 1e3:.0f} kN [{clause}].")
    lay = {"B": B, "L": Lf, "h": h, "cover": cov, "cb": cb, "ch": ch, "bars": {}}
    for dirn, span in (("x", Lf), ("y", B)):
        rr = res[dirn]
        leg = min(max(ctx.hook_ext(rr["bar"].diameter), 12 * rr["bar"].diameter), h - 2 * cov - 0.05)
        mk = sch.add(rr["bar"], rr["n"], "21", {"A": leg, "B": span - 2 * cov, "C": leg},
                     f"Bottom bars, {dirn}-direction, ends turned up")
        lay["bars"][dirn] = {"mark": mk, "bar": rr["bar"].name, "dia": rr["bar"].diameter, "n": rr["n"], "s": rr["s"],
                             "leg": leg}
    # starter bars for the column (match column design)
    try:
        cd = design_column(p, col[0], a)
        mn = cd["layout"]["main"]
        from .materials import bar as _bar
        sb = _bar(mn["bar"])
        foot = max(12 * sb.diameter, 0.3)
        vert = h - cov - 2 * res["x"]["bar"].diameter + mn["lap"] + 0.0
        top_lvl = p.z(el.top)
        gap = max(col[3] - top_lvl, 0.0)
        mk = sch.add(sb, mn["n"], "11", {"A": vert + gap, "B": foot}, "Column starter bars, foot on bottom mat")
        lay["bars"]["starter"] = {"mark": mk, "bar": sb.name, "dia": sb.diameter, "n": mn["n"], "lap": mn["lap"],
                                  "foot": foot, "nb": mn["nb"], "nh": mn["nh"]}
        lk = cd["layout"]["links"]
        nl = 3
        mk2 = sch.add(_bar(lk["bar"]), nl, "51", {"A": cb - 2 * 0.04, "B": ch - 2 * 0.04,
                                                  "C": ctx.hook_ext(lk["dia"], True)}, "Starter links in base")
        lay["bars"]["starter_links"] = {"mark": mk2, "n": nl, "bar": lk["bar"]}
    except ValueError:
        pass
    return _finish(ctx, el, "footing", sch, checks, lay, forces={"Nu": Nu, "Ns": Ns, "q_sls": qs},
                   extra_notes=["Check the service bearing pressure against the soil's allowable value.",
                                "Blinding 50–75 mm below the footing."])


def _finish(ctx: Ctx, el, kind, sch: Schedule, checks, layout, forces, extra_notes) -> dict[str, Any]:
    ok = all(c["ok"] for c in checks)
    refs = ctx.bend_refs()
    notes = [f"Design to {ctx.label}. Forces from the simplified frame analysis (ULS envelope).",
             f"Concrete {ctx.conc_name}; reinforcement {ctx.rebar_name}. All dimensions in mm unless noted.",
             f"Nominal cover {layout['cover'] / MM:.0f} mm to the outermost steel.",
             f"Bend radii: {refs['bend']}. Hooks: {refs['hook']}.",
             "Bars scheduled to BS 8666:2005 shape codes; lengths rounded up to 25 mm.",
             *extra_notes]
    return {"id": el.id, "mark": el.mark or el.id, "kind": kind, "code": ctx.code, "code_label": ctx.label,
            "concrete": ctx.conc_name, "rebar": ctx.rebar_name, "fc": ctx.fc / MPA, "fy": ctx.fy / MPA,
            "exposure": ctx.exposure, "status": "OK" if ok else "FAIL", "checks": checks,
            "schedule": sch.rows, "totals": sch.totals(), "layout": layout, "trace": ctx.trace,
            "notes": notes, "warnings": ctx.warnings, "forces": forces,
            "hooks": {"r_main": max((r["r"] for r in sch.rows if r["shape"] != "51"), default=0),
                      "r_link": max((r["r"] for r in sch.rows if r["shape"] == "51"), default=0)}}


DESIGNERS = {"beam": design_beam, "column": design_column, "slab": design_slab, "footing": design_footing}


def elements(p) -> list[dict[str, Any]]:
    """Elements that can be detailed, grouped for the picker."""
    out = []
    for e in p.elements.values():
        if e.kind in SUPPORTED:
            lvl = getattr(getattr(e, "level", None), "level", None) or getattr(getattr(e, "top", None), "level", None)
            out.append({"id": e.id, "mark": e.mark or e.id, "kind": e.kind, "level": lvl or ""})
    return out


def design(p, element_id: str, analysis: Analysis | None = None) -> dict[str, Any]:
    if element_id not in p.elements:
        raise ValueError(f"No element {element_id}")
    el = p.elements[element_id]
    fn = DESIGNERS.get(el.kind)
    if fn is None:
        raise ValueError(f"{el.kind.replace('_', ' ').capitalize()} detailing is not available yet; "
                         f"choose a beam, column, slab or footing")
    if not p.load_cases:
        raise ValueError("No loads yet: apply loads on the Loads tab first")
    out = fn(p, el, analysis or Analysis(p))
    info = getattr(p, "info", None)
    out["project"] = getattr(info, "name", "") or ""
    out["project_no"] = getattr(info, "number", "") or ""
    out["designer"] = getattr(info, "designer", "") or ""
    out["checker"] = getattr(info, "checker", "") or ""
    return out
