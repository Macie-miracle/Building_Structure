import math

import pytest

from rcstruct.model import (Borehole, CircularSection, LSection, PolygonSection, RectangularSection, SoilLayer,
                            TSection, soil_profile_at)


def test_rectangle_polygon_matches_exact():
    r = RectangularSection("R", 0.3, 0.6)
    exact, poly = r.properties(), PolygonSection("p", points=r.polygon()).properties()
    assert poly.area == pytest.approx(exact.area)
    assert poly.Iy == pytest.approx(0.3 * 0.6**3 / 12)
    assert poly.Iz == pytest.approx(0.6 * 0.3**3 / 12)
    assert poly.Iyz == pytest.approx(0.0, abs=1e-15)


def test_t_section_hand_calc():
    t = TSection("T", bw=0.3, h=0.6, bf=1.2, hf=0.15).properties()
    a_w, a_f = 0.3 * 0.45, 1.2 * 0.15
    cz = (a_w * 0.225 + a_f * 0.525) / (a_w + a_f)
    iy = 0.3 * 0.45**3 / 12 + a_w * (0.225 - cz) ** 2 + 1.2 * 0.15**3 / 12 + a_f * (0.525 - cz) ** 2
    assert t.area == pytest.approx(a_w + a_f)
    assert t.cz == pytest.approx(cz)
    assert t.Iy == pytest.approx(iy)
    assert t.cy == pytest.approx(0.0, abs=1e-12)


def test_l_section_product_of_inertia_nonzero():
    p = LSection("L", bw=0.3, h=0.6, bf=0.8, hf=0.15).properties()
    assert abs(p.Iyz) > 1e-6


def test_circle():
    c = CircularSection("P600", D=0.6).properties()
    assert c.area == pytest.approx(math.pi * 0.09)
    assert c.Iy == pytest.approx(math.pi * 0.6**4 / 64)


BH = Borehole("BH1", 0.0, 0.0, 0.0, -2.5, [
    SoilLayer("Fill", 1.5, "fill", 17e3),
    SoilLayer("Clay", 6.0, "clay", 17.5e3, 18e3, cu=30e3),
    SoilLayer("Sand", 15.0, "sand", 18.5e3, 20e3, phi_deg=32),
])


def test_effective_stress_hand_calc():
    # 1.5·17 + 1.0·17.5 + 3.5·18 + 4·20 = 186 kPa ; u = 9.81·7.5 = 73.575 kPa
    assert BH.vertical_effective_stress(10.0) / 1e3 == pytest.approx(186 - 73.575)
    assert BH.vertical_effective_stress(1.0) / 1e3 == pytest.approx(17.0)
    assert BH.layer_at_depth(7).name == "Sand"


def test_profile_interpolation_between_boreholes():
    bh2 = Borehole("BH2", 10.0, 0.0, -1.0, -3.5, [
        SoilLayer("Fill", 2.5, "fill", 17e3), SoilLayer("Clay", 7.0, "clay", 17.5e3),
        SoilLayer("Sand", 16.0, "sand", 18.5e3)])
    mid = soil_profile_at([BH, bh2], 5.0, 0.0)
    assert mid.ground_level == pytest.approx(-0.5)
    assert mid.water_level == pytest.approx(-3.0)
    # interface elevations average: fill bottom (-1.5, -3.5) -> -2.5 -> depth 2.0 below GL -0.5
    assert mid.layers[0].bottom_depth == pytest.approx(2.0)
    odd = Borehole("BH3", 10, 10, 0, None, [SoilLayer("Rock", 5, "rock")])
    assert soil_profile_at([BH, odd], 1.0, 0.0).name.startswith("BH1")
