"""Structural elements.

Each element stores geometry as references to grids and levels, the names
of its concrete/rebar materials and section, the exposure and fire rating
that drive cover and minimum dimensions, and optional per-element code
overrides (``{"concrete": "EN1992-1-1+UK-NA"}``).

Design results and reinforcement are attached in later phases.
"""

from __future__ import annotations

import dataclasses
from dataclasses import dataclass, field
import typing
from typing import Any

from .grid import LevelRef, PlanPoint


@dataclass
class Element:
    id: str = ""
    mark: str = ""  # drawing mark, e.g. "C1", "B2-05"
    concrete: str | None = None  # material name in the project library
    rebar: str | None = None
    exposure: str | None = None  # code-specific exposure class / condition
    fire_rating: int | None = None  # minutes (R60, REI120 …)
    code_overrides: dict[str, str] = field(default_factory=dict)
    tags: list[str] = field(default_factory=list)
    params: dict[str, Any] = field(default_factory=dict)  # extra, element-specific data

    kind: typing.ClassVar[str] = "element"
    prefix: typing.ClassVar[str] = "E"
    design_kind: typing.ClassVar[str] = "beam"  # element family used by code modules

    def plan_points(self) -> list[PlanPoint]:
        """All plan references (used by modeller transforms)."""
        out: list[PlanPoint] = []
        for f in dataclasses.fields(self):
            v = getattr(self, f.name)
            if isinstance(v, PlanPoint):
                out.append(v)
            elif isinstance(v, list) and v and isinstance(v[0], PlanPoint):
                out.extend(v)
        return out

    def level_refs(self) -> list[LevelRef]:
        return [getattr(self, f.name) for f in dataclasses.fields(self)
                if isinstance(getattr(self, f.name), LevelRef)]

    def to_dict(self) -> dict[str, Any]:
        d = dataclasses.asdict(self)
        d["kind"] = self.kind
        return d

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "Element":
        hints = typing.get_type_hints(cls)
        kwargs = {}
        for f in dataclasses.fields(cls):
            if f.name not in d:
                continue
            v = d[f.name]
            h = hints[f.name]
            if v is None:
                kwargs[f.name] = None
            elif h is PlanPoint or h == (PlanPoint | None):
                kwargs[f.name] = PlanPoint(**v)
            elif h is LevelRef or h == (LevelRef | None):
                kwargs[f.name] = LevelRef(**v)
            elif h == list[PlanPoint]:
                kwargs[f.name] = [PlanPoint(**p) for p in v]
            elif h == list[list[PlanPoint]]:
                kwargs[f.name] = [[PlanPoint(**p) for p in poly] for poly in v]
            elif h == list[tuple[float, float]]:
                kwargs[f.name] = [tuple(p) for p in v]
            else:
                kwargs[f.name] = v
        return cls(**kwargs)


@dataclass
class Column(Element):
    base: PlanPoint = field(default_factory=PlanPoint)
    bottom: LevelRef = field(default_factory=LevelRef)
    top: LevelRef = field(default_factory=LevelRef)
    section: str = ""
    rotation_deg: float = 0.0

    kind = "column"
    prefix = "C"
    design_kind = "column"


@dataclass
class Beam(Element):
    start: PlanPoint = field(default_factory=PlanPoint)
    end: PlanPoint = field(default_factory=PlanPoint)
    level: LevelRef = field(default_factory=LevelRef)  # top of beam
    section: str = ""
    role: str = "beam"  # beam | tie_beam | grade_beam | transfer | deep | coupling
    rotation_deg: float = 0.0

    kind = "beam"
    prefix = "B"
    design_kind = "beam"


@dataclass
class Slab(Element):
    boundary: list[PlanPoint] = field(default_factory=list)
    level: LevelRef = field(default_factory=LevelRef)  # top of slab
    thickness: float = 0.2
    slab_type: str = "two_way"  # one_way | two_way | flat | flat_drop | ribbed | waffle | cantilever | on_grade | post_tensioned
    openings: list[list[PlanPoint]] = field(default_factory=list)

    kind = "slab"
    prefix = "S"
    design_kind = "slab"


@dataclass
class Wall(Element):
    start: PlanPoint = field(default_factory=PlanPoint)
    end: PlanPoint = field(default_factory=PlanPoint)
    bottom: LevelRef = field(default_factory=LevelRef)
    top: LevelRef = field(default_factory=LevelRef)
    thickness: float = 0.2
    wall_type: str = "shear"  # shear | core | basement | coupled | parapet

    kind = "wall"
    prefix = "W"
    design_kind = "wall"


@dataclass
class Footing(Element):
    center: PlanPoint = field(default_factory=PlanPoint)
    top: LevelRef = field(default_factory=LevelRef)
    length: float = 2.0  # along local x
    width: float = 2.0
    thickness: float = 0.6
    footing_type: str = "isolated"  # isolated | combined | strip | strap
    rotation_deg: float = 0.0

    kind = "footing"
    prefix = "F"
    design_kind = "footing"


@dataclass
class Pile(Element):
    head: PlanPoint = field(default_factory=PlanPoint)
    cutoff: LevelRef = field(default_factory=LevelRef)  # pile cut-off level
    length: float = 20.0
    section: str = ""
    pile_type: str = "bored"  # bored | driven_precast | cfa | micropile | steel_h | steel_pipe
    rake: float = 0.0  # horizontal : vertical
    rake_azimuth_deg: float = 0.0

    kind = "pile"
    prefix = "P"
    design_kind = "pile"


@dataclass
class PileCap(Element):
    center: PlanPoint = field(default_factory=PlanPoint)
    top: LevelRef = field(default_factory=LevelRef)
    outline: list[tuple[float, float]] = field(default_factory=list)  # local plan polygon about center
    thickness: float = 1.0
    pile_positions: list[tuple[float, float]] = field(default_factory=list)  # local, about center
    piles: list[str] = field(default_factory=list)  # ids of Pile elements
    rotation_deg: float = 0.0

    kind = "pile_cap"
    prefix = "PC"
    design_kind = "pile_cap"


@dataclass
class Raft(Element):
    boundary: list[PlanPoint] = field(default_factory=list)
    top: LevelRef = field(default_factory=LevelRef)
    thickness: float = 0.8
    piled: bool = False

    kind = "raft"
    prefix = "R"
    design_kind = "slab"


@dataclass
class Stair(Element):
    start: PlanPoint = field(default_factory=PlanPoint)  # plan start of the run
    end: PlanPoint = field(default_factory=PlanPoint)
    bottom: LevelRef = field(default_factory=LevelRef)
    top: LevelRef = field(default_factory=LevelRef)
    width: float = 1.2
    waist: float = 0.15
    riser: float = 0.175
    going: float = 0.25
    stair_type: str = "straight"  # straight | dog_legged | open_well | spiral | helical | cantilever | folded_plate

    kind = "stair"
    prefix = "ST"
    design_kind = "slab"


@dataclass
class RetainingWall(Element):
    start: PlanPoint = field(default_factory=PlanPoint)
    end: PlanPoint = field(default_factory=PlanPoint)
    base: LevelRef = field(default_factory=LevelRef)  # underside of base
    top: LevelRef = field(default_factory=LevelRef)  # top of stem
    stem_thickness: float = 0.3
    base_width: float = 3.0
    toe_length: float = 0.8
    base_thickness: float = 0.5
    wall_type: str = "cantilever"  # cantilever | counterfort | buttressed | gravity | basement_propped | embedded
    retained_side: str = "left"  # side of start→end that retains soil

    kind = "retaining_wall"
    prefix = "RW"
    design_kind = "wall"


@dataclass
class WaterTank(Element):
    """Swimming pools and water-retaining structures."""

    boundary: list[PlanPoint] = field(default_factory=list)
    base: LevelRef = field(default_factory=LevelRef)  # top of base slab
    top: LevelRef = field(default_factory=LevelRef)  # top of walls
    wall_thickness: float = 0.3
    base_thickness: float = 0.3
    water_depth: float = 1.5
    tank_type: str = "pool_inground"  # pool_inground | pool_elevated | tank | reservoir | septic | roof_tank
    tightness_class: int = 1  # EN 1992-3 §7.3.1 Table 7.105 (0–3)

    kind = "water_tank"
    prefix = "T"
    design_kind = "wall"


@dataclass
class GenericElement(Element):
    """Placeholder for corbels, lift pits, ramps, parapets, joints and embedded items."""

    subtype: str = "corbel"
    location: PlanPoint = field(default_factory=PlanPoint)
    level: LevelRef = field(default_factory=LevelRef)

    kind = "generic"
    prefix = "G"
    design_kind = "beam"


ELEMENT_TYPES: dict[str, type[Element]] = {
    c.kind: c for c in (Column, Beam, Slab, Wall, Footing, Pile, PileCap, Raft, Stair, RetainingWall,
                        WaterTank, GenericElement)
}


def element_from_dict(d: dict[str, Any]) -> Element:
    d = dict(d)
    return ELEMENT_TYPES[d.pop("kind")].from_dict(d)
