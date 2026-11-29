"""Material library: concrete grades, reinforcement grades and bar sizes.

Materials store only *input* data (characteristic strengths, density,
optional measured/overridden values). Derived design properties (Ec, fct,
fcd, …) always come from the selected code module, so switching the code
re-derives them with the right clauses.
"""

from __future__ import annotations

from dataclasses import dataclass, field, asdict
import math
from typing import Any

from .calc import CalcTrace

MPA = 1e6
MM = 1e-3


@dataclass
class ConcreteMaterial:
    name: str
    fc: float  # characteristic (EC2 fck) / specified (ACI f'c) cylinder strength, Pa
    density: float = 2500.0  # kg/m³, reinforced concrete
    unit_weight: float = 25e3  # N/m³ for self-weight (EN 1991-1-1 Table A.1: 25 kN/m³)
    poisson: float = 0.2
    thermal_coeff: float = 1.0e-5  # 1/K
    Ec: float | None = None  # override of code value (e.g. measured), Pa
    cement_class: str = "N"  # EC2 3.1.2(6): S, N, R
    creep_coefficient: float | None = None  # φ(∞, t0) if specified by the user
    shrinkage_strain: float | None = None  # total εcs(∞) if specified by the user
    max_aggregate: float = 0.020  # m
    standard: str = ""

    kind = "concrete"

    def properties(self, code) -> CalcTrace:
        t = code.concrete_properties(self.fc)
        if self.Ec is not None:
            t.add("Ec", self.Ec, "stress", note="user override of code value")
        return t

    def to_dict(self) -> dict[str, Any]:
        return asdict(self) | {"kind": self.kind}


@dataclass
class RebarMaterial:
    name: str
    fy: float  # characteristic / specified yield strength, Pa
    fu: float | None = None  # tensile strength, Pa
    Es: float = 200_000 * MPA
    ductility: str = ""  # EC2 class A/B/C, or ASTM A706 "weldable"
    unit_weight: float = 77.0e3  # N/m³ (7850 kg/m³)
    standard: str = ""

    kind = "rebar"

    def properties(self, code) -> CalcTrace:
        return code.rebar_properties(self.fy, self.Es)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self) | {"kind": self.kind}


@dataclass(frozen=True)
class BarSize:
    name: str
    diameter: float  # m (nominal)
    area: float  # m² (nominal)
    mass_per_m: float  # kg/m


def _metric(d_mm: int) -> BarSize:
    a = math.pi * (d_mm * MM) ** 2 / 4
    return BarSize(f"Ø{d_mm}", d_mm * MM, a, round(a * 7850, 3))


# ASTM A615M soft-metric sizes: (designation, nominal diameter mm, area mm², kg/m)
_ASTM = [("#3", 9.5, 71, 0.560), ("#4", 12.7, 129, 0.994), ("#5", 15.9, 199, 1.552),
         ("#6", 19.1, 284, 2.235), ("#7", 22.2, 387, 3.042), ("#8", 25.4, 510, 3.973),
         ("#9", 28.7, 645, 5.060), ("#10", 32.3, 819, 6.404), ("#11", 35.8, 1006, 7.907),
         ("#14", 43.0, 1452, 11.38), ("#18", 57.3, 2581, 20.24)]

BAR_SETS: dict[str, list[BarSize]] = {
    "metric": [_metric(d) for d in (6, 8, 10, 12, 14, 16, 18, 20, 22, 25, 28, 32, 36, 40)],
    "ASTM": [BarSize(n, d * MM, a * MM**2, m) for n, d, a, m in _ASTM],
}


def bar(name: str) -> BarSize:
    for bars in BAR_SETS.values():
        for b in bars:
            if b.name == name or b.name == f"Ø{name}" or b.name.lstrip("Ø") == str(name):
                return b
    raise KeyError(f"Unknown bar '{name}'")


def default_rebar_grades() -> list[RebarMaterial]:
    return [
        RebarMaterial("ASTM A615 Gr 40", 280 * MPA, 420 * MPA, standard="ASTM A615/A615M"),
        RebarMaterial("ASTM A615 Gr 60", 420 * MPA, 620 * MPA, standard="ASTM A615/A615M"),
        RebarMaterial("ASTM A615 Gr 80", 550 * MPA, 725 * MPA, standard="ASTM A615/A615M"),
        RebarMaterial("ASTM A706 Gr 60", 420 * MPA, 550 * MPA, ductility="weldable", standard="ASTM A706/A706M"),
        RebarMaterial("ASTM A706 Gr 80", 550 * MPA, 690 * MPA, ductility="weldable", standard="ASTM A706/A706M"),
        RebarMaterial("B500A", 500 * MPA, 525 * MPA, ductility="A", standard="BS 4449 / EN 10080"),
        RebarMaterial("B500B", 500 * MPA, 540 * MPA, ductility="B", standard="BS 4449 / EN 10080"),
        RebarMaterial("B500C", 500 * MPA, 575 * MPA, ductility="C", standard="BS 4449 / EN 10080"),
        RebarMaterial("Fe415", 415 * MPA, 485 * MPA, standard="IS 1786"),
        RebarMaterial("Fe500", 500 * MPA, 545 * MPA, standard="IS 1786"),
        RebarMaterial("Fe550", 550 * MPA, 585 * MPA, standard="IS 1786"),
    ]


@dataclass
class MaterialLibrary:
    concretes: dict[str, ConcreteMaterial] = field(default_factory=dict)
    rebars: dict[str, RebarMaterial] = field(default_factory=dict)

    @classmethod
    def for_code(cls, code) -> "MaterialLibrary":
        """Library pre-filled with the code's standard concrete grades and all rebar grades."""
        lib = cls()
        for name, fc in code.concrete_grades():
            lib.add(ConcreteMaterial(name, fc, standard=code.code_id))
        for r in default_rebar_grades():
            lib.add(r)
        return lib

    def add(self, mat):
        if isinstance(mat, ConcreteMaterial):
            self.concretes[mat.name] = mat
        elif isinstance(mat, RebarMaterial):
            self.rebars[mat.name] = mat
        else:
            raise TypeError(mat)
        return mat

    def get(self, name: str):
        if name in self.concretes:
            return self.concretes[name]
        if name in self.rebars:
            return self.rebars[name]
        raise KeyError(f"Unknown material '{name}'")

    def to_dict(self) -> dict[str, Any]:
        return {"concretes": [m.to_dict() for m in self.concretes.values()],
                "rebars": [m.to_dict() for m in self.rebars.values()]}

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "MaterialLibrary":
        lib = cls()
        for m in d.get("concretes", []):
            m = {k: v for k, v in m.items() if k != "kind"}
            lib.add(ConcreteMaterial(**m))
        for m in d.get("rebars", []):
            m = {k: v for k, v in m.items() if k != "kind"}
            lib.add(RebarMaterial(**m))
        return lib
