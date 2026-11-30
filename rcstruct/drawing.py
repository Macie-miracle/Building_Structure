"""2D reinforcement detail sheets (A3 landscape) as SVG and DXF.

A :class:`Sheet` collects primitives in sheet millimetres (origin top-left,
y down). :func:`detail_sheet` lays out one designed element from
:mod:`rcstruct.rcdesign`: elevation or plan, cross-sections, bar shapes and
hook details, the bar bending schedule (BS 8666 shape codes), notes and a
title block. ``Sheet.svg()`` renders for the browser and printing,
``Sheet.dxf()`` writes an AutoCAD R12 ASCII DXF in sheet millimetres.
"""

from __future__ import annotations

import datetime as _dt
import math
from html import escape

W, H = 420.0, 297.0
MM = 1e-3

LAYERS = {  # name: (svg colour, stroke mm, DXF colour index)
    "BORDER": ("#000", 0.5, 7), "CONC": ("#000", 0.35, 7), "HIDDEN": ("#555", 0.18, 8),
    "CENTRE": ("#777", 0.13, 8), "REBAR": ("#c8102e", 0.5, 1), "TOPBAR": ("#c8102e", 0.4, 1),
    "LINK": ("#0047b3", 0.25, 5), "DIM": ("#333", 0.13, 3), "TEXT": ("#000", 0.1, 7),
    "FILL": ("#e6e6e6", 0.0, 9), "TABLE": ("#000", 0.18, 7), "CUT": ("#000", 0.35, 7),
    "SOIL": ("#8a6d3b", 0.18, 32), "WATER": ("#1f6fd1", 0.3, 5),
}
SCALES = (5, 10, 15, 20, 25, 40, 50, 75, 100, 200)


class Sheet:
    def __init__(self, w: float = W, h: float = H, paper: str = "A3"):
        self.items: list[tuple] = []
        self.w, self.h, self.paper = w, h, paper

    # -- primitives (sheet mm, y down) ---------------------------------------
    def line(self, x1, y1, x2, y2, layer="CONC", dash=None, w=None):
        self.items.append(("line", (x1, y1, x2, y2), layer, dash, w))

    def poly(self, pts, layer="CONC", closed=False, fill=None, dash=None, w=None):
        if len(pts) >= 2:
            self.items.append(("poly", (list(pts), closed, fill), layer, dash, w))

    def rect(self, x, y, w, h, layer="CONC", fill=None, dash=None, lw=None):
        self.poly([(x, y), (x + w, y), (x + w, y + h), (x, y + h)], layer, True, fill, dash, lw)

    def circle(self, cx, cy, r, layer="REBAR", fill=True):
        self.items.append(("circle", (cx, cy, r, fill), layer, None, None))

    def text(self, x, y, s, h=2.5, layer="TEXT", anchor="start", bold=False, rot=0.0):
        self.items.append(("text", (x, y, str(s), h, anchor, bold, rot), layer, None, None))

    # -- composites ------------------------------------------------------------
    def dim(self, x1, y1, x2, y2, off=6.0, text=None, h=2.0):
        """Aligned dimension between two points, offset to the left of the direction 1→2."""
        dx, dy = x2 - x1, y2 - y1
        L = math.hypot(dx, dy)
        if L < 1e-6:
            return
        ux, uy = dx / L, dy / L
        nx, ny = uy, -ux  # normal (left when y is down)
        a = (x1 + nx * off, y1 + ny * off)
        b = (x2 + nx * off, y2 + ny * off)
        ext = 1.5 if off > 0 else -1.5
        self.line(x1 + nx * 1.0 * math.copysign(1, off), y1 + ny * 1.0 * math.copysign(1, off),
                  a[0] + nx * ext, a[1] + ny * ext, "DIM")
        self.line(x2 + nx * 1.0 * math.copysign(1, off), y2 + ny * 1.0 * math.copysign(1, off),
                  b[0] + nx * ext, b[1] + ny * ext, "DIM")
        self.line(*a, *b, "DIM")
        t = 1.2
        for p in (a, b):  # oblique ticks
            self.line(p[0] - (ux + nx) * t * 0.7, p[1] - (uy + ny) * t * 0.7,
                      p[0] + (ux + nx) * t * 0.7, p[1] + (uy + ny) * t * 0.7, "DIM", w=0.3)
        ang = math.degrees(math.atan2(dy, dx))
        if ang > 90.01 or ang < -89.99:
            ang -= 180 if ang > 0 else -180
        mx, my = (a[0] + b[0]) / 2 + nx * 0.8 * math.copysign(1, off), (a[1] + b[1]) / 2 + ny * 0.8 * math.copysign(1, off)
        label = text if text is not None else f"{L:.0f}"
        self.text(mx, my, label, h, anchor="middle", rot=ang)

    def leader(self, x1, y1, x2, y2, s, h=2.2, anchor=None):
        self.line(x1, y1, x2, y2, "DIM")
        self.circle(x1, y1, 0.45, "DIM")
        anchor = anchor or ("start" if x2 >= x1 else "end")
        self.line(x2, y2, x2 + (1.5 if anchor == "start" else -1.5), y2, "DIM")
        self.text(x2 + (2.2 if anchor == "start" else -2.2), y2 + h * 0.35, s, h, anchor=anchor)

    def break_line(self, x1, y1, x2, y2, layer="CONC"):
        """Zig-zag break symbol along a straight segment."""
        dx, dy = x2 - x1, y2 - y1
        L = math.hypot(dx, dy) or 1
        ux, uy = dx / L, dy / L
        nx, ny = -uy, ux
        m = 0.5
        z = 1.6
        pts = [(x1 - ux * 1.5, y1 - uy * 1.5), (x1 + dx * (m - 0.06), y1 + dy * (m - 0.06)),
               (x1 + dx * (m - 0.02) + nx * z, y1 + dy * (m - 0.02) + ny * z),
               (x1 + dx * (m + 0.02) - nx * z, y1 + dy * (m + 0.02) - ny * z),
               (x1 + dx * (m + 0.06), y1 + dy * (m + 0.06)), (x2 + ux * 1.5, y2 + uy * 1.5)]
        self.poly(pts, layer, w=0.18)

    def title(self, x, y, s, scale=None):
        self.text(x, y, s, 3.2, bold=True)
        tw = len(s) * 3.2 * 0.62
        self.line(x, y + 1.2, x + tw, y + 1.2, "TEXT", w=0.35)
        if scale:
            self.text(x + tw + 2, y, f"Scale 1:{scale}", 2.2)

    def section_mark(self, x, y_top, y_bot, label):
        self.line(x, y_top, x, y_top + 3, "CUT", w=0.5)
        self.line(x, y_bot - 3, x, y_bot, "CUT", w=0.5)
        self.line(x, y_top + 3, x, y_bot - 3, "CENTRE", dash="4 1 1 1")
        for yy, d in ((y_top, -1), (y_bot, 1)):
            self.poly([(x, yy), (x + 3, yy), (x + 2.2, yy - 0.8 * d * -1), (x + 3, yy)], "CUT", w=0.35)
            self.text(x + 4, yy + 1.0, label, 3.0, bold=True)

    def wrap(self, x, y, s, width, h=2.0, lh=1.45):
        words, lines, cur = s.split(), [], ""
        cap = max(int(width / (h * 0.5)), 10)
        for wd in words:
            if len(cur) + len(wd) + 1 > cap and cur:
                lines.append(cur)
                cur = wd
            else:
                cur = f"{cur} {wd}".strip()
        if cur:
            lines.append(cur)
        for i, ln in enumerate(lines):
            self.text(x, y + i * h * lh, ln, h)
        return y + len(lines) * h * lh

    # -- output ------------------------------------------------------------------
    def svg(self) -> str:
        W, H = self.w, self.h
        out = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W:g} {H:g}" width="{W:g}mm" height="{H:g}mm" '
               f'font-family="Arial, Helvetica, sans-serif" stroke-linecap="round" stroke-linejoin="round">',
               f'<rect x="0" y="0" width="{W:g}" height="{H:g}" fill="#fff"/>']
        for kind, g, layer, dash, w in self.items:
            col, sw, _ = LAYERS[layer]
            sw = w or sw
            da = f' stroke-dasharray="{dash}"' if dash else ""
            if kind == "line":
                x1, y1, x2, y2 = g
                out.append(f'<line x1="{x1:.2f}" y1="{y1:.2f}" x2="{x2:.2f}" y2="{y2:.2f}" stroke="{col}" '
                           f'stroke-width="{sw:g}"{da}/>')
            elif kind == "poly":
                pts, closed, fill = g
                tag = "polygon" if closed else "polyline"
                f = fill or "none"
                st = f'stroke="{col}" stroke-width="{sw:g}"' if sw else 'stroke="none"'
                out.append(f'<{tag} points="{" ".join(f"{x:.2f},{y:.2f}" for x, y in pts)}" fill="{f}" {st}{da}/>')
            elif kind == "circle":
                cx, cy, r, fill = g
                out.append(f'<circle cx="{cx:.2f}" cy="{cy:.2f}" r="{r:.2f}" fill="{col if fill else "none"}" '
                           f'stroke="{col}" stroke-width="0.15"/>')
            elif kind == "text":
                x, y, s, h, anchor, bold, rot = g
                tr = f' transform="rotate({rot:.1f} {x:.2f} {y:.2f})"' if rot else ""
                out.append(f'<text x="{x:.2f}" y="{y:.2f}" font-size="{h:g}" fill="{col}" text-anchor="{anchor}"'
                           f'{" font-weight=\"bold\"" if bold else ""}{tr}>{escape(s)}</text>')
        out.append("</svg>")
        return "\n".join(out)

    def dxf(self) -> str:
        W, H = self.w, self.h
        def T(s):
            rep = {"Ø": "%%c", "°": "%%d", "±": "%%p", "×": "x", "≥": ">=", "≤": "<=", "·": ".", "–": "-",
                   "—": "-", "√": "sqrt", "²": "2", "³": "3", "′": "'", "→": "->", "η": "eta", "φ": "phi",
                   "ρ": "rho", "λ": "lambda", "θ": "theta", "γ": "gamma", "α": "alpha", "β": "beta", "ε": "eps"}
            return "".join(rep.get(c, c if ord(c) < 128 else "?") for c in s)

        e = []

        def g(code, val):
            e.append(f"{code}\n{val}")

        def Y(y):
            return H - y

        for kind, geo, layer, dash, w in self.items:
            lt = "DASHED" if dash else "CONTINUOUS"
            if layer == "CENTRE":
                lt = "CENTER"
            if kind == "line" or kind == "poly":
                if kind == "line":
                    segs = [((geo[0], geo[1]), (geo[2], geo[3]))]
                else:
                    pts, closed, fill = geo
                    if layer == "FILL":
                        continue
                    segs = list(zip(pts, pts[1:])) + ([(pts[-1], pts[0])] if closed else [])
                for (x1, y1), (x2, y2) in segs:
                    g(0, "LINE"), g(8, layer), g(6, lt), g(10, f"{x1:.3f}"), g(20, f"{Y(y1):.3f}"), g(30, 0)
                    g(11, f"{x2:.3f}"), g(21, f"{Y(y2):.3f}"), g(31, 0)
            elif kind == "circle":
                cx, cy, r, fill = geo
                g(0, "CIRCLE"), g(8, layer), g(10, f"{cx:.3f}"), g(20, f"{Y(cy):.3f}"), g(30, 0), g(40, f"{r:.3f}")
            elif kind == "text":
                x, y, s, h, anchor, bold, rot = geo
                ha = {"start": 0, "middle": 1, "end": 2}[anchor]
                g(0, "TEXT"), g(8, layer), g(10, f"{x:.3f}"), g(20, f"{Y(y):.3f}"), g(30, 0), g(40, f"{h:.2f}")
                g(1, T(s))
                if rot:
                    g(50, f"{-rot:.2f}")
                if ha:
                    g(72, ha), g(11, f"{x:.3f}"), g(21, f"{Y(y):.3f}"), g(31, 0)
        head = ["0\nSECTION\n2\nHEADER\n9\n$ACADVER\n1\nAC1009\n9\n$INSBASE\n10\n0.0\n20\n0.0\n30\n0.0",
                f"9\n$EXTMIN\n10\n0.0\n20\n0.0\n30\n0.0\n9\n$EXTMAX\n10\n{W:g}\n20\n{H:g}\n30\n0.0",
                f"9\n$LIMMIN\n10\n0.0\n20\n0.0\n9\n$LIMMAX\n10\n{W:g}\n20\n{H:g}\n0\nENDSEC"]
        lts = ["0\nSECTION\n2\nTABLES\n0\nTABLE\n2\nLTYPE\n70\n3",
               "0\nLTYPE\n2\nCONTINUOUS\n70\n0\n3\nSolid line\n72\n65\n73\n0\n40\n0.0",
               "0\nLTYPE\n2\nDASHED\n70\n0\n3\n__ __ __\n72\n65\n73\n2\n40\n4.0\n49\n3.0\n49\n-1.0",
               "0\nLTYPE\n2\nCENTER\n70\n0\n3\n____ _ ____\n72\n65\n73\n4\n40\n8.0\n49\n5.0\n49\n-1.0\n49\n1.0\n49\n-1.0",
               "0\nENDTAB", f"0\nTABLE\n2\nLAYER\n70\n{len(LAYERS)}"]
        for name, (_, _, colour) in LAYERS.items():
            lts.append(f"0\nLAYER\n2\n{name}\n70\n0\n62\n{colour}\n6\nCONTINUOUS")
        lts.append("0\nENDTAB\n0\nENDSEC")
        return "\n".join(head + lts + ["0\nSECTION\n2\nENTITIES"] + e + ["0\nENDSEC\n0\nEOF"]) + "\n"


# ---------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------
def pick_scale(length_m: float, avail_mm: float, minimum: int = 5) -> int:
    for s in SCALES:
        if s >= minimum and length_m * 1000 / s <= avail_mm:
            return s
    return SCALES[-1]


class View:
    """World metres → sheet mm. World y is up."""

    def __init__(self, ox, oy, scale, x0=0.0, y0=0.0):
        self.ox, self.oy, self.k, self.x0, self.y0 = ox, oy, 1000.0 / scale, x0, y0
        self.scale = scale

    def X(self, x):
        return self.ox + (x - self.x0) * self.k

    def Y(self, y):
        return self.oy - (y - self.y0) * self.k

    def P(self, x, y):
        return self.X(x), self.Y(y)

    def L(self, d):
        return d * self.k


def bar_r(view: View, dia: float) -> float:
    return max(view.L(dia) / 2, 0.45)


def frame(sh: Sheet, d: dict, drawing_no: str, scales: list[int]):
    W, H = sh.w, sh.h
    sh.rect(5, 5, W - 10, H - 10, "BORDER", lw=0.25)
    sh.rect(10, 10, W - 20, H - 20, "BORDER")
    # title block
    x0, y0 = W - 170, H - 50
    x1, y1 = x0 + 160, y0 + 40
    sh.rect(x0, y0, x1 - x0, y1 - y0, "BORDER")
    kind = {"beam": "Beam", "column": "Column", "slab": "Slab panel", "footing": "Pad footing",
            "pile_cap": "Pile foundation"}.get(d["kind"], d["kind"])
    rows = [(y0, 9), (y0 + 9, 8), (y0 + 17, 8), (y0 + 25, 7.5), (y0 + 32.5, 7.5)]
    for yy, hh in rows[1:]:
        sh.line(x0, yy, x1, yy, "TABLE")
    sh.text(x0 + 2, y0 + 3.6, "PROJECT", 1.6)
    sh.text(x0 + 2, y0 + 7.6, (d.get("project") or "Untitled project")[:48], 3.0, bold=True)
    if d.get("project_no"):
        sh.text(x1 - 2, y0 + 7.6, f"No. {d['project_no']}"[:20], 2.2, anchor="end")
    sh.text(x0 + 2, y0 + 11.4, "DRAWING TITLE", 1.6)
    sh.text(x0 + 2, y0 + 15.6, d.get("title") or f"{kind} {d['mark']} – reinforcement details", 3.0, bold=True)
    cells = [(x0, "CODE", d["code_label"]), (x0 + 55, "CONCRETE / STEEL", f"{d['concrete']} / {d['rebar']}"),
             (x0 + 118, "STATUS", d.get("status_text") or ("Design OK" if d["status"] == "OK" else "CHECK FAILED"))]
    for i, (cx, lab, val) in enumerate(cells):
        if i:
            sh.line(cx, y0 + 17, cx, y0 + 25, "TABLE")
        sh.text(cx + 2, y0 + 19.6, lab, 1.6)
        sh.text(cx + 2, y0 + 23.4, val[:34], 2.3, bold=i == 2)
    sc = "As shown" if len(set(scales)) > 1 else (f"1:{scales[0]}" if scales else "–")
    cells = [(x0, "DRAWING No.", drawing_no), (x0 + 50, f"SCALE ({sh.paper})", sc),
             (x0 + 88, "DATE", _dt.date.today().isoformat()), (x0 + 128, "REV", "P1")]
    for i, (cx, lab, val) in enumerate(cells):
        if i:
            sh.line(cx, y0 + 25, cx, y0 + 32.5, "TABLE")
        sh.text(cx + 2, y0 + 27.6, lab, 1.6)
        sh.text(cx + 2, y0 + 31.2, val, 2.3)
    who = "   ".join(x for x in (f"Designed: {d['designer']}" if d.get("designer") else "",
                                    f"Checked: {d['checker']}" if d.get("checker") else "") if x)
    sh.text(x0 + 2, y0 + 35.4, "PREPARED WITH", 1.6)
    sh.text(x0 + 2, y0 + 38.8, who or "Building Structure (rcstruct) – check before issue for construction", 2.0)


def notes_block(sh: Sheet, d: dict, x=15, y=247, w=232, h=40):
    sh.rect(x, y, w, h, "TABLE")
    sh.text(x + 2, y + 4, "NOTES", 2.6, bold=True)
    yy = y + 8
    items = d["notes"] + [f"WARNING: {wn}" for wn in d.get("warnings", [])]
    for i, n in enumerate(items, 1):
        if yy > y + h - 2:
            break
        sh.text(x + 2, yy, f"{i}.", 1.9)
        yy = sh.wrap(x + 6, yy, n, w - 9, 1.9, 1.4) + 0.4


def schedule_table(sh: Sheet, d: dict, x=165, y=150, w=245, h=92):
    sh.text(x, y + 3, "BAR BENDING SCHEDULE (BS 8666:2005)", 2.8, bold=True)
    cols = [("Member", 20), ("Bar\nmark", 10), ("Type &\nsize", 13), ("No. of\nmbrs", 11), ("No. in\neach", 11),
            ("Total\nno.", 10), ("Length\n(mm)", 15), ("Shape\ncode", 11), ("A\n(mm)", 14), ("B\n(mm)", 14),
            ("C\n(mm)", 12), ("r\n(mm)", 10), ("Mass\n(kg)", 13)]
    used = sum(c[1] for c in cols)
    cols.append(("Description", w - used))
    top = y + 5.5
    rh, hh = 4.9, 7.5
    rows = d["schedule"]
    n = len(rows)
    tot_h = hh + rh * (n + 1)
    sh.rect(x, top, w, tot_h, "TABLE", lw=0.3)
    cx = x
    for i, (name, cw) in enumerate(cols):
        if i:
            sh.line(cx, top, cx, top + tot_h - rh, "TABLE")
        for j, part in enumerate(name.split("\n")):
            sh.text(cx + cw / 2 if i < len(cols) - 1 else cx + 1.5, top + 3.0 + j * 2.7, part, 1.8,
                    anchor="middle" if i < len(cols) - 1 else "start", bold=True)
        cx += cw
    sh.line(x, top + hh, x + w, top + hh, "TABLE", w=0.3)
    for r_i, r in enumerate(rows):
        ry = top + hh + rh * r_i
        if r_i:
            sh.line(x, ry, x + w, ry, "TABLE", w=0.1)
        mem = r.get("member", d.get("mark", ""))
        prev = rows[r_i - 1].get("member", d.get("mark", "")) if r_i else None
        vals = [mem if mem != prev else "", r["mark"], r["type"], r["n_mbr"], r["n_each"], r["total"],
                r["length"], r["shape"], r["A"], r["B"] or "", r["C"] or "", r["r"], f"{r['mass']:.1f}",
                r["desc"] + (f" ({r['note']})" if r["note"] else "")]
        cx = x
        for i, (v, (_, cw)) in enumerate(zip(vals, cols)):
            s = str(v)
            if i == len(cols) - 1:
                cap = int(cw / (1.75 * 0.5))
                s = s if len(s) <= cap else s[:cap - 1] + "…"
                sh.text(cx + 1.5, ry + 3.4, s, 1.75)
            else:
                sh.text(cx + cw / 2, ry + 3.4, s, 1.9, anchor="middle")
            cx += cw
    ry = top + hh + rh * n
    sh.line(x, ry, x + w, ry, "TABLE", w=0.3)
    tot = "   ".join(f"{t['type']}: {t['mass']:.1f} kg" for t in d["totals"])
    total = sum(t["mass"] for t in d["totals"])
    sh.text(x + 1.5, ry + 3.4, f"Total mass {total:.1f} kg   ({tot})", 1.9, bold=True)
    # design check summary under the schedule
    cy = ry + rh + 6
    if cy > y + h - 10:
        return
    sh.text(x, cy, "DESIGN CHECKS (ULS)", 2.6, bold=True)
    cy += 2
    room = int((y + h - cy) // 3.6)
    items = d["checks"]
    half = (len(items) + 1) // 2 if len(items) > room else len(items)
    for i, c in enumerate(items[: 2 * room]):
        col = 0 if i < half else 1
        yy = cy + 3.4 + (i - col * half) * 3.6
        xx = x + col * (w / 2)
        mark = "OK" if c["ok"] else "FAIL"
        unit = f" {c['unit']}" if c["unit"] else ""
        txt = f"{c['name']}: {c['demand']:.4g} {c['op']} {c['capacity']:.4g}{unit}  η={c['util']:.2f}"
        cap = int((w / 2 if len(items) > room else w) / (1.75 * 0.5)) - 6
        sh.text(xx + 1, yy, txt if len(txt) <= cap else txt[:cap - 1] + "…", 1.75)
        sh.text(xx + (w / 2 if len(items) > room else w) - 2, yy, mark, 1.75, anchor="end", bold=not c["ok"])


def shapes_block(sh: Sheet, d: dict, x=15, y=150, w=145, h=92):
    sh.text(x, y + 3, "BAR SHAPES AND HOOK DETAILS", 2.8, bold=True)
    used: dict[str, list[dict]] = {}
    for r in d["schedule"]:
        used.setdefault(r["shape"], []).append(r)
    boxes = []
    for code in ("00", "11", "21", "51"):
        if code in used:
            boxes.append(("shape", code, used[code]))
    mains = [r for r in d["schedule"] if r["shape"] in ("11", "21")]
    if mains:
        boxes.append(("bend", mains[0]["shape"], [max(mains, key=lambda r: r["dia"])]))
    links = used.get("51")
    if links:
        boxes.append(("hook", "51", [links[0]]))
    boxes = boxes[:6]
    bw, bh = (w - 2) / 3, (h - 8) / 2
    for i, (kind, code, rows) in enumerate(boxes):
        bx, by = x + (i % 3) * (bw + 1), y + 6 + (i // 3) * (bh + 1)
        sh.rect(bx, by, bw, bh, "TABLE", lw=0.15)
        marks = ", ".join(r["mark"] for r in rows)
        cx, cy = bx + bw / 2, by + bh / 2 + 1
        if kind == "shape":
            sh.text(bx + 1.5, by + 3.2, f"Shape code {code}", 2.0, bold=True)
            sh.text(bx + 1.5, by + bh - 1.8, f"Marks {marks}", 1.7)
            if code == "00":
                sh.line(bx + 6, cy, bx + bw - 6, cy, "REBAR")
                sh.dim(bx + 6, cy, bx + bw - 6, cy, -4, "A")
                sh.text(cx, cy + 9, "L = A", 1.8, anchor="middle")
            elif code == "11":
                pts = [(bx + 7, cy - 9), (bx + 7, cy + 4), (bx + bw - 6, cy + 4)]
                sh.poly(pts, "REBAR")
                sh.text(bx + 4.5, cy - 2, "B", 2.0, anchor="middle")
                sh.text(cx + 2, cy + 8, "A", 2.0, anchor="middle")
                sh.text(cx + 8, cy - 6, "L = A + B − 0.5r − d", 1.7, anchor="middle")
            elif code == "21":
                pts = [(bx + 7, cy - 8), (bx + 7, cy + 4), (bx + bw - 7, cy + 4), (bx + bw - 7, cy - 8)]
                sh.poly(pts, "REBAR")
                sh.text(bx + 4.5, cy - 2, "A", 2.0, anchor="middle")
                sh.text(bx + bw - 4.5, cy - 2, "C", 2.0, anchor="middle")
                sh.text(cx, cy + 8, "B", 2.0, anchor="middle")
                sh.text(cx, cy - 5, "L = A + B + C − r − 2d", 1.7, anchor="middle")
            elif code == "51":
                x1, y1, x2, y2 = bx + 9, by + 7, bx + bw - 14, by + bh - 9
                sh.poly([(x1 + 3, y1), (x2, y1), (x2, y2), (x1, y2), (x1, y1 + 3)], "LINK", w=0.4)
                sh.poly([(x1, y1 + 3), (x1 + 0.5, y1 + 0.7), (x1 + 3, y1), (x1 + 6, y1 + 3)], "LINK", w=0.4)
                sh.poly([(x1 + 3, y1), (x1 + 0.8, y1 + 1.4), (x1 + 3.6, y1 + 5)], "LINK", w=0.4)
                sh.text((x1 + x2) / 2, y2 + 3.2, "A", 2.0, anchor="middle")
                sh.text(x2 + 1.8, (y1 + y2) / 2, "B", 2.0)
                sh.text(x1 + 7.5, y1 + 4.5, "C", 1.8)
                sh.text(x2 + 1.2, y1 + 3, "L = 2(A+B+C)", 1.6)
                sh.text(x2 + 1.2, y1 + 5.4, "− 2.5r − 5d", 1.6)
        elif kind == "bend":
            r = rows[0]
            dia, rr = r["dia"], r["r"]
            sh.text(bx + 1.5, by + 3.2, "Standard 90° bend", 2.0, bold=True)
            k = min((bh - 14) / (rr + dia + 14 * dia), 0.09)
            ox, oy = bx + 10, by + bh - 9
            R = (rr + dia / 2) * k
            pts = [(ox + bw - 18, oy)]
            for j in range(0, 11):
                a = math.pi / 2 * j / 10
                pts.append((ox + R - R * math.sin(a) + 0 * j, oy - R + R * math.cos(a)))
            pts.append((ox, oy - R - 12 * dia * k))
            pts = [(p[0], p[1]) for p in pts]
            sh.poly(pts, "REBAR", w=max(dia * k, 0.5))
            sh.text(ox + R + 2, oy - R - 1, f"r = {rr}", 1.8)
            sh.text(ox + 2, oy - R - 12 * dia * k + 2.5, f"≥ {12 * dia:.0f} (12d)", 1.7)
            sh.text(bx + 1.5, by + bh - 1.8, f"{r['type']}: internal radius {rr} mm", 1.7)
        elif kind == "hook":
            r = rows[0]
            sh.text(bx + 1.5, by + 3.2, "Link 135° hook", 2.0, bold=True)
            ox, oy = bx + 12, by + 10
            sh.poly([(ox + bw - 22, oy), (ox, oy), (ox, oy + bh - 18)], "LINK", w=0.45)
            sh.poly([(ox + 2, oy - 0.2), (ox + 0.4, oy + 1), (ox + 7, oy + 7.5)], "LINK", w=0.45)
            sh.circle(ox + 1.6, oy + 1.6, 1.0, "REBAR")
            sh.text(ox + 8.5, oy + 9, f"C = {r['C']} mm", 1.8)
            sh.text(ox + 3, oy + bh - 21, f"r = {r['r']} mm", 1.8)
            sh.text(bx + 1.5, by + bh - 1.8, f"{r['type']} links, hooks around a corner bar", 1.7)


# ---------------------------------------------------------------------------
# element views
# ---------------------------------------------------------------------------
def beam_views(sh: Sheet, d: dict) -> list[int]:
    lay = d["layout"]
    L, Ln, b, h, cov = lay["L"], lay["Ln"], lay["b"], lay["h"], lay["cover"]
    (sl, sr) = lay["supports"]
    wl, wr = sl["w"], sr["w"]
    bars = lay["bars"]
    tl0, tr0, bb0 = bars["top"][0], bars["top"][1], bars["bottom"]
    xmin = min(-wl - 0.3, tl0["x0"] - 0.15, bb0["x0"] - 0.15)
    xmax = max(Ln + wr + 0.3, tr0["x1"] + 0.15, bb0["x1"] + 0.15)
    col_up, col_dn = 0.3, h + 0.35
    sc = max(pick_scale(xmax - xmin, 345, 10), pick_scale(col_up + col_dn, 46, 10))
    v = View(40 + (345 - (xmax - xmin) * 1000 / sc) / 2, 30 + col_up * 1000 / sc, sc, xmin, 0.0)
    sh.title(15, 19, f"ELEVATION – BEAM {d['mark']}", sc)
    top_y, bot_y = v.Y(0), v.Y(-h)
    # supports
    for x0, w, s in ((-wl, wl, sl), (Ln, wr, sr)):
        if w <= 0:
            continue
        if s["type"] == "column":
            sh.rect(v.X(x0), v.Y(col_up), v.L(w), v.L(col_up + col_dn), "CONC", fill="#f2f2f2")
            sh.break_line(v.X(x0) - 1, v.Y(col_up), v.X(x0 + w) + 1, v.Y(col_up))
            sh.break_line(v.X(x0) - 1, v.Y(-col_dn), v.X(x0 + w) + 1, v.Y(-col_dn))
            sh.line(v.X(x0 + w / 2), v.Y(col_up + 0.05), v.X(x0 + w / 2), v.Y(-col_dn - 0.05), "CENTRE",
                    dash="6 1.5 1.5 1.5")
        else:
            sh.rect(v.X(x0), top_y, v.L(w), v.L(h), "CONC", fill="#f2f2f2")
    # beam and slab
    sh.line(v.X(xmin), top_y, v.X(xmax), top_y, "CONC")
    sh.line(v.X(0), bot_y, v.X(Ln), bot_y, "CONC")
    for side, xe, xf in ((0, xmin, -wl), (1, xmax, Ln + wr)):
        cont = lay["supports"][side]["end"] == "internal"
        depth = h if cont else max(lay["t_slab"], 0.1)
        if cont:
            sh.line(v.X(min(xe, xf)), bot_y, v.X(max(xe, xf)), bot_y, "CONC")
        sh.break_line(v.X(xe), top_y - 0.5, v.X(xe), v.Y(-depth) + 0.5)
    if lay["t_slab"] > 0:
        sh.line(v.X(xmin), v.Y(-lay["t_slab"]), v.X(0 if wl else xmin), v.Y(-lay["t_slab"]), "HIDDEN", dash="2 1")
        sh.line(v.X(0), v.Y(-lay["t_slab"]), v.X(Ln), v.Y(-lay["t_slab"]), "HIDDEN", dash="2 1")
        sh.line(v.X(Ln + wr), v.Y(-lay["t_slab"]), v.X(xmax), v.Y(-lay["t_slab"]), "HIDDEN", dash="2 1")
    lk = bars["links"]
    ld = lk["dia"]
    # links
    xs = []
    for i in range(lk["n_end"]):
        xs += [lk["first"] + i * lk["s_end"], Ln - lk["first"] - i * lk["s_end"]]
    z = lk["zone"]
    if lk["n_mid"]:
        span = (Ln - 2 * z)
        for i in range(1, lk["n_mid"] + 1):
            xs.append(z + span * i / (lk["n_mid"] + 1))
    for x in xs:
        sh.line(v.X(x), v.Y(-cov), v.X(x), v.Y(-h + cov), "LINK")
    # bottom bars
    bb = bars["bottom"]
    yb = -h + cov + ld + bb["dia"] / 2
    pts = []
    if bb["hookL"]:
        pts.append(v.P(bb["x0"], yb + bb["hookL"]))
    pts += [v.P(bb["x0"], yb), v.P(bb["x1"], yb)]
    if bb["hookR"]:
        pts.append(v.P(bb["x1"], yb + bb["hookR"]))
    sh.poly(pts, "REBAR", w=0.55)
    if bb["layers"] > 1:
        yb2 = yb + bb["dia"] + 0.025
        sh.line(v.X(0.05), v.Y(yb2), v.X(Ln - 0.05), v.Y(yb2), "REBAR", w=0.45)
    # top bars
    yt = -cov - ld - max(t["dia"] for t in bars["top"]) / 2
    for t in bars["top"]:
        pts = []
        if t["hookL"]:
            pts.append(v.P(t["x0"], yt - t["hookL"]))
        pts += [v.P(t["x0"], yt), v.P(t["x1"], yt)]
        if t["hookR"]:
            pts.append(v.P(t["x1"], yt - t["hookR"]))
        sh.poly(pts, "TOPBAR", w=0.55)
    hg = bars.get("hanger")
    off = 0.9 / v.k
    if hg:
        sh.line(v.X(hg["x0"]), v.Y(yt - off), v.X(hg["x1"]), v.Y(yt - off), "TOPBAR", w=0.4)
    # labels
    tl, tr_ = bars["top"]
    lab_y = top_y - 13
    sh.leader(v.X(max(tl["x0"], -wl) + 0.15), v.Y(yt), v.X(max(tl["x0"], -wl) + 0.15) + 6, lab_y,
              f"{tl['n']} {tl['bar']}-{tl['mark']}")
    sh.leader(v.X(min(tr_["x1"], Ln + wr) - 0.15), v.Y(yt), v.X(min(tr_["x1"], Ln + wr) - 0.15) - 6, lab_y,
              f"{tr_['n']} {tr_['bar']}-{tr_['mark']}", anchor="end")
    if hg:
        sh.leader(v.X(Ln / 2), v.Y(yt - off), v.X(Ln / 2) + 4, lab_y, f"{hg['n']} {hg['bar']}-{hg['mark']}")
    # dimensions of top bar extension beyond the faces
    sh.dim(v.X(0), top_y, v.X(tl["x1"]), top_y, 7.5, f"{tl['x1'] * 1000:.0f}", h=1.8)
    sh.dim(v.X(tr_["x0"]), top_y, v.X(Ln), top_y, 7.5, f"{(Ln - tr_['x0']) * 1000:.0f}", h=1.8)
    # links zone dims and bottom bar label
    yd = bot_y + 4.5
    if lk["n_end"]:
        sh.dim(v.X(0), bot_y, v.X(z), bot_y, -7.5, f"{lk['n_end']} {lk['bar']}-{lk['mark']} @ {lk['s_end'] * 1000:.0f}",
               h=1.7)
        sh.dim(v.X(Ln - z), bot_y, v.X(Ln), bot_y, -7.5,
               f"{lk['n_end']} {lk['bar']}-{lk['mark']} @ {lk['s_end'] * 1000:.0f}", h=1.7)
    if lk["n_mid"]:
        sh.dim(v.X(z), bot_y, v.X(Ln - z), bot_y, -7.5,
               f"{lk['n_mid']} {lk['bar']}-{lk['mark']} @ {lk['s_mid'] * 1000:.0f}", h=1.7)
    sh.leader(v.X(Ln * 0.62), v.Y(yb), v.X(Ln * 0.62) + 5, yd + 7, f"{bb['n']} {bb['bar']}-{bb['mark']}"
              + (" (2 layers)" if bb["layers"] > 1 else ""))
    # overall dims
    ydim = max(v.Y(-col_dn) + 3, bot_y + 13)
    chain = [(-wl, 0, f"{wl * 1000:.0f}"), (0, Ln, f"{Ln * 1000:.0f} clear"), (Ln, Ln + wr, f"{wr * 1000:.0f}")]
    for a, b_, s in chain:
        if b_ - a > 1e-6:
            sh.dim(v.X(a), ydim, v.X(b_), ydim, -3, s, h=1.8)
    sh.dim(v.X(-wl / 2), ydim + 5, v.X(Ln + wr / 2), ydim + 5, -3, f"{L * 1000:.0f} c/c", h=1.8)
    sh.dim(v.X(xmax) + 2, top_y, v.X(xmax) + 2, bot_y, -4, f"{h * 1000:.0f}", h=1.8)
    # section marks
    cuts = [("A", min(max(Ln * 0.12, 0.2), Ln / 3)), ("B", Ln / 2), ("C", Ln - min(max(Ln * 0.12, 0.2), Ln / 3))]
    for lab, x in cuts:
        sh.section_mark(v.X(x), top_y - 3.5, bot_y + 2.5, lab)
    # sections
    ssc = max(pick_scale(b + 0.5, 70, 10), pick_scale(h + 0.05, 28, 10))
    for i, (lab, x) in enumerate(cuts):
        top = tl if lab == "A" else (tr_ if lab == "C" else None)
        if top is None:
            top = {"n": hg["n"], "bar": hg["bar"], "dia": hg["dia"], "mark": hg["mark"]} if hg else tl
        cx = 60 + i * 120
        vs = View(cx, 106, ssc, 0.0, 0.0)
        sh.title(cx - 45, 104, f"SECTION {lab}-{lab}", ssc)
        draw_rect_section(sh, vs, b, h, cov, ld, top, bb, lay["t_slab"], lk)
    return [sc, ssc]


def draw_rect_section(sh, vs: View, b, h, cov, ld, top, bot, t_slab, lk):
    fl = 0.2 if t_slab > 0 else 0.0
    pts = [(-b / 2, 0), (-b / 2 - fl, 0), (-b / 2 - fl, -t_slab), (-b / 2, -t_slab), (-b / 2, -h), (b / 2, -h),
           (b / 2, -t_slab), (b / 2 + fl, -t_slab), (b / 2 + fl, 0)] if fl else \
        [(-b / 2, 0), (-b / 2, -h), (b / 2, -h), (b / 2, 0)]
    ox = vs.ox
    P = lambda x, y: (ox + vs.L(x), vs.Y(y) + 4)  # noqa: E731
    sh.poly([P(*p) for p in pts], "CONC", closed=True, fill="#f4f4f4")
    if fl:
        for xx in (-b / 2 - fl, b / 2 + fl):
            sh.break_line(P(xx, 0)[0], P(xx, 0)[1] - 0.6, P(xx, -t_slab)[0], P(xx, -t_slab)[1] + 0.6)
    c = cov + ld / 2
    sh.rect(P(-b / 2 + c, 0)[0], P(0, -c)[1], vs.L(b - 2 * c), vs.L(h - 2 * c), "LINK", lw=0.35)
    inner = b / 2 - cov - ld

    def row(n, dia, y):
        if n == 1:
            xs_ = [0.0]
        else:
            xs_ = [-inner + dia / 2 + (2 * inner - dia) * k / (n - 1) for k in range(n)]
        for xx in xs_:
            sh.circle(*P(xx, y), bar_r(vs, dia), "REBAR")

    yt = -cov - ld - top["dia"] / 2
    row(top["n"], top["dia"], yt)
    yb = -h + cov + ld + bot["dia"] / 2
    per = bot.get("per") or bot["n"]
    row(min(bot["n"], per), bot["dia"], yb)
    if bot["n"] > per:
        row(bot["n"] - per, bot["dia"], yb + bot["dia"] + 0.025)
    xr = P(b / 2 + fl, 0)[0] + 3
    sh.leader(*P(inner - top["dia"] / 2, yt), xr, P(0, yt)[1] - 2, f"{top['n']} {top['bar']}-{top['mark']}", h=1.9)
    sh.leader(*P(inner - bot["dia"] / 2, yb), xr, P(0, yb)[1] + 2, f"{bot['n']} {bot['bar']}-{bot['mark']}", h=1.9)
    sh.leader(*P(b / 2 - c, -h / 2), xr, P(0, -h / 2)[1], f"{lk['bar']}-{lk['mark']} links", h=1.9)
    sh.dim(*P(-b / 2, -h), *P(b / 2, -h), -3.5, f"{b * 1000:.0f}", h=1.8)
    sh.dim(*P(-b / 2 - fl, -h), *P(-b / 2 - fl, 0), -3.5, f"{h * 1000:.0f}", h=1.8)
    sh.text(P(0, -h)[0], P(0, -h)[1] + 8.5, f"cover {cov * 1000:.0f}", 1.7, anchor="middle")


def column_views(sh: Sheet, d: dict) -> list[int]:
    lay = d["layout"]
    b, h, Hs, cov = lay["b"], lay["h"], lay["H"], lay["cover"]
    mn, lk = lay["main"], lay["links"]
    bd = max(lay["beam_depth"], 0.3)
    top_ext = max(mn["top_ext"], 0)
    total = Hs + top_ext + 0.35 + 0.35
    sc = pick_scale(total, 212, 10)
    v = View(70, 27 + (Hs + top_ext + 0.35) * 1000 / sc, sc, 0.0, 0.0)
    sh.title(15, 19, f"ELEVATION – COLUMN {d['mark']}", sc)
    x0, x1 = -b / 2, b / 2
    # column outline
    sh.rect(v.X(x0), v.Y(Hs - bd), v.L(b), v.L(Hs - bd), "CONC", fill="#f7f7f7")
    # floor beam/slab at the top
    sh.rect(v.X(x0 - 0.45), v.Y(Hs), v.L(b + 0.9), v.L(bd), "CONC", fill="#f0f0f0")
    for xx in (x0 - 0.45, x1 + 0.45):
        sh.break_line(v.X(xx), v.Y(Hs) - 0.5, v.X(xx), v.Y(Hs - bd) + 0.5)
    if lay["has_above"]:
        sh.rect(v.X(x0), v.Y(Hs + 0.35), v.L(b), v.L(0.35), "CONC")
        sh.break_line(v.X(x0) - 1, v.Y(Hs + 0.35), v.X(x1) + 1, v.Y(Hs + 0.35))
    # base
    if lay["on_footing"]:
        sh.rect(v.X(x0 - 0.5), v.Y(0), v.L(b + 1.0), v.L(0.3), "CONC", fill="#f0f0f0")
        sh.text(v.X(x1 + 0.5) + 2, v.Y(-0.15), "footing", 1.8)
    else:
        sh.rect(v.X(x0 - 0.45), v.Y(0), v.L(b + 0.9), v.L(0.3), "CONC", fill="#f0f0f0")
        sh.text(v.X(x1 + 0.45) + 2, v.Y(-0.15), "floor below", 1.8)
    for xx in (x0 - (0.5 if lay["on_footing"] else 0.45), x1 + (0.5 if lay["on_footing"] else 0.45)):
        sh.break_line(v.X(xx), v.Y(0) - 0.5, v.X(xx), v.Y(-0.3) + 0.5)
    sh.line(v.X(0), v.Y(-0.35), v.X(0), v.Y(Hs + 0.45), "CENTRE", dash="6 1.5 1.5 1.5")
    # main bars
    xb = b / 2 - cov - lk["dia"] - mn["dia"] / 2
    for sgn in (-1, 1):
        x = sgn * xb
        if lay["has_above"]:
            sh.line(v.X(x), v.Y(0), v.X(x), v.Y(Hs + mn["top_ext"]), "REBAR", w=0.55)
        else:
            sh.poly([v.P(x, 0), v.P(x, Hs - cov - lk["dia"]), v.P(x - sgn * mn["bend"], Hs - cov - lk["dia"])],
                    "REBAR", w=0.55)
        # bars from below (lap) offset
        xo = x - sgn * 0.9 / v.k
        sh.line(v.X(xo), v.Y(-0.3), v.X(xo), v.Y(mn["lap"]), "REBAR", dash="2 0.8", w=0.4)
    # links
    s, se, zone = lk["s"], lk["s_end"], lk["zone"]
    y = 0.05
    ys = []
    while y < Hs - bd:
        ys.append(y)
        y += se if (y < zone or y > Hs - bd - zone) else s
    for y in ys:
        sh.line(v.X(x0 + cov), v.Y(y), v.X(x1 - cov), v.Y(y), "LINK")
    for y in [Hs - bd + 0.1, Hs - 0.1]:
        if y < Hs:
            sh.line(v.X(x0 + cov), v.Y(y), v.X(x1 - cov), v.Y(y), "LINK", dash="1.5 0.8")
    # labels and dims
    sh.leader(v.X(xb), v.Y(Hs * 0.55), v.X(xb) + 14, v.Y(Hs * 0.55), f"{mn['n']} {mn['bar']}-{mn['mark']}")
    sh.leader(v.X(x0 + cov + 0.02), v.Y(Hs * 0.35), v.X(x1) + 14, v.Y(Hs * 0.35),
              f"{lk['bar']}-{lk['mark']} @ {s * 1000:.0f}" + (f" ({se * 1000:.0f} at ends)" if se != s else ""))
    sh.leader(v.X(-xb), v.Y(mn["lap"] * 0.5), v.X(-xb) - 10, v.Y(mn["lap"] * 0.5) - 6,
              "bars from below", anchor="end")
    xd = v.X(x0 - 0.5) - 6
    sh.dim(xd, v.Y(0), xd, v.Y(Hs), 0, f"{Hs * 1000:.0f}", h=1.8)
    sh.dim(v.X(x1) + 4, v.Y(0), v.X(x1) + 4, v.Y(mn["lap"]), 0, f"lap {mn['lap'] * 1000:.0f}", h=1.7)
    if lay["has_above"]:
        sh.dim(v.X(x1 + 0.45) + 4, v.Y(Hs), v.X(x1 + 0.45) + 4, v.Y(Hs + mn["top_ext"]), 0,
               f"{mn['top_ext'] * 1000:.0f}", h=1.7)
    # section
    ssc = pick_scale(max(b, h) + 0.15, 70, 5)
    vs = View(190, 60, ssc)
    sh.title(150, 19, "TYPICAL SECTION", ssc)
    cx, cy = 190, 62
    P = lambda x, y: (cx + vs.L(x), cy - vs.L(y))  # noqa: E731
    sh.rect(*P(-b / 2, h / 2), vs.L(b), vs.L(h), "CONC", fill="#f4f4f4")
    c = cov + lk["dia"] / 2
    sh.rect(*P(-b / 2 + c, h / 2 - c), vs.L(b - 2 * c), vs.L(h - 2 * c), "LINK", lw=0.35)
    ib, ih = b / 2 - cov - lk["dia"] - mn["dia"] / 2, h / 2 - cov - lk["dia"] - mn["dia"] / 2
    pos = set()
    for k in range(mn["nb"]):
        xx = -ib + 2 * ib * k / (mn["nb"] - 1)
        pos.add((round(xx, 4), round(ih, 4)))
        pos.add((round(xx, 4), round(-ih, 4)))
    for k in range(mn["nh"]):
        yy = -ih + 2 * ih * k / (mn["nh"] - 1)
        pos.add((round(ib, 4), round(yy, 4)))
        pos.add((round(-ib, 4), round(yy, 4)))
    for xx, yy in pos:
        sh.circle(*P(xx, yy), bar_r(vs, mn["dia"]), "REBAR")
    if lk.get("inner"):
        sh.rect(*P(-ib / 2 - 0.01, h / 2 - c), vs.L(ib + 0.02), vs.L(h - 2 * c), "LINK", lw=0.3, dash="1.5 0.6")
    sh.leader(*P(ib, ih), P(b / 2, 0)[0] + 8, P(0, h / 2)[1] - 3, f"{mn['n']} {mn['bar']}-{mn['mark']}")
    sh.leader(*P(b / 2 - c, -h / 4), P(b / 2, 0)[0] + 8, P(0, -h / 4)[1] + 4, f"{lk['bar']}-{lk['mark']} links")
    if lk.get("inner"):
        sh.leader(*P(0, -h / 2 + c), P(b / 2, 0)[0] + 8, P(0, -h / 2)[1] + 4, f"inner {lk['bar']}-{lk['inner']}")
    sh.dim(*P(-b / 2, -h / 2), *P(b / 2, -h / 2), -4, f"{b * 1000:.0f}", h=1.8)
    sh.dim(*P(-b / 2, -h / 2), *P(-b / 2, h / 2), 4, f"{h * 1000:.0f}", h=1.8)
    sh.text(P(0, -h / 2)[0], P(0, -h / 2)[1] + 9, f"cover {cov * 1000:.0f} to links", 1.8, anchor="middle")
    # design summary
    f = d["forces"]
    yy = 118
    sh.text(150, yy, "DESIGN ACTIONS (ULS)", 2.4, bold=True)
    sh.text(150, yy + 5, f"N = {f['N'] / 1e3:.0f} kN    M = {f['M'] / 1e3:.1f} kNm", 2.1)
    sh.text(150, yy + 10, f"Storey height {Hs * 1000:.0f} mm, section {b * 1000:.0f} × {h * 1000:.0f} mm", 2.0)
    return [sc, ssc]


def slab_views(sh: Sheet, d: dict) -> list[int]:
    lay = d["layout"]
    lx, ly, t, cov = lay["lx"], lay["ly"], lay["t"], lay["cover"]
    bars = dict(lay["bars"])
    short_x = lay["short_is_x"]
    rotated = ly > lx
    if rotated:  # draw the long side horizontally
        lx, ly = ly, lx
        short_x = not short_x
        bars["T_x"], bars["T_y"] = bars["T_y"], bars["T_x"]
    bw = 0.25
    sc = max(pick_scale(lx + 0.9, 225, 10), pick_scale(ly + 0.7, 108, 10))
    v = View(25 + (225 - (lx + 0.9) * 1000 / sc) / 2, 140, sc, -0.45, -0.45)
    ax0, ay0 = 20, 136
    sh.line(ax0, ay0, ax0 + 8, ay0, "DIM", w=0.3)
    sh.line(ax0, ay0, ax0, ay0 - 8, "DIM", w=0.3)
    sh.text(ax0 + 9, ay0 + 0.8, "y" if rotated else "x", 2.0)
    sh.text(ax0 - 0.8, ay0 - 9, "x" if rotated else "y", 2.0, anchor="middle")
    sh.title(15, 19, f"PLAN – SLAB {d['mark']} ({lay['kind']})", sc)
    # supporting beams (hidden) and panel
    for (xa, ya, xb, yb) in ((0, 0, lx, 0), (0, ly, lx, ly), (0, 0, 0, ly), (lx, 0, lx, ly)):
        if ya == yb:
            sh.rect(v.X(xa - bw / 2), v.Y(ya + bw / 2), v.L(lx + bw), v.L(bw), "HIDDEN", dash="2 1")
        else:
            sh.rect(v.X(xa - bw / 2), v.Y(yb + bw / 2), v.L(bw), v.L(ly + bw), "HIDDEN", dash="2 1")
        sh.line(v.X(xa) - (3 if ya == yb else 0), v.Y(ya) + (0 if ya == yb else 3),
                v.X(xb) + (3 if ya == yb else 0), v.Y(yb) - (0 if ya == yb else 3), "CENTRE", dash="6 1.5 1.5 1.5")
    sh.rect(v.X(-bw / 2), v.Y(ly + bw / 2), v.L(lx + bw), v.L(ly + bw), "CONC")
    for key, along_x, frac, lab in (("B_short", short_x, 0.38, "B1"), ("B_long", not short_x, 0.62, "B2")):
        bb = bars[key]
        if along_x:
            y = ly * frac
            sh.line(v.X(-bw / 2 + cov), v.Y(y), v.X(lx + bw / 2 - cov), v.Y(y), "REBAR", w=0.55)
            xd = lx * (0.25 if lab == "B1" else 0.75)
            sh.line(v.X(xd), v.Y(0.05), v.X(xd), v.Y(ly - 0.05), "DIM")
            for yy in (0.05, ly - 0.05):
                sh.line(v.X(xd) - 1.2, v.Y(yy), v.X(xd) + 1.2, v.Y(yy), "DIM", w=0.3)
            sh.circle(v.X(xd), v.Y(y), 0.7, "DIM")
            sh.text(v.X(lx * 0.45), v.Y(y) - 1.5, f"{bb['n']} {bb['bar']}-{bb['mark']}-{bb['s'] * 1000:.0f} {lab}",
                    2.2, anchor="start")
        else:
            x = lx * frac
            sh.line(v.X(x), v.Y(-bw / 2 + cov), v.X(x), v.Y(ly + bw / 2 - cov), "REBAR", w=0.55)
            yd = ly * (0.25 if lab == "B1" else 0.8)
            sh.line(v.X(0.05), v.Y(yd), v.X(lx - 0.05), v.Y(yd), "DIM")
            for xx in (0.05, lx - 0.05):
                sh.line(v.X(xx), v.Y(yd) - 1.2, v.X(xx), v.Y(yd) + 1.2, "DIM", w=0.3)
            sh.circle(v.X(x), v.Y(yd), 0.7, "DIM")
            sh.text(v.X(x) - 1.5, v.Y(ly * 0.08), f"{bb['n']} {bb['bar']}-{bb['mark']}-{bb['s'] * 1000:.0f} {lab}",
                    2.2, anchor="start", rot=-90)
    # top edge bars (dashed)
    for key, edge in (("T_x", "x"), ("T_y", "y")):
        tb = bars[key]
        e = tb["e"]
        lab = f"{tb['n'] // 2} {tb['bar']}-{tb['mark']}-{tb['s'] * 1000:.0f} T1 (each edge)"
        if edge == "x":  # bars across the x-edges (y = 0 and y = ly), running in y
            xm = lx * 0.15
            for y0, sgn in ((0, 1), (ly, -1)):
                sh.line(v.X(xm), v.Y(y0 - sgn * (bw / 2 - cov)), v.X(xm), v.Y(y0 + sgn * e), "TOPBAR", dash="3 1",
                        w=0.5)
            sh.text(v.X(xm) + 1.5, v.Y(e) - 1.0, lab, 1.9)
        else:
            ym = ly * 0.85
            for x0, sgn in ((0, 1), (lx, -1)):
                sh.line(v.X(x0 - sgn * (bw / 2 - cov)), v.Y(ym), v.X(x0 + sgn * e), v.Y(ym), "TOPBAR", dash="3 1",
                        w=0.5)
            sh.text(v.X(lx - e) - 1.0, v.Y(ym) - 1.5, lab, 1.9, anchor="end")
    sh.dim(v.X(0), v.Y(-bw / 2), v.X(lx), v.Y(-bw / 2), -8, f"{lx * 1000:.0f}", h=1.9)
    sh.dim(v.X(lx + bw / 2), v.Y(ly), v.X(lx + bw / 2), v.Y(0), 8, f"{ly * 1000:.0f}", h=1.9)
    sh.text(v.X(lx * 0.8), v.Y(ly * 0.25), f"t = {t * 1000:.0f}", 2.4, anchor="middle", bold=True)
    # edge section
    ssc = 20 if t <= 0.3 else 25
    vs = View(285, 60, ssc, -0.25, 0.0)
    sh.title(258, 19, "SECTION A-A (edge detail)", ssc)
    bh = 0.45
    sh.poly([vs.P(-bw / 2, 0), vs.P(-bw / 2, -bh), vs.P(bw / 2, -bh), vs.P(bw / 2, -t), vs.P(1.6, -t)], "CONC")
    sh.line(*vs.P(-bw / 2, 0), *vs.P(1.6, 0), "CONC")
    sh.break_line(*vs.P(1.6, 0.0), *vs.P(1.6, -t))
    bs = bars["B_short"]
    bl = bars["B_long"]
    yb = -t + cov + bs["dia"] / 2
    sh.line(*vs.P(-bw / 2 + cov, yb), *vs.P(1.6, yb), "REBAR", w=0.5)
    x = 0.12
    while x < 1.55:
        sh.circle(*vs.P(x, yb + bs["dia"] / 2 + bl["dia"] / 2), bar_r(vs, bl["dia"]), "REBAR")
        x += bl["s"]
    tb = bars["T_x"]
    yt = -cov - tb["dia"] / 2
    leg = max(t - 2 * cov, 0.05)
    sh.poly([vs.P(-bw / 2 + cov, yt - leg), vs.P(-bw / 2 + cov, yt), vs.P(bw / 2 + tb["e"], yt)], "TOPBAR", w=0.5)
    sh.rect(vs.X(-bw / 2 + cov), vs.Y(-cov), vs.L(bw - 2 * cov), vs.L(bh - 2 * cov), "LINK", lw=0.25, dash="1.5 0.6")
    sh.leader(*vs.P(0.9, yb), vs.X(0.9) + 6, vs.Y(-t) + 9, f"{bs['bar']}-{bs['mark']}-{bs['s'] * 1000:.0f} B1")
    sh.leader(*vs.P(0.12 + bl["s"], yb + bs["dia"]), vs.X(0.5), vs.Y(-t) + 14,
              f"{bl['bar']}-{bl['mark']}-{bl['s'] * 1000:.0f} B2")
    sh.leader(*vs.P(0.5, yt), vs.X(0.6) + 4, vs.Y(0) - 7, f"{tb['bar']}-{tb['mark']}-{tb['s'] * 1000:.0f} T1")
    sh.dim(*vs.P(bw / 2, 0), *vs.P(bw / 2 + tb["e"], 0), 4, f"{tb['e'] * 1000:.0f}", h=1.7)
    sh.dim(*vs.P(1.6, -t), *vs.P(1.6, 0), -4, f"{t * 1000:.0f}", h=1.7)
    sh.text(vs.X(0), vs.Y(-bh) + 4, "supporting beam", 1.8, anchor="middle")
    f = d["forces"]
    yy = 112
    sh.text(258, yy, "DESIGN ACTIONS (ULS)", 2.4, bold=True)
    sh.text(258, yy + 5, f"n = {f['q'] / 1e3:.2f} kPa   Msx = {f['Mx'] / 1e3:.2f}   Msy = {f['My'] / 1e3:.2f} kNm/m",
            2.0)
    sh.text(258, yy + 9.5, f"V = {f['V'] / 1e3:.1f} kN/m", 2.0)
    return [sc, ssc]


def footing_views(sh: Sheet, d: dict) -> list[int]:
    lay = d["layout"]
    B, L, h, cov, cb, ch = lay["B"], lay["L"], lay["h"], lay["cover"], lay["cb"], lay["ch"]
    bars = lay["bars"]
    sc = pick_scale(max(L, B) + 0.6, 112, 10)
    v = View(75, 82, sc)
    sh.title(15, 19, f"PLAN – FOOTING {d['mark']}", sc)
    sh.rect(v.X(-L / 2), v.Y(B / 2), v.L(L), v.L(B), "CONC")
    sh.rect(v.X(-cb / 2), v.Y(ch / 2), v.L(cb), v.L(ch), "CONC", fill="#d9d9d9")
    sh.line(v.X(-L / 2 - 0.15), v.Y(0), v.X(L / 2 + 0.15), v.Y(0), "CENTRE", dash="6 1.5 1.5 1.5")
    sh.line(v.X(0), v.Y(-B / 2 - 0.15), v.X(0), v.Y(B / 2 + 0.15), "CENTRE", dash="6 1.5 1.5 1.5")
    bx, by = bars["x"], bars["y"]
    y = -B * 0.3
    sh.line(v.X(-L / 2 + cov), v.Y(y), v.X(L / 2 - cov), v.Y(y), "REBAR", w=0.55)
    sh.line(v.X(L * 0.3), v.Y(-B / 2 + cov), v.X(L * 0.3), v.Y(B / 2 - cov), "DIM")
    sh.text(v.X(-L / 2) + 2, v.Y(y) + 3.5, f"{bx['n']} {bx['bar']}-{bx['mark']}-{bx['s'] * 1000:.0f} B1", 2.0)
    x = -L * 0.3
    sh.line(v.X(x), v.Y(-B / 2 + cov), v.X(x), v.Y(B / 2 - cov), "REBAR", w=0.55)
    sh.line(v.X(-L / 2 + cov), v.Y(B * 0.3), v.X(L / 2 - cov), v.Y(B * 0.3), "DIM")
    sh.text(v.X(x) - 1.5, v.Y(0.1), f"{by['n']} {by['bar']}-{by['mark']}-{by['s'] * 1000:.0f} B2", 2.0, anchor="end",
            rot=-90)
    sh.dim(v.X(-L / 2), v.Y(-B / 2), v.X(L / 2), v.Y(-B / 2), -6, f"{L * 1000:.0f}", h=1.9)
    sh.dim(v.X(L / 2), v.Y(-B / 2), v.X(L / 2), v.Y(B / 2), -6, f"{B * 1000:.0f}", h=1.9)
    sh.text(v.X(0), v.Y(-B / 2) + 14, "column above shaded", 1.8, anchor="middle")
    # section
    stub = 0.7
    ssc = pick_scale(max(L + 0.6, (h + stub + 0.2) * 1.4), 150, 10)
    vs = View(260, 112, ssc, 0.0, 0.0)
    sh.title(170, 19, "SECTION A-A", ssc)
    sh.rect(vs.X(-L / 2), vs.Y(h), vs.L(L), vs.L(h), "CONC", fill="#f4f4f4")
    sh.rect(vs.X(-cb / 2), vs.Y(h + stub), vs.L(cb), vs.L(stub), "CONC", fill="#f4f4f4")
    sh.break_line(vs.X(-cb / 2) - 1, vs.Y(h + stub), vs.X(cb / 2) + 1, vs.Y(h + stub))
    sh.line(vs.X(-L / 2 - 0.05), vs.Y(-0.06), vs.X(L / 2 + 0.05), vs.Y(-0.06), "HIDDEN", dash="2 1")
    sh.text(vs.X(L / 2) + 2, vs.Y(-0.06) + 1, "blinding", 1.7)
    yb = cov + bx["dia"] / 2
    leg = bx["leg"]
    sh.poly([vs.P(-L / 2 + cov, yb + leg), vs.P(-L / 2 + cov, yb), vs.P(L / 2 - cov, yb), vs.P(L / 2 - cov, yb + leg)],
            "REBAR", w=0.55)
    x = -L / 2 + cov + 0.05
    while x < L / 2 - cov:
        sh.circle(*vs.P(x, yb + bx["dia"] / 2 + by["dia"] / 2), bar_r(vs, by["dia"]), "REBAR")
        x += by["s"]
    st = bars.get("starter")
    if st:
        xs = cb / 2 - 0.04 - 0.008 - st["dia"] / 2
        y0 = yb + bx["dia"] + by["dia"]
        for sgn in (-1, 1):
            sh.poly([vs.P(sgn * (xs + st["foot"]), y0), vs.P(sgn * xs, y0), vs.P(sgn * xs, h + stub - 0.02)],
                    "REBAR", w=0.5)
        for k in range(st and bars.get("starter_links", {}).get("n", 0) or 0):
            yy = h - 0.08 - k * 0.15
            if yy > y0 + 0.05:
                sh.line(vs.X(-cb / 2 + 0.04), vs.Y(yy), vs.X(cb / 2 - 0.04), vs.Y(yy), "LINK")
        sh.leader(*vs.P(xs, h + stub * 0.6), vs.X(cb / 2) + 10, vs.Y(h + stub * 0.75),
                  f"{st['n']} {st['bar']}-{st['mark']} starters")
        sh.dim(vs.X(cb / 2) + 3, vs.Y(h), vs.X(cb / 2) + 3, vs.Y(h + st["lap"] if st["lap"] < stub else h + stub), 0,
               f"lap {st['lap'] * 1000:.0f}", h=1.6)
        sl = bars.get("starter_links")
        if sl:
            sh.leader(*vs.P(-cb / 2 + 0.06, h - 0.08), vs.X(-cb / 2) - 10, vs.Y(h + 0.2),
                      f"{sl['n']} {sl['bar']}-{sl['mark']} links", anchor="end")
    sh.leader(*vs.P(-L / 4, yb), vs.X(-L / 4) - 6, vs.Y(0) + 10, f"{bx['bar']}-{bx['mark']} B1", anchor="end")
    sh.leader(*vs.P(L / 4, yb + bx["dia"]), vs.X(L / 4) + 6, vs.Y(0) + 10, f"{by['bar']}-{by['mark']} B2")
    sh.dim(vs.X(-L / 2), vs.Y(0), vs.X(L / 2), vs.Y(0), -6, f"{L * 1000:.0f}", h=1.8)
    sh.dim(vs.X(-L / 2), vs.Y(0), vs.X(-L / 2), vs.Y(h), -5, f"{h * 1000:.0f}", h=1.8)
    f = d["forces"]
    sh.text(330, 30, "DESIGN ACTIONS", 2.4, bold=True)
    sh.text(330, 35, f"N,ULS = {f['Nu'] / 1e3:.0f} kN", 2.0)
    sh.text(330, 39.5, f"N,SLS = {f['Ns'] / 1e3:.0f} kN", 2.0)
    sh.text(330, 44, f"q,SLS = {f['q_sls'] / 1e3:.0f} kPa", 2.0)
    return [sc, ssc]


VIEWS = {"beam": beam_views, "column": column_views, "slab": slab_views, "footing": footing_views}


def detail_sheet(d: dict) -> Sheet:
    sh = Sheet()
    scales = VIEWS[d["kind"]](sh, d)
    shapes_block(sh, d, **({"x": 255, "y": 15, "w": 155, "h": 100} if d["kind"] == "column" else {}))
    schedule_table(sh, d)
    notes_block(sh, d)
    no = f"RC-{d['kind'][:2].upper()}-{d['mark']}"
    frame(sh, d, no, scales)
    return sh
