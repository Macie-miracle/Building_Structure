"""ACI 318-19 (SI edition, ACI 318M-19) concrete design module.

Phase 1 scope: material models, strength-reduction factors, cover, bar
spacing, longitudinal steel limits, development and lap lengths, crack
control approach, pattern loading rule. Member design (flexure, shear, P-M)
is added in Phase 3 on top of these same parameters.

All internal values are SI base (Pa, m). Formulas written in MPa/mm in the
standard are converted at the boundary.
"""

from __future__ import annotations

import math

from ..calc import CalcTrace
from .base import CodeParameter, ConcreteCode

MPA = 1e6
MM = 1e-3


class ACI318_19(ConcreteCode):
    code_id = "ACI318-19"
    title = "ACI 318-19 Building Code Requirements for Structural Concrete (SI, 318M-19)"
    version = "2019"

    DURABILITY_CATEGORIES = ["F0", "F1", "F2", "F3", "S0", "S1", "S2", "S3",
                             "W0", "W1", "W2", "C0", "C1", "C2"]
    COVER_CONDITIONS = ["cast_against_earth", "exposed_to_weather", "not_exposed"]

    @classmethod
    def default_parameters(cls) -> list[CodeParameter]:
        P = CodeParameter
        return [
            P("phi_tension", 0.90, "21.2.2", "φ, tension-controlled sections"),
            P("phi_comp_tied", 0.65, "21.2.2", "φ, compression-controlled, other (tied)"),
            P("phi_comp_spiral", 0.75, "21.2.2", "φ, compression-controlled, spiral"),
            P("phi_shear", 0.75, "21.2.1(b)", "φ, shear"),
            P("phi_torsion", 0.75, "21.2.1(c)", "φ, torsion"),
            P("phi_bearing", 0.65, "21.2.1(d)", "φ, bearing"),
            P("phi_stm", 0.75, "21.2.1(f)", "φ, strut-and-tie models"),
            P("lambda", 1.0, "19.2.4", "λ, lightweight concrete modification factor"),
            P("alpha1", 0.85, "22.2.2.4.1", "α1, stress-block intensity factor"),
            P("eps_cu", 0.003, "22.2.2.1", "εcu, maximum concrete compressive strain"),
            P("Es", 200_000 * MPA, "20.2.2.2", "Es, modulus of elasticity of reinforcement", "stress"),
            P("Ec_coeff", 4700.0, "19.2.2.1(b)", "Ec = coeff·√f'c (MPa), normalweight"),
            P("fr_coeff", 0.62, "19.2.3.1", "fr = coeff·λ·√f'c (MPa)"),
            P("fc_min", 17 * MPA, "19.2.1.1", "minimum f'c for structural concrete", "stress"),
            P("fy_max_flexure", 550 * MPA, "Table 20.2.2.4(a)", "max fy, flexure/axial (special systems excluded)", "stress"),
            P("fy_max_shear", 420 * MPA, "Table 20.2.2.4(a)", "max fyt for shear", "stress"),
            P("eps_t_min_beam", 0.004, "9.3.3.1", "minimum net tensile strain, beams"),
            P("rho_min_slab", 0.0018, "7.6.1.1 / 24.4.3.2", "minimum flexural/S&T steel ratio, slabs"),
            P("rho_min_col", 0.01, "10.6.1.1", "minimum longitudinal ratio, columns"),
            P("rho_max_col", 0.08, "10.6.1.1", "maximum longitudinal ratio, columns"),
            P("rho_min_wall_small", 0.0012, "11.6.1", "min vertical ratio, walls, bars ≤ No.16, fy ≥ 420"),
            P("rho_min_wall_other", 0.0015, "11.6.1", "min vertical ratio, walls, other bars"),
            P("ld_min", 300 * MM, "25.4.2.1(b)", "minimum tension development length", "section"),
            P("sqrt_fc_max", 8.3 * MPA, "25.4.1.4", "upper limit on √f'c for development (MPa^0.5)", "stress"),
            P("cbKtr_db_max", 2.5, "25.4.2.4", "upper limit on (cb + Ktr)/db"),
            P("lap_class_A", 1.0, "25.5.2.1", "Class A splice factor on ld"),
            P("lap_class_B", 1.3, "25.5.2.1", "Class B splice factor on ld"),
            P("lap_min", 300 * MM, "25.5.2.1", "minimum tension lap length", "section"),
            P("cover_earth", 75 * MM, "Table 20.5.1.3.1", "cast against and permanently in contact with ground", "section"),
            P("cover_exposed_large", 50 * MM, "Table 20.5.1.3.1", "exposed to weather/ground, No.19 – No.57", "section"),
            P("cover_exposed_small", 40 * MM, "Table 20.5.1.3.1", "exposed to weather/ground, No.16 and smaller", "section"),
            P("cover_interior_slab_large", 40 * MM, "Table 20.5.1.3.1", "not exposed, slabs/walls/joists, No.43 and No.57", "section"),
            P("cover_interior_slab_small", 20 * MM, "Table 20.5.1.3.1", "not exposed, slabs/walls/joists, No.36 and smaller", "section"),
            P("cover_interior_beam_col", 40 * MM, "Table 20.5.1.3.1", "not exposed, beams/columns/pedestals/ties", "section"),
            P("spacing_min_abs", 25 * MM, "25.2.1", "minimum clear spacing, parallel bars in a layer", "section"),
            P("spacing_min_abs_col", 40 * MM, "25.2.3", "minimum clear spacing, column longitudinal bars", "section"),
        ]

    # -- materials ----------------------------------------------------------
    def concrete_properties(self, fc: float) -> CalcTrace:
        t = self.trace("Concrete material properties")
        fcm = fc / MPA
        lam = self.p("lambda")
        t.add("f'c", fc, "stress", clause="19.2.1")
        t.check("f'c ≥ f'c,min", fc, self.p("fc_min"), "19.2.1.1", "stress", mode="ge")
        ec = self.p("Ec_coeff") * math.sqrt(fcm)
        t.add("Ec", ec * MPA, "stress", f"{self.p('Ec_coeff'):g}·√f'c", f"{self.p('Ec_coeff'):g}·√{fcm:g}", self.clause("Ec_coeff"))
        fr = self.p("fr_coeff") * lam * math.sqrt(fcm)
        t.add("fct", fr * MPA, "stress", "fr = 0.62·λ·√f'c", f"0.62·{lam:g}·√{fcm:g}", self.clause("fr_coeff"),
              note="modulus of rupture")
        if fcm <= 28:
            b1, f_txt = 0.85, "0.85 (17 ≤ f'c ≤ 28 MPa)"
        elif fcm < 55:
            b1, f_txt = 0.85 - 0.05 * (fcm - 28) / 7, f"0.85 − 0.05·({fcm:g} − 28)/7"
        else:
            b1, f_txt = 0.65, "0.65 (f'c ≥ 55 MPa)"
        a1 = self.p("alpha1")
        t.add("alpha_sb", a1, formula="α1", clause=self.clause("alpha1"))
        t.add("f_sb", a1 * fc, "stress", "α1·f'c", f"{a1:g}·{fcm:g}", self.clause("alpha1"),
              note="stress-block stress")
        t.add("beta_sb", b1, formula="β1", substituted=f_txt, clause="Table 22.2.2.4.3")
        t.add("eps_cu", self.p("eps_cu"), clause=self.clause("eps_cu"))
        return t

    def rebar_properties(self, fy: float, Es: float | None = None) -> CalcTrace:
        t = self.trace("Reinforcement properties")
        es = Es or self.p("Es")
        t.add("fy", fy, "stress", clause="20.2.2")
        t.add("fyd", fy, "stress", "fy", note="ACI applies φ to member strength, not to fy")
        t.add("Es", es, "stress", clause=self.clause("Es"))
        t.add("eps_y", fy / es, formula="fy/Es", substituted=f"{fy / MPA:g}/{es / MPA:g}", clause="21.2.2.1")
        t.check("fy ≤ fy,max (flexure/axial)", fy, self.p("fy_max_flexure"), self.clause("fy_max_flexure"), "stress")
        return t

    def concrete_grades(self) -> list[tuple[str, float]]:
        si = [(f"f'c {v} MPa", v * MPA) for v in (21, 25, 28, 30, 35, 40, 45, 50, 55, 60)]
        psi = [(f"f'c {v} psi", v * 6894.757293168) for v in (3000, 4000, 5000, 6000, 8000)]
        return si + psi

    def exposure_classes(self) -> list[str]:
        return self.COVER_CONDITIONS + self.DURABILITY_CATEGORIES

    # -- detailing ------------------------------------------------------------
    def min_cover(self, element: str, exposure: str, bar_dia: float, **kw) -> CalcTrace:
        t = self.trace(f"Specified concrete cover – {element}")
        db_mm = bar_dia / MM
        if exposure not in self.COVER_CONDITIONS:
            raise ValueError(
                f"ACI 318-19 cover depends on the exposure condition {self.COVER_CONDITIONS}; "
                f"durability category '{exposure}' governs the concrete mix (Table 19.3.2.1), not cover")
        slab_like = element in ("slab", "wall", "stair", "joist")
        if exposure == "cast_against_earth":
            key = "cover_earth"
        elif exposure == "exposed_to_weather":
            key = "cover_exposed_large" if db_mm > 16 else "cover_exposed_small"
        elif slab_like:
            key = "cover_interior_slab_large" if db_mm > 36 else "cover_interior_slab_small"
        else:
            key = "cover_interior_beam_col"
        t.add("c_nom", self.p(key), "section", clause=self.clause(key), note=self.param(key).description)
        return t

    def min_clear_spacing(self, bar_dia: float, agg_size: float = 0.020, element: str = "beam") -> CalcTrace:
        t = self.trace("Minimum clear spacing of bars")
        if element == "column":
            vals = (self.p("spacing_min_abs_col"), 1.5 * bar_dia, 4 / 3 * agg_size)
            t.add("s_min", max(vals), "section", "max(40 mm, 1.5·db, 4/3·dagg)",
                  f"max(40, {1.5 * bar_dia / MM:g}, {4 / 3 * agg_size / MM:.1f})", self.clause("spacing_min_abs_col"))
        else:
            vals = (self.p("spacing_min_abs"), bar_dia, 4 / 3 * agg_size)
            t.add("s_min", max(vals), "section", "max(25 mm, db, 4/3·dagg)",
                  f"max(25, {bar_dia / MM:g}, {4 / 3 * agg_size / MM:.1f})", self.clause("spacing_min_abs"))
        return t

    def steel_limits(self, element: str, b: float, h: float, d: float, fc: float, fy: float,
                     N: float = 0.0, bar_dia: float = 0.016) -> CalcTrace:
        t = self.trace(f"Longitudinal steel limits – {element}")
        fcm, fym = fc / MPA, fy / MPA
        Ag = b * h
        if element in ("beam", "tie_beam"):
            a = 0.25 * math.sqrt(fcm) / fym * b * d
            c = 1.4 / fym * b * d
            t.add("As_min", max(a, c), "rebar_area", "max(0.25·√f'c/fy, 1.4/fy)·bw·d",
                  f"max({a / MM**2:.0f}, {c / MM**2:.0f}) mm²", "9.6.1.2")
            t.add("As_max", self._as_max_strain(b, d, fc, fy, self.p("eps_t_min_beam")), "rebar_area",
                  "0.85·f'c·b·β1·c/fy, c = εcu/(εcu+εt,min)·d", clause=self.clause("eps_t_min_beam"),
                  note="net tensile strain limit")
        elif element in ("slab", "footing", "pile_cap", "stair", "raft"):
            rho = self.p("rho_min_slab")
            t.add("As_min", rho * Ag, "rebar_area", "0.0018·Ag", f"{rho:g}·{b / MM:g}·{h / MM:g}",
                  self.clause("rho_min_slab"))
            t.add("As_max", self._as_max_strain(b, d, fc, fy, 0.004), "rebar_area",
                  clause="7.3.3.1 / 8.3.3.1", note="net tensile strain εt ≥ 0.004")
        elif element in ("column", "pile"):
            t.add("As_min", self.p("rho_min_col") * Ag, "rebar_area", "0.01·Ag", clause=self.clause("rho_min_col"))
            t.add("As_max", self.p("rho_max_col") * Ag, "rebar_area", "0.08·Ag", clause=self.clause("rho_max_col"))
        elif element == "wall":
            key = "rho_min_wall_small" if (bar_dia <= 16 * MM and fy >= 420 * MPA) else "rho_min_wall_other"
            t.add("As_min", self.p(key) * Ag, "rebar_area", f"{self.p(key):g}·Ag", clause=self.clause(key))
            t.add("As_max", math.inf, "rebar_area", clause="11.6", note="no explicit maximum for walls")
        else:
            raise ValueError(f"Steel limits not defined for element '{element}'")
        return t

    def _as_max_strain(self, b: float, d: float, fc: float, fy: float, eps_t: float) -> float:
        eps_cu = self.p("eps_cu")
        c = eps_cu / (eps_cu + eps_t) * d
        b1 = self.concrete_properties(fc).value("beta_sb")
        return self.p("alpha1") * fc * b * b1 * c / fy

    def development_length(self, bar_dia: float, fc: float, fy: float, *, cover: float = 0.040,
                           spacing: float = 0.150, Ktr: float = 0.0, top_bar: bool = False,
                           epoxy: str = "none", **kw) -> CalcTrace:
        """ACI 318-19 §25.4.2.4 general equation for deformed bars in tension."""
        t = self.trace("Tension development length")
        db = bar_dia
        lam = self.p("lambda")
        sq = min(math.sqrt(fc / MPA), self.p("sqrt_fc_max") / MPA)
        t.add("√f'c", sq * MPA, "stress", clause=self.clause("sqrt_fc_max"), note="≤ 8.3 MPa")
        psi_t = 1.3 if top_bar else 1.0
        if epoxy == "none":
            psi_e = 1.0
        elif epoxy == "low_cover":  # cover < 3db or clear spacing < 6db
            psi_e = 1.5
        else:
            psi_e = 1.2
        te = min(psi_t * psi_e, 1.7)
        psi_s = 0.8 if db <= 19 * MM + 1e-9 else 1.0
        fym = fy / MPA
        psi_g = 1.0 if fym <= 420 + 1e-6 else (1.15 if fym <= 550 + 1e-6 else 1.3)
        t.add("ψt·ψe", te, formula="min(ψt·ψe, 1.7)", substituted=f"min({psi_t:g}·{psi_e:g}, 1.7)", clause="Table 25.4.2.5")
        t.add("ψs", psi_s, clause="Table 25.4.2.5")
        t.add("ψg", psi_g, clause="Table 25.4.2.5")
        cb = min(cover + db / 2, spacing / 2)
        t.add("cb", cb, "section", "min(cover + db/2, s/2)", clause="25.4.2.4")
        conf = min((cb + Ktr) / db, self.p("cbKtr_db_max"))
        t.add("(cb+Ktr)/db", conf, formula="min((cb + Ktr)/db, 2.5)",
              substituted=f"min(({cb / MM:.1f} + {Ktr / MM:g})/{db / MM:g}, 2.5)", clause=self.clause("cbKtr_db_max"))
        ld = fym / (1.1 * lam * sq) * (te * psi_s * psi_g) / conf * db
        t.add("l_d,calc", ld, "section", "fy·ψt·ψe·ψs·ψg / (1.1·λ·√f'c·(cb+Ktr)/db) · db",
              f"{fym:g}·{te:g}·{psi_s:g}·{psi_g:g} / (1.1·{lam:g}·{sq:.3f}·{conf:.3f}) · {db / MM:g}", "25.4.2.4")
        t.add("l_d", max(ld, self.p("ld_min")), "section", "max(l_d,calc, 300 mm)", clause=self.clause("ld_min"))
        return t

    def lap_length(self, bar_dia: float, fc: float, fy: float, *, splice_class: str = "B", **kw) -> CalcTrace:
        ld_t = self.development_length(bar_dia, fc, fy, **kw)
        t = self.trace(f"Tension lap splice – Class {splice_class}")
        t.lines.extend(ld_t.lines)
        f = self.p("lap_class_A" if splice_class == "A" else "lap_class_B")
        ld = ld_t.value("l_d")
        t.add("l_lap", max(f * ld, self.p("lap_min")), "section", f"max({f:g}·l_d, 300 mm)",
              f"max({f:g}·{ld / MM:.0f}, 300)", "25.5.2.1")
        return t

    def crack_width_limit(self, exposure: str) -> tuple[float | None, str]:
        return None, ("ACI 318-19 §24.3.2 controls flexural cracking through maximum bar spacing; "
                      "no explicit crack width. Use ACI 350 for liquid-retaining structures.")

    def pattern_loading_clause(self) -> str:
        return ("ACI 318-19 §6.4.3.2: factored L on the span and alternate spans for maximum positive "
                "moment; on adjacent spans for maximum negative moment at a support. §6.4.3.3 permits "
                "using all spans loaded only where L ≤ 0.75·D (with §6.4.3.1).")

    def geometric_imperfection(self, height: float, n_members: int = 1) -> CalcTrace:
        t = self.trace("Global geometric imperfection")
        t.add("theta_i", 0.0, clause="6.6.4.5.4",
              note="ACI 318 covers imperfections through the minimum moment M2,min = Pu(15 + 0.03h) "
                   "in slenderness design, not by notional loads")
        return t
