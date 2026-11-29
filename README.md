# Building_Structure

Software for the analysis, design, 3D modelling, drawing production and documentation of reinforced
concrete structures, built in phases. **Phase 1 (core) is in this repository:** data model, units, Code
Manager, grid modeller, materials, soil input, loads and load combinations.

| | |
|---|---|
| Codes (Phase 1) | BS 8110 + BS 6399 loads, ACI 318-19, EN 1992-1-1 (+ National Annex profiles), ASCE 7-22, EN 1990 |
| Elements | columns, beams (incl. tie/transfer), slabs (all types), walls, footings, piles, pile caps, rafts, stairs, retaining walls, pools/tanks, corbels & misc. |
| Units | SI and Imperial, switchable at any time (model stored in SI) |
| Traceability | every computed value carries its formula, substituted numbers and clause |
| File | documented JSON project file with version history and autosave |

```bash
pip install -e ".[test]"
python -m pytest                                   # 113 verification & unit tests
rcstruct material EN1992-1-1 --fc 30 --fy 500      # traced material properties
rcstruct sample building.rcs.json --code BS        # sample 5-storey building on bored piles
rcstruct info building.rcs.json
```

### Windows: Desktop icon

```powershell
powershell -ExecutionPolicy Bypass -File scripts\install_windows.ps1
```

This installs Python 3.12 with winget if needed, installs the app for your user, and creates a **Building Structure**
icon on the Desktop. The icon opens the app in your browser. It works offline, and projects are saved in
`Documents\Building Structure Projects`. On any OS you can also run `python -m rcstruct gui`.

Documentation:
[architecture](docs/architecture.md) ·
[assumptions & open questions](docs/assumptions.md) ·
[user guide](docs/user-guide-phase1.md) ·
[verification](docs/verification-phase1.md)

> **Disclaimer:** results produced by this software must be checked and approved by a qualified,
> licensed structural engineer.
