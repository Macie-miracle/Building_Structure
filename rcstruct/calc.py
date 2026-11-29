"""Traceable calculation records.

Every value a code module computes is recorded as a :class:`CalcLine`:
symbol, the formula written symbolically, the formula with numbers
substituted, the result, its unit and the clause it came from. Reports
(Phase 8) render these lines directly, so the calculation note always shows
the clause each line used.
"""

from __future__ import annotations

from dataclasses import dataclass, field, asdict
from typing import Any

from . import units as U


@dataclass
class CalcLine:
    symbol: str
    value: float  # SI base value
    kind: str = "ratio"  # units.KINDS key used for display
    formula: str = ""  # symbolic, e.g. "4700·√f'c"
    substituted: str = ""  # numeric, e.g. "4700·√28"
    clause: str = ""
    note: str = ""

    def render(self, system: str = "SI") -> str:
        parts = [self.symbol]
        if self.formula:
            parts.append(f"= {self.formula}")
        if self.substituted:
            parts.append(f"= {self.substituted}")
        parts.append(f"= {U.fmt(self.value, self.kind, system, 4)}")
        text = " ".join(parts)
        if self.clause:
            text += f"   [{self.clause}]"
        if self.note:
            text += f"   ({self.note})"
        return text


@dataclass
class Check:
    """A design check: demand vs capacity, with pass/fail and utilisation."""

    name: str
    demand: float
    capacity: float
    clause: str = ""
    kind: str = "ratio"
    mode: str = "le"  # "le": demand <= capacity ; "ge": demand >= capacity (e.g. minimum steel)

    @property
    def utilisation(self) -> float:
        if self.mode == "le":
            return self.demand / self.capacity if self.capacity else float("inf")
        return self.capacity / self.demand if self.demand else float("inf")

    @property
    def passed(self) -> bool:
        return self.utilisation <= 1.0 + 1e-12

    def render(self, system: str = "SI") -> str:
        op = "≤" if self.mode == "le" else "≥"
        status = "OK" if self.passed else "FAIL"
        return (
            f"{self.name}: {U.fmt(self.demand, self.kind, system)} {op} "
            f"{U.fmt(self.capacity, self.kind, system)}  → {status} "
            f"(η = {self.utilisation:.3f})" + (f"   [{self.clause}]" if self.clause else "")
        )


@dataclass
class CalcTrace:
    title: str
    code_id: str = ""
    lines: list[CalcLine] = field(default_factory=list)
    checks: list[Check] = field(default_factory=list)

    def add(self, symbol: str, value: float, kind: str = "ratio", formula: str = "",
            substituted: str = "", clause: str = "", note: str = "") -> float:
        self.lines.append(CalcLine(symbol, value, kind, formula, substituted, clause, note))
        return value

    def check(self, name: str, demand: float, capacity: float, clause: str = "",
              kind: str = "ratio", mode: str = "le") -> Check:
        c = Check(name, demand, capacity, clause, kind, mode)
        self.checks.append(c)
        return c

    def value(self, symbol: str) -> float:
        for line in reversed(self.lines):
            if line.symbol == symbol:
                return line.value
        raise KeyError(symbol)

    @property
    def passed(self) -> bool:
        return all(c.passed for c in self.checks)

    def render(self, system: str = "SI") -> str:
        out = [f"== {self.title}" + (f" ({self.code_id})" if self.code_id else "")]
        out += ["  " + ln.render(system) for ln in self.lines]
        out += ["  " + c.render(system) for c in self.checks]
        return "\n".join(out)

    def to_dict(self) -> dict[str, Any]:
        return {
            "title": self.title,
            "code_id": self.code_id,
            "lines": [asdict(ln) for ln in self.lines],
            "checks": [asdict(c) | {"utilisation": c.utilisation, "passed": c.passed} for c in self.checks],
        }
