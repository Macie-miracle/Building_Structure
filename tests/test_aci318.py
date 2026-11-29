"""ACI 318-19 module checked against hand calculations (SI)."""
import math

import pytest

from rcstruct.codes import ACI318_19

MPA, MM = 1e6, 1e-3
aci = ACI318_19()
REL = 0.001  # ±0.1 %, well inside the ±1 % acceptance tolerance


def test_concrete_properties_28mpa():
    t = aci.concrete_properties(28 * MPA)
    assert t.value("Ec") / MPA == pytest.approx(4700 * math.sqrt(28), rel=REL)  # 24 870 MPa
    assert t.value("fct") / MPA == pytest.approx(0.62 * math.sqrt(28), rel=REL)  # 3.281 MPa
    assert t.value("beta_sb") == 0.85
    assert t.value("f_sb") / MPA == pytest.approx(23.8, rel=REL)
    assert t.passed


@pytest.mark.parametrize("fc,beta", [(17, 0.85), (28, 0.85), (35, 0.80), (42, 0.75), (55, 0.65), (70, 0.65)])
def test_beta1_table_22_2_2_4_3(fc, beta):
    assert aci.concrete_properties(fc * MPA).value("beta_sb") == pytest.approx(beta, abs=1e-9)


def test_low_strength_fails_minimum():
    assert not aci.concrete_properties(15 * MPA).passed


def test_every_line_has_a_clause():
    t = aci.concrete_properties(30 * MPA)
    assert all(line.clause for line in t.lines)


def test_beam_steel_limits():
    t = aci.steel_limits("beam", 0.300, 0.600, 0.540, 28 * MPA, 420 * MPA)
    # max(0.25√28/420, 1.4/420)·300·540 = 1.4/420·162000 = 540 mm²
    assert t.value("As_min") / MM**2 == pytest.approx(540.0, rel=REL)
    # εt = 0.004: c = 0.003/0.007·540 = 231.43; As = 0.85·28·300·0.85·231.43/420 = 3344.1 mm²
    assert t.value("As_max") / MM**2 == pytest.approx(3344.1, rel=REL)


def test_column_and_slab_limits():
    t = aci.steel_limits("column", 0.5, 0.5, 0.45, 35 * MPA, 420 * MPA)
    assert t.value("As_min") == pytest.approx(0.01 * 0.25)
    assert t.value("As_max") == pytest.approx(0.08 * 0.25)
    s = aci.steel_limits("slab", 1.0, 0.2, 0.17, 28 * MPA, 420 * MPA)
    assert s.value("As_min") / MM**2 == pytest.approx(360.0, rel=REL)


@pytest.mark.parametrize("element,exposure,db,expected", [
    ("beam", "cast_against_earth", 20, 75), ("beam", "exposed_to_weather", 20, 50),
    ("slab", "exposed_to_weather", 16, 40), ("slab", "not_exposed", 16, 20),
    ("slab", "not_exposed", 43, 40), ("column", "not_exposed", 25, 40), ("wall", "not_exposed", 12, 20),
])
def test_cover_table_20_5_1_3_1(element, exposure, db, expected):
    assert aci.min_cover(element, exposure, db * MM).value("c_nom") / MM == pytest.approx(expected)


def test_cover_rejects_durability_category():
    with pytest.raises(ValueError):
        aci.min_cover("beam", "C2", 0.02)


def test_clear_spacing():
    assert aci.min_clear_spacing(0.020, 0.020).value("s_min") / MM == pytest.approx(26.667, rel=REL)
    assert aci.min_clear_spacing(0.032, 0.020).value("s_min") / MM == pytest.approx(32.0)
    assert aci.min_clear_spacing(0.032, 0.020, element="column").value("s_min") / MM == pytest.approx(48.0)


def test_development_length_25_4_2_4():
    # db 20, fy 420, f'c 28, bottom, uncoated, cover 40, s 150 -> cb = 50, (cb+Ktr)/db = 2.5
    t = aci.development_length(0.020, 28 * MPA, 420 * MPA, cover=0.040, spacing=0.150)
    hand = 420 / (1.1 * math.sqrt(28) * 2.5) * 20  # 577.2 mm
    assert t.value("l_d") / MM == pytest.approx(hand, rel=REL)
    top = aci.development_length(0.020, 28 * MPA, 420 * MPA, cover=0.040, spacing=0.150, top_bar=True)
    assert top.value("l_d") / MM == pytest.approx(1.3 * hand, rel=REL)
    small = aci.development_length(0.016, 28 * MPA, 420 * MPA, cover=0.040, spacing=0.150)
    assert small.value("l_d") / MM == pytest.approx(420 * 0.8 / (1.1 * math.sqrt(28) * 2.5) * 16, rel=REL)
    # ψg for Grade 550 and the 300 mm floor
    g80 = aci.development_length(0.010, 70 * MPA, 550 * MPA, cover=0.075, spacing=0.3)
    assert g80.value("ψg") == 1.15
    assert g80.value("l_d") / MM == pytest.approx(300.0)


def test_lap_class_b():
    ld = aci.development_length(0.020, 28 * MPA, 420 * MPA).value("l_d")
    assert aci.lap_length(0.020, 28 * MPA, 420 * MPA).value("l_lap") == pytest.approx(1.3 * ld)


def test_rebar_and_crack_and_misc():
    r = aci.rebar_properties(420 * MPA)
    assert r.value("eps_y") == pytest.approx(0.0021)
    assert not aci.rebar_properties(690 * MPA).passed
    assert aci.crack_width_limit("not_exposed")[0] is None
    assert "6.4.3" in aci.pattern_loading_clause()
    assert aci.geometric_imperfection(20.0).value("theta_i") == 0.0
