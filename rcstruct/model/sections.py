"""Cross-sections of frame members (beams, columns, piles).

Coordinates are local (y horizontal, z vertical), metres. Every section can
be expressed as a polygon so arbitrary L/T/irregular shapes share one
property calculation.
"""

from __future__ import annotations

from dataclasses import dataclass, asdict
import math
from typing import Any

Point2 = tuple[float, float]


@dataclass(frozen=True)
class SectionProperties:
    area: float
    cy: float  # centroid
    cz: float
    Iy: float  # second moment about the centroidal horizontal axis (bending in the vertical plane)
    Iz: float  # about the centroidal vertical axis
    Iyz: float
    perimeter: float


def polygon_properties(pts: list[Point2]) -> SectionProperties:
    """Area, centroid and centroidal second moments of a simple polygon
    (counter-clockwise or clockwise)."""
    n = len(pts)
    if n < 3:
        raise ValueError("polygon needs at least 3 points")
    a = sy = sz = iyy = izz = iyz = 0.0
    per = 0.0
    for i in range(n):
        y0, z0 = pts[i]
        y1, z1 = pts[(i + 1) % n]
        cr = y0 * z1 - y1 * z0
        a += cr
        sy += (y0 + y1) * cr
        sz += (z0 + z1) * cr
        iyy += (z0 * z0 + z0 * z1 + z1 * z1) * cr  # about y axis (z²)
        izz += (y0 * y0 + y0 * y1 + y1 * y1) * cr
        iyz += (y0 * z1 + 2 * y0 * z0 + 2 * y1 * z1 + y1 * z0) * cr
        per += math.hypot(y1 - y0, z1 - z0)
    a /= 2
    sign = 1.0 if a > 0 else -1.0
    a = abs(a)
    cy = sign * sy / (6 * a)
    cz = sign * sz / (6 * a)
    iyy = sign * iyy / 12 - a * cz * cz
    izz = sign * izz / 12 - a * cy * cy
    iyz = sign * iyz / 24 - a * cy * cz
    return SectionProperties(a, cy, cz, iyy, izz, iyz, per)


@dataclass
class Section:
    name: str

    shape = "section"

    def polygon(self) -> list[Point2]:
        raise NotImplementedError

    def properties(self) -> SectionProperties:
        return polygon_properties(self.polygon())

    @property
    def depth(self) -> float:
        zs = [p[1] for p in self.polygon()]
        return max(zs) - min(zs)

    @property
    def width(self) -> float:
        ys = [p[0] for p in self.polygon()]
        return max(ys) - min(ys)

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["shape"] = self.shape
        return d


@dataclass
class RectangularSection(Section):
    b: float = 0.3
    h: float = 0.5

    shape = "rectangular"

    def polygon(self) -> list[Point2]:
        b, h = self.b / 2, self.h / 2
        return [(-b, -h), (b, -h), (b, h), (-b, h)]

    def properties(self) -> SectionProperties:
        b, h = self.b, self.h
        return SectionProperties(b * h, 0.0, 0.0, b * h**3 / 12, h * b**3 / 12, 0.0, 2 * (b + h))


@dataclass
class CircularSection(Section):
    D: float = 0.6
    segments: int = 48  # polygon resolution for drawing only

    shape = "circular"

    def polygon(self) -> list[Point2]:
        r = self.D / 2
        return [(r * math.cos(2 * math.pi * i / self.segments), r * math.sin(2 * math.pi * i / self.segments))
                for i in range(self.segments)]

    def properties(self) -> SectionProperties:
        r = self.D / 2
        i = math.pi * r**4 / 4
        return SectionProperties(math.pi * r * r, 0.0, 0.0, i, i, 0.0, math.pi * self.D)

    @property
    def depth(self) -> float:
        return self.D

    @property
    def width(self) -> float:
        return self.D


@dataclass
class TSection(Section):
    """T-beam: web bw×h with a top flange bf×hf (symmetric)."""

    bw: float = 0.3
    h: float = 0.6
    bf: float = 1.2
    hf: float = 0.15

    shape = "T"

    def polygon(self) -> list[Point2]:
        w, f = self.bw / 2, self.bf / 2
        return [(-w, 0.0), (w, 0.0), (w, self.h - self.hf), (f, self.h - self.hf), (f, self.h),
                (-f, self.h), (-f, self.h - self.hf), (-w, self.h - self.hf)]


@dataclass
class LSection(Section):
    """L-beam (edge beam): web bw×h with a top flange extending to one side."""

    bw: float = 0.3
    h: float = 0.6
    bf: float = 0.8  # total flange width including web
    hf: float = 0.15

    shape = "L"

    def polygon(self) -> list[Point2]:
        return [(0.0, 0.0), (self.bw, 0.0), (self.bw, self.h - self.hf), (self.bf, self.h - self.hf),
                (self.bf, self.h), (0.0, self.h)]


@dataclass
class PolygonSection(Section):
    points: list[Point2] | None = None

    shape = "polygon"

    def __post_init__(self):
        self.points = [tuple(p) for p in (self.points or [])]

    def polygon(self) -> list[Point2]:
        return list(self.points)


SECTION_TYPES: dict[str, type[Section]] = {
    c.shape: c for c in (RectangularSection, CircularSection, TSection, LSection, PolygonSection)
}


def section_from_dict(d: dict[str, Any]) -> Section:
    d = dict(d)
    return SECTION_TYPES[d.pop("shape")](**d)
