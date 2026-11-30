# Building Structure

Software for the analysis, design, 3D modelling, drawing production and documentation of reinforced
concrete structures, built in phases. Phase 1 (core) is done: data model, units, Code Manager, grid
modeller, materials, soil input, loads and load combinations. It also has a browser app with a
**New Project** tab.

## Run the software

| Where | How |
|---|---|
| Any computer | Open **https://macie-miracle.github.io/Building_Structure/** in Chrome or Edge. Nothing to install. |
| Your Windows PC | Double-click the **Building Structure** icon on the Desktop (set up by `scripts/install_windows.ps1`). |
| From source | `python scripts/build_web.py` then `python -m http.server -d site 8000`, or `python -m rcstruct gui` |

Projects are saved as `.rcs.json` files in a private GitHub repository (by default
`Building_Structure_Projects`, folder `projects/`) or in the browser. Click **Storage** in the app to
connect. The [web app guide](docs/web-app.md) explains the access token and hosting.

| | |
|---|---|
| Codes | BS 8110 + BS 6399 loads (default), ACI 318-19, EN 1992-1-1 (+ National Annex profiles), ASCE 7-22, EN 1990 |
| Elements | columns, beams (incl. tie/transfer), slabs (all types), walls, footings, piles, pile caps, rafts, stairs, retaining walls, pools/tanks, corbels & misc. |
| Units | SI and Imperial, switchable at any time (model stored in SI) |
| Traceability | every computed value carries its formula, substituted numbers and clause |
| File | documented JSON project file with version history |

## Folder layout

| Folder | Contents |
|---|---|
| `rcstruct/` | The calculation engine (Python, standard library only). It runs in the browser and on the command line. |
| `rcstruct/codes/` | Design code modules (BS 8110, EC2, ACI 318, loads codes) with clause references |
| `rcstruct/model/` | Project data model: grid, levels, sections, elements, loads, soil |
| `rcstruct/io/` | Project file format (`.rcs.json`) |
| `rcstruct/gui/` | Desktop launcher: serves the web app on your computer |
| `web/` | The browser app: page, styles, script, icon, three.js for the 3D view |
| `scripts/` | `build_web.py` (builds the site into `site/`) and `install_windows.ps1` (Desktop icon) |
| `tests/` | Verification and unit tests (`python -m pytest`) |
| `docs/` | Guides and design notes (see below) |
| `examples/` | Python example: the sample 5-storey building |
| `.github/workflows/` | `pages.yml` publishes the web app to GitHub Pages on every push to `main` |

## Command line

```bash
pip install -e ".[test]"
python -m pytest                                   # verification & unit tests
rcstruct material EN1992-1-1 --fc 30 --fy 500      # traced material properties
rcstruct sample building.rcs.json --code BS        # sample 5-storey building on bored piles
rcstruct info building.rcs.json
```

## Documentation

* [Web app guide](docs/web-app.md): running, storage, New Project, frame generator, Loads, 3D diagrams, 2D Detail, hosting
* [User guide (Phase 1)](docs/user-guide-phase1.md): command line and Python API
* [Architecture](docs/architecture.md)
* [Assumptions & open questions](docs/assumptions.md)
* [Verification](docs/verification-phase1.md)

> **Disclaimer:** results produced by this software must be checked and approved by a qualified,
> licensed structural engineer.
