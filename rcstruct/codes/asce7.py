"""ASCE/SEI 7-22 load combinations (strength §2.3 and allowable stress §2.4)
and live load reduction (§4.7)."""

from __future__ import annotations

import math
from typing import Iterable

from ..calc import CalcTrace
from ..model.loads import LoadCase, LoadCategory as C, LoadCombination, LimitState
from .base import CodeParameter, CombinationBuilder, CombinationOptions, LoadCode

M2 = 1.0
KPA = 1e3

# Table 4.7-1 live load element factor K_LL
K_LL = {
    "interior_column": 4,
    "exterior_column": 4,  # without cantilever slabs
    "edge_column_cantilever": 3,
    "corner_column_cantilever": 2,
    "edge_beam": 2,  # without cantilever slabs
    "interior_beam": 2,
    "other": 1,  # incl. edge beams with cantilever slabs, cantilever beams, one-way slabs, two-way slabs
}


class ASCE7_22(LoadCode):
    code_id = "ASCE7-22"
    title = "ASCE/SEI 7-22 Minimum Design Loads and Associated Criteria"
    version = "2022"

    @classmethod
    def default_parameters(cls) -> list[CodeParameter]:
        P = CodeParameter
        return [
            P("live_factor_reduced", 1.0, "2.3.1 Exception 1",
              "factor on L in combos 3, 4, 6; 0.5 permitted where Lo ≤ 4.79 kPa (except garages / assembly)"),
            P("SDS", 0.0, "11.4.5 / 12.4.2.2", "design spectral acceleration for Ev = 0.2·SDS·D"),
            P("rho", 1.0, "12.3.4", "redundancy factor ρ on QE"),
            P("snow_factor_seismic", 0.2, "2.3.6", "factor on S with seismic"),
            P("L_reduction_min_one", 0.50, "4.7.2", "minimum reduced L, members supporting one floor"),
            P("L_reduction_min_multi", 0.40, "4.7.2", "minimum reduced L, members supporting ≥ 2 floors"),
            P("L_reduction_area_min", 37.16 * M2, "4.7.2", "K_LL·A_T threshold (400 ft²)", "area"),
            P("L_reduction_Lo_max", 4.79 * KPA, "4.7.3", "Lo above which live load is not reduced (100 psf)", "pressure"),
        ]

    def generate_combinations(self, cases: Iterable[LoadCase],
                              options: CombinationOptions | None = None) -> list[LoadCombination]:
        o = options or CombinationOptions()
        cases = list(cases)
        D = self._sum_alt(self._by_cat(cases, C.DEAD, C.SUPERIMPOSED_DEAD))
        F = self._sum_alt(self._by_cat(cases, C.FLUID))
        H = self._sum_alt(self._by_cat(cases, C.EARTH))
        Ls = self._live_alternatives(self._by_cat(cases, C.LIVE, C.CONSTRUCTION)) or [{}]
        Rs = self._each_alternative(self._by_cat(cases, C.LIVE_ROOF, C.SNOW, C.RAIN))
        Ss = self._each_alternative(self._by_cat(cases, C.SNOW)) or [{}]
        Ws = self._each_alternative(self._by_cat(cases, C.WIND), o.reverse_lateral)
        Es = self._seismic_alternatives(self._by_cat(cases, C.SEISMIC), o)
        T = self._sum_alt(self._by_cat(cases, C.TEMPERATURE, C.SHRINKAGE))
        fl = self.p("live_factor_reduced")
        sds, rho, fs = self.p("SDS"), self.p("rho"), self.p("snow_factor_seismic")

        b = CombinationBuilder("LRFD")
        U = LimitState.ULS
        # Self-straining loads (T): §2.3.4 requires them in combination with other loads; include at 1.0
        # in the gravity combinations where present. H adverse at 1.6 (§2.3.1 note on H).
        b.add([(1.4, D), (1.4, F), (1.6, H)], U, "2.3.1(1)")
        for L in Ls:
            for R in (Rs or [{}]):
                b.add([(1.2, D), (1.2, F), (1.6, L), (0.5, R), (1.6, H), (1.0, T)], U, "2.3.1(2)")
        for R in Rs:
            for L in Ls:
                b.add([(1.2, D), (1.2, F), (1.6, R), (fl, L), (1.6, H), (1.0, T)], U, "2.3.1(3)")
            for W in Ws:
                b.add([(1.2, D), (1.2, F), (1.6, R), (0.5, W), (1.6, H)], U, "2.3.1(3)")
        for W in Ws:
            for L in Ls:
                for R in (Rs or [{}]):
                    b.add([(1.2, D), (1.2, F), (1.0, W), (fl, L), (0.5, R), (1.6, H)], U, "2.3.1(4)")
            b.add([(0.9, D), (0.9, F), (1.0, W), (1.6, H)], U, "2.3.1(5)")
            if H:
                b.add([(0.9, D), (0.9, F), (1.0, W), (0.9, H)], U, "2.3.1(5)", "H resisting")
        for E in Es:
            for L in Ls:
                for S in Ss:
                    b.add([(1.2 + 0.2 * sds, D), (1.2 + 0.2 * sds, F), (rho, E), (fl, L), (fs, S), (1.6, H)],
                          LimitState.ULS_SEISMIC, "2.3.6(6)")
            b.add([(0.9 - 0.2 * sds, D), (0.9 - 0.2 * sds, F), (rho, E), (1.6, H)], LimitState.ULS_SEISMIC,
                  "2.3.6(7)")
            if H:
                b.add([(0.9 - 0.2 * sds, D), (0.9 - 0.2 * sds, F), (rho, E), (0.9, H)], LimitState.ULS_SEISMIC,
                      "2.3.6(7)", "H resisting")
        if o.include_accidental:
            A = self._each_alternative(self._by_cat(cases, C.ACCIDENTAL))
            for Ak in A:
                for L in Ls:
                    for S in Ss:
                        b.add([(1.2, D), (1.0, Ak), (0.5, L), (0.2, S)], LimitState.ULS_ACCIDENTAL, "2.5.2.1")
        combos = b.items

        if o.include_service_asd:
            a = CombinationBuilder("ASD")
            S_ = LimitState.SERVICE_ASD
            a.add([(1.0, D), (1.0, F), (1.0, H)], S_, "2.4.1(1)")
            for L in Ls:
                a.add([(1.0, D), (1.0, F), (1.0, L), (1.0, H), (1.0, T)], S_, "2.4.1(2)")
            for R in Rs:
                a.add([(1.0, D), (1.0, F), (1.0, R), (1.0, H)], S_, "2.4.1(3)")
                for L in Ls:
                    a.add([(1.0, D), (1.0, F), (0.75, L), (0.75, R), (1.0, H)], S_, "2.4.1(4)")
            for W in Ws:
                a.add([(1.0, D), (1.0, F), (0.6, W), (1.0, H)], S_, "2.4.1(5)")
                for L in Ls:
                    for R in (Rs or [{}]):
                        a.add([(1.0, D), (1.0, F), (0.75, L), (0.45, W), (0.75, R), (1.0, H)], S_, "2.4.1(6)")
                a.add([(0.6, D), (0.6, F), (0.6, W), (1.0, H)], S_, "2.4.1(7)")
            for E in Es:
                a.add([(1.0 + 0.14 * sds, D), (1.0 + 0.14 * sds, F), (0.7 * rho, E), (1.0, H)], S_, "2.4.5(8)")
                for L in Ls:
                    for S in Ss:
                        a.add([(1.0 + 0.105 * sds, D), (1.0 + 0.105 * sds, F), (0.525 * rho, E), (0.75, L),
                               (0.75, S), (1.0, H)], S_, "2.4.5(9)")
                a.add([(0.6 - 0.14 * sds, D), (0.6 - 0.14 * sds, F), (0.7 * rho, E), (1.0, H)], S_, "2.4.5(10)")
            combos += a.items
        return combos

    def live_load_reduction(self, Lo: float, area: float, member: str = "interior_column",
                            floors_supported: int = 1, occupancy: str | None = None) -> CalcTrace:
        t = self.trace("Live load reduction")
        k = K_LL.get(member, 1)
        t.add("Lo", Lo, "pressure", clause="Table 4.3-1")
        t.add("K_LL", k, formula=member, clause="Table 4.7-1")
        t.add("A_T", area, "area", clause="4.7.2")
        kat = k * area
        no_reduction = (kat < self.p("L_reduction_area_min") or Lo > self.p("L_reduction_Lo_max")
                        or (occupancy or "").lower() in ("assembly", "garage", "roof"))
        if no_reduction:
            t.add("L", Lo, "pressure", "Lo", clause="4.7.2 / 4.7.3 / 4.7.4",
                  note="reduction not permitted (K_LL·A_T < 37.16 m², Lo > 4.79 kPa, or occupancy excluded)")
            return t
        factor = 0.25 + 4.57 / math.sqrt(kat)
        lim = self.p("L_reduction_min_one") if floors_supported <= 1 else self.p("L_reduction_min_multi")
        t.add("factor", factor, formula="0.25 + 4.57/√(K_LL·A_T)", substituted=f"0.25 + 4.57/√({kat:.2f})",
              clause="4.7.2 Eq. 4.7-1")
        t.add("L", Lo * max(factor, lim), "pressure", f"Lo·max(factor, {lim:g})", clause="4.7.2")
        return t
