"""Geotechnical input: borehole logs, soil layers and soil profiles."""

from __future__ import annotations

from dataclasses import dataclass, field, asdict
import math
from typing import Any


@dataclass
class SoilLayer:
    name: str
    bottom_depth: float  # m below borehole ground level
    soil_type: str = "clay"  # clay | silt | sand | gravel | rock | fill
    gamma: float = 18e3  # unit weight N/m³ (bulk)
    gamma_sat: float | None = None  # saturated unit weight N/m³
    phi_deg: float | None = None  # effective friction angle
    cu: float | None = None  # undrained shear strength Pa
    spt_n: float | None = None  # SPT N (field, uncorrected)
    cpt_qc: float | None = None  # CPT cone resistance Pa
    E: float | None = None  # Young's modulus Pa
    ucs: float | None = None  # rock unconfined compressive strength Pa

    @property
    def is_cohesive(self) -> bool:
        return self.soil_type in ("clay", "silt")


@dataclass
class Borehole:
    name: str
    x: float
    y: float
    ground_level: float  # m (project datum)
    water_level: float | None = None  # elevation of groundwater, m
    layers: list[SoilLayer] = field(default_factory=list)  # top to bottom

    def layer_at_depth(self, depth: float) -> SoilLayer:
        for layer in self.layers:
            if depth <= layer.bottom_depth + 1e-9:
                return layer
        raise ValueError(f"Depth {depth} m is below the end of borehole {self.name}")

    def interfaces(self) -> list[float]:
        """Elevations of layer bottoms."""
        return [self.ground_level - lyr.bottom_depth for lyr in self.layers]

    def vertical_effective_stress(self, depth: float) -> float:
        """σ'v at ``depth`` (Pa), hydrostatic pore pressure below the water level."""
        sigma, top = 0.0, 0.0
        gw = 9.81e3
        z_w = None if self.water_level is None else self.ground_level - self.water_level
        for layer in self.layers:
            bot = min(layer.bottom_depth, depth)
            if bot <= top:
                break
            for a, b in _split(top, bot, z_w):
                below = z_w is not None and a >= z_w - 1e-12
                g = (layer.gamma_sat or layer.gamma) if below else layer.gamma
                sigma += g * (b - a)
            top = layer.bottom_depth
            if top >= depth:
                break
        u = 0.0 if z_w is None or depth <= z_w else gw * (depth - z_w)
        return sigma - u

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "Borehole":
        d = dict(d)
        d["layers"] = [SoilLayer(**lyr) for lyr in d.get("layers", [])]
        return cls(**d)


def _split(a: float, b: float, cut: float | None):
    if cut is None or cut <= a or cut >= b:
        return [(a, b)]
    return [(a, cut), (cut, b)]


def soil_profile_at(boreholes: list[Borehole], x: float, y: float, power: float = 2.0) -> Borehole:
    """Generate a soil profile at (x, y) between boreholes.

    Where all boreholes log the same layer sequence (by name), the ground
    level, water level and every layer interface elevation are interpolated
    by inverse-distance weighting; layer parameters are taken from the
    nearest borehole. Otherwise the nearest borehole is returned (and the
    caller should flag the location for engineering review).
    """
    if not boreholes:
        raise ValueError("no boreholes")
    dists = [math.hypot(b.x - x, b.y - y) for b in boreholes]
    nearest = boreholes[dists.index(min(dists))]
    if min(dists) < 1e-6:
        return nearest
    seq = [lyr.name for lyr in nearest.layers]
    if any([lyr.name for lyr in b.layers] != seq for b in boreholes):
        return Borehole(f"{nearest.name}* (nearest)", x, y, nearest.ground_level, nearest.water_level,
                        [SoilLayer(**asdict(lyr)) for lyr in nearest.layers])
    w = [1 / d**power for d in dists]
    sw = sum(w)
    gl = sum(wi * b.ground_level for wi, b in zip(w, boreholes)) / sw
    wls = [(wi, b.water_level) for wi, b in zip(w, boreholes) if b.water_level is not None]
    wl = sum(wi * v for wi, v in wls) / sum(wi for wi, _ in wls) if wls else None
    layers = []
    for i, lyr in enumerate(nearest.layers):
        elev = sum(wi * b.interfaces()[i] for wi, b in zip(w, boreholes)) / sw
        d = asdict(lyr)
        d["bottom_depth"] = gl - elev
        layers.append(SoilLayer(**d))
    return Borehole(f"profile@({x:.1f},{y:.1f})", x, y, gl, wl, layers)
