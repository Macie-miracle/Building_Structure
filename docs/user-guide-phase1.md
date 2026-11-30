# User guide – Phase 1 (core)

> Results produced by this software must be checked and approved by a qualified, licensed structural engineer.

## Install

```bash
pip install -e ".[test]"     # Python 3.10+
python -m pytest             # run the verification tests
rcstruct --help              # or: python -m rcstruct --help
```

## Command line

| Command | What it does |
|---|---|
| `rcstruct codes` | Code Manager catalogue: available modules, profiles (National Annexes) and planned codes |
| `rcstruct params EN1992-1-1` | Every parameter of a code module with value, clause and description |
| `rcstruct material EN1992-1-1 --fc 30 --fy 500` | Concrete and rebar properties as a calculation trace with clauses (`--units Imperial` to switch) |
| `rcstruct sample building.rcs.json --code ACI` | Writes the sample 5-storey project (BS, EC2 or ACI) |
| `rcstruct info building.rcs.json` | Summary and validation (errors / warnings) |
| `rcstruct combos building.rcs.json [--regenerate] [--limit-state ULS]` | Lists the load combinations with their clauses |
| `rcstruct units building.rcs.json Imperial` | Switches display units (stored values are unchanged) |

## Python API

```python
from rcstruct import Project, Modeller, CodeSet, CodeProfile, MaterialLibrary
from rcstruct.model import GridSystem, RectangularSection, LoadCase, AreaLoad
from rcstruct import io

p = Project(code_set=CodeSet(concrete="EN1992-1-1"))          # loads code defaults to EN1990
p.materials = MaterialLibrary.for_code(p.concrete_code())       # C12/15 … C90/105 + rebar grades
p.defaults = {"*": {"concrete": "C30/37", "rebar": "B500B", "exposure": "XC1", "fire_rating": 60}}

p.add_grid(GridSystem.from_spacings([7.5, 7.5, 7.5], [6.0, 6.0]))   # grid lines 1–4, A–C
for name, z in [("GF", 0.0), ("L1", 3.6), ("L2", 7.2)]:
    p.add_level(name, z)
p.add_section(RectangularSection("C450", 0.45, 0.45))
p.add_section(RectangularSection("B300x550", 0.30, 0.55))

m = Modeller(p)
cols = m.columns_at_all_intersections("GF", "L1", "C450")
m.copy_to_levels([c.id for c in cols], ["L2"])
m.beams_on_grid("L1", "B300x550")
slabs = m.slab_panels("L1", 0.20)

p.grid.move_line("2", 8.0)      # parametric: columns, beams and slabs on line 2 follow

p.add_load_case(LoadCase("G", "D", self_weight=True))
p.add_load_case(LoadCase("Q", "L", occupancy="B"))
for s in slabs:
    p.add_load(AreaLoad("Q", s.id, pressure=3.0e3))
p.generate_combinations()

print(p.concrete_code().min_cover("beam", "XC1", 0.016, fck=30e6).render())
print([str(i) for i in p.validate()])
io.save(p, "office.rcs.json")
```

### Units
All stored values are SI base: N, m, Pa. Use `rcstruct.units` for input in any unit
(`U.to_si(4000, "psi")`, `U.Q(12, "in")`) and `U.fmt(value, kind, "Imperial")` for display.

### Code Manager
* `p.code_set` chooses the code per area: `concrete`, `loads`, `seismic`, `geotech`, `liquid`, `detailing`, `materials`.
* An element can override any area: `Beam(..., code_overrides={"concrete": "EN1992-1-1+UK-NA"})`.
* User code profiles (company standards, local amendments) are created with
  `p.add_profile(CodeProfile(name, base_code, description))`. Values are changed with
  `p.set_profile_value(name, key, value, user=..., reason=...)`. Each change is logged in `profile.audit`, and invalid
  keys are rejected. Built-in National Annex profiles are locked.
* Every value comes back as a `CalcTrace`. `trace.render()` prints each line with its formula, substituted numbers, result
  and clause, and `trace.value("c_nom")` gives the number.

### Load combinations
`p.generate_combinations(CombinationOptions(...))` builds ULS, seismic, accidental, EQU, SLS (characteristic, frequent,
quasi-permanent) and ASD combinations from the project's load code. Combinations you edit (`user_edited = True`) or add
are kept when combinations are regenerated.

### Soil
`Borehole(name, x, y, ground_level, water_level, layers=[SoilLayer(...)])` holds SPT N, CPT qc, cu, φ, γ, γsat, E and UCS.
`soil_profile_at(p.boreholes, x, y)` generates the profile at a location, and `vertical_effective_stress(depth)` gives σ'v.

## Project file format

`*.rcs.json`, UTF-8 JSON. All values are SI base units.

| Key | Content |
|---|---|
| `format`, `schema_version` | `"rcstruct-project"`, integer (current: 1). Newer files are refused by older software. |
| `info` | name, number, client, location, designer, checker, approver, language (English only) |
| `unit_system` | `"SI"` or `"Imperial"` (display only) |
| `code_set` | code id or profile name per area |
| `profiles` | user code profiles: `name`, `base_code`, `overrides`, `audit[]`, `locked` |
| `materials` | `concretes[]` and `rebars[]` |
| `sections` | `shape` (`rectangular`, `circular`, `T`, `L`, `polygon`) + dimensions |
| `grids` | `name`, `origin`, `angle_deg`, `x_lines[]`, `y_lines[]` (label, offset) |
| `levels` | `name`, `elevation` |
| `elements` | `kind` + fields. Plan points are `{x_label, y_label, dx, dy}` or `{x, y}`, levels are `{level, offset}` |
| `load_cases`, `loads`, `combinations` | see `rcstruct/model/loads.py` |
| `boreholes` | borehole logs with layers |

Saving writes atomically and moves the previous version to `<file>.history/<UTC timestamp>.json` (last 50 kept).
`Autosaver(project, path).tick()` writes `<file>.autosave.json` when there are unsaved changes. Saving removes it.
