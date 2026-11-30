"""Simplified structural analysis of a regular RC frame (until the FEM solver).

Gravity
    Slab area loads go to the beams around each panel by 45° yield lines
    (triangles on the short sides, trapezoids on the long sides). Each beam
    line along a grid line is analysed as a continuous beam on knife-edge
    supports at the columns (slope-deflection method), with a
    moment-equivalent UDL for bending and deflection and a load-equivalent
    UDL for shear and reactions. Beam reactions and self-weights accumulate
    down the columns to the foundations.
Wind
    Portal method: storey shear shared equally by the frames in the wind
    direction; interior columns take twice the shear of exterior columns,
    points of contraflexure at mid-height of columns and mid-span of beams.

Linear-elastic: combinations are sums of factored load-case results. All
values SI (N, N·m, m). Torsion is not computed by this method.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any

from .model.loads import AreaLoad, LoadCategory, PointLoad

N_ST = 21  # stations per beam span


@dataclass
class CaseResult:
    beams: dict[str, dict[str, list[float]]] = field(default_factory=dict)  # M, V, d at stations
    columns: dict[str, dict[str, float]] = field(default_factory=dict)  # N_top, N_bot, Vx, Vy, Mx_t, Mx_b, My_t, My_b
    reactions: dict[str, list[float]] = field(default_factory=dict)  # column id -> Fx, Fy, Fz, Mx, My
    beam_w: dict[str, float] = field(default_factory=dict)  # moment-equivalent UDL on each beam (N/m)


def _solve(a: list[list[float]], b: list[float]) -> list[float]:
    n = len(b)
    m = [row[:] + [b[i]] for i, row in enumerate(a)]
    for c in range(n):
        piv = max(range(c, n), key=lambda r: abs(m[r][c]))
        m[c], m[piv] = m[piv], m[c]
        if abs(m[c][c]) < 1e-30:
            continue
        for r in range(c + 1, n):
            f = m[r][c] / m[c][c]
            if f:
                for k in range(c, n + 1):
                    m[r][k] -= f * m[c][k]
    x = [0.0] * n
    for r in range(n - 1, -1, -1):
        s = m[r][n] - sum(m[r][k] * x[k] for k in range(r + 1, n))
        x[r] = s / m[r][r] if abs(m[r][r]) > 1e-30 else 0.0
    return x


def continuous_beam(spans: list[float], wM: list[float], wV: list[float], EI: float) -> list[dict[str, list[float]]]:
    """Continuous beam on pinned supports. Returns per span: x, M (sagging +), V, d (down +), R (left, right)."""
    n = len(spans)

    def end_moments(w):
        # slope-deflection: unknown rotations at the n+1 supports, pinned outer ends
        k = [2 * EI / L for L in spans]
        A = [[0.0] * (n + 1) for _ in range(n + 1)]
        B = [0.0] * (n + 1)
        for i, L in enumerate(spans):
            fem = w[i] * L * L / 12
            # M_ab = k(2θa + θb) − fem ; M_ba = k(θa + 2θb) + fem
            A[i][i] += 2 * k[i]
            A[i][i + 1] += k[i]
            B[i] -= -fem
            A[i + 1][i] += k[i]
            A[i + 1][i + 1] += 2 * k[i]
            B[i + 1] -= fem
        th = _solve(A, B)
        return [(k[i] * (2 * th[i] + th[i + 1]) - w[i] * L * L / 12,
                 k[i] * (th[i] + 2 * th[i + 1]) + w[i] * L * L / 12) for i, L in enumerate(spans)]

    emM, emV = end_moments(wM), end_moments(wV)
    out = []
    for i, L in enumerate(spans):
        xs = [L * j / (N_ST - 1) for j in range(N_ST)]
        mab, mba = emM[i]
        M = [mab * (1 - x / L) - mba * (x / L) + wM[i] * x * (L - x) / 2 for x in xs]
        vab, vba = emV[i]
        V = [(-vab - vba) / L + wV[i] * (L / 2 - x) for x in xs]
        # deflection: v" = M/EI (v up, sagging +), v(0) = v(L) = 0
        th, v = [0.0], [0.0]
        for j in range(1, N_ST):
            dx = xs[j] - xs[j - 1]
            th.append(th[-1] + (M[j] + M[j - 1]) / 2 * dx / EI)
            v.append(v[-1] + (th[j] + th[j - 1]) / 2 * dx)
        d = [-(v[j] - v[-1] * xs[j] / L) for j in range(N_ST)]
        out.append({"x": xs, "M": M, "V": V, "d": d, "R": [V[0], -V[-1]]})
    return out


def _E(p, el) -> float:
    try:
        mat = p.materials.concretes[el.concrete]
        tr = p.concrete_code(el).concrete_properties(mat.fc)
        for sym in ("Ecm", "Ec"):
            try:
                return tr.value(sym)
            except KeyError:
                continue
    except Exception:  # noqa: BLE001 - fall back to a typical modulus
        pass
    return 30e9


def _gamma_c(p) -> float:
    ls = p.defaults.get("load_setup") or {}
    try:
        return float(ls.get("gamma_c")) * 1000
    except (TypeError, ValueError):
        return 24_000.0 if p.code_set.concrete == "BS8110" else 25_000.0


class FrameModel:
    """Topology of a grid-aligned frame: beam lines, column stacks, panels."""

    def __init__(self, p):
        self.p = p
        g = p.grid
        self.g = g
        self.levels = list(p.levels.values())
        self.tol = 0.01
        self.cols = []  # (el, x, y, z0, z1, b, h)
        for e in p.by_kind("column"):
            try:
                x, y = g.to_local(*p.xy(e.base))
                sec = p.sections[e.section]
                self.cols.append((e, x, y, p.z(e.bottom), p.z(e.top), sec.width, sec.depth))
            except (KeyError, ValueError, AttributeError):
                continue
        self.beams = []  # (el, level z, axis, fixed coord, a, b, bw, bh)
        for e in p.by_kind("beam"):
            try:
                x0, y0 = g.to_local(*p.xy(e.start))
                x1, y1 = g.to_local(*p.xy(e.end))
                sec = p.sections[e.section]
            except (KeyError, ValueError, AttributeError):
                continue
            z = p.z(e.level)
            if abs(y0 - y1) < self.tol:
                self.beams.append((e, z, "x", y0, min(x0, x1), max(x0, x1), sec.width, sec.depth))
            elif abs(x0 - x1) < self.tol:
                self.beams.append((e, z, "y", x0, min(y0, y1), max(y0, y1), sec.width, sec.depth))
        self.slabs = []  # (el, z, x0, x1, y0, y1, t)
        for e in p.by_kind("slab"):
            try:
                pts = [g.to_local(*p.xy(q)) for q in e.boundary]
            except (KeyError, ValueError, AttributeError):
                continue
            xs, ys = [q[0] for q in pts], [q[1] for q in pts]
            if len(pts) == 4:
                self.slabs.append((e, p.z(e.level), min(xs), max(xs), min(ys), max(ys), e.thickness))

    def has_column(self, x, y, z) -> bool:
        return any(abs(c[1] - x) < self.tol and abs(c[2] - y) < self.tol and
                   (abs(c[4] - z) < self.tol or abs(c[3] - z) < self.tol) for c in self.cols)

    def beam_lines(self):
        lines: dict[tuple, list] = {}
        for bm in self.beams:
            lines.setdefault((round(bm[1], 3), bm[2], round(bm[3], 3)), []).append(bm)
        out = []
        for key, items in lines.items():
            items.sort(key=lambda t: t[4])
            # split the line where beams are not contiguous
            run = [items[0]]
            for bm in items[1:]:
                if abs(bm[4] - run[-1][5]) < self.tol:
                    run.append(bm)
                else:
                    out.append((key, run))
                    run = [bm]
            out.append((key, run))
        return out


def _panel_loads(p, model: FrameModel, case: str) -> dict[str, float]:
    """Area load (Pa) on each slab for one load case."""
    q: dict[str, float] = {}
    for ld in p.loads:
        if ld.case != case or not isinstance(ld, AreaLoad) or ld.direction not in ("-Z", "z", "-z"):
            continue
        for s in model.slabs:
            el = s[0]
            if ld.element == el.id or (ld.element is None and ld.level is not None
                                       and abs(p.levels[ld.level].elevation - s[1]) < model.tol):
                q[el.id] = q.get(el.id, 0.0) + ld.pressure
    return q


def _beam_udl(model: FrameModel, bm, q: dict[str, float]) -> tuple[float, float]:
    """(moment-equivalent, load-equivalent) UDL on a beam from adjacent slab panels."""
    el, z, axis, c, a, b, bw, bh = bm
    L = b - a
    wM = wV = 0.0
    for s in model.slabs:
        sel, sz, x0, x1, y0, y1, t = s
        qq = q.get(sel.id, 0.0)
        if not qq or abs(sz - z) > model.tol:
            continue
        if axis == "x":
            on_edge = (abs(y0 - c) < model.tol or abs(y1 - c) < model.tol) and x0 - model.tol <= a and b <= x1 + model.tol
            along, across = x1 - x0, y1 - y0
        else:
            on_edge = (abs(x0 - c) < model.tol or abs(x1 - c) < model.tol) and y0 - model.tol <= a and b <= y1 + model.tol
            along, across = y1 - y0, x1 - x0
        if not on_edge or abs(along - L) > model.tol:
            continue
        sh, lo = min(along, across), max(along, across)
        if along <= across + 1e-9:  # beam on a short side: triangle
            wM += qq * sh / 3
            wV += qq * sh / 4
        else:  # long side: trapezoid
            wM += qq * sh / 2 * (1 - sh * sh / (3 * lo * lo))
            wV += qq * (sh * lo / 2 - sh * sh / 4) / lo
    return wM, wV


def analyse_case(p, model: FrameModel, case) -> CaseResult:
    r = CaseResult()
    cat = case.category
    gc = _gamma_c(p)
    if cat.is_lateral:
        if cat == LoadCategory.WIND:
            _portal(p, model, case, r)
        return r
    q = _panel_loads(p, model, case.name)
    is_dead = cat == LoadCategory.DEAD
    node_load: dict[tuple, float] = {}
    for key, run in model.beam_lines():
        z, axis, c = key
        spans, wM, wV = [], [], []
        for bm in run:
            m_, v_ = _beam_udl(model, bm, q)
            if is_dead:  # downstand self-weight below the slab
                t = max((s[6] for s in model.slabs if abs(s[1] - bm[1]) < model.tol), default=0.0)
                sw = gc * bm[6] * max(bm[7] - t, 0.0)
                m_ += sw
                v_ += sw
            spans.append(bm[5] - bm[4])
            wM.append(m_)
            wV.append(v_)
        if not any(wM) and not any(wV):
            continue
        EI = _E(p, run[0][0]) * run[0][6] * run[0][7] ** 3 / 12
        res = continuous_beam(spans, wM, wV, EI)
        for bm, rs, w in zip(run, res, wM):
            r.beams[bm[0].id] = {"M": rs["M"], "V": rs["V"], "d": rs["d"]}
            r.beam_w[bm[0].id] = w
            for pos, R in ((bm[4], rs["R"][0]), (bm[5], rs["R"][1])):
                xy = (pos, c) if axis == "x" else (c, pos)
                k = (round(xy[0], 3), round(xy[1], 3), round(z, 3))
                node_load[k] = node_load.get(k, 0.0) + R
    # columns: accumulate from the top down
    stacks: dict[tuple, list] = {}
    for col in model.cols:
        stacks.setdefault((round(col[1], 3), round(col[2], 3)), []).append(col)
    for (x, y), cols in stacks.items():
        cols.sort(key=lambda c: -c[4])
        N = 0.0
        for col in cols:
            el, _, _, z0, z1, b, h = col
            N += node_load.get((x, y, round(z1, 3)), 0.0)
            top = N
            if is_dead:
                N += gc * b * h * (z1 - z0)
            r.columns[el.id] = {"N_top": top, "N_bot": N, "Vx": 0.0, "Vy": 0.0,
                                "Mx_t": 0.0, "Mx_b": 0.0, "My_t": 0.0, "My_b": 0.0}
        r.reactions[cols[-1][0].id] = [0.0, 0.0, N, 0.0, 0.0]
    return r


def _portal(p, model: FrameModel, case, r: CaseResult) -> None:
    forces = [ld for ld in p.loads if ld.case == case.name and isinstance(ld, PointLoad) and ld.position]
    if not forces or not model.cols:
        return
    zs = sorted({round(c[4], 3) for c in model.cols})
    for d, comp in (("x", 0), ("y", 1)):
        F = {z: 0.0 for z in zs}
        for ld in forces:
            fz = min(zs, key=lambda z: abs(z - ld.position[2]))
            F[fz] += ld.force[comp]
        if not any(F.values()):
            continue
        # frames along the wind: columns sharing the cross coordinate
        cross = 2 if d == "x" else 1
        along = 1 if d == "x" else 2
        frames: dict[float, list] = {}
        for col in model.cols:
            frames.setdefault(round(col[cross], 3), []).append(col)
        nf = len(frames)
        for top_z in zs:
            Vs = sum(F[z] for z in zs if z >= top_z - 1e-6)  # storey shear in the storey below top_z
            for fc, cols in frames.items():
                storey = sorted([c for c in cols if abs(c[4] - top_z) < model.tol], key=lambda c: c[along])
                n = len(storey)
                if n < 2:
                    continue
                Vf = Vs / nf
                for i, col in enumerate(storey):
                    el, h = col[0], col[4] - col[3]
                    Vc = Vf / (2 * (n - 1)) * (1 if i in (0, n - 1) else 2)
                    res = r.columns.setdefault(el.id, {"N_top": 0.0, "N_bot": 0.0, "Vx": 0.0, "Vy": 0.0,
                                                        "Mx_t": 0.0, "Mx_b": 0.0, "My_t": 0.0, "My_b": 0.0})
                    res["V" + d] += Vc
                    mk = "My" if d == "x" else "Mx"
                    res[mk + "_t"] += Vc * h / 2
                    res[mk + "_b"] -= Vc * h / 2
        # beam moments from joint equilibrium, then column axial forces from beam shears
        for fc, cols in frames.items():
            for z in zs:
                at = sorted({round(c[along], 3) for c in cols if abs(c[4] - z) < model.tol})
                beams = [bm for bm in model.beams if bm[2] == d and abs(bm[3] - fc) < model.tol and abs(bm[1] - z) < model.tol]
                if len(at) < 2 or not beams:
                    continue
                below = {round(c[along], 3): c for c in cols if abs(c[4] - z) < model.tol}
                above = {round(c[along], 3): c for c in cols if abs(c[3] - z) < model.tol}

                def jm(pos):
                    m = 0.0
                    if pos in below:
                        m += abs(r.columns.get(below[pos][0].id, {}).get(("My" if d == "x" else "Mx") + "_t", 0.0))
                    if pos in above:
                        m += abs(r.columns.get(above[pos][0].id, {}).get(("My" if d == "x" else "Mx") + "_b", 0.0))
                    return m

                for bm in beams:
                    a, b = round(bm[4], 3), round(bm[5], 3)
                    na = 1 if a in (at[0], at[-1]) else 2
                    nb = 1 if b in (at[0], at[-1]) else 2
                    M = (jm(a) / na + jm(b) / nb) / 2 * (1 if Vs_sign(F) > 0 else -1)
                    L = bm[5] - bm[4]
                    xs = [L * j / (N_ST - 1) for j in range(N_ST)]
                    r.beams[bm[0].id] = {"M": [M * (1 - 2 * x / L) for x in xs], "V": [-2 * M / L] * N_ST,
                                         "d": [0.0] * N_ST}
                    Vb = 2 * M / L
                    for pos, sgn in ((a, -1), (b, 1)):
                        for c in cols:
                            if abs(c[along] - pos) < model.tol and c[4] <= z + model.tol:
                                res = r.columns[c[0].id]
                                res["N_top"] += sgn * Vb if abs(c[4] - z) > model.tol else sgn * Vb
                                res["N_bot"] += sgn * Vb
        for col in model.cols:
            if abs(col[3] - min(c[3] for c in model.cols)) < model.tol and col[0].id in r.columns:
                res = r.columns[col[0].id]
                rx = r.reactions.setdefault(col[0].id, [0.0, 0.0, 0.0, 0.0, 0.0])
                rx[2] = res["N_bot"]
                rx[0], rx[1] = -res["Vx"], -res["Vy"]
                rx[3], rx[4] = -res["Mx_b"], -res["My_b"]


def Vs_sign(F: dict) -> float:
    return sum(F.values())


class Analysis:
    def __init__(self, p):
        self.p = p
        self.model = FrameModel(p)
        self.cases = {name: analyse_case(p, self.model, c) for name, c in p.load_cases.items()}

    def combine(self, factors: dict[str, float]) -> CaseResult:
        out = CaseResult()
        for case, f in factors.items():
            r = self.cases.get(case)
            if r is None or not f:
                continue
            for bid, d in r.beams.items():
                tgt = out.beams.setdefault(bid, {k: [0.0] * N_ST for k in ("M", "V", "d")})
                for k in ("M", "V", "d"):
                    tgt[k] = [a + f * b for a, b in zip(tgt[k], d[k])]
            for bid, w in r.beam_w.items():
                out.beam_w[bid] = out.beam_w.get(bid, 0.0) + f * w
            for cid, d in r.columns.items():
                tgt = out.columns.setdefault(cid, {k: 0.0 for k in d})
                for k, v in d.items():
                    tgt[k] += f * v
            for cid, v in r.reactions.items():
                tgt = out.reactions.setdefault(cid, [0.0] * 5)
                for i in range(5):
                    tgt[i] += f * v[i]
        return out

    def result(self, name: str) -> CaseResult:
        if name in self.cases:
            return self.cases[name]
        for c in self.p.combinations:
            if c.name == name:
                return self.combine(c.factors)
        raise KeyError(f"No load case or combination named {name}")

    def envelope(self, limit_states=("ULS",)) -> dict[str, Any]:
        """Max/min of each quantity over the combinations of the given limit states."""
        key = tuple(limit_states)
        cache = self.__dict__.setdefault("_env_cache", {})
        if key in cache:
            return cache[key]
        cache[key] = self._envelope(limit_states)
        return cache[key]

    def _envelope(self, limit_states) -> dict[str, Any]:
        beams: dict[str, dict[str, list[float]]] = {}
        cols: dict[str, dict[str, float]] = {}
        combos = [c for c in self.p.combinations if c.limit_state.value in limit_states]
        if not combos:  # no combinations yet: unfactored sum of all gravity cases
            combos = []
        for c in combos:
            r = self.combine(c.factors)
            for bid, d in r.beams.items():
                e = beams.setdefault(bid, {"Mmax": [-math.inf] * N_ST, "Mmin": [math.inf] * N_ST,
                                           "Vabs": [0.0] * N_ST})
                e["Mmax"] = [max(a, b) for a, b in zip(e["Mmax"], d["M"])]
                e["Mmin"] = [min(a, b) for a, b in zip(e["Mmin"], d["M"])]
                e["Vabs"] = [max(a, abs(b)) for a, b in zip(e["Vabs"], d["V"])]
            for cid, d in r.columns.items():
                e = cols.setdefault(cid, {"N": 0.0, "M": 0.0})
                e["N"] = max(e["N"], d["N_bot"], d["N_top"])
                e["M"] = max(e["M"], abs(d["Mx_t"]), abs(d["Mx_b"]), abs(d["My_t"]), abs(d["My_b"]))
        return {"beams": beams, "columns": cols, "combinations": len(combos)}
