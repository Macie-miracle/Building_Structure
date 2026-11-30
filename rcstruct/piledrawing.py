"""A1 pile foundation sheet: setting-out plan, soil section, cap reinforcement, cage and connection details,
pile schedule and bar bending schedule, all drawn from one :func:`rcstruct.piles.design` result.

Every bar label uses the marks of the schedule in ``result["bbs"]``, so drawings and quantities agree.
Identical cages share one detail that lists the pile IDs it applies to.
"""

from __future__ import annotations

import math

from .drawing import Sheet, View, bar_r, frame, notes_block, pick_scale, schedule_table

A1 = (841.0, 594.0)
SOIL_FILL = {"fill": "#f3efe6", "clay": "#e9dfcf", "silt": "#efe6d2", "sand": "#f7efd2", "gravel": "#ece4c8",
             "rock": "#dcdcdc", "peat": "#d9cfbf"}
CHAIN = "6 1.5 1.5 1.5"


# ---------------------------------------------------------------------------
# small helpers
# ---------------------------------------------------------------------------
def _lvl(z: float) -> str:
    return f"{'+' if z >= 0 else '−'}{abs(z):.3f}"


def _rot(pts, ang_deg, cx, cy):
    a = math.radians(ang_deg)
    c, s = math.cos(a), math.sin(a)
    return [(cx + x * c - y * s, cy + x * s + y * c) for x, y in pts]


def pile_shape(sh: Sheet, v: View, x: float, y: float, geo: dict, layer="CONC", dash=None, fill=None,
               rotation: float = 0.0):
    """Pile outline in plan at world (x, y)."""
    shape, dims = geo["shape"], geo["dims"]
    if shape in ("circular", "hollow_circular"):
        D = dims.get("D", geo["w"])
        pts = [v.P(x + D / 2 * math.cos(t * math.pi / 18), y + D / 2 * math.sin(t * math.pi / 18)) for t in range(36)]
        sh.poly(pts, layer, True, fill, dash)
        if shape == "hollow_circular":
            d = D - 2 * dims.get("t", 0.1)
            pts = [v.P(x + d / 2 * math.cos(t * math.pi / 18), y + d / 2 * math.sin(t * math.pi / 18))
                   for t in range(36)]
            sh.poly(pts, layer, True, "#fff" if fill else None, dash)
        return
    b = dims.get("b", geo["w"])
    h = dims.get("h", b)
    ang = dims.get("angle", 0.0) + rotation
    corners = _rot([(-b / 2, -h / 2), (b / 2, -h / 2), (b / 2, h / 2), (-b / 2, h / 2)], ang, x, y)
    sh.poly([v.P(*c) for c in corners], layer, True, fill, dash)
    if shape == "steel":  # H-pile web and flanges
        tf = 0.12 * h
        for sgn in (-1, 1):
            a_, b_ = _rot([(-b / 2, sgn * (h / 2 - tf)), (b / 2, sgn * (h / 2 - tf))], ang, x, y)
            sh.line(*v.P(*a_), *v.P(*b_), layer, dash=dash)


def cut_line(sh: Sheet, x1, y1, x2, y2, label: str, look=(0, -1)):
    """Section cut: chain line with heavy ends, arrows pointing in the viewing direction and labels."""
    sh.line(x1, y1, x2, y2, "CENTRE", dash=CHAIN)
    dx, dy = x2 - x1, y2 - y1
    L = math.hypot(dx, dy) or 1
    ux, uy = dx / L, dy / L
    for (px, py), sgn in (((x1, y1), 1), ((x2, y2), -1)):
        sh.line(px, py, px + ux * 5 * sgn, py + uy * 5 * sgn, "CUT", w=0.7)
        ax, ay = px + look[0] * 4, py + look[1] * 4
        sh.line(px, py, ax, ay, "CUT", w=0.35)
        sh.poly([(ax, ay), (ax - look[1] * 1 - look[0] * 1.6, ay + look[0] * 1 - look[1] * 1.6),
                 (ax + look[1] * 1 - look[0] * 1.6, ay - look[0] * 1 - look[1] * 1.6)], "CUT", True, "#000")
        sh.text(px - ux * 3.2 * sgn, py - uy * 3.2 * sgn + 1.2, label, 3.2, anchor="middle", bold=True)


def level_mark(sh: Sheet, x, y, text, side="right"):
    sh.poly([(x, y), (x - 1.4, y - 2.2), (x + 1.4, y - 2.2)], "DIM", True)
    sh.line(x - 3, y, x + 3, y, "DIM")
    sh.text(x + (2.5 if side == "right" else -2.5), y - 0.8, text, 1.9, anchor="start" if side == "right" else "end")


def table(sh: Sheet, x, y, w, title, cols, rows, rh=4.4, h=1.85):
    sh.text(x, y + 3, title, 2.8, bold=True)
    top = y + 5.5
    hh = 6.5
    tot = hh + rh * len(rows)
    sh.rect(x, top, w, tot, "TABLE", lw=0.3)
    widths = [c[1] for c in cols]
    scale = w / sum(widths)
    cx = x
    xs = []
    for i, (name, cw) in enumerate(cols):
        cw *= scale
        xs.append((cx, cw))
        if i:
            sh.line(cx, top, cx, top + tot, "TABLE")
        for j, part in enumerate(name.split("\n")):
            sh.text(cx + cw / 2, top + 2.7 + j * 2.5, part, 1.75, anchor="middle", bold=True)
        cx += cw
    sh.line(x, top + hh, x + w, top + hh, "TABLE", w=0.3)
    for r_i, r in enumerate(rows):
        ry = top + hh + rh * r_i
        if r_i:
            sh.line(x, ry, x + w, ry, "TABLE", w=0.1)
        for (cx, cw), val in zip(xs, r):
            sh.text(cx + cw / 2, ry + rh * 0.72, str(val), h, anchor="middle")
    return top + tot


# ---------------------------------------------------------------------------
# views
# ---------------------------------------------------------------------------
def _rows(piles):
    ys = sorted({round(q["y"], 3) for q in piles})
    xs = sorted({round(q["x"], 3) for q in piles})
    return xs, ys


def setting_out_plan(sh: Sheet, r: dict, box):
    x0, y0, x1, y1 = box
    lay, sup, geo = r["layout"], r["support"], r["pile"]["geo"]
    Lc, Bc, piles = lay["Lc"], lay["Bc"], lay["piles"]
    sc = pick_scale(max(Lc, Bc) + 1.6, min(x1 - x0, y1 - y0 - 12) - 26, 20)
    v = View((x0 + x1) / 2 - 6, (y0 + y1) / 2 + 2, sc)
    sh.title(x0, y0 + 4, f"SETTING-OUT PLAN – {r['foundation_id']}", sc)
    ext = 0.6
    gx, gy = (sup.get("grid") or "/").split("/")[:2] if "/" in (sup.get("grid") or "") else ("", "")
    sh.line(v.X(0), v.Y(-Bc / 2 - ext), v.X(0), v.Y(Bc / 2 + ext), "CENTRE", dash=CHAIN)
    sh.line(v.X(-Lc / 2 - ext), v.Y(0), v.X(Lc / 2 + ext), v.Y(0), "CENTRE", dash=CHAIN)
    for lab, (cx, cy) in ((gx, v.P(0, Bc / 2 + ext)), (gy, v.P(-Lc / 2 - ext, 0))):
        if lab:
            off = (0, -3.2) if lab == gx else (-3.2, 0)
            sh.circle(cx + off[0], cy + off[1], 3.0, "DIM", fill=False)
            sh.text(cx + off[0], cy + off[1] + 1.1, lab, 2.8, anchor="middle", bold=True)
    sh.rect(v.X(-Lc / 2), v.Y(Bc / 2), v.L(Lc), v.L(Bc), "CONC", lw=0.5)
    sh.rect(v.X(-sup["b"] / 2), v.Y(sup["h"] / 2), v.L(sup["b"]), v.L(sup["h"]), "CONC", fill="#cfcfcf")
    for q in piles:
        pile_shape(sh, v, q["x"], q["y"], geo, "CONC", fill="#fff", rotation=lay.get("rotation", 0.0))
        cx, cy = v.P(q["x"], q["y"])
        sh.line(cx - 1.8, cy, cx + 1.8, cy, "CENTRE")
        sh.line(cx, cy - 1.8, cx, cy + 1.8, "CENTRE")
        sh.text(cx + v.L(geo["w"]) * 0.36 + 0.6, cy - v.L(geo["w"]) * 0.36 - 0.6, q["id"], 2.4, bold=True)
    xs, ys = _rows(piles)
    # dimension chains: edge – centres – edge, then overall
    chain = [-Lc / 2] + xs + [Lc / 2]
    for a, b in zip(chain, chain[1:]):
        if b - a > 1e-3:
            sh.dim(v.X(a), v.Y(-Bc / 2), v.X(b), v.Y(-Bc / 2), -6, f"{(b - a) * 1000:.0f}", h=1.8)
    sh.dim(v.X(-Lc / 2), v.Y(-Bc / 2), v.X(Lc / 2), v.Y(-Bc / 2), -12, f"{Lc * 1000:.0f}", h=1.9)
    chain = [-Bc / 2] + ys + [Bc / 2]
    for a, b in zip(chain, chain[1:]):
        if b - a > 1e-3:
            sh.dim(v.X(Lc / 2), v.Y(a), v.X(Lc / 2), v.Y(b), -6, f"{(b - a) * 1000:.0f}", h=1.8)
    sh.dim(v.X(Lc / 2), v.Y(-Bc / 2), v.X(Lc / 2), v.Y(Bc / 2), -12, f"{Bc * 1000:.0f}", h=1.9)
    # sections: A-A along x through the top row, B-B along y through the right column
    ya, xb = ys[-1], xs[-1]
    cut_line(sh, v.X(-Lc / 2 - ext - 0.3), v.Y(ya), v.X(Lc / 2 + ext + 0.3), v.Y(ya), "A", look=(0, 1))
    cut_line(sh, v.X(xb), v.Y(Bc / 2 + ext + 0.3), v.X(xb), v.Y(-Bc / 2 - ext - 0.3), "B", look=(-1, 0))
    sh.text(x0, y1 - 6, f"Pile centres from the centre of column {sup['mark']}"
            + (f" (grid {sup['grid']})" if sup.get("grid") else "") + f". Edge distance to pile face ≥ "
            f"{lay['edge'] * 1000:.0f} mm." + (f" Spacing {lay['spacing'] * 1000:.0f} mm." if len(piles) > 1 else ""), 1.9)
    sh.text(x0, y1 - 2.5, f"{len(piles)} No. {geo['label']} {r['pile']['installation']} piles, cap "
            f"{Lc * 1000:.0f} × {Bc * 1000:.0f} × {lay['h'] * 1000:.0f} mm.", 1.9)
    return sc, ya, xb


def soil_section(sh: Sheet, r: dict, box, ya: float):
    """Section A-A along x through the pile row at y = ya: cap, piles to the toe, soil layers, groundwater."""
    x0, y0, x1, y1 = box
    lay, pl, soil, sup, geo = r["layout"], r["pile"], r["soil"], r["support"], r["pile"]["geo"]
    Lc = lay["Lc"]
    gl, inv = soil["ground_level"], soil["investigation_depth"]
    z_top = lay["cap_top"] + 1.0
    z_bot = min(pl["toe_el"] - 1.5, gl - inv - 0.5)
    xa = Lc / 2 + 1.2
    avail_w = x1 - x0 - 75
    sc = pick_scale(max(2 * xa, (z_top - z_bot) * avail_w / (y1 - y0 - 30)), avail_w, 50)
    v = View(x0 + 8 + avail_w / 2, y0 + 16, sc, 0.0, z_top)
    sh.title(x0, y0 + 4, "SECTION A-A – PILES AND SOIL", sc)
    # soil layers
    for i, L_ in enumerate(soil["layers"]):
        zt, zb = L_["top_el"], max(L_["bottom_el"], z_bot)
        if zt <= z_bot:
            break
        sh.rect(v.X(-xa), v.Y(zt), v.L(2 * xa), v.L(zt - zb), "SOIL", fill=SOIL_FILL.get(L_["type"], "#f2f2f2"))
        parts = [L_["name"]]
        if L_.get("cu"):
            parts.append(f"cu {L_['cu']:.0f} kPa")
        if L_.get("phi"):
            parts.append(f"φ' {L_['phi']:.0f}°")
        if L_.get("spt_n"):
            parts.append(f"N {L_['spt_n']:.0f}")
        if L_.get("ucs"):
            parts.append(f"qu {L_['ucs']:.1f} MPa")
        ym = v.Y((zt + zb) / 2)
        sh.text(v.X(xa) + 2, ym - 0.6, parts[0][:26], 1.9, bold=True)
        sh.text(v.X(xa) + 2, ym + 2.0, ", ".join(parts[1:])[:34], 1.7)
        if L_.get("nsf"):
            sh.text(v.X(xa) + 2, ym + 4.4, "negative skin friction", 1.6)
        if abs(zt - gl) > 1e-3:
            sh.text(v.X(-xa) - 1, v.Y(zt) + 0.7, _lvl(zt), 1.7, anchor="end")
    last = soil["layers"][-1]["bottom_el"] if soil["layers"] else z_bot
    if last > z_bot:
        sh.text(v.X(-xa) - 1, v.Y(last) + 0.7, _lvl(last), 1.7, anchor="end")
    sh.line(v.X(-xa - 0.3), v.Y(gl), v.X(xa + 0.3), v.Y(gl), "CONC", w=0.6)
    sh.text(v.X(-xa), v.Y(gl) - 1.5, f"GL {_lvl(gl)}", 2.0, bold=True)
    if soil.get("water_level") is not None and soil["water_level"] > z_bot:
        zw = soil["water_level"]
        sh.line(v.X(-xa), v.Y(zw), v.X(xa), v.Y(zw), "WATER", dash="3 1.2")
        wx = v.X(-xa) + 4
        sh.poly([(wx, v.Y(zw)), (wx - 1.6, v.Y(zw) - 2.4), (wx + 1.6, v.Y(zw) - 2.4)], "WATER", True)
        sh.text(wx + 2.5, v.Y(zw) - 0.8, f"GWL {_lvl(zw)}", 1.9)
    zi = gl - inv
    if zi > z_bot:
        sh.line(v.X(-xa), v.Y(zi), v.X(xa), v.Y(zi), "HIDDEN", dash="1 1")
        sh.text(v.X(0), v.Y(zi) + 3, f"end of investigation {_lvl(zi)}", 1.7, anchor="middle")
    # piles, then cap and column stub over them (embedded part dashed)
    ct, cb_ = lay["cap_top"], lay["cap_bottom"]
    row = sorted([q for q in lay["piles"] if abs(q["y"] - ya) < 1e-3], key=lambda q: q["x"])
    w = geo["w"] if geo["shape"] not in ("rectangular", "steel") else geo["dims"].get("b", geo["w"])
    for q in row:
        sh.rect(v.X(q["x"] - w / 2), v.Y(pl["cut_el"]), v.L(w), v.L(pl["L"]), "CONC", fill="#ffffff")
    sh.rect(v.X(-Lc / 2), v.Y(ct), v.L(Lc), v.L(lay["h"]), "CONC", fill="#ffffff", lw=0.5)
    sh.rect(v.X(-sup["b"] / 2), v.Y(ct + 0.8), v.L(sup["b"]), v.L(0.8), "CONC", fill="#ffffff")
    sh.break_line(v.X(-sup["b"] / 2) - 1, v.Y(ct + 0.8), v.X(sup["b"] / 2) + 1, v.Y(ct + 0.8))
    for q in row:
        sh.poly([v.P(q["x"] - w / 2, cb_), v.P(q["x"] - w / 2, pl["cut_el"]), v.P(q["x"] + w / 2, pl["cut_el"]),
                 v.P(q["x"] + w / 2, cb_)], "HIDDEN", dash="1.5 1")
        sh.line(v.X(q["x"]), v.Y(ct + 0.2), v.X(q["x"]), v.Y(pl["toe_el"] - 0.3), "CENTRE", dash=CHAIN)
        sh.text(v.X(q["x"]), v.Y(pl["toe_el"]) + 4.5, q["id"], 2.4, anchor="middle", bold=True)
    # levels and dimensions
    lx = v.X(Lc / 2) + 3
    level_mark(sh, lx, v.Y(ct), f"cap top {_lvl(ct)}")
    level_mark(sh, lx, v.Y(cb_), f"cap underside {_lvl(cb_)}")
    q0 = row[-1]
    px = v.X(q0["x"] + w / 2) + 3
    level_mark(sh, v.X(row[0]["x"] - w / 2) - 3, v.Y(pl["cut_el"]), f"cut-off {_lvl(pl['cut_el'])}", side="left")
    level_mark(sh, px, v.Y(pl["toe_el"]), f"toe {_lvl(pl['toe_el'])}")
    sh.dim(v.X(q0["x"] + w / 2), v.Y(pl["cut_el"]), v.X(q0["x"] + w / 2), v.Y(pl["toe_el"]), 9,
           f"L = {pl['L'] * 1000:.0f}", h=1.9)
    sh.dim(v.X(-Lc / 2), v.Y(ct), v.X(-Lc / 2), v.Y(cb_), 5, f"{lay['h'] * 1000:.0f}", h=1.7)
    sh.text(x0, y1 - 6, f"Section through {', '.join(q['id'] for q in row)}. Embedment into the cap "
            f"{lay['embed'] * 1000:.0f} mm (see enlarged detail).", 1.9)
    sh.text(x0, y1 - 2.5, "Soil profile from the Pile tab; levels in m.", 1.9)
    return sc


def cap_plan(sh: Sheet, r: dict, box):
    x0, y0, x1, y1 = box
    lay, sup, geo, cl = r["layout"], r["support"], r["pile"]["geo"], r["cap"]["layout"]
    Lc, Bc = lay["Lc"], lay["Bc"]
    bars = cl["bars"]
    sc = pick_scale(max(Lc, Bc) + 1.0, min(x1 - x0, y1 - y0 - 10) - 30, 20)
    v = View((x0 + x1) / 2 - 8, (y0 + y1) / 2 + 2, sc)
    sh.title(x0, y0 + 4, "PILE CAP REINFORCEMENT PLAN", sc)
    sh.rect(v.X(-Lc / 2), v.Y(Bc / 2), v.L(Lc), v.L(Bc), "CONC", lw=0.5)
    sh.rect(v.X(-sup["b"] / 2), v.Y(sup["h"] / 2), v.L(sup["b"]), v.L(sup["h"]), "CONC", fill="#cfcfcf")
    cov = 0.075
    for q in lay["piles"]:
        pile_shape(sh, v, q["x"], q["y"], geo, "HIDDEN", dash="2 1", rotation=lay.get("rotation", 0.0))
    # pile-head projection bars meeting the cap bars
    for g in r["cages"]["groups"]:
        if g.get("steel"):
            continue
        for q in lay["piles"]:
            if q["id"] not in g["piles"]:
                continue
            for k in range(g["n"]):
                t = 2 * math.pi * k / g["n"] + math.pi / 2
                sh.circle(*v.P(q["x"] + g["r_s"] * math.cos(t), q["y"] + g["r_s"] * math.sin(t)),
                          bar_r(v, g["dia"]), "REBAR")
    bx, by, tx, ty = bars["Bx"], bars["By"], bars["Tx"], bars["Ty"]
    yb = -Bc / 2 + cov + 0.15
    sh.line(v.X(-Lc / 2 + cov), v.Y(yb), v.X(Lc / 2 - cov), v.Y(yb), "REBAR", w=0.6)
    sh.line(v.X(-Lc / 2 + cov + 0.25), v.Y(-Bc / 2 + cov), v.X(-Lc / 2 + cov + 0.25), v.Y(Bc / 2 - cov), "DIM")
    sh.text(v.X(-Lc / 2) + 1.5, v.Y(yb) + 3.4, f"{bx['n']} {bx['bar']}-{bx['mark']}-{bx['s'] * 1000:.0f} B1", 2.0)
    xb = Lc / 2 - cov - 0.15
    sh.line(v.X(xb), v.Y(-Bc / 2 + cov), v.X(xb), v.Y(Bc / 2 - cov), "REBAR", w=0.6)
    sh.line(v.X(-Lc / 2 + cov), v.Y(-Bc / 2 + cov + 0.25), v.X(Lc / 2 - cov), v.Y(-Bc / 2 + cov + 0.25), "DIM")
    sh.text(v.X(xb) - 1.5, v.Y(0), f"{by['n']} {by['bar']}-{by['mark']}-{by['s'] * 1000:.0f} B2", 2.0,
            anchor="middle", rot=-90)
    yt = Bc / 2 - cov - 0.12
    sh.line(v.X(-Lc / 2 + cov), v.Y(yt), v.X(Lc / 2 - cov), v.Y(yt), "TOPBAR", dash="4 1.5", w=0.45)
    sh.text(v.X(-Lc / 2) + 1.5, v.Y(yt) - 1.4, f"{tx['n']} {tx['bar']}-{tx['mark']}-{tx['s'] * 1000:.0f} T1", 2.0)
    xt = -Lc / 2 + cov + 0.12
    sh.line(v.X(xt), v.Y(-Bc / 2 + cov), v.X(xt), v.Y(Bc / 2 - cov), "TOPBAR", dash="4 1.5", w=0.45)
    sh.text(v.X(xt) + 3, v.Y(0), f"{ty['n']} {ty['bar']}-{ty['mark']}-{ty['s'] * 1000:.0f} T2", 2.0,
            anchor="middle", rot=-90)
    sh.dim(v.X(-Lc / 2), v.Y(-Bc / 2), v.X(Lc / 2), v.Y(-Bc / 2), -6, f"{Lc * 1000:.0f}", h=1.8)
    sh.dim(v.X(Lc / 2), v.Y(-Bc / 2), v.X(Lc / 2), v.Y(Bc / 2), -6, f"{Bc * 1000:.0f}", h=1.8)
    note = "Bottom bars B1 lowest, B2 above; top bars T1/T2 dashed. Pile heads hidden; red dots = pile bars."
    if "Sx" in bars:
        note += f" Side U-bars {bars['Sx']['bar']}-{bars['Sx']['mark']}/{bars['Sy']['mark']} at ≤ 250 mm."
    sh.wrap(x0, y1 - 6, note, x1 - x0, 1.8, 1.4)
    return sc


def cap_section(sh: Sheet, r: dict, box, xb: float):
    """Section B-B along y through the pile column at x = xb: bars of both mats, pile heads, column starters."""
    x0, y0, x1, y1 = box
    lay, sup, geo, cl, conn = r["layout"], r["support"], r["pile"]["geo"], r["cap"]["layout"], r["connection"]
    Bc, h = lay["Bc"], lay["h"]
    bars = cl["bars"]
    stub, below = 0.6, 0.8
    sc = pick_scale(max(Bc + 0.8, (h + stub + below) * (x1 - x0 - 40) / (y1 - y0 - 25)), x1 - x0 - 40, 20)
    v = View((x0 + x1) / 2 - 8, y0 + 18, sc, 0.0, h + stub)
    sh.title(x0, y0 + 4, "SECTION B-B – CAP", sc)
    cov_b, cov_t = cl["cov_b"], cl["cov_t"]
    sh.rect(v.X(-Bc / 2), v.Y(h), v.L(Bc), v.L(h), "CONC", fill="#f6f6f6", lw=0.5)
    cbw = sup["h"]
    sh.rect(v.X(-cbw / 2), v.Y(h + stub), v.L(cbw), v.L(stub), "CONC", fill="#f6f6f6")
    sh.break_line(v.X(-cbw / 2) - 1, v.Y(h + stub), v.X(cbw / 2) + 1, v.Y(h + stub))
    sh.line(v.X(-Bc / 2 - 0.1), v.Y(-0.05), v.X(Bc / 2 + 0.1), v.Y(-0.05), "HIDDEN", dash="2 1")
    col = sorted([q for q in lay["piles"] if abs(q["x"] - xb) < 1e-3], key=lambda q: q["y"])
    w = geo["w"]
    emb = lay["embed"]
    for q in col:
        y = q["y"]
        sh.rect(v.X(y - w / 2), v.Y(0), v.L(w), v.L(below), "CONC", fill="#ffffff")
        sh.line(v.X(y - w / 2), v.Y(0), v.X(y - w / 2), v.Y(emb), "CONC", dash="2 1")
        sh.line(v.X(y + w / 2), v.Y(0), v.X(y + w / 2), v.Y(emb), "CONC", dash="2 1")
        sh.line(v.X(y - w / 2), v.Y(emb), v.X(y + w / 2), v.Y(emb), "CONC", dash="2 1")
        sh.break_line(v.X(y - w / 2) - 1, v.Y(-below), v.X(y + w / 2) + 1, v.Y(-below))
        g = next((g for g in r["cages"]["groups"] if q["id"] in g["piles"]), None)
        if g and not g.get("steel"):
            cg = conn["groups"].get(g["ref"], {})
            for sgn in (-1, 1):
                xx = y + sgn * g["r_s"]
                pts = [v.P(xx, -below), v.P(xx, emb + cg.get("proj", 0))]
                if cg.get("leg"):
                    pts.append(v.P(xx + sgn * cg["leg"], emb + cg["proj"]))
                sh.poly(pts, "REBAR", w=0.5)
            sh.leader(*v.P(y + g["r_s"], emb + cg.get("proj", 0) * 0.6), v.X(y + g["r_s"]) + 9,
                      v.Y(emb + cg.get("proj", 0) * 0.85), f"{g['n']} {g['bar']}-{g['mark_main']} ({g['ref']})", 1.8)
        sh.text(v.X(y), v.Y(-below) + 5, q["id"], 2.3, anchor="middle", bold=True)
    bxb, byb, txb, tyb = bars["Bx"], bars["By"], bars["Tx"], bars["Ty"]
    # B1 (x bars) seen as dots, B2 (y bars) as the U along the section
    yb1 = cov_b + bxb["dia"] / 2
    y_ = -Bc / 2 + 0.075
    while y_ <= Bc / 2 - 0.075 + 1e-6:
        sh.circle(*v.P(y_, yb1), bar_r(v, bxb["dia"]), "REBAR")
        y_ += bxb["s"]
    yb2 = cov_b + bxb["dia"] + byb["dia"] / 2
    leg = h - cov_b - cov_t - 0.02
    sh.poly([v.P(-Bc / 2 + 0.075, yb2 + leg - 0.02), v.P(-Bc / 2 + 0.075, yb2), v.P(Bc / 2 - 0.075, yb2),
             v.P(Bc / 2 - 0.075, yb2 + leg - 0.02)], "REBAR", w=0.6)
    yt1 = h - cov_t - txb["dia"] / 2
    y_ = -Bc / 2 + 0.075
    while y_ <= Bc / 2 - 0.075 + 1e-6:
        sh.circle(*v.P(y_, yt1), bar_r(v, txb["dia"]), "TOPBAR")
        y_ += txb["s"]
    yt2 = yt1 - txb["dia"] / 2 - tyb["dia"] / 2
    sh.line(v.X(-Bc / 2 + 0.075), v.Y(yt2), v.X(Bc / 2 - 0.075), v.Y(yt2), "TOPBAR", w=0.45)
    if "Sy" in bars:
        n = bars["Sy"]["n"]
        for k in range(1, n + 1):
            yy = cov_b + (h - cov_b - cov_t) * k / (n + 1)
            for sgn in (-1, 1):
                sh.circle(*v.P(sgn * (Bc / 2 - 0.06), yy), bar_r(v, 0.016), "REBAR")
    # column starters
    xs = cbw / 2 - 0.05
    for sgn in (-1, 1):
        sh.poly([v.P(sgn * (xs + 0.3), yb2 + byb["dia"]), v.P(sgn * xs, yb2 + byb["dia"]), v.P(sgn * xs, h + stub - 0.05)],
                "REBAR", w=0.45)
    sh.text(v.X(cbw / 2) + 2, v.Y(h + stub * 0.6), "column starters (see column detail)", 1.7)
    lx = v.X(Bc / 2) + 2
    sh.leader(*v.P(Bc / 2 - 0.3, yb2), lx + 6, v.Y(yb2) + 6, f"{byb['bar']}-{byb['mark']} B2", 1.8)
    sh.leader(*v.P(-Bc / 2 + 0.075 + bxb["s"], yb1), v.X(-Bc / 2) - 6, v.Y(yb1) + 7, f"{bxb['bar']}-{bxb['mark']} B1",
              1.8, anchor="end")
    sh.leader(*v.P(Bc / 2 - 0.3, yt2), lx + 6, v.Y(yt2) - 4, f"{tyb['bar']}-{tyb['mark']} T2", 1.8)
    sh.leader(*v.P(-Bc / 2 + 0.075 + txb["s"], yt1), v.X(-Bc / 2) - 6, v.Y(yt1) - 5,
              f"{txb['bar']}-{txb['mark']} T1", 1.8, anchor="end")
    sh.dim(v.X(-Bc / 2), v.Y(h), v.X(Bc / 2), v.Y(h), 4, f"{Bc * 1000:.0f}", h=1.8)
    sh.dim(v.X(-Bc / 2), v.Y(0), v.X(-Bc / 2), v.Y(h), -5, f"{h * 1000:.0f}", h=1.8)
    sh.text(x0, y1 - 2.5, f"Bottom cover {cov_b * 1000:.0f} mm (above the pile heads), top cover "
            f"{cov_t * 1000:.0f} mm.", 1.8)
    return sc


def cage_detail(sh: Sheet, r: dict, g: dict, box, sec_box, label_c: str, label_d: str):
    """Longitudinal cage view (head at the left) with cross-sections at the head and in the shaft."""
    x0, y0, x1, y1 = box
    pl, conn, lay = r["pile"], r["connection"], r["layout"]
    geo = pl["geo"]
    cg = conn["groups"].get(g["ref"], {})
    proj, leg = cg.get("proj", 0.0), cg.get("leg", 0.0)
    w, L, cage = geo["w"], pl["L"], g["cage"]
    show = min(L, cage + 1.0)
    avail = x1 - x0 - 30
    sc = pick_scale(proj + show + 0.3, avail, 20)
    k = 1000 / sc
    if w * k < 6:
        k_y = 6 / w  # exaggerate the diameter so the bars stay legible
    else:
        k_y = k
    ox = x0 + 14 + proj * k
    cy = (y0 + y1) / 2 + 1

    def P(z, y):
        return ox + z * k, cy - y * k_y

    ids = ", ".join(g["piles"])
    sh.title(x0, y0 + 4, f"PILE CAGE {g['ref']} – {ids} ({len(g['piles'])} No.)", sc)
    if k_y != k:
        sh.text(x1, y0 + 4, "diameter not to scale", 1.7, anchor="end")
    # cap (dashed) and pile outline
    sh.line(*P(0, -w / 2 - 0.15), *P(0, w / 2 + 0.15), "HIDDEN", dash="2 1")
    sh.text(P(0, 0)[0] - 1, P(0, w / 2 + 0.15)[1] - 1.2, "cut-off", 1.7, anchor="end")
    sh.line(*P(-lay["embed"], -w / 2 - 0.25), *P(-lay["embed"], w / 2 + 0.25), "HIDDEN", dash="4 1")
    sh.text(*P(-lay["embed"] - 0.05, w / 2 + 0.3), "cap underside", 1.6, anchor="end")
    for sgn in (-1, 1):
        sh.line(*P(-lay["embed"], sgn * w / 2), *P(show, sgn * w / 2), "CONC")
    if show < L:
        sh.break_line(*P(show, -w / 2), *P(show, w / 2))
        sh.text(P(show, 0)[0] + 3, cy + 0.7, f"pile continues to toe, L = {L:.2f} m", 1.8)
    else:
        sh.line(*P(L, -w / 2), *P(L, w / 2), "CONC")
    rs = g["r_s"]
    for yy in (-rs, 0.0, rs):
        pts = [P(cage, yy), P(-lay["embed"] - proj, yy)]
        if leg and yy:
            pts.append(P(-lay["embed"] - proj, yy + math.copysign(leg, yy)))
        sh.poly(pts, "REBAR", w=0.5)
    # spiral / ties
    rl = rs + g["dia"] / 2 + g["link_dia"] / 2
    z, s = 0.05, g["s_head"]
    drawn = 0
    while z < cage - 0.02 and drawn < 400:
        if z > g["z_head"]:
            s = g["s_typ"]
        if g["spiral"]:
            sh.line(*P(z, rl), *P(z + s / 2, -rl), "LINK", w=0.3)
            sh.line(*P(z + s / 2, -rl), *P(min(z + s, cage), rl), "LINK", w=0.3)
        else:
            sh.line(*P(z, rl), *P(z, -rl), "LINK", w=0.3)
        z += s
        drawn += 1
    zr = 3.0
    while zr < cage:
        sh.line(*P(zr, rs + 0.02), *P(zr, -rs - 0.02), "LINK", w=0.6)
        zr += 3.0
    if g["splices"]:
        seg = (cage + proj) / (g["splices"] + 1)
        for j in range(1, g["splices"] + 1):
            zs = j * seg - proj
            sh.line(*P(zs, rs + 0.03), *P(zs + g["lap"], rs + 0.03), "REBAR", w=0.8)
            sh.text(*P(zs, rs + 0.08), f"lap {g['lap'] * 1000:.0f}", 1.6)
    # dimension chain
    yd = cy + max(w / 2 * k_y, 4) + 5
    pts = [(-lay["embed"] - proj, f"{proj * 1000:.0f}"), (-lay["embed"], ""), (0, ""),
           (g["z_head"], f"{g['z_head'] * 1000:.0f} head zone @ {g['s_head'] * 1000:.0f}"),
           (cage, f"{(cage - g['z_head']) * 1000:.0f} @ {g['s_typ'] * 1000:.0f}")]
    for (za, _), (zb, txt) in zip(pts, pts[1:]):
        if zb - za > 1e-3:
            sh.dim(P(za, 0)[0], yd, P(zb, 0)[0], yd, 0, txt or f"{(zb - za) * 1000:.0f}", h=1.7)
    sh.dim(P(-lay["embed"] - proj, 0)[0], yd + 6, P(cage, 0)[0], yd + 6, 0,
           f"cage {(cage + proj + lay['embed']) * 1000:.0f} (incl. projection)", h=1.8)
    yu = cy - max(w / 2 * k_y, 4) - 3
    sh.leader(*P(cage * 0.55, rs), P(cage * 0.55, 0)[0] + 8, yu - 4,
              f"{g['n']} {g['bar']}-{g['mark_main']} main bars", 1.9)
    hd = g.get("mark_sp_head")
    sh.leader(*P(g["z_head"] / 2, rl), P(g["z_head"] / 2, 0)[0] + 4, yu - 9,
              f"{g['link']}-{hd} {'spiral' if g['spiral'] else 'ties'} @ {g['s_head'] * 1000:.0f} head zone", 1.9)
    if cage > g["z_head"] + 0.1:
        sh.leader(*P((g["z_head"] + cage) / 2, -rl), P((g["z_head"] + cage) / 2, 0)[0] + 6, yd + 13,
                  f"{g['link']}-{g.get('mark_sp_shaft')} @ {g['s_typ'] * 1000:.0f}", 1.9)
    sh.text(*P(3.0 if cage > 3 else cage / 2, -rs - 0.12), f"rings {g.get('mark_ring')} @ 3 m", 1.6)
    # section marks
    for z_, lab in ((g["z_head"] / 2, label_c), ((g["z_head"] + cage) / 2 if cage > g["z_head"] else cage * 0.8,
                                                 label_d)):
        xm = P(z_, 0)[0]
        sh.line(xm, cy - w / 2 * k_y - 3, xm, cy - w / 2 * k_y - 1, "CUT", w=0.6)
        sh.line(xm, cy + w / 2 * k_y + 1, xm, cy + w / 2 * k_y + 3, "CUT", w=0.6)
        sh.text(xm + 1, cy - w / 2 * k_y - 3.5, lab, 2.6, bold=True)
    # cross-sections
    sx0, sy0, sx1, sy1 = sec_box
    ssc = pick_scale(w + 0.1, min((sx1 - sx0) / 2 - 8, sy1 - sy0 - 14), 10)
    for i, (lab, sp) in enumerate(((label_c, g["s_head"]), (label_d, g["s_typ"]))):
        cxs = sx0 + (sx1 - sx0) * (0.25 + 0.5 * i)
        cys = (sy0 + sy1) / 2 + 2
        vs = View(cxs, cys, ssc)
        sh.text(cxs, sy0 + 4, f"{lab}-{lab}", 2.6, anchor="middle", bold=True)
        sh.text(cxs, sy0 + 7, f"1:{ssc}", 1.7, anchor="middle")
        pile_shape(sh, vs, 0, 0, geo, "CONC", fill="#f6f6f6")
        if geo["shape"] in ("circular", "hollow_circular"):
            pts = [vs.P(rl * math.cos(t * math.pi / 18), rl * math.sin(t * math.pi / 18)) for t in range(36)]
            sh.poly(pts, "LINK", True, w=0.35)
            for j in range(g["n"]):
                t = 2 * math.pi * j / g["n"] + math.pi / 2
                sh.circle(*vs.P(rs * math.cos(t), rs * math.sin(t)), bar_r(vs, g["dia"]), "REBAR")
        else:
            a = rl
            sh.rect(vs.X(-a), vs.Y(a), vs.L(2 * a), vs.L(2 * a), "LINK", lw=0.35)
            per_side = max(g["n"] // 4, 1)
            for j in range(g["n"]):
                side, pos = divmod(j, per_side)
                f = -rs + 2 * rs * pos / per_side
                xy = [(f, -rs), (rs, f), (-f, rs), (-rs, -f)][side % 4]
                sh.circle(*vs.P(*xy), bar_r(vs, g["dia"]), "REBAR")
        yl = cys + vs.L(w) / 2 + 5
        sh.text(cxs, yl, f"{g['n']} {g['bar']}, {g['link']} @ {sp * 1000:.0f}", 1.8, anchor="middle")
        sh.text(cxs, yl + 3, f"cover {g['cover'] * 1000:.0f} mm", 1.7, anchor="middle")
    return [sc, ssc]


def connection_detail(sh: Sheet, r: dict, box):
    x0, y0, x1, y1 = box
    lay, cl, conn, geo = r["layout"], r["cap"]["layout"], r["connection"], r["pile"]["geo"]
    g = next((g for g in r["cages"]["groups"] if not g.get("steel")), None)
    sh.title(x0, y0 + 4, "PILE-TO-CAP CONNECTION", None)
    if g is None:
        sh.wrap(x0, y0 + 12, "Steel pile: cap plate and embedment detail by the steel designer.", x1 - x0, 2.0)
        return 10
    cg = conn["groups"].get(g["ref"], {})
    emb, proj, leg = lay["embed"], cg.get("proj", 0), cg.get("leg", 0)
    w = geo["w"]
    hh = min(lay["h"], emb + proj + 0.25)
    below = 0.45
    sc = pick_scale(max(w + 0.7, (hh + below) * (x1 - x0 - 40) / (y1 - y0 - 30)), x1 - x0 - 40, 10)
    sh.text(x0 + len("PILE-TO-CAP CONNECTION") * 3.2 * 0.62 + 2, y0 + 4, f"Scale 1:{sc}", 2.2)
    v = View((x0 + x1) / 2 - 10, y0 + 14, sc, 0.0, hh)
    xa = w / 2 + 0.35
    sh.poly([v.P(-xa, hh), v.P(-xa, 0), v.P(xa, 0), v.P(xa, hh)], "CONC", w=0.5)
    sh.break_line(v.X(-xa) - 1, v.Y(hh), v.X(xa) + 1, v.Y(hh))
    sh.line(v.X(-xa - 0.1), v.Y(-0.05), v.X(xa + 0.1), v.Y(-0.05), "HIDDEN", dash="2 1")
    sh.text(v.X(xa) + 1, v.Y(-0.05) + 1, "blinding", 1.6)
    sh.rect(v.X(-w / 2), v.Y(emb), v.L(w), v.L(emb + below), "CONC", fill="#f6f6f6")
    sh.break_line(v.X(-w / 2) - 1, v.Y(-below), v.X(w / 2) + 1, v.Y(-below))
    rs = g["r_s"]
    for sgn in (-1, 1):
        pts = [v.P(sgn * rs, -below), v.P(sgn * rs, emb + proj)]
        if leg:
            pts.append(v.P(sgn * (rs + leg), emb + proj))
        sh.poly(pts, "REBAR", w=0.7)
    rl = rs + g["dia"] / 2 + g["link_dia"] / 2
    z = -0.05
    while z > -below:
        sh.line(v.X(-rl), v.Y(z), v.X(rl), v.Y(z), "LINK", w=0.3)
        z -= g["s_head"]
    bx, by = cl["bars"]["Bx"], cl["bars"]["By"]
    yb1 = cl["cov_b"] + bx["dia"] / 2
    x_ = -xa + 0.05
    while x_ < xa:
        sh.circle(*v.P(x_, yb1), bar_r(v, bx["dia"]), "REBAR")
        x_ += bx["s"]
    yb2 = cl["cov_b"] + bx["dia"] + by["dia"] / 2
    sh.line(v.X(-xa), v.Y(yb2), v.X(xa), v.Y(yb2), "REBAR", w=0.7)
    xd = v.X(-xa) - 2
    sh.dim(xd, v.Y(0), xd, v.Y(emb), 3, f"{emb * 1000:.0f}", h=1.7)
    sh.dim(v.X(xa) + 3, v.Y(emb), v.X(xa) + 3, v.Y(emb + proj), -3, f"{proj * 1000:.0f}", h=1.7)
    sh.dim(xd - 7, v.Y(0), xd - 7, v.Y(cl["cov_b"]), 3, f"{cl['cov_b'] * 1000:.0f}", h=1.7)
    sh.leader(*v.P(rs, emb + proj * 0.7), v.X(xa) + 12, v.Y(emb + proj * 0.8),
              f"{g['n']} {g['bar']}-{g['mark_main']} projecting", 1.8)
    sh.leader(*v.P(xa - 0.1, yb2), v.X(xa) + 12, v.Y(yb2) - 3, f"{by['bar']}-{by['mark']} B2", 1.8)
    sh.leader(*v.P(-xa + 0.05 + bx["s"], yb1), v.X(xa) + 12, v.Y(yb1) + 5, f"{bx['bar']}-{bx['mark']} B1", 1.8)
    ty = v.Y(-below) + 6
    for line in (f"Embedment {emb * 1000:.0f} mm; projection {proj * 1000:.0f} mm"
                 + (f" + {leg * 1000:.0f} mm leg (bent out)" if leg else " straight")
                 + f" ≥ anchorage {cg.get('ld', proj) * 1000:.0f} mm.",
                 "Cut pile down to sound concrete at cut-off level; clean and straighten projecting bars.",
                 "Pile bars pass between the bottom bars of the cap."):
        ty = sh.wrap(x0, ty, line, x1 - x0, 1.8, 1.35) + 0.4
    return sc


# ---------------------------------------------------------------------------
# sheet
# ---------------------------------------------------------------------------
def pile_sheet(r: dict, info: dict | None = None) -> Sheet:
    info = info or {}
    W, H = A1
    sh = Sheet(W, H, "A1")
    scales = []
    sc, ya, xb = setting_out_plan(sh, r, (235, 15, 430, 205))
    scales.append(sc)
    scales.append(soil_section(sh, r, (15, 15, 225, 584), ya))
    scales.append(cap_plan(sh, r, (440, 15, 630, 205)))
    scales.append(cap_section(sh, r, (640, 15, 831, 205), xb))
    groups = [g for g in r["cages"]["groups"] if not g.get("steel")]
    shown = groups[:3]
    if shown:
        hgt = (365 - 212) / len(shown)
        labels = "CDEFGH"
        for i, g in enumerate(shown):
            yb0 = 212 + i * hgt
            scales += cage_detail(sh, r, g, (235, yb0, 690, yb0 + hgt - 2), (695, yb0, 831, yb0 + hgt - 2),
                                  labels[2 * i], labels[2 * i + 1])
        if len(groups) > 3:
            sh.text(235, 366, f"Further cages: {', '.join(g['ref'] for g in groups[3:])} – see the bar schedule "
                               "and calculation note.", 1.9)
    else:
        sh.text(235, 220, "Steel piles: no reinforcement cage.", 2.4, bold=True)
    scales.append(connection_detail(sh, r, (235, 372, 405, 540)))
    rows = [[q["foundation"], q["id"], q["type"], q["section"], f"{q['x']:.3f}", f"{q['y']:.3f}",
             _lvl(q["cutoff"]), _lvl(q["toe"]), f"{q['length']:.2f}", q["cage"]] for q in r["schedule_piles"]]
    cols = [("Foundation", 16), ("Pile", 10), ("Type", 24), ("Section", 18), ("X (m)", 14), ("Y (m)", 14),
            ("Cut-off\n(m)", 15), ("Toe\n(m)", 15), ("Length\n(m)", 14), ("Cage\nref.", 12)]
    yb = table(sh, 415, 372, 416, "PILE SCHEDULE", cols, rows, rh=4.2 if len(rows) <= 9 else 3.6,
               h=1.85 if len(rows) <= 9 else 1.65)
    totals: dict[str, float] = {}
    for b in r["bbs"]:
        totals[b["type"]] = totals.get(b["type"], 0.0) + b["mass"]
    d = {"schedule": r["bbs"], "totals": [{"type": k, "mass": m} for k, m in totals.items()], "checks": [],
         "mark": ""}
    schedule_table(sh, d, x=415, y=yb + 4, w=416, h=10)
    flags = r.get("flags", [])
    std = r["standards"]
    notes = [f"Geotechnical: {std['geotech']}. Structural: {std['structural']}. Cap: {std['cap']}"
             + "".join(f", {k} {std[k]}" for k in ("edition", "part", "annex", "amendments") if std.get(k)) + ".",
             f"Concrete {r['concrete']}, reinforcement {r['rebar']}. Dimensions in mm, levels in m.",
             f"Pile resistance: {r['pile']['res_text']}",
             "Bar marks match the bar bending schedule; cage references group identical piles."]
    nb = {"notes": notes, "warnings": flags}
    notes_block(sh, nb, x=15 + 220, y=545, w=425, h=39)
    st = r["status"]
    fd = {"project": info.get("project"), "project_no": info.get("project_no"), "designer": info.get("designer"),
          "checker": info.get("checker"), "kind": "pile_cap", "mark": r["foundation_id"],
          "title": f"Pile foundation {r['foundation_id']} – piles, cap and cages", "code_label": r["code_label"],
          "concrete": r["concrete"], "rebar": r["rebar"], "status": "OK" if st == "PASS" else st,
          "status_text": {"PASS": "Design OK", "FAIL": "CHECK FAILED", "INCOMPLETE": "INCOMPLETE – see notes"}
          .get(st, st) + (f" (rev {info['revision']})" if info.get("revision") else "")}
    frame(sh, fd, f"RC-PF-{r['foundation_id']}", [s for s in scales if s])
    return sh


def soil_column_svg(soil: dict) -> str:
    """Small borehole column for the Pile tab, redrawn whenever a layer changes."""
    from .piles import borehole
    try:
        _, rows, _ = borehole(soil)
    except Exception:  # noqa: BLE001 - incomplete table while typing
        rows = []
    gl = float(soil.get("ground_level") or 0.0)
    depth = max([r["bottom"] for r in rows] + [float(soil.get("investigation_depth") or 0), 5.0])
    W, H = 120.0, 190.0
    sh = Sheet(W, H, "")
    k = (H - 16) / depth
    x0, x1 = 22.0, 52.0
    for r in rows:
        y0, y1 = 8 + r["top"] * k, 8 + r["bottom"] * k
        sh.rect(x0, y0, x1 - x0, y1 - y0, "SOIL", fill=SOIL_FILL.get(r["type"], "#f2f2f2"))
        sh.text(x0 - 1.5, y0 + 1.2, _lvl(gl - r["top"]), 3.0, anchor="end")
        label = r["name"][:22] + (" (NSF)" if r.get("nsf") else "")
        sh.text(x1 + 2, (y0 + y1) / 2, label, 3.4, bold=True)
        parts = [f"cu {r['cu']:.0f}" if r.get("cu") else "", f"φ {r['phi']:.0f}°" if r.get("phi") else "",
                 f"N {r['spt_n']:.0f}" if r.get("spt_n") else ""]
        sh.text(x1 + 2, (y0 + y1) / 2 + 4, "  ".join(x for x in parts if x), 3.0)
    if rows:
        sh.text(x0 - 1.5, 8 + rows[-1]["bottom"] * k + 1.2, _lvl(gl - rows[-1]["bottom"]), 3.0, anchor="end")
    sh.line(x0 - 4, 8, x1 + 4, 8, "CONC", w=0.6)
    wd = soil.get("water_depth")
    if wd not in (None, ""):
        y = 8 + float(wd) * k
        sh.line(x0 - 3, y, x1 + 3, y, "WATER", dash="2 1")
        sh.poly([(x1 - 4, y), (x1 - 5.5, y - 2.4), (x1 - 2.5, y - 2.4)], "WATER", True)
    inv = soil.get("investigation_depth")
    if inv not in (None, ""):
        y = 8 + float(inv) * k
        sh.line(x0 - 3, y, x1 + 3, y, "HIDDEN", dash="1 1")
        sh.text((x0 + x1) / 2, y + 4, "end of investigation", 2.8, anchor="middle")
    return sh.svg()
