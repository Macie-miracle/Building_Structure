"""Load cases, applied loads and load combinations (data only).

Generation of combinations is done by the selected *load code* module
(:mod:`rcstruct.codes`); this module only holds the data structures.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any


class LoadCategory(str, Enum):
    DEAD = "D"  # self-weight and permanent structure
    SUPERIMPOSED_DEAD = "SD"  # finishes, partitions, services
    LIVE = "L"  # imposed floor load
    LIVE_ROOF = "Lr"
    SNOW = "S"
    RAIN = "R"
    WIND = "W"
    SEISMIC = "E"  # horizontal seismic (QE / AEd)
    EARTH = "H"  # lateral earth pressure, surcharge on walls
    FLUID = "F"  # hydrostatic water pressure / uplift with defined max level
    TEMPERATURE = "T"
    SHRINKAGE = "SH"  # shrinkage / creep (self-straining)
    ACCIDENTAL = "A"
    CONSTRUCTION = "C"  # construction stage loads

    @property
    def is_lateral(self) -> bool:
        return self in (LoadCategory.WIND, LoadCategory.SEISMIC)


class LimitState(str, Enum):
    ULS = "ULS"
    ULS_SEISMIC = "ULS-seismic"
    ULS_ACCIDENTAL = "ULS-accidental"
    EQU = "EQU"
    SLS_CHARACTERISTIC = "SLS-characteristic"
    SLS_FREQUENT = "SLS-frequent"
    SLS_QUASI_PERMANENT = "SLS-quasi-permanent"
    SERVICE_ASD = "Service-ASD"  # allowable stress combinations (geotechnical checks)


@dataclass
class LoadCase:
    name: str
    category: LoadCategory
    description: str = ""
    occupancy: str | None = None  # EN 1991-1-1 category A..H, or ASCE occupancy text
    reducible: bool = False  # live load reduction permitted
    self_weight: bool = False  # analysis adds element self-weight to this case
    pattern_group: str | None = None  # pattern live cases in the same group are alternatives
    psi: tuple[float, float, float] | None = None  # explicit (ψ0, ψ1, ψ2) override

    def __post_init__(self):
        self.category = LoadCategory(self.category)
        if self.psi is not None:
            self.psi = tuple(self.psi)

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "category": self.category.value,
            "description": self.description,
            "occupancy": self.occupancy,
            "reducible": self.reducible,
            "self_weight": self.self_weight,
            "pattern_group": self.pattern_group,
            "psi": list(self.psi) if self.psi else None,
        }

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "LoadCase":
        return cls(**d)


# ---------------------------------------------------------------------------
# Applied loads (all values SI base: N, m, Pa)
# ---------------------------------------------------------------------------
@dataclass
class Load:
    case: str
    element: str | None = None  # element id the load is applied to

    kind = "load"

    def to_dict(self) -> dict[str, Any]:
        d = {k: v for k, v in self.__dict__.items()}
        d["kind"] = self.kind
        return d


@dataclass
class PointLoad(Load):
    position: tuple[float, float, float] | None = None  # global position, or None = element node
    distance: float | None = None  # distance along a frame element from its start (m)
    force: tuple[float, float, float] = (0.0, 0.0, 0.0)  # Fx, Fy, Fz (N), global axes, Z up
    moment: tuple[float, float, float] = (0.0, 0.0, 0.0)  # Mx, My, Mz (N·m)

    kind = "point"


@dataclass
class LineLoad(Load):
    w_start: float = 0.0  # N/m
    w_end: float | None = None  # None = uniform
    direction: str = "-Z"  # global (±X, ±Y, ±Z) or local (x, y, z)
    start: float = 0.0  # relative position 0..1
    end: float = 1.0

    kind = "line"


@dataclass
class AreaLoad(Load):
    pressure: float = 0.0  # Pa
    direction: str = "-Z"
    level: str | None = None  # apply to all slabs on this level when element is None
    projected: bool = False  # load given on horizontal projection (stairs, ramps)

    kind = "area"


@dataclass
class SurfacePressure(Load):
    """Linearly varying pressure on a wall/slab: earth, water, surcharge.

    p(z) = p_top + gradient · (z_top − z) for z ≤ z_top, applied normal to the
    element face named by ``face``.
    """

    z_top: float = 0.0  # elevation where pressure starts (m)
    p_top: float = 0.0  # Pa at z_top (e.g. surcharge · K)
    gradient: float = 0.0  # Pa/m (e.g. K·γ for earth, γw for water)
    face: str = "+n"

    kind = "surface_pressure"


@dataclass
class TemperatureLoad(Load):
    uniform: float = 0.0  # ΔT (K)
    gradient: float = 0.0  # ΔT through depth (K)

    kind = "temperature"


LOAD_TYPES: dict[str, type[Load]] = {
    c.kind: c for c in (PointLoad, LineLoad, AreaLoad, SurfacePressure, TemperatureLoad)
}


def load_from_dict(d: dict[str, Any]) -> Load:
    d = dict(d)
    cls = LOAD_TYPES[d.pop("kind")]
    for key in ("position", "force", "moment"):
        if d.get(key) is not None:
            d[key] = tuple(d[key])
    return cls(**d)


# ---------------------------------------------------------------------------
# Combinations
# ---------------------------------------------------------------------------
@dataclass
class LoadCombination:
    name: str
    factors: dict[str, float]  # load case name -> factor
    limit_state: LimitState = LimitState.ULS
    clause: str = ""
    user_edited: bool = False

    def __post_init__(self):
        self.limit_state = LimitState(self.limit_state)

    def describe(self) -> str:
        parts = []
        for case, f in self.factors.items():
            sign = "−" if f < 0 else "+"
            mag = abs(f)
            txt = f"{mag:g}{case}" if not abs(mag - 1.0) < 1e-12 else case
            parts.append((sign, txt))
        if not parts:
            return "(empty)"
        first_sign, first = parts[0]
        s = ("−" if first_sign == "−" else "") + first
        for sign, txt in parts[1:]:
            s += f" {sign} {txt}"
        return s

    def key(self) -> tuple:
        return (self.limit_state.value,) + tuple(sorted((k, round(v, 9)) for k, v in self.factors.items() if v))

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "factors": dict(self.factors),
            "limit_state": self.limit_state.value,
            "clause": self.clause,
            "user_edited": self.user_edited,
        }

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "LoadCombination":
        return cls(**d)


def pattern_live_layouts(n_spans: int) -> list[tuple[str, list[int]]]:
    """Span-loading layouts for pattern (checkerboard) live load on a
    continuous member with ``n_spans`` spans (0-based span indices).

    Returns all-spans-loaded, alternate spans (max span moments) and
    adjacent pairs (max support moments). The clause justifying the
    arrangement comes from the concrete code (ACI 318-19 §6.4.3,
    EN 1992-1-1 §5.1.3).
    """
    if n_spans < 1:
        return []
    spans = list(range(n_spans))
    layouts: list[tuple[str, list[int]]] = [("all", spans)]
    if n_spans == 1:
        return layouts
    layouts.append(("odd", spans[0::2]))
    layouts.append(("even", spans[1::2]))
    for i in range(n_spans - 1):
        # adjacent spans i, i+1 loaded, then alternate spans beyond
        loaded = {i, i + 1}
        loaded |= {j for j in spans if j > i + 1 and (j - (i + 1)) % 2 == 0}
        loaded |= {j for j in spans if j < i and (i - j) % 2 == 0}
        layouts.append((f"support-{i + 1}", sorted(loaded)))
    return layouts
