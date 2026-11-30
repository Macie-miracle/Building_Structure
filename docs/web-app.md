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
