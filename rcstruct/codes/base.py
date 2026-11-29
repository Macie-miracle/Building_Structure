"""Code-module interface.

Every formula, factor and limit used by the software lives in a code module.
Modules are versioned, register themselves with the :class:`CodeRegistry`, and
expose their numeric constants as named :class:`CodeParameter` objects. A
:class:`CodeProfile` (a National Annex, company standard or local amendment)
is the base module plus a set of parameter overrides with an audit trail, so
nothing is hard-coded and every change is traceable.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field, replace
from datetime import datetime, timezone
import itertools
from typing import Any, Iterable

from ..calc import CalcTrace
from ..model.loads import LoadCase, LoadCategory, LoadCombination, LimitState


@dataclass(frozen=True)
class CodeParameter:
    key: str
    value: Any
    clause: str
    description: str = ""
    kind: str = "ratio"  # units kind, for display


class CodeModule(ABC):
    """Base class of every code module."""

    code_id: str = ""  # e.g. "ACI318-19"
    title: str = ""
    version: str = ""  # edition / module version
    area: str = ""  # "concrete", "loads", "seismic", "geotech", "liquid", "detailing"
    module_version: str = "1.0.0"  # version of this implementation

    def __init__(self, overrides: dict[str, Any] | None = None, profile_name: str | None = None):
        self._params: dict[str, CodeParameter] = {p.key: p for p in self.default_parameters()}
        self.profile_name = profile_name
        for key, value in (overrides or {}).items():
            if key not in self._params:
                raise KeyError(f"{self.code_id}: unknown parameter '{key}'")
            self._params[key] = replace(self._params[key], value=value)
        self._overrides = dict(overrides or {})

    @classmethod
    @abstractmethod
    def default_parameters(cls) -> list[CodeParameter]:
        ...

    # -- parameter access ------------------------------------------------
    def p(self, key: str) -> Any:
        return self._params[key].value

    def param(self, key: str) -> CodeParameter:
        return self._params[key]

    def clause(self, key: str) -> str:
        return self._params[key].clause

    def parameters(self) -> list[CodeParameter]:
        return list(self._params.values())

    @property
    def overrides(self) -> dict[str, Any]:
        return dict(self._overrides)

    @property
    def label(self) -> str:
        return self.profile_name or self.code_id

    def trace(self, title: str) -> CalcTrace:
        return CalcTrace(title=title, code_id=self.label)

    def describe(self) -> dict[str, Any]:
        return {
            "code_id": self.code_id,
            "title": self.title,
            "version": self.version,
            "area": self.area,
            "module_version": self.module_version,
            "profile": self.profile_name,
            "parameters": {
                p.key: {"value": p.value, "clause": p.clause, "description": p.description}
                for p in self.parameters()
            },
        }


# ---------------------------------------------------------------------------
# Concrete design codes
# ---------------------------------------------------------------------------
ELEMENT_KINDS = ("beam", "column", "slab", "wall", "footing", "pile", "pile_cap", "stair")


class ConcreteCode(CodeModule):
    area = "concrete"

    @abstractmethod
    def concrete_properties(self, fc: float) -> CalcTrace:
        """Material properties for characteristic/specified strength ``fc`` (Pa).

        The trace must contain at least: ``fc``, ``fcd`` (design or
        stress-block strength), ``Ec``, ``fct`` (tensile/rupture strength),
        ``eps_cu``, ``alpha_sb`` and ``beta_sb`` (rectangular stress block
        intensity and depth factor).
        """

    @abstractmethod
    def rebar_properties(self, fy: float, Es: float | None = None) -> CalcTrace:
        """Trace with ``fy``, ``fyd``, ``Es``, ``eps_y``."""

    @abstractmethod
    def concrete_grades(self) -> list[tuple[str, float]]:
        """Standard grade names with characteristic/specified strength (Pa)."""

    @abstractmethod
    def exposure_classes(self) -> list[str]:
        ...

    @abstractmethod
    def min_cover(self, element: str, exposure: str, bar_dia: float, **kw) -> CalcTrace:
        """Nominal cover (m); result symbol ``c_nom``."""

    @abstractmethod
    def min_clear_spacing(self, bar_dia: float, agg_size: float = 0.020) -> CalcTrace:
        """Minimum clear spacing between parallel bars; result ``s_min``."""

    @abstractmethod
    def steel_limits(self, element: str, b: float, h: float, d: float, fc: float, fy: float,
                     N: float = 0.0) -> CalcTrace:
        """Minimum and maximum longitudinal steel; results ``As_min``, ``As_max``."""

    @abstractmethod
    def development_length(self, bar_dia: float, fc: float, fy: float, **kw) -> CalcTrace:
        """Tension development / design anchorage length; result ``l_d``."""

    @abstractmethod
    def lap_length(self, bar_dia: float, fc: float, fy: float, **kw) -> CalcTrace:
        """Tension lap length; result ``l_lap``."""

    @abstractmethod
    def crack_width_limit(self, exposure: str) -> tuple[float | None, str]:
        """Limiting crack width (m) or None where the code controls cracking otherwise."""

    @abstractmethod
    def pattern_loading_clause(self) -> str:
        ...

    @abstractmethod
    def geometric_imperfection(self, height: float, n_members: int = 1) -> CalcTrace:
        """Notional lateral load ratio Hi/N for global analysis; result ``theta_i``."""


# ---------------------------------------------------------------------------
# Load codes
# ---------------------------------------------------------------------------
Alternative = dict[str, float]  # case name -> factor (before the combination factor)


@dataclass
class CombinationOptions:
    reverse_lateral: bool = True  # include ± for each wind / seismic case
    orthogonal_seismic: bool = True  # 100 % + 30 % rule when ≥ 2 seismic cases
    include_sls: bool = True
    include_service_asd: bool = True
    include_accidental: bool = True


class LoadCode(CodeModule):
    area = "loads"

    @abstractmethod
    def generate_combinations(self, cases: Iterable[LoadCase],
                              options: CombinationOptions | None = None) -> list[LoadCombination]:
        ...

    @abstractmethod
    def live_load_reduction(self, Lo: float, area: float, member: str = "interior_column",
                            floors_supported: int = 1, occupancy: str | None = None) -> CalcTrace:
        """Reduced live load; result symbol ``L``."""

    # -- shared helpers for subclasses -------------------------------------
    @staticmethod
    def _by_cat(cases: Iterable[LoadCase], *cats: LoadCategory) -> list[LoadCase]:
        return [c for c in cases if c.category in cats]

    @staticmethod
    def _sum_alt(cases: list[LoadCase]) -> Alternative:
        return {c.name: 1.0 for c in cases}

    @staticmethod
    def _live_alternatives(live: list[LoadCase]) -> list[Alternative]:
        """Live cases act together, except pattern cases of the same group,
        which are alternatives to each other."""
        base = {c.name: 1.0 for c in live if not c.pattern_group}
        groups: dict[str, list[LoadCase]] = {}
        for c in live:
            if c.pattern_group:
                groups.setdefault(c.pattern_group, []).append(c)
        if not groups:
            return [base] if base else []
        alts: list[Alternative] = []
        for combo in itertools.product(*groups.values()):
            a = dict(base)
            a.update({c.name: 1.0 for c in combo})
            alts.append(a)
        return alts

    @staticmethod
    def _each_alternative(cases: list[LoadCase], reverse: bool = False) -> list[Alternative]:
        alts: list[Alternative] = []
        for c in cases:
            alts.append({c.name: 1.0})
            if reverse:
                alts.append({c.name: -1.0})
        return alts

    @staticmethod
    def _seismic_alternatives(cases: list[LoadCase], options: CombinationOptions) -> list[Alternative]:
        alts: list[Alternative] = []
        signs = (1.0, -1.0) if options.reverse_lateral else (1.0,)
        for c in cases:
            for s in signs:
                alts.append({c.name: s})
                if options.orthogonal_seismic and len(cases) > 1:
                    for o in cases:
                        if o is c:
                            continue
                        for t in signs:
                            alts.append({c.name: s, o.name: 0.3 * t})
        return alts


class CombinationBuilder:
    """Accumulates combinations, scaling alternatives and removing duplicates."""

    def __init__(self, prefix: str):
        self.prefix = prefix
        self.items: list[LoadCombination] = []
        self._seen: set[tuple] = set()

    def add(self, terms: list[tuple[float, Alternative]], limit_state: LimitState, clause: str,
            tag: str = "") -> None:
        factors: dict[str, float] = {}
        for factor, alt in terms:
            for case, f in alt.items():
                v = factors.get(case, 0.0) + factor * f
                factors[case] = round(v, 10)
        factors = {k: v for k, v in factors.items() if abs(v) > 1e-12}
        if not factors:
            return
        combo = LoadCombination(name="", factors=factors, limit_state=limit_state, clause=clause)
        key = combo.key()
        if key in self._seen:
            return
        self._seen.add(key)
        combo.name = f"{self.prefix}{len(self.items) + 1:03d}" + (f" {tag}" if tag else "")
        self.items.append(combo)


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


@dataclass
class AuditEntry:
    timestamp: str
    user: str
    key: str
    old: Any
    new: Any
    reason: str = ""


@dataclass
class CodeProfile:
    """A named set of parameter overrides on top of a base code module.

    Used for National Annexes, company standards and local amendments.
    Every change is recorded in ``audit``.
    """

    name: str
    base_code: str
    description: str = ""
    overrides: dict[str, Any] = field(default_factory=dict)
    audit: list[AuditEntry] = field(default_factory=list)
    locked: bool = False

    def set(self, key: str, value: Any, user: str, reason: str = "") -> None:
        if self.locked:
            raise PermissionError(f"Profile '{self.name}' is locked")
        old = self.overrides.get(key)
        self.overrides[key] = value
        self.audit.append(AuditEntry(utc_now(), user, key, old, value, reason))

    def reset(self, key: str, user: str, reason: str = "") -> None:
        if self.locked:
            raise PermissionError(f"Profile '{self.name}' is locked")
        old = self.overrides.pop(key, None)
        self.audit.append(AuditEntry(utc_now(), user, key, old, None, reason or "reset to code default"))

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "base_code": self.base_code,
            "description": self.description,
            "overrides": dict(self.overrides),
            "audit": [e.__dict__ for e in self.audit],
            "locked": self.locked,
        }

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "CodeProfile":
        d = dict(d)
        d["audit"] = [AuditEntry(**e) for e in d.get("audit", [])]
        return cls(**d)
