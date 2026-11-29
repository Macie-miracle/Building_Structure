"""Sample project from the requirements: a 5-storey RC building on bored
piles with a basement retaining wall and a rooftop pool.

Phase 1 builds the model (grids, levels, materials, elements, soil, loads
and combinations). Later phases carry it through analysis, design,
drawings, BBS and the calculation report.

Wind and seismic storey forces here are illustrative placeholders; the
code-based generators arrive with the analysis phase.
"""

from __future__ import annotations

from .codes import CodeSet
from .materials import ConcreteMaterial, MaterialLibrary
from .model import (AreaLoad, Borehole, CircularSection, LoadCase, PointLoad, Project, ProjectInfo,
                    RectangularSection, RetainingWall, SoilLayer, SurfacePressure, WaterTank, Slab, PlanPoint,
                    LevelRef)
from .modeller import Modeller

KPA = 1e3
KN = 1e3
MPA = 1e6


def build_sample_project(code: str = "BS") -> Project:
    code = code.upper()
    if code in ("BS", "BS8110"):
        cs = CodeSet(concrete="BS8110")
        conc_col, conc, rebar = "C40 (fcu)", "C35 (fcu)", "B500B"
        exp_int, exp_ground, exp_pool = "mild", "against_blinding", "severe"
        live, live_occ = 3.0 * KPA, "office"
    elif code in ("EC2", "EN1992-1-1"):
        cs = CodeSet(concrete="EN1992-1-1")
        conc_col, conc, rebar = "C35/45", "C30/37", "B500B"
        exp_int, exp_ground, exp_pool = "XC1", "XC2", "XD2"
        live, live_occ = 3.0 * KPA, "B"
    elif code in ("ACI", "ACI318-19"):
        cs = CodeSet(concrete="ACI318-19")
        conc_col, conc, rebar = "f'c 35 MPa", "f'c 28 MPa", "ASTM A615 Gr 60"
        exp_int, exp_ground, exp_pool = "not_exposed", "cast_against_earth", "exposed_to_weather"
        live, live_occ = 2.4 * KPA, "office"
    else:
        raise ValueError("code must be 'BS', 'EC2' or 'ACI'")

    p = Project(info=ProjectInfo(name="Sample – 5-storey RC building on bored piles", number="RC-0001"),
                code_set=cs)
    p.materials = MaterialLibrary.for_code(p.concrete_code())
    p.materials.add(ConcreteMaterial("Pile concrete", {"BS": 40 * MPA, "EC2": 30 * MPA}.get(code, 32 * MPA),
                                     standard=cs.concrete))
    p.defaults = {"*": {"concrete": conc, "rebar": rebar, "exposure": exp_int, "fire_rating": 90},
                  "column": {"concrete": conc_col, "fire_rating": 120}}

    # Grid 4 × 8.0 m by 3 × 7.0 m
    from .model import GridSystem
    p.add_grid(GridSystem.from_spacings([8.0] * 4, [7.0] * 3))
    for name, z in [("B1", -3.5), ("GF", 0.0), ("L1", 4.0), ("L2", 7.5), ("L3", 11.0), ("L4", 14.5),
                    ("Roof", 18.0)]:
        p.add_level(name, z)

    p.add_section(RectangularSection("C500x500", b=0.5, h=0.5))
    p.add_section(RectangularSection("B300x600", b=0.3, h=0.6))
    p.add_section(RectangularSection("TB400x700", b=0.4, h=0.7))
    p.add_section(CircularSection("P600", D=0.6))

    m = Modeller(p)
    levels = p.level_names()

    # Columns storey by storey: place B1→GF, copy up
    base_cols = m.columns_at_all_intersections("B1", "GF", "C500x500")
    m.copy_to_levels([c.id for c in base_cols], levels[2:])

    # Beams and slabs on every suspended level
    for lvl in levels[1:]:
        m.beams_on_grid(lvl, "B300x600")
        m.slab_panels(lvl, 0.20, slab_type="two_way")

    # Foundations: 2×2 bored pile groups under each column, tie beams, basement slab
    for x, y in p.grid.intersections():
        m.pile_group(x, y, "B1", 2, 2, 1.8, "P600", 18.0, 1.2, edge=0.6, exposure=exp_ground)
    for pile in p.by_kind("pile"):
        pile.concrete = "Pile concrete"
    for tb in m.beams_on_grid("B1", "TB400x700", role="tie_beam", exposure=exp_ground):
        pass
    g = p.grid
    p.add_element(Slab(boundary=[PlanPoint.at(g.x_lines[0].label, g.y_lines[0].label),
                                 PlanPoint.at(g.x_lines[-1].label, g.y_lines[0].label),
                                 PlanPoint.at(g.x_lines[-1].label, g.y_lines[-1].label),
                                 PlanPoint.at(g.x_lines[0].label, g.y_lines[-1].label)],
                       level=LevelRef("B1"), thickness=0.25, slab_type="on_grade", exposure=exp_ground))

    # Basement retaining walls (propped by GF slab) around the perimeter
    xs, ys = [ln.label for ln in g.x_lines], [ln.label for ln in g.y_lines]
    corners = [(xs[0], ys[0]), (xs[-1], ys[0]), (xs[-1], ys[-1]), (xs[0], ys[-1])]
    walls = []
    for a, b in zip(corners, corners[1:] + corners[:1]):
        walls.append(p.add_element(RetainingWall(start=PlanPoint.at(*a), end=PlanPoint.at(*b),
                                                 base=LevelRef("B1", -1.2), top=LevelRef("GF"),
                                                 stem_thickness=0.3, base_width=0.0, toe_length=0.0,
                                                 base_thickness=0.0, wall_type="basement_propped",
                                                 retained_side="right", exposure=exp_ground)))

    # Rooftop pool between grids 2–4 / B–C
    pool = p.add_element(WaterTank(boundary=[PlanPoint.at("2", "B"), PlanPoint.at("4", "B"),
                                             PlanPoint.at("4", "C"), PlanPoint.at("2", "C")],
                                   base=LevelRef("Roof"), top=LevelRef("Roof", 1.8), wall_thickness=0.3,
                                   base_thickness=0.3, water_depth=1.5, tank_type="pool_elevated",
                                   tightness_class=1, exposure=exp_pool,
                                   concrete="C40 (fcu)" if code.startswith("BS") else None))

    # Soil investigation
    p.boreholes = [
        Borehole("BH1", 0.0, 0.0, 0.0, -2.5, [
            SoilLayer("Fill", 1.5, "fill", 17e3),
            SoilLayer("Soft clay", 6.0, "clay", 17.5e3, 18e3, cu=30 * KPA, spt_n=4),
            SoilLayer("Medium sand", 15.0, "sand", 18.5e3, 20e3, phi_deg=32, spt_n=25),
            SoilLayer("Dense sand", 30.0, "sand", 19.5e3, 21e3, phi_deg=36, spt_n=45),
        ]),
        Borehole("BH2", 32.0, 21.0, -0.3, -2.8, [
            SoilLayer("Fill", 1.2, "fill", 17e3),
            SoilLayer("Soft clay", 7.0, "clay", 17.5e3, 18e3, cu=28 * KPA, spt_n=3),
            SoilLayer("Medium sand", 16.0, "sand", 18.5e3, 20e3, phi_deg=31, spt_n=22),
            SoilLayer("Dense sand", 30.0, "sand", 19.5e3, 21e3, phi_deg=36, spt_n=48),
        ]),
    ]

    # Load cases
    for c in [LoadCase("DL", "D", "Self-weight", self_weight=True),
              LoadCase("SDL", "SD", "Finishes, services, partitions"),
              LoadCase("LL", "L", "Office imposed load", occupancy=live_occ, reducible=True),
              LoadCase("LR", "Lr", "Roof imposed load", occupancy="H"),
              LoadCase("WX", "W", "Wind +X (illustrative)"), LoadCase("WY", "W", "Wind +Y (illustrative)"),
              *([] if code.startswith("BS") else
                [LoadCase("EX", "E", "Seismic X (illustrative)"), LoadCase("EY", "E", "Seismic Y (illustrative)")]),
              LoadCase("H", "H", "At-rest earth pressure + surcharge on basement walls"),
              LoadCase("POOL", "F", "Pool water")]:
        p.add_load_case(c)

    for s in p.by_kind("slab"):
        lvl = s.level.level
        if s.slab_type == "on_grade":
            p.add_load(AreaLoad("LL", s.id, pressure=5.0 * KPA))
            continue
        p.add_load(AreaLoad("SDL", s.id, pressure=1.5 * KPA))
        p.add_load(AreaLoad("LR" if lvl == "Roof" else "LL", s.id, pressure=1.0 * KPA if lvl == "Roof" else live))

    k0, gamma, q = 0.5, 19e3, 10 * KPA
    for w in walls:
        p.add_load(SurfacePressure("H", w.id, z_top=0.0, p_top=k0 * q, gradient=k0 * gamma, face="retained"))
    p.add_load(SurfacePressure("POOL", pool.id, z_top=p.z(pool.base) + pool.water_depth, gradient=9.81e3,
                               face="inner"))
    p.add_load(AreaLoad("POOL", pool.id, pressure=9.81e3 * pool.water_depth))

    cx, cy = p.grid.point("3", "B", 0.0, 3.5)
    for lvl in levels[2:]:
        z = p.levels[lvl].elevation
        p.add_load(PointLoad("WX", position=(cx, cy, z), force=(60 * KN, 0.0, 0.0)))
        p.add_load(PointLoad("WY", position=(cx, cy, z), force=(0.0, 80 * KN, 0.0)))
        if "EX" in p.load_cases:
            p.add_load(PointLoad("EX", position=(cx, cy, z), force=(150 * KN * z / 18.0, 0.0, 0.0)))
            p.add_load(PointLoad("EY", position=(cx, cy, z), force=(0.0, 150 * KN * z / 18.0, 0.0)))

    p.generate_combinations()
    return p
