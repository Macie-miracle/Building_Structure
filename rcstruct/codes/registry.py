"""Code Manager: registry of code modules, profiles and per-project code sets."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from .aci318 import ACI318_19
from .bs8110 import BS8110, BS8110Loads
from .asce7 import ASCE7_22
from .base import CodeModule, CodeProfile
from .ec2 import EN1992_1_1
from .en1990 import EN1990

# Codes named in the requirements, to be delivered in later phases. The Code
# Manager lists them so users can see what is coming; they cannot be selected.
PLANNED_CODES: dict[str, list[str]] = {
    "concrete": ["ACI318-25", "IS456", "AS3600", "CSA-A23.3", "GB50010", "TCVN5574:2018"],
    "loads": ["EN1991", "IS875", "AS/NZS1170", "TCVN2737"],
    "seismic": ["ASCE7-22+ACI318-Ch18", "EN1998", "IS1893+IS13920", "TCVN9386"],
    "geotech": ["EN1997", "AASHTO-LRFD", "FHWA-GEC", "IS2911", "BS8004", "API-RP-2A"],
    "liquid": ["ACI350", "EN1992-3", "BS8007", "IS3370"],
    "detailing": ["ACI315/SP-66", "BS8666", "ISO3766", "ISO4066", "IS2502"],
    "materials": ["ASTM-A615/A706", "BS4449", "EN10080", "IS1786"],
}

# Natural pairings used when a project picks a concrete code.
DEFAULT_LOAD_CODE = {"ACI318-19": "ASCE7-22", "EN1992-1-1": "EN1990", "BS8110": "BS8110-loads"}


class CodeRegistry:
    def __init__(self) -> None:
        self._modules: dict[str, type[CodeModule]] = {}
        self.profiles: dict[str, CodeProfile] = {}

    def register(self, cls: type[CodeModule]) -> type[CodeModule]:
        if not cls.code_id:
            raise ValueError("code module must define code_id")
        self._modules[cls.code_id] = cls
        return cls

    def add_profile(self, profile: CodeProfile) -> CodeProfile:
        if profile.base_code not in self._modules:
            raise KeyError(f"Profile '{profile.name}' refers to unknown code '{profile.base_code}'")
        if profile.name in self._modules:
            raise ValueError(f"Profile name '{profile.name}' clashes with a code id")
        # validate keys now so bad profiles fail early
        self._modules[profile.base_code](profile.overrides, profile.name)
        self.profiles[profile.name] = profile
        return profile

    def available(self, area: str | None = None) -> list[str]:
        ids = [k for k, c in self._modules.items() if area is None or c.area == area]
        ids += [p.name for p in self.profiles.values() if area is None or self._modules[p.base_code].area == area]
        return ids

    def get(self, name: str) -> CodeModule:
        """Instantiate a code module or a profile by name."""
        if name in self._modules:
            return self._modules[name]()
        if name in self.profiles:
            prof = self.profiles[name]
            return self._modules[prof.base_code](prof.overrides, prof.name)
        for planned in PLANNED_CODES.values():
            if name in planned:
                raise NotImplementedError(f"Code '{name}' is planned for a later phase")
        raise KeyError(f"Unknown code or profile '{name}'")

    def catalogue(self) -> dict[str, list[dict[str, Any]]]:
        out: dict[str, list[dict[str, Any]]] = {}
        for cid, cls in self._modules.items():
            out.setdefault(cls.area, []).append({"id": cid, "title": cls.title, "status": "available"})
        for p in self.profiles.values():
            area = self._modules[p.base_code].area
            out.setdefault(area, []).append({"id": p.name, "title": p.description, "status": "profile",
                                             "base": p.base_code})
        for area, ids in PLANNED_CODES.items():
            for cid in ids:
                out.setdefault(area, []).append({"id": cid, "title": "", "status": "planned"})
        return out


def _builtin_profiles() -> list[CodeProfile]:
    return [
        CodeProfile(
            name="EN1992-1-1+UK-NA",
            base_code="EN1992-1-1",
            description="EC2 with UK National Annex NDPs that differ from the recommended values "
                        "(cover per BS 8500 is not yet modelled; set cover overrides per project)",
            overrides={"alpha_cc": 0.85},
            locked=True,
        ),
        CodeProfile(
            name="EN1990+UK-NA",
            base_code="EN1990",
            description="EN 1990 with UK National Annex (ξ = 0.925, expressions 6.10a/6.10b)",
            overrides={"xi": 0.925, "uls_expression": "6.10ab"},
            locked=True,
        ),
    ]


def default_registry() -> CodeRegistry:
    reg = CodeRegistry()
    for cls in (ACI318_19, EN1992_1_1, BS8110, ASCE7_22, EN1990, BS8110Loads):
        reg.register(cls)
    for prof in _builtin_profiles():
        reg.add_profile(prof)
    return reg


@dataclass
class CodeSet:
    """The codes selected for a project, by area. Elements may override any area."""

    concrete: str = "EN1992-1-1"
    loads: str | None = None  # None -> natural pairing with the concrete code
    seismic: str | None = None
    geotech: str | None = None
    liquid: str | None = None
    detailing: str | None = None
    materials: str | None = None

    def __post_init__(self):
        if self.loads is None:
            base = self.concrete.split("+")[0]
            self.loads = DEFAULT_LOAD_CODE.get(base, DEFAULT_LOAD_CODE.get(self.concrete))

    def resolve(self, area: str, element_overrides: dict[str, str] | None = None) -> str | None:
        if element_overrides and area in element_overrides:
            return element_overrides[area]
        return getattr(self, area)

    def to_dict(self) -> dict[str, Any]:
        return dict(self.__dict__)

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "CodeSet":
        return cls(**d)


class CodeManager:
    """Facade used by the application: resolves the module for an element."""

    def __init__(self, registry: CodeRegistry | None = None, code_set: CodeSet | None = None):
        self.registry = registry or default_registry()
        self.code_set = code_set or CodeSet()
        self._cache: dict[str, CodeModule] = {}

    def module(self, area: str, element_overrides: dict[str, str] | None = None) -> CodeModule:
        name = self.code_set.resolve(area, element_overrides)
        if name is None:
            raise KeyError(f"No code selected for area '{area}'")
        if name not in self._cache:
            self._cache[name] = self.registry.get(name)
        return self._cache[name]

    def invalidate(self) -> None:
        """Call after profiles change so modules are rebuilt with new overrides."""
        self._cache.clear()

    def concrete(self, element=None):
        return self.module("concrete", getattr(element, "code_overrides", None))

    def loads(self):
        return self.module("loads")


__all__ = ["CodeRegistry", "CodeSet", "CodeManager", "default_registry", "PLANNED_CODES"]
