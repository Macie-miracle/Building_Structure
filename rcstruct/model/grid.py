"""Grids, levels and parametric references to them.

Elements locate themselves by *reference* (grid intersection + offset,
level name + offset) rather than by raw coordinates. Moving a grid line or
changing a storey height therefore moves every element attached to it,
which is what makes the modeller parametric.
"""

from __future__ import annotations

from dataclasses import dataclass, field
import math
from typing import Any


@dataclass
class GridLine:
    label: str
    offset: float  # m from the grid origin, measured perpendicular to the line


@dataclass
class GridSystem:
    """Orthogonal grid, optionally rotated about its origin.

    ``x_lines`` are lines of constant local x (they run in local y; usually
    labelled 1, 2, 3 …). ``y_lines`` are lines of constant local y (usually
    labelled A, B, C …).
    """

    name: str = "G1"
    origin: tuple[float, float] = (0.0, 0.0)
    angle_deg: float = 0.0
    x_lines: list[GridLine] = field(default_factory=list)
    y_lines: list[GridLine] = field(default_factory=list)

    @classmethod
    def from_spacings(cls, x_spacings: list[float], y_spacings: list[float], *, name: str = "G1",
                      x_labels: list[str] | None = None, y_labels: list[str] | None = None,
                      origin: tuple[float, float] = (0.0, 0.0), angle_deg: float = 0.0) -> "GridSystem":
        xs = [0.0]
        for s in x_spacings:
            xs.append(xs[-1] + s)
        ys = [0.0]
        for s in y_spacings:
            ys.append(ys[-1] + s)
        xl = x_labels or [str(i + 1) for i in range(len(xs))]
        yl = y_labels or [_alpha(i) for i in range(len(ys))]
        if len(xl) != len(xs) or len(yl) != len(ys):
            raise ValueError("label count must equal number of grid lines")
        return cls(name, origin, angle_deg, [GridLine(a, o) for a, o in zip(xl, xs)],
                   [GridLine(a, o) for a, o in zip(yl, ys)])

    def _line(self, lines: list[GridLine], label: str) -> GridLine:
        for ln in lines:
            if ln.label == label:
                return ln
        raise KeyError(f"Grid '{self.name}' has no line '{label}'")

    def x_line(self, label: str) -> GridLine:
        return self._line(self.x_lines, label)

    def y_line(self, label: str) -> GridLine:
        return self._line(self.y_lines, label)

    def move_line(self, label: str, offset: float) -> None:
        for ln in self.x_lines + self.y_lines:
            if ln.label == label:
                ln.offset = offset
                return
        raise KeyError(label)

    def to_global(self, lx: float, ly: float) -> tuple[float, float]:
        a = math.radians(self.angle_deg)
        c, s = math.cos(a), math.sin(a)
        return (self.origin[0] + lx * c - ly * s, self.origin[1] + lx * s + ly * c)

    def to_local(self, x: float, y: float) -> tuple[float, float]:
        a = math.radians(self.angle_deg)
        c, s = math.cos(a), math.sin(a)
        dx, dy = x - self.origin[0], y - self.origin[1]
        return (dx * c + dy * s, -dx * s + dy * c)

    def point(self, x_label: str, y_label: str, dx: float = 0.0, dy: float = 0.0) -> tuple[float, float]:
        return self.to_global(self.x_line(x_label).offset + dx, self.y_line(y_label).offset + dy)

    def snap(self, x: float, y: float, tol: float = 1e-3) -> tuple[str, str] | None:
        lx, ly = self.to_local(x, y)
        xl = next((ln for ln in self.x_lines if abs(ln.offset - lx) <= tol), None)
        yl = next((ln for ln in self.y_lines if abs(ln.offset - ly) <= tol), None)
        if xl and yl:
            return xl.label, yl.label
        return None

    def intersections(self) -> list[tuple[str, str]]:
        return [(x.label, y.label) for y in self.y_lines for x in self.x_lines]

    def to_dict(self) -> dict[str, Any]:
        return {"name": self.name, "origin": list(self.origin), "angle_deg": self.angle_deg,
                "x_lines": [ln.__dict__ for ln in self.x_lines],
                "y_lines": [ln.__dict__ for ln in self.y_lines]}

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "GridSystem":
        return cls(d["name"], tuple(d["origin"]), d["angle_deg"],
                   [GridLine(**x) for x in d["x_lines"]], [GridLine(**y) for y in d["y_lines"]])


def _alpha(i: int) -> str:
    # A..Z, then AA, AB … (I and O are commonly skipped on drawings; kept simple here)
    s = ""
    i += 1
    while i:
        i, r = divmod(i - 1, 26)
        s = chr(65 + r) + s
    return s


@dataclass
class Level:
    name: str
    elevation: float  # m, top of structural slab (structural floor level)


@dataclass
class PlanPoint:
    """A plan position: grid intersection (+ offset) or absolute coordinates."""

    x_label: str | None = None
    y_label: str | None = None
    dx: float = 0.0
    dy: float = 0.0
    grid: str | None = None  # grid system name; None = project primary grid
    x: float | None = None  # absolute (used when no grid labels)
    y: float | None = None

    @classmethod
    def at(cls, x_label: str, y_label: str, dx: float = 0.0, dy: float = 0.0) -> "PlanPoint":
        return cls(x_label=x_label, y_label=y_label, dx=dx, dy=dy)

    @classmethod
    def xy(cls, x: float, y: float) -> "PlanPoint":
        return cls(x=x, y=y)

    @property
    def is_grid(self) -> bool:
        return self.x_label is not None and self.y_label is not None

    def resolve(self, grids: dict[str, GridSystem], primary: str) -> tuple[float, float]:
        if self.is_grid:
            return grids[self.grid or primary].point(self.x_label, self.y_label, self.dx, self.dy)
        if self.x is None or self.y is None:
            raise ValueError("PlanPoint has neither grid labels nor coordinates")
        return (self.x, self.y)

    def label(self) -> str:
        if self.is_grid:
            off = f"{self.dx:+.3f},{self.dy:+.3f}" if (self.dx or self.dy) else ""
            return f"{self.x_label}/{self.y_label}{off}"
        return f"({self.x:.3f}, {self.y:.3f})"


@dataclass
class LevelRef:
    level: str | None = None
    offset: float = 0.0  # m, + up
    z: float | None = None  # absolute elevation when level is None

    def resolve(self, levels: dict[str, Level]) -> float:
        if self.level is not None:
            return levels[self.level].elevation + self.offset
        if self.z is None:
            raise ValueError("LevelRef has neither level nor elevation")
        return self.z
