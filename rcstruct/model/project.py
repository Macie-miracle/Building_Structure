"""The project: the root of the data model."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from ..codes.base import CodeProfile, CombinationOptions
from ..codes.registry import CodeManager, CodeRegistry, CodeSet, default_registry
from ..materials import MaterialLibrary
from .elements import Element, element_from_dict
from .grid import GridSystem, Level
from .loads import Load, LoadCase, LoadCombination, load_from_dict
from .sections import Section, section_from_dict
from .soil import Borehole

SCHEMA_VERSION = 1


@dataclass
class ProjectInfo:
    name: str = "Untitled"
    number: str = ""
    client: str = ""
    location: str = ""
    building_type: str = ""
    description: str = ""
    designer: str = ""
    checker: str = ""
    approver: str = ""
    language: str = "en"  # reports and drawings are English-only (decided 2026-11-29)


@dataclass
class Issue:
    severity: str  # "error" | "warning"
    message: str
    element: str | None = None

    def __str__(self) -> str:
        return f"[{self.severity}] " + (f"{self.element}: " if self.element else "") + self.message


@dataclass
class Project:
    info: ProjectInfo = field(default_factory=ProjectInfo)
    unit_system: str = "SI"  # display only; the model is always SI base
    code_set: CodeSet = field(default_factory=CodeSet)
    profiles: dict[str, CodeProfile] = field(default_factory=dict)  # user-defined code profiles
    materials: MaterialLibrary = field(default_factory=MaterialLibrary)
    sections: dict[str, Section] = field(default_factory=dict)
    grids: dict[str, GridSystem] = field(default_factory=dict)
    primary_grid: str = "G1"
    levels: dict[str, Level] = field(default_factory=dict)
    elements: dict[str, Element] = field(default_factory=dict)
    load_cases: dict[str, LoadCase] = field(default_factory=dict)
    loads: list[Load] = field(default_factory=list)
    combinations: list[LoadCombination] = field(default_factory=list)
    boreholes: list[Borehole] = field(default_factory=list)
    defaults: dict[str, Any] = field(default_factory=dict)  # default concrete/rebar/exposure per element kind

    def __post_init__(self):
        self._registry: CodeRegistry | None = None
        self._manager: CodeManager | None = None

    # -- codes ------------------------------------------------------------------
    @property
    def registry(self) -> CodeRegistry:
        if self._registry is None:
            self._registry = default_registry()
            for p in self.profiles.values():
                self._registry.add_profile(p)
        return self._registry

    @property
    def codes(self) -> CodeManager:
        if self._manager is None or self._manager.code_set is not self.code_set:
            self._manager = CodeManager(self.registry, self.code_set)
        return self._manager

    def add_profile(self, profile: CodeProfile) -> CodeProfile:
        self.registry.add_profile(profile)
        self.profiles[profile.name] = profile
        self.codes.invalidate()
        return profile

    def set_profile_value(self, profile: str, key: str, value: Any, user: str, reason: str = "") -> None:
        prof = self.profiles[profile]
        # validate against the base code before recording
        self.registry._modules[prof.base_code]({**prof.overrides, key: value}, prof.name)
        prof.set(key, value, user, reason)
        self.codes.invalidate()

    def concrete_code(self, element: Element | None = None):
        return self.codes.concrete(element)

    def load_code(self):
        return self.codes.loads()

    # -- model content ------------------------------------------------------------
    def add_section(self, section: Section) -> Section:
        self.sections[section.name] = section
        return section

    def add_grid(self, grid: GridSystem, primary: bool = False) -> GridSystem:
        self.grids[grid.name] = grid
        if primary or len(self.grids) == 1:
            self.primary_grid = grid.name
        return grid

    @property
    def grid(self) -> GridSystem:
        return self.grids[self.primary_grid]

    def add_level(self, name: str, elevation: float) -> Level:
        lvl = Level(name, elevation)
        self.levels[name] = lvl
        self.levels = dict(sorted(self.levels.items(), key=lambda kv: kv[1].elevation))
        return lvl

    def level_names(self) -> list[str]:
        return list(self.levels)

    def next_id(self, prefix: str) -> str:
        n = 1
        while f"{prefix}{n}" in self.elements:
            n += 1
        return f"{prefix}{n}"

    def add_element(self, el: Element) -> Element:
        if not el.id:
            el.id = self.next_id(el.prefix)
        if el.id in self.elements:
            raise ValueError(f"Duplicate element id {el.id}")
        d = {**self.defaults.get("*", {}), **self.defaults.get(el.kind, {})}  # kind-specific wins
        for attr in ("concrete", "rebar", "exposure", "fire_rating"):
            if getattr(el, attr) is None and d.get(attr) is not None:
                setattr(el, attr, d[attr])
        if not el.mark:
            el.mark = el.id
        self.elements[el.id] = el
        return el

    def remove_element(self, el_id: str) -> None:
        self.elements.pop(el_id)
        self.loads = [ld for ld in self.loads if ld.element != el_id]

    def by_kind(self, kind: str) -> list[Element]:
        return [e for e in self.elements.values() if e.kind == kind]

    def add_load_case(self, case: LoadCase) -> LoadCase:
        self.load_cases[case.name] = case
        return case

    def add_load(self, load: Load) -> Load:
        if load.case not in self.load_cases:
            raise KeyError(f"Unknown load case '{load.case}'")
        if load.element is not None and load.element not in self.elements:
            raise KeyError(f"Unknown element '{load.element}'")
        self.loads.append(load)
        return load

    def generate_combinations(self, options: CombinationOptions | None = None,
                              keep_user_edited: bool = True) -> list[LoadCombination]:
        """(Re)generate combinations from the selected load code. Combinations
        the user edited or added are kept."""
        generated = self.load_code().generate_combinations(self.load_cases.values(), options)
        kept = [c for c in self.combinations if c.user_edited] if keep_user_edited else []
        self.combinations = generated + kept
        return self.combinations

    # -- geometry helpers -----------------------------------------------------------
    def xy(self, p) -> tuple[float, float]:
        return p.resolve(self.grids, self.primary_grid)

    def z(self, ref) -> float:
        return ref.resolve(self.levels)

    # -- validation -----------------------------------------------------------------
    def validate(self) -> list[Issue]:
        issues: list[Issue] = []
        for e in self.elements.values():
            try:
                for p in e.plan_points():
                    self.xy(p)
                for r in e.level_refs():
                    self.z(r)
            except (KeyError, ValueError) as exc:
                issues.append(Issue("error", f"unresolved reference: {exc}", e.id))
                continue
            for attr in ("concrete", "rebar"):
                name = getattr(e, attr)
                if name is None:
                    issues.append(Issue("warning", f"no {attr} material assigned", e.id))
                else:
                    try:
                        self.materials.get(name)
                    except KeyError:
                        issues.append(Issue("error", f"unknown {attr} material '{name}'", e.id))
            sec = getattr(e, "section", None)
            if sec is not None and e.kind in ("column", "beam", "pile"):
                if sec not in self.sections:
                    issues.append(Issue("error", f"unknown section '{sec}'", e.id))
            if e.exposure is None:
                issues.append(Issue("warning", "no exposure class (needed for cover and crack width)", e.id))
            if hasattr(e, "start") and hasattr(e, "end"):
                a, b = self.xy(e.start), self.xy(e.end)
                if abs(a[0] - b[0]) < 1e-6 and abs(a[1] - b[1]) < 1e-6:
                    issues.append(Issue("error", "zero-length member", e.id))
            if hasattr(e, "bottom") and hasattr(e, "top") and self.z(e.top) <= self.z(e.bottom):
                issues.append(Issue("error", "top is not above bottom", e.id))
            for ov_area, ov_code in e.code_overrides.items():
                if ov_code not in self.registry.available():
                    issues.append(Issue("error", f"override {ov_area} → unknown code '{ov_code}'", e.id))
        cats = {c.category.value for c in self.load_cases.values()}
        if "D" not in cats:
            issues.append(Issue("warning", "no dead load case defined"))
        if self.elements and not cats & {"L", "Lr", "S"}:
            issues.append(Issue("warning", "no live / roof / snow load case defined"))
        used = {ld.case for ld in self.loads}
        for c in self.load_cases.values():
            if c.name not in used and not c.self_weight:
                issues.append(Issue("warning", f"load case '{c.name}' has no loads"))
        if self.load_cases and not self.combinations:
            issues.append(Issue("warning", "no load combinations generated"))
        return issues

    # -- serialisation ----------------------------------------------------------------
    def to_dict(self) -> dict[str, Any]:
        return {
            "format": "rcstruct-project",
            "schema_version": SCHEMA_VERSION,
            "info": dict(self.info.__dict__),
            "unit_system": self.unit_system,
            "code_set": self.code_set.to_dict(),
            "profiles": [p.to_dict() for p in self.profiles.values()],
            "materials": self.materials.to_dict(),
            "sections": [s.to_dict() for s in self.sections.values()],
            "grids": [g.to_dict() for g in self.grids.values()],
            "primary_grid": self.primary_grid,
            "levels": [dict(lv.__dict__) for lv in self.levels.values()],
            "elements": [e.to_dict() for e in self.elements.values()],
            "load_cases": [c.to_dict() for c in self.load_cases.values()],
            "loads": [ld.to_dict() for ld in self.loads],
            "combinations": [c.to_dict() for c in self.combinations],
            "boreholes": [b.to_dict() for b in self.boreholes],
            "defaults": self.defaults,
        }

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "Project":
        if d.get("format") != "rcstruct-project":
            raise ValueError("not an rcstruct project file")
        if d.get("schema_version", 0) > SCHEMA_VERSION:
            raise ValueError(f"project schema {d['schema_version']} is newer than this software ({SCHEMA_VERSION})")
        p = cls(
            info=ProjectInfo(**d.get("info", {})),
            unit_system=d.get("unit_system", "SI"),
            code_set=CodeSet.from_dict(d.get("code_set", {})),
            materials=MaterialLibrary.from_dict(d.get("materials", {})),
            primary_grid=d.get("primary_grid", "G1"),
            defaults=d.get("defaults", {}),
        )
        for pr in d.get("profiles", []):
            p.add_profile(CodeProfile.from_dict(pr))
        for s in d.get("sections", []):
            p.add_section(section_from_dict(s))
        for g in d.get("grids", []):
            p.grids[g["name"]] = GridSystem.from_dict(g)
        for lv in d.get("levels", []):
            p.add_level(lv["name"], lv["elevation"])
        for e in d.get("elements", []):
            el = element_from_dict(e)
            p.elements[el.id] = el
        for c in d.get("load_cases", []):
            p.add_load_case(LoadCase.from_dict(c))
        p.loads = [load_from_dict(ld) for ld in d.get("loads", [])]
        p.combinations = [LoadCombination.from_dict(c) for c in d.get("combinations", [])]
        p.boreholes = [Borehole.from_dict(b) for b in d.get("boreholes", [])]
        return p
