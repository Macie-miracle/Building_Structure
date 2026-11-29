"""EN 1990:2002+A1 (Annex A1, buildings) load combinations with EN 1991-1-1
imposed load reduction. Recommended values; National Annex values are applied
through code profiles."""

from __future__ import annotations

import itertools
from typing import Iterable

from ..calc import CalcTrace
from ..model.loads import LoadCase, LoadCategory as C, LoadCombination, LimitState
from .base import Alternative, CodeParameter, CombinationBuilder, CombinationOptions, LoadCode

# Table A1.1 (recommended ψ factors for buildings)
PSI_TABLE = {
    "A": (0.7, 0.5, 0.3),  # domestic, residential
    "B": (0.7, 0.5, 0.3),  # office
    "C": (0.7, 0.7, 0.6),  # congregation
    "D": (0.7, 0.7, 0.6),  # shopping
    "E": (1.0, 0.9, 0.8),  # storage
    "F": (0.7, 0.7, 0.6),  # traffic, vehicle ≤ 30 kN
    "G": (0.7, 0.5, 0.3),  # traffic, 30–160 kN
    "H": (0.0, 0.0, 0.0),  # roofs
    "snow_low": (0.5, 0.2, 0.0),  # sites H ≤ 1000 m a.s.l. (Finland, Iceland, Norway, Sweden differ)
    "snow_high": (0.7, 0.5, 0.2),  # sites H > 1000 m
    "wind": (0.6, 0.2, 0.0),
    "temperature": (0.6, 0.5, 0.0),
    "construction": (1.0, 1.0, 1.0),  # not tabulated in A1.1: conservative default, override per case
}


class _Action:
    """A variable action: alternatives that never act together, plus ψ."""

    def __init__(self, name: str, alternatives: list[Alternative], psi: tuple[float, float, float]):
        self.name = name
        self.alternatives = alternatives
        self.psi = psi


class EN1990(LoadCode):
    code_id = "EN1990"
    title = "EN 1990 Basis of structural design, Annex A1 (buildings), recommended values"
    version = "2002+A1:2005"

    @classmethod
    def default_parameters(cls) -> list[CodeParameter]:
        P = CodeParameter
        return [
            P("gamma_G_sup", 1.35, "Table A1.2(B)", "γG,sup, STR/GEO set B"),
            P("gamma_G_inf", 1.00, "Table A1.2(B)", "γG,inf, STR/GEO set B"),
            P("gamma_Q", 1.50, "Table A1.2(B)", "γQ, STR/GEO set B"),
            P("xi", 0.85, "Table A1.2(B)", "ξ reduction on unfavourable permanent actions in 6.10b"),
            P("uls_expression", "6.10", "A1.3.1(4) NOTE", "'6.10' or '6.10ab' (NDP)"),
            P("equ_gamma_G_sup", 1.10, "Table A1.2(A)", "γG,sup, EQU set A"),
            P("equ_gamma_G_inf", 0.90, "Table A1.2(A)", "γG,inf, EQU set A"),
            P("equ_gamma_Q", 1.50, "Table A1.2(A)", "γQ, EQU set A"),
            P("psi_table", PSI_TABLE, "Table A1.1", "ψ0, ψ1, ψ2 by action"),
            P("snow_site", "snow_low", "Table A1.1", "snow ψ row: 'snow_low' (≤ 1000 m) or 'snow_high'"),
            P("accidental_leading_psi", 1, "6.4.3.3(4) NOTE", "ψ1 (1) or ψ2 (2) on leading action in 6.11b"),
            P("fluid_as_permanent", True, "4.1.1(1) / 4.1.1(4)", "treat F (water pressure, defined level) as permanent"),
            P("alpha_A_A0", 10.0, "EN 1991-1-1 6.3.1.2(10)", "A0 = 10 m² for αA", "area"),
            P("alpha_A_min_CD", 0.6, "EN 1991-1-1 6.3.1.2(10) NOTE 2", "αA lower bound, categories C and D"),
        ]

    # -- ψ factors -------------------------------------------------------------
    def psi_for(self, case: LoadCase) -> tuple[float, float, float]:
        if case.psi:
            return tuple(case.psi)
        tbl = self.p("psi_table")
        cat = case.category
        if cat in (C.LIVE,):
            return tbl[(case.occupancy or "B").upper()[0]]
        if cat == C.LIVE_ROOF:
            return tbl["H"]
        if cat in (C.SNOW, C.RAIN):
            return tbl[self.p("snow_site")]
        if cat == C.WIND:
            return tbl["wind"]
        if cat in (C.TEMPERATURE, C.SHRINKAGE):
            return tbl["temperature"]
        if cat == C.CONSTRUCTION:
            return tbl["construction"]
        if cat == C.FLUID:
            return (1.0, 1.0, 1.0)
        raise ValueError(f"No ψ factors for category {cat}")

    def _actions(self, cases: list[LoadCase], o: CombinationOptions) -> list[_Action]:
        acts: list[_Action] = []
        live = self._by_cat(cases, C.LIVE)
        by_occ: dict[str, list[LoadCase]] = {}
        for c in live:
            by_occ.setdefault((c.occupancy or "B").upper()[0], []).append(c)
        for occ, group in by_occ.items():
            psi = self.psi_for(group[0])
            acts.append(_Action(f"L-{occ}", self._live_alternatives(group), psi))
        singles = [(C.LIVE_ROOF, False), (C.SNOW, False), (C.RAIN, False), (C.WIND, o.reverse_lateral),
                   (C.TEMPERATURE, False), (C.SHRINKAGE, False), (C.CONSTRUCTION, False)]
        if not self.p("fluid_as_permanent"):
            singles.append((C.FLUID, False))
        for cat, rev in singles:
            group = self._by_cat(cases, cat)
            if group:
                acts.append(_Action(cat.value, self._each_alternative(group, rev), self.psi_for(group[0])))
        return acts

    @staticmethod
    def _accompanying(actions: list[_Action], idx: int) -> list[list[tuple[_Action, Alternative]]]:
        """Every combination of accompanying actions. Each accompanying action
        may also be absent (variable actions are omitted where favourable)."""
        others = [a for i, a in enumerate(actions) if i != idx]
        if not others:
            return [[]]
        options = [[(a, alt) for alt in a.alternatives] + [None] for a in others]
        return [[x for x in combo if x is not None] for combo in itertools.product(*options)]

    def generate_combinations(self, cases: Iterable[LoadCase],
                              options: CombinationOptions | None = None) -> list[LoadCombination]:
        o = options or CombinationOptions()
        cases = list(cases)
        perm_cats = [C.DEAD, C.SUPERIMPOSED_DEAD, C.EARTH] + ([C.FLUID] if self.p("fluid_as_permanent") else [])
        G = self._sum_alt(self._by_cat(cases, *perm_cats))
        acts = self._actions(cases, o)
        gs, gi, gq, xi = self.p("gamma_G_sup"), self.p("gamma_G_inf"), self.p("gamma_Q"), self.p("xi")
        expr = self.p("uls_expression")

        b = CombinationBuilder("ULS")
        U = LimitState.ULS
        if not acts:
            b.add([(gs, G)], U, "6.10")
        for i, lead in enumerate(acts):
            for la in lead.alternatives:
                for acc in self._accompanying(acts, i):
                    acc_terms = [(gq * a.psi[0], alt) for a, alt in acc if a.psi[0] > 0]
                    if expr == "6.10ab":
                        b.add([(gs, G), (gq * lead.psi[0], la)] + acc_terms, U, "6.10a")
                        b.add([(xi * gs, G), (gq, la)] + acc_terms, U, "6.10b")
                    else:
                        b.add([(gs, G), (gq, la)] + acc_terms, U, "6.10")
            if lead.name == C.WIND.value:
                for la in lead.alternatives:  # permanent favourable (uplift / overturning)
                    b.add([(gi, G), (gq, la)], U, "6.10", "G favourable")
        if expr == "6.10ab":
            b.add([(gs, G)], U, "6.10a")
        combos = b.items

        # EQU (set A): overturning / uplift with favourable permanent actions
        e = CombinationBuilder("EQU")
        for a in acts:
            if a.name == C.WIND.value:
                for la in a.alternatives:
                    e.add([(self.p("equ_gamma_G_inf"), G), (self.p("equ_gamma_Q"), la)], LimitState.EQU, "6.10 set A")
        combos += e.items

        # Seismic design situation 6.12b
        Es = self._seismic_alternatives(self._by_cat(cases, C.SEISMIC), o)
        if Es:
            s = CombinationBuilder("SEIS")
            psi2_acts = [a for a in acts if a.psi[2] > 0]
            for E in Es:
                for combo in itertools.product(*(a.alternatives for a in psi2_acts)) if psi2_acts else [()]:
                    terms = [(1.0, G), (1.0, E)] + [(a.psi[2], alt) for a, alt in zip(psi2_acts, combo)]
                    s.add(terms, LimitState.ULS_SEISMIC, "6.4.3.4 Eq. 6.12b")
            combos += s.items

        # Accidental design situation 6.11b
        if o.include_accidental:
            A = self._each_alternative(self._by_cat(cases, C.ACCIDENTAL))
            if A:
                ac = CombinationBuilder("ACC")
                k = self.p("accidental_leading_psi")
                for Ad in A:
                    if not acts:
                        ac.add([(1.0, G), (1.0, Ad)], LimitState.ULS_ACCIDENTAL, "6.4.3.3 Eq. 6.11b")
                    for i, lead in enumerate(acts):
                        for la in lead.alternatives:
                            for acc in self._accompanying(acts, i):
                                terms = [(1.0, G), (1.0, Ad), (lead.psi[k], la)]
                                terms += [(a.psi[2], alt) for a, alt in acc if a.psi[2] > 0]
                                ac.add(terms, LimitState.ULS_ACCIDENTAL, "6.4.3.3 Eq. 6.11b")
                combos += ac.items

        if o.include_sls:
            ch, fr, qp = CombinationBuilder("SLSc"), CombinationBuilder("SLSf"), CombinationBuilder("SLSq")
            if not acts:
                ch.add([(1.0, G)], LimitState.SLS_CHARACTERISTIC, "6.5.3 Eq. 6.14b")
            for i, lead in enumerate(acts):
                for la in lead.alternatives:
                    for acc in self._accompanying(acts, i):
                        ch.add([(1.0, G), (1.0, la)] + [(a.psi[0], alt) for a, alt in acc if a.psi[0] > 0],
                               LimitState.SLS_CHARACTERISTIC, "6.5.3 Eq. 6.14b")
                        fr.add([(1.0, G), (lead.psi[1], la)] + [(a.psi[2], alt) for a, alt in acc if a.psi[2] > 0],
                               LimitState.SLS_FREQUENT, "6.5.3 Eq. 6.15b")
            psi2_acts = [a for a in acts if a.psi[2] > 0]
            for combo in itertools.product(*(a.alternatives for a in psi2_acts)) if psi2_acts else [()]:
                qp.add([(1.0, G)] + [(a.psi[2], alt) for a, alt in zip(psi2_acts, combo)],
                       LimitState.SLS_QUASI_PERMANENT, "6.5.3 Eq. 6.16b")
            combos += ch.items + fr.items + qp.items
        return combos

    def live_load_reduction(self, Lo: float, area: float, member: str = "slab",
                            floors_supported: int = 1, occupancy: str | None = "B") -> CalcTrace:
        """EN 1991-1-1 §6.3.1.2(10) αA for floors/beams; §6.3.1.2(11) αn for
        columns and walls carrying ``floors_supported`` storeys (> 2).
        αA and αn are not multiplied together: for columns and walls the
        smaller (more favourable) of the two is used."""
        t = self.trace("Imposed load reduction")
        occ = (occupancy or "B").upper()[0]
        t.add("qk", Lo, "pressure", clause="EN 1991-1-1 Table 6.2")
        if occ not in "ABCDE":
            t.add("L", Lo, "pressure", clause="EN 1991-1-1 6.3.1.2(10)", note=f"no reduction for category {occ}")
            return t
        psi0 = self.p("psi_table")[occ][0]
        a0 = self.p("alpha_A_A0")
        aA = min(5 / 7 * psi0 + a0 / area, 1.0)
        if occ in "CD":
            aA = max(aA, self.p("alpha_A_min_CD"))
        t.add("αA", aA, formula="5/7·ψ0 + A0/A ≤ 1.0", substituted=f"5/7·{psi0:g} + {a0:g}/{area:g}",
              clause="EN 1991-1-1 6.3.1.2(10) Eq. 6.1")
        factor = aA
        if member.endswith("column") or member == "wall":
            n = floors_supported
            if n > 2:
                an = (2 + (n - 2) * psi0) / n
                t.add("αn", an, formula="(2 + (n − 2)·ψ0)/n", substituted=f"(2 + ({n} − 2)·{psi0:g})/{n}",
                      clause="EN 1991-1-1 6.3.1.2(11) Eq. 6.2")
                factor = min(aA, an)
        t.add("L", Lo * factor, "pressure", "qk·α", clause="EN 1991-1-1 6.3.1.2")
        return t
