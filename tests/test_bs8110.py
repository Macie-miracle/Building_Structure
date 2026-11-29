"""BS 8110-1:1997 (Amd 3) module and BS 8110 / BS 6399-1 combinations against hand calculations."""
import math

import pytest

from rcstruct.codes import BS8110, BS8110Loads, CodeSet
from rcstruct.model import LoadCase, LimitState

MPA, MM, KPA = 1e6, 1e-3, 1e3
bs = BS8110()
REL = 0.001


def test_concrete_c35():
    t = bs.concrete_properties(35 * MPA)
    assert t.value("Ec") / MPA == pytest.approx(27_000)  # 20 + 0.2·35 kN/mm²
    assert t.value("f_sb") / MPA == pytest.approx(0.67 * 35 / 1.5, rel=REL)  # 15.63
    assert t.value("beta_sb") == 0.9
    assert t.passed
    assert not bs.concrete_properties(20 * MPA).passed


def test_rebar_amd3_gamma():
    assert bs.rebar_properties(500 * MPA).value("fyd") / MPA == pytest.approx(500 / 1.05, rel=REL)


@pytest.mark.parametrize("exposure,fcu,dia,expected", [
    ("mild", 30, 12, 25), ("mild", 35, 12, 20), ("moderate", 35, 12, 35), ("moderate", 40, 12, 30),
    ("severe", 40, 16, 40), ("very_severe", 45, 16, 40), ("most_severe", 50, 16, 50), ("mild", 35, 25, 25),
    ("against_earth", 35, 16, 75), ("against_blinding", 35, 16, 40),
])
def test_cover_table_3_3(exposure, fcu, dia, expected):
    assert bs.min_cover("beam", exposure, dia * MM, fcu=fcu * MPA).value("c_nom") / MM == pytest.approx(expected)


def test_cover_grade_not_permitted():
    with pytest.raises(ValueError):
        bs.min_cover("beam", "severe", 0.016, fcu=35 * MPA)


def test_steel_limits_table_3_25():
    b = bs.steel_limits("beam", 0.3, 0.6, 0.54, 35 * MPA, 500 * MPA)
    assert b.value("As_min") / MM**2 == pytest.approx(0.0013 * 300 * 600)  # 234 mm²
    assert b.value("As_max") / MM**2 == pytest.approx(0.04 * 300 * 600)
    c = bs.steel_limits("column", 0.4, 0.4, 0.35, 40 * MPA, 500 * MPA)
    assert c.value("As_min") == pytest.approx(0.004 * 0.16) and c.value("As_max") == pytest.approx(0.06 * 0.16)
    assert bs.steel_limits("slab", 1, 0.2, 0.17, 30 * MPA, 250 * MPA).value("As_min") == pytest.approx(0.0024 * 0.2)


def test_anchorage_and_lap():
    t = bs.development_length(0.020, 30 * MPA, 500 * MPA)
    fbu = 0.5 * math.sqrt(30)
    hand = (500 / 1.05) * 20 / (4 * fbu)  # 869 mm
    assert t.value("l_d") / MM == pytest.approx(hand, rel=REL)
    assert bs.lap_length(0.020, 30 * MPA, 500 * MPA).value("l_lap") == pytest.approx(t.value("l_d"))
    assert bs.lap_length(0.020, 30 * MPA, 500 * MPA, condition="top_or_corner").value("l_lap") == \
        pytest.approx(1.4 * t.value("l_d"))
    assert bs.lap_length(0.010, 50 * MPA, 250 * MPA).value("l_lap") / MM == pytest.approx(300.0)
    comp = bs.development_length(0.020, 30 * MPA, 500 * MPA, compression=True)
    assert comp.value("l_d") == pytest.approx(t.value("l_d") * 0.5 / 0.63, rel=REL)


def test_spacing_crack_notional():
    assert bs.min_clear_spacing(0.016, 0.020).value("s_min") / MM == pytest.approx(25.0)
    assert bs.min_clear_spacing(0.032, 0.020).value("s_min") / MM == pytest.approx(32.0)
    assert bs.crack_width_limit("mild")[0] == pytest.approx(0.3e-3)
    assert bs.geometric_imperfection(18.0).value("theta_i") == 0.015


def _f(combos, ls=None):
    return [{k: round(v, 6) for k, v in c.factors.items()} for c in combos if ls is None or c.limit_state == ls]


def test_table_2_1_combinations():
    code = BS8110Loads()
    cases = [LoadCase("G", "D"), LoadCase("Q", "L"), LoadCase("W", "W"), LoadCase("H", "H")]
    uls = _f(code.generate_combinations(cases), LimitState.ULS)
    for e in [{"G": 1.4, "Q": 1.6, "H": 1.4}, {"G": 1.0, "Q": 1.6, "H": 1.4}, {"G": 1.4, "W": 1.4, "H": 1.4},
              {"G": 1.0, "W": -1.4, "H": 1.4}, {"G": 1.2, "Q": 1.2, "W": 1.2, "H": 1.4}]:
        assert e in uls, e
    sls = _f(code.generate_combinations(cases), LimitState.SLS_CHARACTERISTIC)
    assert {"G": 1.0, "Q": 1.0, "H": 1.0} in sls and {"G": 1.0, "Q": 0.8, "W": 0.8, "H": 1.0} in sls


def test_seismic_rejected():
    with pytest.raises(ValueError):
        BS8110Loads().generate_combinations([LoadCase("G", "D"), LoadCase("E", "E")])


def test_bs6399_floor_reduction():
    code = BS8110Loads()
    for n, factor in [(1, 1.0), (2, 0.9), (3, 0.8), (4, 0.7), (7, 0.6), (12, 0.5)]:
        t = code.live_load_reduction(3 * KPA, 50, "interior_column", floors_supported=n)
        assert t.value("L") == pytest.approx(3 * KPA * factor)
    assert code.live_load_reduction(3 * KPA, 50, "interior_column", 5, "storage").value("L") == 3 * KPA


def test_bs_is_paired_with_bs_loads():
    assert CodeSet(concrete="BS8110").loads == "BS8110-loads"
