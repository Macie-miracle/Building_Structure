import pytest

from rcstruct.codes import ASCE7_22, EN1990, CombinationOptions, default_registry
from rcstruct.model import LoadCase, LimitState, pattern_live_layouts

KPA = 1e3


def facs(combos, ls=None):
    return [{k: round(v, 6) for k, v in c.factors.items()} for c in combos if ls is None or c.limit_state == ls]


CASES = [LoadCase("D", "D"), LoadCase("L", "L", occupancy="B"), LoadCase("Lr", "Lr"), LoadCase("W", "W")]


class TestASCE7:
    code = ASCE7_22()

    def test_strength_combinations_2_3_1(self):
        f = facs(self.code.generate_combinations(CASES), LimitState.ULS)
        expected = [
            {"D": 1.4},
            {"D": 1.2, "L": 1.6, "Lr": 0.5},
            {"D": 1.2, "Lr": 1.6, "L": 1.0},
            {"D": 1.2, "Lr": 1.6, "W": 0.5},
            {"D": 1.2, "Lr": 1.6, "W": -0.5},
            {"D": 1.2, "W": 1.0, "L": 1.0, "Lr": 0.5},
            {"D": 1.2, "W": -1.0, "L": 1.0, "Lr": 0.5},
            {"D": 0.9, "W": 1.0},
            {"D": 0.9, "W": -1.0},
        ]
        for e in expected:
            assert e in f, e
        assert len(f) == len(expected)

    def test_asd_combinations_2_4_1(self):
        f = facs(self.code.generate_combinations(CASES), LimitState.SERVICE_ASD)
        for e in [{"D": 1.0}, {"D": 1.0, "L": 1.0}, {"D": 1.0, "Lr": 1.0}, {"D": 1.0, "L": 0.75, "Lr": 0.75},
                  {"D": 1.0, "W": 0.6}, {"D": 1.0, "L": 0.75, "W": 0.45, "Lr": 0.75}, {"D": 0.6, "W": 0.6}]:
            assert e in f, e

    def test_seismic_with_sds_and_orthogonal(self):
        code = default_registry().get("ASCE7-22")
        code = type(code)({"SDS": 1.0})
        cases = [LoadCase("D", "D"), LoadCase("L", "L"), LoadCase("EX", "E"), LoadCase("EY", "E")]
        f = facs(code.generate_combinations(cases), LimitState.ULS_SEISMIC)
        assert {"D": 1.4, "EX": 1.0, "EY": 0.3, "L": 1.0} in f
        assert {"D": 0.7, "EX": -1.0, "EY": -0.3} in f

    def test_earth_pressure_adverse_and_resisting(self):
        cases = [LoadCase("D", "D"), LoadCase("W", "W"), LoadCase("H", "H")]
        f = facs(self.code.generate_combinations(cases), LimitState.ULS)
        assert {"D": 0.9, "W": 1.0, "H": 1.6} in f and {"D": 0.9, "W": 1.0, "H": 0.9} in f

    def test_pattern_cases_are_alternatives(self):
        cases = [LoadCase("D", "D"), LoadCase("L-odd", "L", pattern_group="P"), LoadCase("L-even", "L", pattern_group="P")]
        f = facs(self.code.generate_combinations(cases), LimitState.ULS)
        assert {"D": 1.2, "L-odd": 1.6} in f and {"D": 1.2, "L-even": 1.6} in f
        assert not any("L-odd" in x and "L-even" in x for x in f)

    def test_live_load_reduction_4_7(self):
        t = self.code.live_load_reduction(2.4 * KPA, 50.0, "interior_column", floors_supported=1)
        assert t.value("L") == pytest.approx(2.4 * KPA * (0.25 + 4.57 / (200 ** 0.5)), rel=1e-6)
        small = self.code.live_load_reduction(2.4 * KPA, 9.0, "interior_column")
        assert small.value("L") == 2.4 * KPA  # K_LL·A_T = 36 < 37.16
        big = self.code.live_load_reduction(2.4 * KPA, 1000.0, "interior_column", floors_supported=4)
        assert big.value("L") == pytest.approx(0.4 * 2.4 * KPA)
        heavy = self.code.live_load_reduction(6.0 * KPA, 100.0, "interior_column")
        assert heavy.value("L") == 6.0 * KPA

    def test_user_option_no_reversal(self):
        f = facs(self.code.generate_combinations(CASES, CombinationOptions(reverse_lateral=False)))
        assert not any(v < 0 for x in f for v in x.values())


class TestEN1990:
    code = EN1990()
    cases = [LoadCase("G", "D"), LoadCase("Q", "L", occupancy="B"), LoadCase("W", "W")]

    def test_6_10(self):
        f = facs(self.code.generate_combinations(self.cases), LimitState.ULS)
        for e in [{"G": 1.35, "Q": 1.5, "W": 0.9}, {"G": 1.35, "Q": 1.5}, {"G": 1.35, "W": 1.5, "Q": 1.05},
                  {"G": 1.35, "W": -1.5}, {"G": 1.0, "W": 1.5}, {"G": 1.0, "W": -1.5}]:
            assert e in f, e

    def test_6_10a_b_with_uk_na(self):
        uk = default_registry().get("EN1990+UK-NA")
        f = facs(uk.generate_combinations(self.cases), LimitState.ULS)
        assert {"G": 1.35, "Q": 1.05, "W": 0.9} in f  # 6.10a
        assert {"G": round(0.925 * 1.35, 6), "Q": 1.5, "W": 0.9} in f  # 6.10b
        assert {"G": 1.35} in f

    def test_sls(self):
        combos = self.code.generate_combinations(self.cases)
        assert {"G": 1.0, "Q": 1.0, "W": 0.6} in facs(combos, LimitState.SLS_CHARACTERISTIC)
        fr = facs(combos, LimitState.SLS_FREQUENT)
        assert {"G": 1.0, "Q": 0.5} in fr and {"G": 1.0, "W": 0.2, "Q": 0.3} in fr
        assert facs(combos, LimitState.SLS_QUASI_PERMANENT) == [{"G": 1.0, "Q": 0.3}]

    def test_equ_and_seismic(self):
        cases = self.cases + [LoadCase("EX", "E"), LoadCase("EY", "E")]
        combos = self.code.generate_combinations(cases)
        assert {"G": 0.9, "W": 1.5} in facs(combos, LimitState.EQU)
        seis = facs(combos, LimitState.ULS_SEISMIC)
        assert {"G": 1.0, "EX": 1.0, "Q": 0.3} in seis
        assert {"G": 1.0, "EX": -1.0, "EY": 0.3, "Q": 0.3} in seis

    def test_psi_by_category_and_override(self):
        assert self.code.psi_for(LoadCase("Q", "L", occupancy="C")) == (0.7, 0.7, 0.6)
        assert self.code.psi_for(LoadCase("S", "S")) == (0.5, 0.2, 0.0)
        assert self.code.psi_for(LoadCase("X", "L", psi=(0.1, 0.2, 0.3))) == (0.1, 0.2, 0.3)

    def test_accidental(self):
        combos = self.code.generate_combinations(self.cases + [LoadCase("A", "A")])
        acc = facs(combos, LimitState.ULS_ACCIDENTAL)
        assert {"G": 1.0, "A": 1.0, "Q": 0.5} in acc  # ψ1 on leading Q
        assert {"G": 1.0, "A": 1.0, "W": 0.2, "Q": 0.3} in acc

    def test_imposed_load_reduction(self):
        t = self.code.live_load_reduction(3 * KPA, 50.0, "slab", occupancy="B")
        assert t.value("αA") == pytest.approx(0.7)
        col = self.code.live_load_reduction(3 * KPA, 200.0, "interior_column", floors_supported=5, occupancy="B")
        assert col.value("αn") == pytest.approx(0.82)
        assert col.value("L") == pytest.approx(3 * KPA * 0.55)
        cd = self.code.live_load_reduction(5 * KPA, 1000.0, "slab", occupancy="C")
        assert cd.value("αA") == pytest.approx(0.6)


def test_pattern_layouts():
    assert pattern_live_layouts(1) == [("all", [0])]
    lay = dict(pattern_live_layouts(4))
    assert lay["all"] == [0, 1, 2, 3]
    assert lay["odd"] == [0, 2] and lay["even"] == [1, 3]
    assert lay["support-1"] == [0, 1, 3]
    assert lay["support-2"] == [1, 2]
    assert lay["support-3"] == [0, 2, 3]
