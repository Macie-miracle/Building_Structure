# Architecture

This document covers the whole product as described in the requirements brief and marks what Phase 1 delivers.
Phase 1 scope: data model, units, code manager framework, grid modeller, materials, loads and combinations.

## System diagram

```mermaid
flowchart TB
  subgraph UI["Application (Phase 2+): Electron + React, Three.js/WebGL"]
    M3D[3D grid modeller] --- RES[Result diagrams & contours] --- DRW[Drawing sheets] --- REP[Report preview]
  end

  subgraph PY["Python core & scripting API  (Phase 1: rcstruct)"]
    MODEL[Data model<br/>grids · levels · elements · sections · soil]
    UNITS[Units<br/>SI base inside, SI/Imperial display]
    MAT[Material library]
    LOADS[Load cases · loads · combinations]
    MOD[Modeller commands<br/>place · copy · mirror · array · copy-to-level · edit]
    CM[Code Manager<br/>registry · profiles · audit trail]
    IO[Project file<br/>JSON · history · autosave]
    CALC[Calc trace<br/>formula · substitution · result · clause]
  end

  subgraph CODES["Code modules (plug-ins)"]
    BS[BS 8110 + BS 6399 loads] --- ACI[ACI 318-19] --- EC2[EN 1992-1-1 + NA profiles] --- ASCE[ASCE 7-22] --- EN0[EN 1990]
    LATER[Planned: BS 8004, BS 8007, BS 8666, EN 1997, ACI 350 …]
  end

  subgraph ENGINE["Analysis engine (Phase 2): Rust, sparse multi-threaded solver"]
    FEM[Frame + shell FEM · P-Δ · modal · RSA]
    SSI[Winkler · p-y / t-z / q-z springs]
  end

  subgraph DESIGN["Design & detailing (Phases 3–6)"]
    DES[Element design modules] --> RB[Rebar engine · BBS · clash]
  end

  subgraph OUT["Outputs (Phases 7–8)"]
    DWG[DXF writer + free ODA File Converter for DWG · PDF] --- IFC[IFC 4 with rebar] --- DOC[PDF/DOCX/XLSX reports · QTO, English]
  end

  UI <--> PY
  MOD --> MODEL
  MODEL --> IO
  MODEL --> ENGINE
  CM --> CODES
  LOADS --> CM
  DESIGN --> CM
  ENGINE --> DESIGN
  DESIGN --> OUT
  CALC --> DOC
```

## Key decisions

| Topic | Decision | Why |
|---|---|---|
| Core language (Phase 1) | Python 3.10+, no runtime dependencies | The brief asks for a Python API for scripting and parametric design. Writing the data model, code modules and modeller in Python makes them the API from day one. |
| FEM solver (Phase 2) | Rust crate with Python bindings (PyO3) | Matches the brief (C++ or Rust). Rust gives memory safety with C++-level speed and easy multithreading. The solver reads the same JSON model. |
| Application | Electron + React + Three.js (web-based desktop app, confirmed by Miracle) | One UI codebase serves desktop and web, and Three.js covers the 3D model and rebar views. |
| Internal units | SI base (N, m, Pa) everywhere; units applied only at input/display | Switching SI/imperial never touches stored numbers, so there are no rounding drifts or conversion bugs inside design code. |
| Code modules | One class per code edition, numeric constants exposed as named `CodeParameter`s with clause references | Nothing hard-coded: National Annexes, company standards and local amendments are `CodeProfile`s (overrides + audit trail) over the same module. |
| Calculation output | Every code method returns a `CalcTrace` of lines (symbol, symbolic formula, substituted formula, result, clause) and checks (demand, capacity, utilisation, pass/fail) | Reports in Phase 8 render traces directly, so every printed line carries its clause. |
| Geometry | Elements reference grid intersections + offsets and level names + offsets | This is what makes the modeller parametric: moving a grid line or changing a storey height moves the attached elements. |
| Project file | Documented JSON (`format: rcstruct-project`, `schema_version`), atomic save, history folder, autosave | Open, diffable, and easy for other tools to read. SQLite can be added later for result storage, since FEM results get large. |
| Plug-ins | Code modules register with a `CodeRegistry`; element types and load types live in typed registries (`ELEMENT_TYPES`, `LOAD_TYPES`, `SECTION_TYPES`) | New codes, elements and exporters can be added without changing the core. |

## Module list (Phase 1)

| Module | Contents |
|---|---|
| `rcstruct.units` | Dimension-checked units, `Quantity`, SI and Imperial display systems, formatting |
| `rcstruct.calc` | `CalcLine`, `Check`, `CalcTrace` (render to text / dict) |
| `rcstruct.materials` | `ConcreteMaterial`, `RebarMaterial`, ASTM and metric bar tables, standard grades (ASTM A615/A706, BS 4449/EN 10080, IS 1786) |
| `rcstruct.model.grid` | `GridSystem` (rotatable, auto labels), `Level`, `PlanPoint`, `LevelRef` |
| `rcstruct.model.sections` | Rectangular, circular, T, L, polygon sections and general polygon properties |
| `rcstruct.model.elements` | Column, Beam (incl. tie/grade/transfer roles), Slab (all slab types), Wall, Footing, Pile, PileCap, Raft, Stair, RetainingWall, WaterTank (pools/tanks), GenericElement (corbels, lift pits …) |
| `rcstruct.model.soil` | Borehole logs (SPT N, CPT qc, cu, φ, γ, groundwater), σ'v, automatic soil profile between boreholes |
| `rcstruct.model.loads` | Load categories, load cases, point/line/area/surface-pressure/temperature loads, combinations, pattern live-load layouts |
| `rcstruct.model.project` | `Project` root: info, code set, profiles, materials, sections, grids, levels, elements, loads, combinations, boreholes, validation |
| `rcstruct.codes` | Code module interface, `CodeRegistry`, `CodeProfile`, `CodeSet`, `CodeManager`; BS 8110 + BS 6399 loads, ACI 318-19, EN 1992-1-1, ASCE 7-22, EN 1990 |
| `rcstruct.modeller` | Modeller commands (placement, bulk placement, pile groups, copy, move, mirror, array, copy-to-levels, edit, rename, storey height, selection) |
| `rcstruct.io` | Save/load, version history, restore, autosave |
| `rcstruct.samples` | The sample 5-storey building on bored piles with basement wall and rooftop pool |
| `rcstruct.webapi` | JSON entry point used by the browser app (Pyodide runs the package in the browser) |
| `rcstruct.newproject` | New Project properties: validation, floor schedule, grid, project creation |
| `rcstruct.webbuild` | Builds the static site (`web/` + Python sources) for Cloudflare Pages or local use |
| `rcstruct.gui` | Desktop launcher: builds and serves the web app on 127.0.0.1:8765 |
| `rcstruct.viewer` | Resolves elements to 3D primitives for viewers |
| `rcstruct.cli` | `rcstruct codes | params | material | sample | info | combos | units | export-json` |

## Object model

```mermaid
classDiagram
  Project "1" *-- "1" CodeSet
  Project "1" *-- "*" CodeProfile
  Project "1" *-- "1" MaterialLibrary
  Project "1" *-- "*" GridSystem
  Project "1" *-- "*" Level
  Project "1" *-- "*" Section
  Project "1" *-- "*" Element
  Project "1" *-- "*" LoadCase
  Project "1" *-- "*" Load
  Project "1" *-- "*" LoadCombination
  Project "1" *-- "*" Borehole
  Element <|-- Column
  Element <|-- Beam
  Element <|-- Slab
  Element <|-- Wall
  Element <|-- Footing
  Element <|-- Pile
  Element <|-- PileCap
  Element <|-- Raft
  Element <|-- Stair
  Element <|-- RetainingWall
  Element <|-- WaterTank
  Element <|-- GenericElement
  Element --> PlanPoint : located by
  Element --> LevelRef : located by
  Element --> Section : section name
  Element --> ConcreteMaterial : concrete name
  Element --> RebarMaterial : rebar name
  Load --> LoadCase
  Load --> Element
  Borehole *-- SoilLayer
  CodeModule <|-- ConcreteCode
  CodeModule <|-- LoadCode
  CodeModule *-- CodeParameter
  CodeProfile --> CodeModule : overrides
```

Results (Phase 2) and reinforcement (Phase 6) attach to elements by id: `AnalysisResult(element, combination, station, N, Vy, Vz, T, My, Mz)` and `RebarSet(element, bars[], shape_code, mark)`. Results are stored in a SQLite side file next to the JSON project, so the model stays small and readable.

## Code-module interface

`ConcreteCode` (implemented: BS 8110, ACI 318-19, EN 1992-1-1):

| Method | Result symbols |
|---|---|
| `concrete_properties(fc)` | `Ec`, `fct`, `f_sb` (stress-block stress), `alpha_sb`, `beta_sb` (depth factor), `eps_cu` (+ `fcd`, `fcm`, `eps_ca_inf` for EC2) |
| `rebar_properties(fy, Es)` | `fy`, `fyd`, `Es`, `eps_y` |
| `concrete_grades()` / `exposure_classes()` | lists |
| `min_cover(element, exposure, bar_dia, …)` | `c_nom` |
| `min_clear_spacing(bar_dia, agg_size, element)` | `s_min` |
| `steel_limits(element, b, h, d, fc, fy, N)` | `As_min`, `As_max` |
| `development_length(bar_dia, fc, fy, …)` | `l_d` |
| `lap_length(bar_dia, fc, fy, …)` | `l_lap` |
| `crack_width_limit(exposure)` | (w_max or None, clause) |
| `pattern_loading_clause()` | text |
| `geometric_imperfection(height, n_members)` | `theta_i` |

`LoadCode` (implemented: BS 8110 Table 2.1 / BS 6399-1, ASCE 7-22, EN 1990):

| Method | Notes |
|---|---|
| `generate_combinations(cases, options)` | ULS, seismic, accidental, EQU, SLS characteristic/frequent/quasi-permanent, ASD service |
| `live_load_reduction(Lo, area, member, floors_supported, occupancy)` | ASCE 7 §4.7 or EN 1991-1-1 §6.3.1.2 |

Phase 3 adds member design methods (`flexure`, `shear`, `torsion`, `pm_interaction`, `punching`, `deflection`, `crack_width`) to `ConcreteCode`. Every one returns a `CalcTrace`, built on the same parameters.

## Phase plan (from the brief)

1. Core: **delivered in this PR**
2. Analysis: Rust FEM (frame + shell), soil springs, result visualisation, code-based wind/seismic load generators
3. Superstructure design: beams, columns, slabs, stairs, shear walls with calculation notes
4. Foundations: piles, pile caps, footings, rafts, geotechnical reports
5. Special structures: retaining walls, pools and water-retaining structures
6. Detailing: rebar engine, 3D rebar, clash detection, BBS
7. Drawings and BIM: 2D drawings, DXF (+ DWG via the free ODA File Converter) / PDF / IFC export
8. Documents: report templates, QTO, cost estimate (English only)
9. QA and release: verification manual, user manual, tutorials, installer, licensing
