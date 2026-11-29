# Web app

Building Structure runs in a web browser with nothing to install. The calculation engine is the same
`rcstruct` Python package as the command line tools. The browser runs it with
[Pyodide](https://pyodide.org) (Python compiled to WebAssembly), so every result and calculation trace
matches the desktop and CLI exactly.

## Where projects are saved

Use the **Storage** button in the header.

* **GitHub repository (recommended).** Each project is one `.rcs.json` file in a folder of a repository,
  by default `projects/` in `Macie-miracle/Building_Structure` on `main`. Every Save is a commit, so the
  repository keeps the full history of every project.
* **This browser only.** Projects are kept in the browser's local storage. Use *Download current* to
  keep a copy.

### Creating the GitHub access token (once per browser)

1. Open <https://github.com/settings/personal-access-tokens/new>.
2. Name it "Building Structure", set an expiry, and under *Repository access* choose
   **Only select repositories** and pick `Building_Structure`.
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

## Hosting on Cloudflare Pages

The site is static. Cloudflare builds it from this repository on every push.

1. Sign in at <https://dash.cloudflare.com> (a free account is enough).
2. Go to **Workers & Pages → Create → Pages → Connect to Git**, authorise GitHub, and pick
   `Building_Structure`.
3. Build settings:
   * Production branch: `main`
   * Framework preset: None
   * Build command: `python3 scripts/build_web.py`
   * Build output directory: `site`
4. Under **Settings → Build → Build watch paths**, exclude `projects/*` so that saving a project
   doesn't trigger a new deployment.
5. Save and deploy. The app is then at `https://<project-name>.pages.dev`.

Optionally protect the site with **Cloudflare Zero Trust → Access** (free for up to 50 users) so only
your email address can open it. Projects stay private either way, because they live in the private
repository and need your token.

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
