"""EN 1992-1-1 module checked against hand calculations."""
import math

import pytest

from rcstruct.codes import EN1992_1_1, default_registry

MPA, MM = 1e6, 1e-3
ec2 = EN1992_1_1()
REL = 0.001


def test_table_3_1_c30():
    t = ec2.concrete_properties(30 * MPA)
    assert t.value("fcm") / MPA == 38
    assert t.value("fct") / MPA == pytest.approx(2.8965, rel=REL)
    assert t.value("fctk,0.05") / MPA == pytest.approx(2.0276, rel=REL)
    assert t.value("Ec") / MPA == pytest.approx(32837, rel=REL)
    assert t.value("fcd") / MPA == pytest.approx(20.0)
    assert t.value("eps_cu") == 0.0035
    assert t.value("beta_sb") == 0.8 and t.value("alpha_sb") == 1.0


def test_table_3_1_high_strength_c60():
    t = ec2.concrete_properties(60 * MPA)
    assert t.value("fct") / MPA == pytest.approx(2.12 * math.log(1 + 6.8), rel=REL)  # 4.35
    assert t.value("eps_cu") == pytest.approx(0.0028835, rel=REL)
    assert t.value("beta_sb") == pytest.approx(0.775)
    assert t.value("alpha_sb") == pytest.approx(0.95)


def test_uk_national_annex_profile_changes_fcd():
    uk = default_registry().get("EN1992-1-1+UK-NA")
    assert uk.concrete_properties(30 * MPA).value("fcd") / MPA == pytest.approx(17.0)
    assert uk.label == "EN1992-1-1+UK-NA"


def test_rebar_b500():
    t = ec2.rebar_properties(500 * MPA)
    assert t.value("fyd") / MPA == pytest.approx(434.78, rel=REL)
    assert t.passed
    assert not ec2.rebar_properties(650 * MPA).passed


@pytest.mark.parametrize("element,exposure,dia,fck,life,against,expected", [
    ("beam", "XC1", 16, 25, 50, None, 26),     # S4: cmin,dur 15 < φ16 -> 16 + 10
    ("beam", "XC1", 12, 30, 50, None, 22),     # S3 (≥C30/37): 10 < φ12 -> 12 + 10
    ("slab", "XC1", 10, 30, 50, None, 20),     # S2: 10 -> 10 + 10
    ("beam", "XD2", 20, 30, 50, None, 50),     # S4: 40 + 10
    ("beam", "XD2", 20, 40, 50, None, 45),     # S3 (≥C40/50): 35 + 10
    ("beam", "XC1", 12, 25, 100, None, 35),    # S6: 25 + 10
    ("footing", "XC2", 16, 30, 50, "soil", 75),
    ("footing", "XC2", 16, 30, 50, "prepared_ground", 40),  # 25 + 10 = 35 -> k1 40
])
def test_cover_4_4_1(element, exposure, dia, fck, life, against, expected):
    t = ec2.min_cover(element, exposure, dia * MM, fck=fck * MPA, design_life=life, cast_against=against)
    assert t.value("c_nom") / MM == pytest.approx(expected)


def test_cover_rejects_freeze_thaw_class():
    with pytest.raises(ValueError):
        ec2.min_cover("beam", "XF1", 0.016)


def test_clear_spacing_8_2():
    assert ec2.min_clear_spacing(0.016, 0.020).value("s_min") / MM == pytest.approx(25.0)
    assert ec2.min_clear_spacing(0.032, 0.020).value("s_min") / MM == pytest.approx(32.0)


def test_steel_limits():
    b = ec2.steel_limits("beam", 0.3, 0.6, 0.54, 30 * MPA, 500 * MPA)
    assert b.value("As_min") / MM**2 == pytest.approx(0.26 * 2.8965 / 500 * 300 * 540, rel=REL)  # 244 mm²
    assert b.value("As_max") / MM**2 == pytest.approx(0.04 * 300 * 600)
    c = ec2.steel_limits("column", 0.5, 0.5, 0.45, 35 * MPA, 500 * MPA, N=2000e3)
    assert c.value("As_min") / MM**2 == pytest.approx(500.0)  # 0.002·Ac governs over 460 mm²
    c2 = ec2.steel_limits("column", 0.5, 0.5, 0.45, 35 * MPA, 500 * MPA, N=6000e3)
    assert c2.value("As_min") / MM**2 == pytest.approx(0.10 * 6000e3 / (500 / 1.15), rel=REL)


def test_anchorage_8_4():
    t = ec2.development_length(0.020, 30 * MPA, 500 * MPA)
    fctd = 0.7 * 0.30 * 30 ** (2 / 3) / 1.5
    fbd = 2.25 * fctd
    hand = 20 / 4 * (500 / 1.15) / fbd  # 714.8 mm
    assert t.value("fbd") / MPA == pytest.approx(fbd, rel=REL)
    assert t.value("l_d") / MM == pytest.approx(hand, rel=REL)
    poor = ec2.development_length(0.020, 30 * MPA, 500 * MPA, good_bond=False)
    assert poor.value("l_d") == pytest.approx(t.value("l_d") / 0.7, rel=REL)
    # bond capped at C60/75
    assert ec2.development_length(0.02, 90 * MPA, 500 * MPA).value("fbd") == \
        pytest.approx(ec2.development_length(0.02, 60 * MPA, 500 * MPA).value("fbd"))


def test_lap_8_7_3():
    t = ec2.lap_length(0.020, 30 * MPA, 500 * MPA, lapped_percent=50)
    lb = t.value("l_b,rqd")
    assert t.value("α6") == pytest.approx(math.sqrt(2), rel=REL)
    assert t.value("l_lap") == pytest.approx(math.sqrt(2) * lb, rel=REL)
    assert ec2.lap_length(0.020, 30 * MPA, 500 * MPA, lapped_percent=100).value("α6") == 1.5
    assert ec2.lap_length(0.020, 30 * MPA, 500 * MPA, lapped_percent=20).value("α6") == 1.0


def test_imperfection_5_2():
    t = ec2.geometric_imperfection(17.5, 20)
    assert t.value("theta_i") == pytest.approx(1 / 200 * (2 / 3) * math.sqrt(0.5 * (1 + 1 / 20)), rel=REL)
    assert ec2.geometric_imperfection(3.0, 1).value("θ0") == 1 / 200


def test_crack_width_table_7_1n():
    assert ec2.crack_width_limit("XC1")[0] == pytest.approx(0.4e-3)
    assert ec2.crack_width_limit("XS3")[0] == pytest.approx(0.3e-3)
