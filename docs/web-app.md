# Web app

Building Structure runs in a web browser with nothing to install. The calculation engine is the same
`rcstruct` Python package as the command line tools. The browser runs it with
[Pyodide](https://pyodide.org) (Python compiled to WebAssembly), so every result and calculation trace
matches the desktop and CLI exactly.

## Opening the app

* Online: **https://macie-miracle.github.io/Building_Structure/** (Chrome or Edge recommended).
* On Windows: the **Building Structure** icon on the Desktop.

The first visit takes about 20 seconds while the engine loads. After that the browser caches it.

## Where projects are saved

Use the **Storage** button in the header.

* **GitHub repository (recommended).** Each project is one `.rcs.json` file in a folder of a repository,
  by default `projects/` in the private repository `Macie-miracle/Building_Structure_Projects` on `main`
  (the app's own repository is public, so projects are kept in a separate private one). Every Save is a commit, so the
  repository keeps the full history of every project.
* **This browser only.** Projects are kept in the browser's local storage. Use *Download current* to
  keep a copy.

### Creating the GitHub access token (once per browser)

1. Open <https://github.com/settings/personal-access-tokens/new>.
2. Name it "Building Structure", set an expiry, and under *Repository access* choose
   **Only select repositories** and pick `Building_Structure_Projects`.
3. Under *Permissions → Repository permissions* set **Contents** to **Read and write**.
4. Generate the token, copy it, and paste it into **Storage → Access token**. Click Save. The app
   checks that the token can write to the repository.

The token is stored only in that browser (local storage) and is sent only to `api.github.com`.
Anyone with access to the browser profile can use it, so don't save it on a shared computer.

## New Project tab

The Project Properties table defines the building's floors and structural grid:

| Section | What it does |
|---|---|
| Project information | Name (required), number, location, building type, description |
| Design code, units and reference level | BS 8110 by default; length unit m, mm or ft, shown beside every length; ground-floor elevation (default 0.00) |
| Floor configuration | Above-ground floors count the ground floor (2 = Ground Floor + First Floor); basements are counted separately |
| Floor schedule | One row per floor. Rename floors or override a height and the elevations above (or below, for basements) recalculate |
| Structural grid | Spans and typical span in X and Y. Grid lines = spans + 1 |
| Custom span lengths | Uniform or Custom per axis. Custom shows one length per span, labelled by its grid lines (A–B, B–C…) |
| Grid labels and origin | Letters along X, numbers along Y, origin (0, 0) by default. Labels are comma-separated |

The plan preview shows grid labels, each span and the overall dimensions (the sum of the spans). The
elevation preview shows floor names, level elevations and the roof. Both update as you type. Invalid
entries are explained beside the field, and **Create Project** saves the project, generates the levels
and grid lines, and opens it in the Workspace.

Example: 2 above-ground floors, 0 basements and 3.5 m heights give Ground Floor 0.00 m, First Floor
+3.50 m and Roof +7.00 m. 3 X spans of 4 m and 2 Y spans of 5 m give a 12 m × 10 m grid with 4 grid
lines along X and 3 along Y.

## Loads & combinations tab

1. Pick the design code with the buttons at the top: **BS 8110** (loads to BS 6399, combinations to
   BS 8110-1 Table 2.1), **Eurocode 2** (EN 1991-1-1 loads, EN 1990 combinations) or **ACI 318-19**
   (ASCE 7-22 loads and combinations). The concrete unit weight, partition allowance and imposed loads
   change to that code's values.
2. Enter the slab thickness, finishes, services and partitions, and optionally a design wind pressure
   q with a net pressure coefficient Cp (0 = no wind).
3. Choose the use of each level (residential, office, shop, roof). The imposed load qk and its code
   reference fill in, and you can overwrite qk.
4. Click **Apply loads and generate combinations**. This sets the project's design code and creates the
   load cases DL (slab self-weight), SDL (finishes and services), LL (floor imposed and partitions),
   LR (roof imposed) and WX/WY (wind). It applies area loads on every level, applies wind forces at
   each level and generates the code's combinations. Then click **Save**.

**Load calculation notes** below the tables show every step with its formula, numbers and clause:
- load factors
- dead and imposed loads per m²
- loads per level and the total factored load
- wind forces
- BS 8110 notional horizontal loads or the EC2 imperfection forces
- every combination

The wind force is simplified (F = q·Cp,net·B·h at the plan centre); the full wind calculation to
BS 6399-2, EN 1991-1-4 or ASCE 7 is planned for a later phase.

## Generating the structure (Workspace tab)

A new project has only a grid and levels. **Structural elements: generate frame** on the Workspace tab
places a regular RC frame:
- a column at every grid intersection, from the footing up to the top level
- a beam on every grid line and a slab panel in every bay, on each level above the lowest one
- a square pad footing under every column (optional ground beams at the lowest level)

Enter the column and beam sizes, slab thickness, footing size, thickness and depth, and the concrete,
reinforcement and exposure. Click **Generate frame** (regenerating replaces only the generated elements),
then apply loads on the Loads tab and **Save**. The sample building on the Projects tab already has
elements and loads, so it shows every view straight away.

## 3D model tab

- **View**: *Solid* (members with their real thickness), *Transparent*, *Wireframe* or *Centre lines*.
  **Show up to level** hides the levels above.
- **Diagram** and **Load case / combination**: *Applied loads* (slab pressures, beam loads and point
  loads), *Axial force N*, *Shear force V*, *Bending moment M*, *Deflection*, *Support reactions* and
  *Torsion* (not computed yet, so it shows zero). The default result is the governing gravity ULS
  combination. **Scale** stretches the diagrams and **Values** shows the peak values.
- In Solid view the members fade while a force diagram is shown, so the diagram stays visible.
- Click a member to select it; the 2D Detail tab then shows that member.

The forces come from a simplified analysis, not a finite-element model: slab loads go to the beams by
45° yield lines, each beam line is a continuous beam on pinned supports, column axial loads add up
from the top down with self-weight, and wind is shared by the portal method. Use it for preliminary
design and check the governing members independently.

## 2D Detail tab

A white A3 drawing sheet for the selected beam, column, slab panel or pad footing, designed to the
project's code (BS 8110, EC2 or ACI 318) from the ULS envelope of the analysis:
- **Beam**: elevation with supports, bottom bars, top support bars, hanger bars, link zones, section
  marks and dimensions; sections A-A, B-B and C-C with the slab flange.
- **Column**: elevation with laps, floor beam and footing or floor below; typical section.
- **Slab**: plan with bottom bars in both directions and top edge bars; edge section at the beam.
- **Footing**: plan and section with the bottom mat and the column starter bars.
- On every sheet: bar shapes and hook details (bend radius, 90° anchorage, 135° link hooks), the bar
  bending schedule to BS 8666:2005 (shape codes 00, 11, 21, 51 and their length formulas), the design
  check summary, notes and a title block.

Below the sheet are the design calculation (formulas with clause numbers) and the table of checks.
A failed check shows in red on the page and as CHECK FAILED in the title block.
**Print / PDF** prints only the sheet (choose A3 landscape, or Save as PDF). **Download DXF** writes an
AutoCAD R12 DXF in sheet millimetres with layers (CONC, REBAR, LINK, DIM, TEXT, …), and **Download SVG**
saves the drawing as a vector image.

## Piles tab

Designs a pile group and an RC pile cap for one column at the lowest level, and draws an A1 sheet.

1. **Column, Foundation ID and standards.** Pick the column and give the foundation an ID (PF1, PF2,
   …). Typing an existing ID reloads its saved revision. Choose the standard for geotechnical
   resistance (BS 8004:1986 global factor, BS 8004:2015 / UK National Annex, EN 1997-1, AASHTO LRFD,
   or Other / Custom), structural pile design and cap design from the searchable lists. Edition, part,
   national annex and amendments are recorded on the drawing and the calculation note. A custom
   standard runs the nearest built-in method and is marked for manual verification.
2. **Soil profile.** Edit the layer table (name, type, thickness, γ, γsat, cu, φ′, SPT N, rock qu,
   negative skin friction). Add, split, reorder or delete layers; the section beside it redraws as you
   type. Set ground level, groundwater depth and investigation depth. A blank cu or φ′ is estimated
   from SPT N and flagged.
3. **Pile and constraints.** Material, installation and shape are chosen separately. Only the
   dimensions for the chosen shape are shown: circular (D), square (side), rectangular (w, d,
   orientation), hollow / spun (OD, wall, toe) or steel / custom (catalogue or your own properties).
   List the sizes to try, then the length range, number of piles, cap footprint, settlement and
   lateral deflection limits, spacing, edge distance, cap level, materials, covers, embedment and
   permitted bar sizes.
4. **Loads.** The combinations come from the frame analysis (all forces in a combination act
   together, at the cap top). Add extra N, H, M or torsion to any combination, or your own ULS
   (factored) or SLS (service) rows. When the model has no SLS combinations, service combinations
   are derived from the ULS ones with all factors set to 1.0.
5. **Layout.** Automatic compares 1 to 16 piles for each size and picks the lowest concrete volume
   that passes. Manual uses your count, rows, spacing and rotation, or exact x, y positions.

**Design piles and cap** shows the status (PASS, FAIL or INCOMPLETE), the comparison table (pick a row
to use that option), the pile-head reactions for every combination, all checks, the A1 sheet and the
calculation note (design basis, soil, combinations, single-pile resistance, group reactions, pile
and cap checks, reinforcement, connection, then missing inputs and items to verify). Changing any
input after a design shows **Recalculation required** and greys the sheet until you design again.

**Save revision and add to model** stores the inputs as a numbered revision in the project, replaces
the pad footing under that column with the cap and piles, and starts the column at the cap top.
Save the project afterwards. The 3D model shows the piles; **Show piles** hides them in 3D only
(drawings and quantities are not affected), and piles that do not reach a cap are shown in red.

The A1 sheet holds the setting-out plan (grids, pile IDs, spacing, edge and overall dimensions,
section cuts), section A-A through a pile row with soil layers, groundwater and the cap, cut-off and
toe levels, the cap reinforcement plan and section B-B with the pile heads, one cage detail per group
of identical piles (longitudinal view with tie zones, laps and cross-sections at the head and in the
shaft, listing the piles it applies to), the enlarged pile-to-cap connection, the pile schedule and
the bar bending schedule. Bar marks are the same on the drawings and in the schedule. Print it on
A1 landscape, or download DXF or SVG.

## Hosting on GitHub Pages

The site is static. `.github/workflows/pages.yml` tests, builds and publishes it on every push to `main`
(saving a project, which only changes `projects/`, doesn't redeploy).

1. GitHub Pages needs a **public** repository on the free plan, so `Building_Structure` is public and
   projects live in the private `Building_Structure_Projects` repository. Create that repository once
   (private, with a README so it has a `main` branch).
2. In the repository go to **Settings → Pages → Build and deployment** and set **Source** to
   **GitHub Actions** (one time).
3. Run the workflow: **Actions → Deploy web app to GitHub Pages → Run workflow** (or push to `main`).
4. The app is then at **https://macie-miracle.github.io/Building_Structure/**.

If the repository is public, anything saved in its `projects/` folder is public too. To keep projects
private, create a separate private repository (for example `Building_Structure_Projects`), give the
access token access to that repository, and enter it under **Storage → Repository**.

The same `site/` folder also works on any other static host, such as Cloudflare Pages (build command
`python3 scripts/build_web.py`, output directory `site`).

## Building locally

```bash
python scripts/build_web.py          # writes ./site
python -m http.server -d site 8000   # then open http://localhost:8000
```

The Desktop icon (`python -m rcstruct gui`) does the same: it builds the site from the installed
checkout and serves it at <http://127.0.0.1:8765/>. It needs an internet connection to load Pyodide
and to reach GitHub. `--pyodide-dir` serves a downloaded Pyodide release instead of the CDN.

Projects from the earlier desktop version (in `Documents\Building Structure Projects`) can be
brought in with **Projects → Import .rcs.json**.
