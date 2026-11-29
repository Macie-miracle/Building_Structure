"""Eurocode 2 (EN 1992-1-1:2004 + A1:2014) concrete design module.

Default parameters are the CEN recommended values. National Annexes are
provided as :class:`~rcstruct.codes.base.CodeProfile` presets that override
the nationally determined parameters (NDPs); see ``registry.py``.
"""

from __future__ import annotations

import math

from ..calc import CalcTrace
from .base import CodeParameter, ConcreteCode

MPA = 1e6
MM = 1e-3

# Table 4.4N: c_min,dur (mm) for reinforcing steel, by structural class S1..S6
_CMIN_DUR = {
    #      X0  XC1 XC2/3 XC4 XD1/XS1 XD2/XS2 XD3/XS3
    1: (10, 10, 10, 15, 20, 25, 30),
    2: (10, 10, 15, 20, 25, 30, 35),
    3: (10, 10, 20, 25, 30, 35, 40),
    4: (10, 15, 25, 30, 35, 40, 45),
    5: (15, 20, 30, 35, 40, 45, 50),
    6: (20, 25, 35, 40, 45, 50, 55),
}
_EXPO_COL = {"X0": 0, "XC1": 1, "XC2": 2, "XC3": 2, "XC4": 3, "XD1": 4, "XS1": 4,
             "XD2": 5, "XS2": 5, "XD3": 6, "XS3": 6}
# Table 4.3N: strength class at or above which the structural class may be reduced by 1
_CLASS_REDUCTION_FCK = {"X0": 30, "XC1": 30, "XC2": 35, "XC3": 35, "XC4": 40, "XD1": 40,
                        "XS1": 40, "XD2": 40, "XS2": 45, "XD3": 45, "XS3": 45}

_GRADES = [(12, 15), (16, 20), (20, 25), (25, 30), (30, 37), (35, 45), (40, 50), (45, 55),
           (50, 60), (55, 67), (60, 75), (70, 85), (80, 95), (90, 105)]


class EN1992_1_1(ConcreteCode):
    code_id = "EN1992-1-1"
    title = "Eurocode 2: Design of concrete structures – Part 1-1 (recommended values)"
    version = "2004+A1:2014"

    @classmethod
    def default_parameters(cls) -> list[CodeParameter]:
        P = CodeParameter
        return [
            P("gamma_c", 1.5, "2.4.2.4 Table 2.1N", "γc, persistent & transient"),
            P("gamma_s", 1.15, "2.4.2.4 Table 2.1N", "γs, persistent & transient"),
            P("gamma_c_acc", 1.2, "2.4.2.4 Table 2.1N", "γc, accidental"),
            P("gamma_s_acc", 1.0, "2.4.2.4 Table 2.1N", "γs, accidental"),
            P("alpha_cc", 1.0, "3.1.6(1)", "αcc, long-term effects on compressive strength (NDP)"),
            P("alpha_ct", 1.0, "3.1.6(2)", "αct, long-term effects on tensile strength (NDP)"),
            P("Es", 200_000 * MPA, "3.2.7(4)", "Es, reinforcement modulus", "stress"),
            P("fyk_min", 400 * MPA, "3.2.2(3)", "lower bound of fyk range", "stress"),
            P("fyk_max", 600 * MPA, "3.2.2(3)", "upper bound of fyk range", "stress"),
            P("structural_class", 4, "4.4.1.2(5) Table 4.3N", "recommended structural class (design life 50 years)"),
            P("cmin_dur_table", _CMIN_DUR, "4.4.1.2(5) Table 4.4N", "c_min,dur by structural class"),
            P("dc_dur_gamma", 0.0, "4.4.1.2(6)", "Δc_dur,γ additive safety element (NDP)", "section"),
            P("dc_dur_st", 0.0, "4.4.1.2(7)", "Δc_dur,st reduction for stainless steel (NDP)", "section"),
            P("dc_dur_add", 0.0, "4.4.1.2(8)", "Δc_dur,add reduction for additional protection (NDP)", "section"),
            P("dc_dev", 10 * MM, "4.4.1.3(1)", "Δc_dev allowance for deviation (NDP)", "section"),
            P("cmin_abs", 10 * MM, "4.4.1.2(2)", "absolute minimum cover", "section"),
            P("cover_prepared_ground", 40 * MM, "4.4.1.3(4)", "k1, cast against prepared ground (NDP)", "section"),
            P("cover_against_soil", 75 * MM, "4.4.1.3(4)", "k2, cast directly against soil (NDP)", "section"),
            P("spacing_k1", 1.0, "8.2(2)", "k1 for minimum clear spacing (NDP)"),
            P("spacing_k2", 5 * MM, "8.2(2)", "k2 for minimum clear spacing (NDP)", "section"),
            P("spacing_min_abs", 20 * MM, "8.2(2)", "absolute minimum clear spacing", "section"),
            P("As_min_k_fctm", 0.26, "9.2.1.1(1)", "As,min coefficient on fctm/fyk (NDP)"),
            P("As_min_k_abs", 0.0013, "9.2.1.1(1)", "As,min lower bound on bt·d (NDP)"),
            P("As_max_beam", 0.04, "9.2.1.1(3)", "As,max/Ac for beams and slabs (NDP)"),
            P("col_min_k_N", 0.10, "9.5.2(2)", "As,min coefficient on NEd/fyd (NDP)"),
            P("col_min_k_Ac", 0.002, "9.5.2(2)", "As,min lower bound on Ac (NDP)"),
            P("col_max", 0.04, "9.5.2(3)", "As,max/Ac for columns outside laps (NDP)"),
            P("wall_v_min", 0.002, "9.6.2(1)", "As,vmin/Ac for walls (NDP)"),
            P("wall_v_max", 0.04, "9.6.2(1)", "As,vmax/Ac for walls (NDP)"),
            P("bond_fck_cap", 60 * MPA, "8.4.2(2)", "fck cap for fctd in bond (C60/75)", "stress"),
            P("lb_min_k", 0.3, "8.4.4(1)", "lb,min factor on lb,rqd (tension)"),
            P("lap_min_k", 0.3, "8.7.3(1)", "l0,min factor on α6·lb,rqd"),
            P("theta_0", 1 / 200, "5.2(5)", "θ0 basic inclination (NDP)"),
            P("wmax_x0_xc1", 0.4 * MM, "7.3.1(5) Table 7.1N", "wmax, X0/XC1, RC quasi-permanent (NDP)", "section"),
            P("wmax_other", 0.3 * MM, "7.3.1(5) Table 7.1N", "wmax, XC2–XC4, XD, XS, RC quasi-permanent (NDP)", "section"),
            P("density_rc", 25e3, "EN 1991-1-1 Table A.1", "unit weight of normal reinforced concrete", "unit_weight"),
        ]

    # -- materials ----------------------------------------------------------
    def concrete_properties(self, fc: float) -> CalcTrace:
        t = self.trace("Concrete material properties")
        fck = fc / MPA
        t.add("fck", fc, "stress", clause="3.1.2 Table 3.1")
        fcm = fck + 8
        t.add("fcm", fcm * MPA, "stress", "fck + 8", f"{fck:g} + 8", "Table 3.1")
        if fck <= 50:
            fctm = 0.30 * fck ** (2 / 3)
            t.add("fct", fctm * MPA, "stress", "fctm = 0.30·fck^(2/3)", f"0.30·{fck:g}^(2/3)", "Table 3.1")
        else:
            fctm = 2.12 * math.log(1 + fcm / 10)
            t.add("fct", fctm * MPA, "stress", "fctm = 2.12·ln(1 + fcm/10)", f"2.12·ln(1 + {fcm:g}/10)", "Table 3.1")
        t.add("fctk,0.05", 0.7 * fctm * MPA, "stress", "0.7·fctm", clause="Table 3.1")
        ecm = 22 * (fcm / 10) ** 0.3 * 1000
        t.add("Ec", ecm * MPA, "stress", "Ecm = 22·(fcm/10)^0.3 GPa", f"22·({fcm:g}/10)^0.3", "Table 3.1")
        gc, acc = self.p("gamma_c"), self.p("alpha_cc")
        fcd = acc * fck / gc
        t.add("fcd", fcd * MPA, "stress", "αcc·fck/γc", f"{acc:g}·{fck:g}/{gc:g}", "3.1.6(1)")
        if fck <= 50:
            eps_cu3, lam, eta = 0.0035, 0.8, 1.0
        else:
            eps_cu3 = (2.6 + 35 * ((90 - fck) / 100) ** 4) / 1000
            lam = 0.8 - (fck - 50) / 400
            eta = 1.0 - (fck - 50) / 200
        t.add("eps_cu", eps_cu3, formula="εcu3", clause="Table 3.1")
        t.add("alpha_sb", eta, formula="η", clause="3.1.7(3)")
        t.add("f_sb", eta * fcd * MPA, "stress", "η·fcd", f"{eta:g}·{fcd:.3f}", "3.1.7(3)", note="stress-block stress")
        t.add("beta_sb", lam, formula="λ", clause="3.1.7(3)")
        t.add("eps_ca_inf", 2.5 * (fck - 10) * 1e-6, formula="2.5·(fck − 10)·10⁻⁶",
              substituted=f"2.5·({fck:g} − 10)·10⁻⁶", clause="3.1.4(6) Eq. 3.12", note="autogenous shrinkage")
        return t

    def rebar_properties(self, fy: float, Es: float | None = None) -> CalcTrace:
        t = self.trace("Reinforcement properties")
        es = Es or self.p("Es")
        gs = self.p("gamma_s")
        t.add("fy", fy, "stress", formula="fyk", clause="3.2.2")
        t.add("fyd", fy / gs, "stress", "fyk/γs", f"{fy / MPA:g}/{gs:g}", "3.2.7(2)")
        t.add("Es", es, "stress", clause=self.clause("Es"))
        t.add("eps_y", fy / gs / es, formula="fyd/Es", clause="3.2.7")
        t.check("fyk ≥ 400 MPa", fy, self.p("fyk_min"), "3.2.2(3)", "stress", mode="ge")
        t.check("fyk ≤ 600 MPa", fy, self.p("fyk_max"), "3.2.2(3)", "stress")
        return t

    def concrete_grades(self) -> list[tuple[str, float]]:
        return [(f"C{a}/{b}", a * MPA) for a, b in _GRADES]

    def exposure_classes(self) -> list[str]:
        return list(_EXPO_COL) + ["XF1", "XF2", "XF3", "XF4", "XA1", "XA2", "XA3"]

    # -- detailing ------------------------------------------------------------
    def structural_class(self, exposure: str, *, fck: float | None = None, design_life: int = 50,
                         slab_geometry: bool = False, special_qc: bool = False) -> tuple[int, str]:
        sc = int(self.p("structural_class"))
        notes = [f"S{sc} base"]
        if design_life >= 100:
            sc += 2
            notes.append("+2 design life 100 y")
        if fck is not None and fck / MPA >= _CLASS_REDUCTION_FCK.get(exposure, 999):
            sc -= 1
            notes.append("−1 strength class")
        if slab_geometry:
            sc -= 1
            notes.append("−1 slab geometry")
        if special_qc:
            sc -= 1
            notes.append("−1 special QC")
        sc = max(1, min(6, sc))
        return sc, ", ".join(notes)

    def min_cover(self, element: str, exposure: str, bar_dia: float, *, fck: float | None = None,
                  design_life: int = 50, special_qc: bool = False, cast_against: str | None = None,
                  agg_size: float = 0.020, **kw) -> CalcTrace:
        t = self.trace(f"Nominal concrete cover – {element}")
        if exposure not in _EXPO_COL:
            raise ValueError(f"Exposure class '{exposure}' does not set cover in Table 4.4N "
                             f"(XF/XA govern concrete composition per EN 206); use one of {list(_EXPO_COL)}")
        sc, why = self.structural_class(exposure, fck=fck, design_life=design_life,
                                        slab_geometry=element in ("slab", "stair"), special_qc=special_qc)
        t.add("structural class", sc, formula=f"S{sc}", substituted=why, clause="Table 4.3N")
        cmin_b = bar_dia + (5 * MM if agg_size > 32 * MM else 0.0)
        t.add("c_min,b", cmin_b, "section", "φ (+5 mm if dg > 32 mm)", clause="4.4.1.2(3) Table 4.2")
        cmin_dur = self.p("cmin_dur_table")[sc][_EXPO_COL[exposure]] * MM
        t.add("c_min,dur", cmin_dur, "section", f"Table 4.4N, S{sc}, {exposure}", clause="Table 4.4N")
        adj = self.p("dc_dur_gamma") - self.p("dc_dur_st") - self.p("dc_dur_add")
        cmin = max(cmin_b, cmin_dur + adj, self.p("cmin_abs"))
        t.add("c_min", cmin, "section", "max(c_min,b; c_min,dur + Δc_dur,γ − Δc_dur,st − Δc_dur,add; 10 mm)",
              f"max({cmin_b / MM:g}; {(cmin_dur + adj) / MM:g}; 10)", "4.4.1.2(2) Eq. 4.2")
        dev = self.p("dc_dev")
        cnom = cmin + dev
        t.add("c_nom,calc", cnom, "section", "c_min + Δc_dev", f"{cmin / MM:g} + {dev / MM:g}", "4.4.1.1(2) Eq. 4.1")
        if cast_against == "soil":
            cnom = max(cnom, self.p("cover_against_soil"))
            t.add("c_nom", cnom, "section", "max(c_nom,calc, k2)", clause=self.clause("cover_against_soil"),
                  note="cast directly against soil")
        elif cast_against == "prepared_ground":
            cnom = max(cnom, self.p("cover_prepared_ground"))
            t.add("c_nom", cnom, "section", "max(c_nom,calc, k1)", clause=self.clause("cover_prepared_ground"),
                  note="cast against prepared ground / blinding")
        else:
            t.add("c_nom", cnom, "section", clause="4.4.1.1(2)")
        return t

    def min_clear_spacing(self, bar_dia: float, agg_size: float = 0.020, element: str = "beam") -> CalcTrace:
        t = self.trace("Minimum clear spacing of bars")
        k1, k2, smin = self.p("spacing_k1"), self.p("spacing_k2"), self.p("spacing_min_abs")
        t.add("s_min", max(k1 * bar_dia, agg_size + k2, smin), "section", "max(k1·φ, dg + k2, 20 mm)",
              f"max({k1 * bar_dia / MM:g}, {(agg_size + k2) / MM:g}, {smin / MM:g})", "8.2(2)")
        return t

    def steel_limits(self, element: str, b: float, h: float, d: float, fc: float, fy: float,
                     N: float = 0.0, **kw) -> CalcTrace:
        t = self.trace(f"Longitudinal steel limits – {element}")
        Ac = b * h
        if element in ("beam", "tie_beam", "slab", "footing", "pile_cap", "stair", "raft"):
            fctm = self.concrete_properties(fc).value("fct")
            k, kabs = self.p("As_min_k_fctm"), self.p("As_min_k_abs")
            a, c = k * fctm / fy * b * d, kabs * b * d
            clause = "9.2.1.1(1)" if element not in ("slab", "stair", "raft") else "9.3.1.1(1) → 9.2.1.1(1)"
            t.add("As_min", max(a, c), "rebar_area", "max(0.26·fctm/fyk·bt·d, 0.0013·bt·d)",
                  f"max({a / MM**2:.0f}, {c / MM**2:.0f}) mm²", clause)
            t.add("As_max", self.p("As_max_beam") * Ac, "rebar_area", "0.04·Ac", clause=self.clause("As_max_beam"))
        elif element in ("column", "pile"):
            fyd = fy / self.p("gamma_s")
            a, c = self.p("col_min_k_N") * abs(N) / fyd, self.p("col_min_k_Ac") * Ac
            t.add("As_min", max(a, c), "rebar_area", "max(0.10·NEd/fyd, 0.002·Ac)",
                  f"max({a / MM**2:.0f}, {c / MM**2:.0f}) mm²", "9.5.2(2)")
            t.add("As_max", self.p("col_max") * Ac, "rebar_area", "0.04·Ac", clause=self.clause("col_max"))
        elif element == "wall":
            t.add("As_min", self.p("wall_v_min") * Ac, "rebar_area", "0.002·Ac", clause=self.clause("wall_v_min"))
            t.add("As_max", self.p("wall_v_max") * Ac, "rebar_area", "0.04·Ac", clause=self.clause("wall_v_max"))
        else:
            raise ValueError(f"Steel limits not defined for element '{element}'")
        return t

    def _fbd(self, t: CalcTrace, bar_dia: float, fc: float, good_bond: bool) -> float:
        fck_b = min(fc, self.p("bond_fck_cap"))
        fctk = self.concrete_properties(fck_b).value("fctk,0.05")
        act, gc = self.p("alpha_ct"), self.p("gamma_c")
        fctd = act * fctk / gc
        t.add("fctd", fctd, "stress", "αct·fctk,0.05/γc", f"{act:g}·{fctk / MPA:.3f}/{gc:g}", "3.1.6(2)",
              note="fck ≤ C60/75 for bond")
        eta1 = 1.0 if good_bond else 0.7
        phi_mm = bar_dia / MM
        eta2 = 1.0 if phi_mm <= 32 else (132 - phi_mm) / 100
        fbd = 2.25 * eta1 * eta2 * fctd
        t.add("fbd", fbd, "stress", "2.25·η1·η2·fctd", f"2.25·{eta1:g}·{eta2:g}·{fctd / MPA:.3f}", "8.4.2(2) Eq. 8.2")
        return fbd

    def development_length(self, bar_dia: float, fc: float, fy: float, *, good_bond: bool = True,
                           sigma_sd: float | None = None, alphas: float = 1.0, **kw) -> CalcTrace:
        """Design anchorage length in tension, §8.4.3–8.4.4.

        ``alphas`` is the product α1·α2·α3·α4·α5 (Table 8.2, ≥ 0.7 for
        α2·α3·α5); the default 1.0 is conservative.
        """
        t = self.trace("Design anchorage length (tension)")
        fbd = self._fbd(t, bar_dia, fc, good_bond)
        sig = sigma_sd if sigma_sd is not None else fy / self.p("gamma_s")
        t.add("σsd", sig, "stress", formula="fyd (default)", clause="8.4.3(2)")
        lb_rqd = bar_dia / 4 * sig / fbd
        t.add("l_b,rqd", lb_rqd, "section", "(φ/4)·(σsd/fbd)",
              f"({bar_dia / MM:g}/4)·({sig / MPA:.1f}/{fbd / MPA:.3f})", "8.4.3(2) Eq. 8.3")
        lb_min = max(self.p("lb_min_k") * lb_rqd, 10 * bar_dia, 100 * MM)
        t.add("l_b,min", lb_min, "section", "max(0.3·l_b,rqd, 10φ, 100 mm)", clause="8.4.4(1) Eq. 8.6")
        t.add("l_d", max(alphas * lb_rqd, lb_min), "section", "max(α1α2α3α4α5·l_b,rqd, l_b,min)",
              f"max({alphas:g}·{lb_rqd / MM:.0f}, {lb_min / MM:.0f})", "8.4.4(1) Eq. 8.4")
        return t

    def lap_length(self, bar_dia: float, fc: float, fy: float, *, lapped_percent: float = 50.0,
                   alphas: float = 1.0, **kw) -> CalcTrace:
        t = self.trace("Design lap length (tension)")
        base = self.development_length(bar_dia, fc, fy, alphas=alphas, **kw)
        t.lines.extend(base.lines)
        lb_rqd = base.value("l_b,rqd")
        a6 = min(max(math.sqrt(lapped_percent / 25), 1.0), 1.5)
        t.add("α6", a6, formula="(ρ1/25)^0.5, 1.0 ≤ α6 ≤ 1.5", substituted=f"({lapped_percent:g}/25)^0.5",
              clause="8.7.3(1) Table 8.3")
        l0_min = max(self.p("lap_min_k") * a6 * lb_rqd, 15 * bar_dia, 200 * MM)
        t.add("l_0,min", l0_min, "section", "max(0.3·α6·l_b,rqd, 15φ, 200 mm)", clause="8.7.3(1) Eq. 8.11")
        l0 = max(alphas * a6 * lb_rqd, l0_min)
        t.add("l_lap", l0, "section", "max(α1α2α3α5α6·l_b,rqd, l_0,min)",
              f"max({alphas:g}·{a6:.3f}·{lb_rqd / MM:.0f}, {l0_min / MM:.0f})", "8.7.3(1) Eq. 8.10")
        return t

    def crack_width_limit(self, exposure: str) -> tuple[float | None, str]:
        if exposure in ("X0", "XC1"):
            return self.p("wmax_x0_xc1"), "EN 1992-1-1 §7.3.1(5) Table 7.1N (X0, XC1; appearance)"
        return self.p("wmax_other"), "EN 1992-1-1 §7.3.1(5) Table 7.1N"

    def pattern_loading_clause(self) -> str:
        return ("EN 1992-1-1 §5.1.3(1)P and NOTE (recommended): alternate spans carrying γQ·Qk + γG·Gk, "
                "other spans γG·Gk; and any two adjacent spans carrying γQ·Qk + γG·Gk.")

    def geometric_imperfection(self, height: float, n_members: int = 1) -> CalcTrace:
        t = self.trace("Global geometric imperfection")
        th0 = self.p("theta_0")
        t.add("θ0", th0, clause=self.clause("theta_0"))
        ah_raw = 2 / math.sqrt(height)
        ah = min(max(ah_raw, 2 / 3), 1.0)
        t.add("αh", ah, "ratio", "2/√l, 2/3 ≤ αh ≤ 1", f"2/√{height:g} = {ah_raw:.3f}", "5.2(5)")
        m = max(1, n_members)
        am = math.sqrt(0.5 * (1 + 1 / m))
        t.add("αm", am, "ratio", "√(0.5·(1 + 1/m))", f"√(0.5·(1 + 1/{m}))", "5.2(5)")
        t.add("theta_i", th0 * ah * am, "ratio", "θ0·αh·αm", clause="5.2(5) Eq. 5.1",
              note="Hi = θi·N for bracing/sway design, §5.2(7)")
        return t
