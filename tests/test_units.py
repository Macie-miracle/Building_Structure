import math

import pytest

from rcstruct import units as U


def test_basic_conversions():
    assert U.convert(1, "ksi", "MPa") == pytest.approx(6.894757, rel=1e-6)
    assert U.convert(1, "kip.ft", "kN.m") == pytest.approx(1.355818, rel=1e-6)
    assert U.convert(100, "psf", "kPa") == pytest.approx(4.788026, rel=1e-6)
    assert U.convert(1, "ft", "mm") == pytest.approx(304.8)
    assert U.convert(150, "pcf", "kN/m3") == pytest.approx(23.5631, rel=1e-5)
    assert U.convert(1, "in2", "mm2") == pytest.approx(645.16)


def test_incompatible_dimensions_raise():
    with pytest.raises(U.UnitError):
        U.convert(1, "kN", "m")
    with pytest.raises(U.UnitError):
        U.Q(1, "m") + U.Q(1, "kN")
    with pytest.raises(U.UnitError):
        U.to_si(1, "furlong")


def test_quantity_arithmetic():
    a = U.Q(300, "mm") + U.Q(1, "ft")
    assert a.to("mm") == pytest.approx(604.8)
    stress = U.Q(100, "kN") / (U.Q(100, "mm") * U.Q(100, "mm"))
    assert stress.to("MPa") == pytest.approx(10.0)
    moment = U.Q(10, "kN") * U.Q(2, "m")
    assert moment.to("kN.m") == pytest.approx(20.0)


def test_display_systems_round_trip():
    v = U.from_display(25.0, "stress", "SI")
    assert v == pytest.approx(25e6)
    assert U.to_display(v, "stress", "Imperial") == pytest.approx(3.6259, rel=1e-4)
    for kind in U.KINDS:
        for system in U.UNIT_SYSTEMS:
            x = 123.456
            assert U.to_display(U.from_display(x, kind, system), kind, system) == pytest.approx(x)
            assert U.dimension_of(U.display_unit(kind, system)) == U.KINDS[kind]


def test_fmt():
    assert U.fmt(0.3, "section") == "300 mm"
    assert U.fmt(25e3, "pressure", "SI") == "25 kPa"
    assert "psf" in U.fmt(25e3, "pressure", "Imperial")
    assert not math.isnan(U.from_si(1.0, "%"))
