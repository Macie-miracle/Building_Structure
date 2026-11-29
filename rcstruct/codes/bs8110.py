"""BS 8110-1:1997 (incl. Amendment 3, 2005) concrete design module and the
BS 8110 / BS 6399-1 load combinations.

BS 8110 is withdrawn (replaced by Eurocode 2 in the UK) but is still widely
used. Its strengths are **cube** strengths: the ``fc`` passed to this module
is fcu (N/mm²), and its grade list uses fcu names.

Values marked "verify" in a parameter description could not be confirmed
against the printed standard at the time of writing and are flagged in
docs/assumptions.md.
"""

from __future__ import annotations

import math
from typing import Iterable

from ..calc import CalcTrace
from ..model.loads import LoadCase, LoadCategory as C, LoadCombination, LimitState
from .base import CodeParameter, CombinationBuilder, CombinationOptions, ConcreteCode, LoadCode

MPA = 1e6
MM = 1e-3

# Table 3.3: nominal cover (mm) to all reinforcement, by exposure and grade C30..C50.
# None = grade not permitted for that exposure.
_GRADES = (30, 35, 40, 45, 50)
_COVER_TABLE = {
    "mild": (25, 20, 20, 20, 20),
    "moderate": (None, 35, 30, 25, 20),
    "severe": (None, None, 40, 30, 25),
    "very_severe": (None, None, 50, 40, 30),
    "most_severe": (None, None, None, None, 50),
}


class BS8110(ConcreteCode):
    code_id = "BS8110"
    title = "BS 8110-1:1997 Structural use of concrete (incl. Amd 3:2005) – legacy"
    version = "1997+A3:2005"

    @classmethod
    def default_parameters(cls) -> list[CodeParameter]:
        P = CodeParameter
        return [
            P("gamma_m_flexure", 1.5, "2.4.4.1 Table 2.2", "γm, concrete in flexure or axial load"),
            P("gamma_m_shear", 1.25, "2.4.4.1 Table 2.2", "γm, shear strength without shear reinforcement"),
            P("gamma_m_bond", 1.4, "2.4.4.1 Table 2.2", "γm, bond strength"),
            P("gamma_s", 1.05, "2.4.4.1 Table 2.2 (Amd 3)", "γm, reinforcement (1.15 before Amd 3:2005)"),
            P("Es", 200_000 * MPA, "2.5.4 Figure 2.2", "Es, reinforcement modulus", "stress"),
            P("K0", 20_000 * MPA, "BS 8110-2 7.2 Eq. 17", "K0 for Ec,28 = K0 + 0.2·fcu (normal weight)", "stress"),
            P("stress_block_k", 0.67, "3.4.4.4 Figure 3.3", "stress-block intensity 0.67·fcu/γm"),
            P("stress_block_depth", 0.9, "3.4.4.4", "depth of stress block = 0.9·x"),
            P("eps_cu", 0.0035, "2.5.3 Figure 2.1", "ultimate concrete strain"),
            P("fct_coeff", 0.36, "BS 8110-2 (verify)", "flexural tensile strength 0.36·√fcu (verify)"),
            P("fcu_min", 25 * MPA, "3.1.7.2 / Table 3.3", "lowest grade for reinforced concrete", "stress"),
            P("cover_table", _COVER_TABLE, "3.3.4 Table 3.3", "nominal cover by exposure and grade"),
            P("cover_against_earth", 75 * MM, "3.3.1.4", "concrete cast directly against earth", "section"),
            P("cover_blinding", 40 * MM, "3.3.1.4", "concrete cast against adequate blinding", "section"),
            P("rho_min_beam", 0.0013, "3.12.5.3 Table 3.25", "min tension steel, rectangular, fy = 460 (100As/Ac)"),
            P("rho_min_beam_mild", 0.0024, "3.12.5.3 Table 3.25", "min tension steel, rectangular, fy = 250"),
            P("rho_min_comp", 0.004, "3.12.5.3 Table 3.25", "min compression steel, columns / walls"),
            P("rho_max_beam", 0.04, "3.12.6.1", "max tension or compression steel, beams"),
            P("rho_max_col", 0.06, "3.12.6.2", "max longitudinal steel, vertically cast columns"),
            P("rho_max_wall", 0.04, "3.12.6.3", "max vertical steel, walls"),
            P("beta_bond_tension", 0.5, "3.12.8.4 Table 3.26", "β for type 2 deformed bars in tension"),
            P("beta_bond_compression", 0.63, "3.12.8.4 Table 3.26", "β for type 2 deformed bars in compression"),
            P("lap_min", 300 * MM, "3.12.8.11", "minimum lap length", "section"),
            P("lap_min_dia", 15, "3.12.8.11", "minimum lap length in bar diameters"),
            P("lap_factor_top_or_corner", 1.4, "3.12.8.13", "factor where cover < 2φ, or laps < 75 mm / 6φ apart"),
            P("lap_factor_both", 2.0, "3.12.8.13", "factor where both conditions apply"),
            P("spacing_k_agg", 5 * MM, "3.12.11.1", "clear horizontal spacing ≥ hagg + 5 mm", "section"),
            P("crack_width", 0.3 * MM, "3.2.4.1", "limiting design surface crack width", "section"),
            P("notional_load_ratio", 0.015, "3.1.4.2", "notional horizontal load = 1.5 % of characteristic dead load"),
        ]

    # -- materials ----------------------------------------------------------
    def concrete_properties(self, fc: float) -> CalcTrace:
        t = self.trace("Concrete material properties (fcu = cube strength)")
        fcu = fc / MPA
        t.add("fcu", fc, "stress", clause="2.4.2 (cube strength)")
        t.check("fcu ≥ minimum grade", fc, self.p("fcu_min"), self.clause("fcu_min"), "stress", mode="ge")
        ec = self.p("K0") / MPA + 0.2 * fcu * 1000
        t.add("Ec", ec * MPA, "stress", "K0 + 0.2·fcu (kN/mm²)", f"20 + 0.2·{fcu:g}", self.clause("K0"))
        fct = self.p("fct_coeff") * math.sqrt(fcu)
        t.add("fct", fct * MPA, "stress", "0.36·√fcu", f"0.36·√{fcu:g}", self.clause("fct_coeff"),
              note="flexural tensile strength; verify against BS 8110-2")
        k, gm = self.p("stress_block_k"), self.p("gamma_m_flexure")
        t.add("alpha_sb", k / gm, formula="0.67/γm", substituted=f"0.67/{gm:g}", clause=self.clause("stress_block_k"))
        t.add("f_sb", k * fc / gm, "stress", "0.67·fcu/γm", f"0.67·{fcu:g}/{gm:g}", self.clause("stress_block_k"),
              note="stress-block stress")
        t.add("beta_sb", self.p("stress_block_depth"), formula="0.9", clause=self.clause("stress_block_depth"))
        t.add("eps_cu", self.p("eps_cu"), clause=self.clause("eps_cu"))
        return t

    def rebar_properties(self, fy: float, Es: float | None = None) -> CalcTrace:
        t = self.trace("Reinforcement properties")
        es = Es or self.p("Es")
        gs = self.p("gamma_s")
        t.add("fy", fy, "stress", clause="3.1.7.4 Table 3.1")
        t.add("fyd", fy / gs, "stress", "fy/γm", f"{fy / MPA:g}/{gs:g}", "2.4.4.1 / Figure 2.2")
        t.add("Es", es, "stress", clause=self.clause("Es"))
        t.add("eps_y", fy / gs / es, formula="fy/(γm·Es)", clause="Figure 2.2")
        return t

    def concrete_grades(self) -> list[tuple[str, float]]:
        return [(f"C{v} (fcu)", v * MPA) for v in (25, 30, 35, 40, 45, 50)]

    def exposure_classes(self) -> list[str]:
        return list(_COVER_TABLE) + ["against_earth", "against_blinding"]

    # -- detailing ------------------------------------------------------------
    def min_cover(self, element: str, exposure: str, bar_dia: float, *, fck: float | None = None,
                  fcu: float | None = None, **kw) -> CalcTrace:
        t = self.trace(f"Nominal cover – {element}")
        if exposure == "against_earth":
            c = self.p("cover_against_earth")
            t.add("c_nom", max(c, bar_dia), "section", "max(75 mm, φ)", clause=self.clause("cover_against_earth"))
            return t
        if exposure == "against_blinding":
            c = self.p("cover_blinding")
            t.add("c_nom", max(c, bar_dia), "section", "max(40 mm, φ)", clause=self.clause("cover_blinding"))
            return t
        if exposure not in _COVER_TABLE:
            raise ValueError(f"BS 8110 exposure must be one of {self.exposure_classes()}")
        grade = (fcu or fck)
        if grade is None:
            raise ValueError("BS 8110 cover depends on the concrete grade: pass fcu=")
        g = grade / MPA
        row = self.p("cover_table")[exposure]
        usable = [(gr, c) for gr, c in zip(_GRADES, row) if c is not None and g >= gr]
        if not usable:
            raise ValueError(f"Grade C{g:g} is not permitted for '{exposure}' exposure (Table 3.3)")
        gr, c = usable[-1]
        t.add("c_table", c * MM, "section", f"Table 3.3, {exposure}, C{gr}", clause="3.3.4 Table 3.3")
        t.add("c_nom", max(c * MM, bar_dia), "section", "max(c_table, φ)", clause="3.3.1.1",
              note="cover also ≥ bar size; check fire resistance per Table 3.4")
        return t

    def min_clear_spacing(self, bar_dia: float, agg_size: float = 0.020, element: str = "beam") -> CalcTrace:
        t = self.trace("Minimum clear spacing of bars")
        k = self.p("spacing_k_agg")
        t.add("s_min", max(agg_size + k, bar_dia), "section", "max(hagg + 5 mm, φ)",
              f"max({(agg_size + k) / MM:g}, {bar_dia / MM:g})", self.clause("spacing_k_agg"))
        return t

    def steel_limits(self, element: str, b: float, h: float, d: float, fc: float, fy: float,
                     N: float = 0.0, **kw) -> CalcTrace:
        t = self.trace(f"Longitudinal steel limits – {element}")
        Ac = b * h
        if element in ("beam", "tie_beam", "slab", "footing", "pile_cap", "stair", "raft"):
            key = "rho_min_beam" if fy >= 460 * MPA - 1e-3 else "rho_min_beam_mild"
            t.add("As_min", self.p(key) * Ac, "rebar_area", f"{self.p(key) * 100:g} %·Ac", clause=self.clause(key),
                  note="rectangular section; flanged sections per Table 3.25")
            t.add("As_max", self.p("rho_max_beam") * Ac, "rebar_area", "4 %·Ac", clause=self.clause("rho_max_beam"))
        elif element in ("column", "pile"):
            t.add("As_min", self.p("rho_min_comp") * Ac, "rebar_area", "0.4 %·Ac", clause=self.clause("rho_min_comp"))
            t.add("As_max", self.p("rho_max_col") * Ac, "rebar_area", "6 %·Ac", clause=self.clause("rho_max_col"))
        elif element == "wall":
            t.add("As_min", self.p("rho_min_comp") * Ac, "rebar_area", "0.4 %·Ac", clause=self.clause("rho_min_comp"))
            t.add("As_max", self.p("rho_max_wall") * Ac, "rebar_area", "4 %·Ac", clause=self.clause("rho_max_wall"))
        else:
            raise ValueError(f"Steel limits not defined for element '{element}'")
        return t

    def development_length(self, bar_dia: float, fc: float, fy: float, *, compression: bool = False,
                           **kw) -> CalcTrace:
        t = self.trace("Anchorage length")
        beta = self.p("beta_bond_compression" if compression else "beta_bond_tension")
        fcu = fc / MPA
        fbu = beta * math.sqrt(fcu)
        t.add("fbu", fbu * MPA, "stress", "β·√fcu", f"{beta:g}·√{fcu:g}", "3.12.8.4 Eq. 49")
        fs = fy / self.p("gamma_s")
        t.add("fs", fs, "stress", "fy/γm", f"{fy / MPA:g}/{self.p('gamma_s'):g}", "3.12.8.4")
        lb = fs * bar_dia / (4 * fbu * MPA)
        t.add("l_d", lb, "section", "fs·φ/(4·fbu)", f"{fs / MPA:.1f}·{bar_dia / MM:g}/(4·{fbu:.3f})", "3.12.8.3 Eq. 48")
        return t

    def lap_length(self, bar_dia: float, fc: float, fy: float, *, condition: str = "normal", **kw) -> CalcTrace:
        t = self.trace("Tension lap length")
        base = self.development_length(bar_dia, fc, fy)
        t.lines.extend(base.lines)
        f = {"normal": 1.0, "top_or_corner": self.p("lap_factor_top_or_corner"),
             "both": self.p("lap_factor_both")}[condition]
        lmin = max(self.p("lap_min"), self.p("lap_min_dia") * bar_dia)
        ld = base.value("l_d")
        t.add("l_lap", max(f * ld, lmin), "section", f"max({f:g}·l_b, 15φ, 300 mm)",
              f"max({f:g}·{ld / MM:.0f}, {lmin / MM:.0f})", "3.12.8.11 / 3.12.8.13")
        return t

    def crack_width_limit(self, exposure: str) -> tuple[float | None, str]:
        return self.p("crack_width"), "BS 8110-1 §3.2.4.1 (use BS 8007 for liquid-retaining structures)"

    def pattern_loading_clause(self) -> str:
        return ("BS 8110-1 §3.2.1.2.2: all spans 1.4Gk + 1.6Qk, and alternate spans 1.4Gk + 1.6Qk "
                "with all other spans 1.0Gk.")

    def geometric_imperfection(self, height: float, n_members: int = 1) -> CalcTrace:
        t = self.trace("Notional horizontal load")
        t.add("theta_i", self.p("notional_load_ratio"), formula="1.5 % of characteristic dead load",
              clause=self.clause("notional_load_ratio"),
              note="applied at each floor/roof level; not combined with wind (§3.1.4.2)")
        return t


# BS 6399-1:1996 Table 2: reduction in total distributed imposed floor load by number of floors carried
_FLOOR_REDUCTION = [(1, 0.0), (2, 0.10), (3, 0.20), (4, 0.30), (10, 0.40)]


class BS8110Loads(LoadCode):
    code_id = "BS8110-loads"
    title = "BS 8110-1 Table 2.1 load combinations with BS 6399-1 imposed-load reduction"
    version = "1997 / BS 6399-1:1996"

    @classmethod
    def default_parameters(cls) -> list[CodeParameter]:
        P = CodeParameter
        return [
            P("gG_adverse", 1.4, "2.4.3.1 Table 2.1", "γf dead, adverse"),
            P("gG_beneficial", 1.0, "2.4.3.1 Table 2.1", "γf dead, beneficial"),
            P("gQ_adverse", 1.6, "2.4.3.1 Table 2.1", "γf imposed, adverse"),
            P("gW", 1.4, "2.4.3.1 Table 2.1", "γf wind, dead + wind"),
            P("g_all_combined", 1.2, "2.4.3.1 Table 2.1", "γf dead, imposed and wind together"),
            P("g_earth_water", 1.4, "3.2.1.2.3", "γf earth and water pressure"),
            P("sls_factor", 1.0, "BS 8110-2 3.3", "γf at serviceability, dead + imposed"),
            P("sls_factor_wind", 0.8, "BS 8110-2 3.3", "γf at serviceability, imposed + wind together"),
        ]

    def generate_combinations(self, cases: Iterable[LoadCase],
                              options: CombinationOptions | None = None) -> list[LoadCombination]:
        o = options or CombinationOptions()
        cases = list(cases)
        if self._by_cat(cases, C.SEISMIC):
            raise ValueError("BS 8110 / BS 6399 have no seismic combinations; use EN 1998 (planned) or remove E cases")
        G = self._sum_alt(self._by_cat(cases, C.DEAD, C.SUPERIMPOSED_DEAD))
        HF = self._sum_alt(self._by_cat(cases, C.EARTH, C.FLUID))
        # imposed floor, roof, snow and rain loads are all "imposed" in BS 6399; roof variants are alternatives
        Ls = self._live_alternatives(self._by_cat(cases, C.LIVE, C.CONSTRUCTION)) or [{}]
        Rs = self._each_alternative(self._by_cat(cases, C.LIVE_ROOF, C.SNOW, C.RAIN)) or [{}]
        Ws = self._each_alternative(self._by_cat(cases, C.WIND), o.reverse_lateral)
        T = self._sum_alt(self._by_cat(cases, C.TEMPERATURE, C.SHRINKAGE))
        ga, gb, gq = self.p("gG_adverse"), self.p("gG_beneficial"), self.p("gQ_adverse")
        gw, gc, ge = self.p("gW"), self.p("g_all_combined"), self.p("g_earth_water")

        b = CombinationBuilder("ULS")
        U = LimitState.ULS
        b.add([(ga, G), (ge, HF)], U, "Table 2.1")
        for L in Ls:
            for R in Rs:
                b.add([(ga, G), (gq, L), (gq, R), (ge, HF), (1.0, T)], U, "Table 2.1 dead + imposed")
                b.add([(gb, G), (gq, L), (gq, R), (ge, HF)], U, "Table 2.1 dead beneficial")
        for W in Ws:
            b.add([(ga, G), (gw, W), (ge, HF)], U, "Table 2.1 dead + wind")
            b.add([(gb, G), (gw, W), (ge, HF)], U, "Table 2.1 dead beneficial + wind")
            for L in Ls:
                for R in Rs:
                    b.add([(gc, G), (gc, L), (gc, R), (gc, W), (ge, HF)], U, "Table 2.1 dead + imposed + wind")
        combos = b.items
        if o.include_sls:
            s = CombinationBuilder("SLS")
            S_ = LimitState.SLS_CHARACTERISTIC
            sf, sw = self.p("sls_factor"), self.p("sls_factor_wind")
            for L in Ls:
                for R in Rs:
                    s.add([(sf, G), (sf, L), (sf, R), (sf, HF)], S_, "BS 8110-2 3.3")
                    for W in Ws:
                        s.add([(sf, G), (sw, L), (sw, R), (sw, W), (sf, HF)], S_, "BS 8110-2 3.3")
            for W in Ws:
                s.add([(sf, G), (sf, W), (sf, HF)], S_, "BS 8110-2 3.3")
            combos += s.items
        return combos

    def live_load_reduction(self, Lo: float, area: float, member: str = "interior_column",
                            floors_supported: int = 1, occupancy: str | None = None) -> CalcTrace:
        t = self.trace("Imposed load reduction")
        t.add("qk", Lo, "pressure", clause="BS 6399-1 Table 1")
        if (occupancy or "").lower() in ("storage", "plant"):
            t.add("L", Lo, "pressure", clause="BS 6399-1 5.1", note="no reduction for storage / plant loads")
            return t
        if not (member.endswith("column") or member in ("wall", "foundation")):
            t.add("L", Lo, "pressure", clause="BS 6399-1 5.2",
                  note="beam area reduction not applied (conservative)")
            return t
        red = 0.5
        for n, r in _FLOOR_REDUCTION:
            if floors_supported <= n:
                red = r
                break
        t.add("reduction", red, formula=f"{floors_supported} floors carried", clause="BS 6399-1 5.1 Table 2")
        t.add("L", Lo * (1 - red), "pressure", "qk·(1 − reduction)", clause="BS 6399-1 5.1")
        return t
