"""Units of measure.

Design rule: the model and every code module work internally in a single
coherent SI base (N, m, s). Units are only applied at the edges: when the
user types a value, and when a value is displayed or reported. Because the
stored numbers never change, the display system (SI or imperial) can be
switched at any time without touching the model.

Dimensions are tracked as exponents of (force, length, time) so that a
quantity such as a stress (F·L^-2) cannot be converted to a moment (F·L).
"""

from __future__ import annotations

from dataclasses import dataclass
import math

# ----------------------------------------------------------------------------
# Dimensions: (force, length, time) exponents
# ----------------------------------------------------------------------------
Dim = tuple[int, int, int]

DIMENSIONLESS: Dim = (0, 0, 0)
LENGTH: Dim = (0, 1, 0)
AREA: Dim = (0, 2, 0)
VOLUME: Dim = (0, 3, 0)
SECOND_MOMENT: Dim = (0, 4, 0)
FORCE: Dim = (1, 0, 0)
MOMENT: Dim = (1, 1, 0)
STRESS: Dim = (1, -2, 0)  # also pressure / area load
LINE_LOAD: Dim = (1, -1, 0)
UNIT_WEIGHT: Dim = (1, -3, 0)
MASS: Dim = (1, -1, 2)  # F = m·a  ->  m = F·T²/L
DENSITY: Dim = (1, -4, 2)
SUBGRADE_MODULUS: Dim = (1, -3, 0)  # kN/m³, same dimension as unit weight

_G = 9.80665  # m/s², standard gravity (used only for lb mass / kg conversions)

# name -> (factor to SI base, dimension)
_UNITS: dict[str, tuple[float, Dim]] = {
    "1": (1.0, DIMENSIONLESS),
    "%": (0.01, DIMENSIONLESS),
    # length
    "m": (1.0, LENGTH),
    "cm": (0.01, LENGTH),
    "mm": (0.001, LENGTH),
    "in": (0.0254, LENGTH),
    "ft": (0.3048, LENGTH),
    # area / volume / second moment
    "m2": (1.0, AREA),
    "cm2": (1e-4, AREA),
    "mm2": (1e-6, AREA),
    "in2": (0.0254**2, AREA),
    "ft2": (0.3048**2, AREA),
    "m3": (1.0, VOLUME),
    "ft3": (0.3048**3, VOLUME),
    "yd3": (0.9144**3, VOLUME),
    "mm4": (1e-12, SECOND_MOMENT),
    "m4": (1.0, SECOND_MOMENT),
    "in4": (0.0254**4, SECOND_MOMENT),
    # force
    "N": (1.0, FORCE),
    "kN": (1e3, FORCE),
    "MN": (1e6, FORCE),
    "lbf": (4.4482216152605, FORCE),
    "kip": (4448.2216152605, FORCE),
    # moment
    "N.m": (1.0, MOMENT),
    "kN.m": (1e3, MOMENT),
    "MN.m": (1e6, MOMENT),
    "kip.ft": (4448.2216152605 * 0.3048, MOMENT),
    "kip.in": (4448.2216152605 * 0.0254, MOMENT),
    "lbf.ft": (4.4482216152605 * 0.3048, MOMENT),
    # stress / pressure / area load
    "Pa": (1.0, STRESS),
    "kPa": (1e3, STRESS),
    "MPa": (1e6, STRESS),
    "GPa": (1e9, STRESS),
    "kN/m2": (1e3, STRESS),
    "N/mm2": (1e6, STRESS),
    "psi": (4.4482216152605 / 0.0254**2, STRESS),
    "ksi": (4448.2216152605 / 0.0254**2, STRESS),
    "psf": (4.4482216152605 / 0.3048**2, STRESS),
    "ksf": (4448.2216152605 / 0.3048**2, STRESS),
    # line load
    "N/m": (1.0, LINE_LOAD),
    "kN/m": (1e3, LINE_LOAD),
    "plf": (4.4482216152605 / 0.3048, LINE_LOAD),
    "kip/ft": (4448.2216152605 / 0.3048, LINE_LOAD),
    # unit weight / subgrade modulus
    "kN/m3": (1e3, UNIT_WEIGHT),
    "N/m3": (1.0, UNIT_WEIGHT),
    "pcf": (4.4482216152605 / 0.3048**3, UNIT_WEIGHT),
    "kip/ft3": (4448.2216152605 / 0.3048**3, UNIT_WEIGHT),
    "pci": (4.4482216152605 / 0.0254**3, UNIT_WEIGHT),
    # mass / density
    "kg": (1.0, MASS),
    "t": (1e3, MASS),
    "lb": (0.45359237, MASS),
    "kg/m3": (1.0, DENSITY),
    "lb/ft3": (0.45359237 / 0.3048**3, DENSITY),
}

# Aliases so users can type natural spellings.
_ALIASES = {
    "kNm": "kN.m",
    "kN·m": "kN.m",
    "kN-m": "kN.m",
    "kip-ft": "kip.ft",
    "kip·ft": "kip.ft",
    "kip-in": "kip.in",
    "m²": "m2",
    "mm²": "mm2",
    "m³": "m3",
    "kN/m²": "kN/m2",
    "kN/m³": "kN/m3",
    "kg/m³": "kg/m3",
    "lb": "lb",
    "kips": "kip",
    "k/ft": "kip/ft",
}


class UnitError(ValueError):
    """Raised for unknown units or incompatible dimensions."""


def _lookup(unit: str) -> tuple[float, Dim]:
    key = _ALIASES.get(unit, unit)
    try:
        return _UNITS[key]
    except KeyError as exc:
        raise UnitError(f"Unknown unit '{unit}'") from exc


def dimension_of(unit: str) -> Dim:
    return _lookup(unit)[1]


def to_si(value: float, unit: str) -> float:
    """Convert ``value`` given in ``unit`` to the SI base (N, m, s)."""
    return value * _lookup(unit)[0]


def from_si(value: float, unit: str) -> float:
    """Convert an SI base value to ``unit``."""
    return value / _lookup(unit)[0]


def convert(value: float, from_unit: str, to_unit: str) -> float:
    f1, d1 = _lookup(from_unit)
    f2, d2 = _lookup(to_unit)
    if d1 != d2:
        raise UnitError(f"Cannot convert '{from_unit}' to '{to_unit}': dimensions differ")
    return value * f1 / f2


def known_units() -> list[str]:
    return sorted(_UNITS)


# ----------------------------------------------------------------------------
# Quantity: optional dimension-checked value for the public API
# ----------------------------------------------------------------------------
@dataclass(frozen=True)
class Quantity:
    """A value stored in SI base with its dimension.

    ``Q(300, "mm") + Q(1, "ft")`` works; ``Q(1, "m") + Q(1, "kN")`` raises.
    """

    si: float
    dim: Dim

    @classmethod
    def of(cls, value: float, unit: str) -> "Quantity":
        f, d = _lookup(unit)
        return cls(value * f, d)

    def to(self, unit: str) -> float:
        f, d = _lookup(unit)
        if d != self.dim:
            raise UnitError(f"Quantity of dimension {self.dim} cannot be expressed in '{unit}'")
        return self.si / f

    def _same(self, other: "Quantity") -> None:
        if not isinstance(other, Quantity) or other.dim != self.dim:
            raise UnitError("Dimension mismatch in addition/comparison")

    def __add__(self, other: "Quantity") -> "Quantity":
        self._same(other)
        return Quantity(self.si + other.si, self.dim)

    def __sub__(self, other: "Quantity") -> "Quantity":
        self._same(other)
        return Quantity(self.si - other.si, self.dim)

    def __mul__(self, other):
        if isinstance(other, Quantity):
            return Quantity(self.si * other.si, tuple(a + b for a, b in zip(self.dim, other.dim)))
        return Quantity(self.si * other, self.dim)

    __rmul__ = __mul__

    def __truediv__(self, other):
        if isinstance(other, Quantity):
            return Quantity(self.si / other.si, tuple(a - b for a, b in zip(self.dim, other.dim)))
        return Quantity(self.si / other, self.dim)

    def __lt__(self, other: "Quantity") -> bool:
        self._same(other)
        return self.si < other.si

    def __le__(self, other: "Quantity") -> bool:
        self._same(other)
        return self.si <= other.si

    def __float__(self) -> float:
        return self.si

    def isclose(self, other: "Quantity", rel: float = 1e-9) -> bool:
        self._same(other)
        return math.isclose(self.si, other.si, rel_tol=rel)


def Q(value: float, unit: str) -> Quantity:  # noqa: N802 - short constructor by design
    return Quantity.of(value, unit)


def si(value, unit: str | None = None) -> float:
    """Accept a float already in SI, a Quantity, or a (value, unit) pair."""
    if isinstance(value, Quantity):
        return value.si
    if unit is not None:
        return to_si(value, unit)
    return float(value)


# ----------------------------------------------------------------------------
# Display unit systems
# ----------------------------------------------------------------------------
# Quantity "kinds" map an engineering meaning to a dimension and a preferred
# display unit for each system.
KINDS: dict[str, Dim] = {
    "length": LENGTH,  # grid spacing, spans, elevations
    "section": LENGTH,  # section dimensions, cover, bar diameter
    "area": AREA,
    "rebar_area": AREA,
    "volume": VOLUME,
    "inertia": SECOND_MOMENT,
    "force": FORCE,
    "moment": MOMENT,
    "stress": STRESS,  # material strengths
    "pressure": STRESS,  # area loads, soil pressure
    "line_load": LINE_LOAD,
    "unit_weight": UNIT_WEIGHT,
    "density": DENSITY,
    "subgrade_modulus": SUBGRADE_MODULUS,
    "mass": MASS,
    "ratio": DIMENSIONLESS,
}

UNIT_SYSTEMS: dict[str, dict[str, str]] = {
    "SI": {
        "length": "m",
        "section": "mm",
        "area": "m2",
        "rebar_area": "mm2",
        "volume": "m3",
        "inertia": "mm4",
        "force": "kN",
        "moment": "kN.m",
        "stress": "MPa",
        "pressure": "kPa",
        "line_load": "kN/m",
        "unit_weight": "kN/m3",
        "density": "kg/m3",
        "subgrade_modulus": "kN/m3",
        "mass": "kg",
        "ratio": "1",
    },
    "Imperial": {
        "length": "ft",
        "section": "in",
        "area": "ft2",
        "rebar_area": "in2",
        "volume": "yd3",
        "inertia": "in4",
        "force": "kip",
        "moment": "kip.ft",
        "stress": "ksi",
        "pressure": "psf",
        "line_load": "kip/ft",
        "unit_weight": "pcf",
        "density": "lb/ft3",
        "subgrade_modulus": "kip/ft3",
        "mass": "lb",
        "ratio": "1",
    },
}


def display_unit(kind: str, system: str = "SI") -> str:
    try:
        return UNIT_SYSTEMS[system][kind]
    except KeyError as exc:
        raise UnitError(f"No display unit for kind '{kind}' in system '{system}'") from exc


def to_display(value_si: float, kind: str, system: str = "SI") -> float:
    return from_si(value_si, display_unit(kind, system))


def from_display(value: float, kind: str, system: str = "SI") -> float:
    return to_si(value, display_unit(kind, system))


def fmt(value_si: float, kind: str, system: str = "SI", digits: int = 3) -> str:
    unit = display_unit(kind, system)
    v = from_si(value_si, unit)
    shown = f"{v:.{digits}g}" if abs(v) >= 1e5 or (v != 0 and abs(v) < 1e-3) else f"{v:,.{digits}f}".rstrip("0").rstrip(".")
    return shown if unit == "1" else f"{shown} {unit}"


# Common helpers for terse input in scripts: mm(300) -> 0.3 (m)
def mm(v: float) -> float:
    return v * 1e-3


def MPa(v: float) -> float:  # noqa: N802
    return v * 1e6


def kN(v: float) -> float:  # noqa: N802
    return v * 1e3


def kPa(v: float) -> float:  # noqa: N802
    return v * 1e3
