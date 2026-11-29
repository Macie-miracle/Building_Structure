"""Build the static web app: ``python -m rcstruct.webbuild [out_dir]``.

Copies ``web/`` and the ``rcstruct`` Python sources (which the browser runs
with Pyodide) into one folder that any static host can serve.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import shutil

from . import __version__

PKG = Path(__file__).resolve().parent
ROOT = PKG.parent
WEB = ROOT / "web"


def build(out: Path, pyodide_dir: Path | None = None) -> Path:
    out = Path(out)
    if out.exists():
        shutil.rmtree(out)
    shutil.copytree(WEB, out)
    files = []
    for src in sorted(PKG.rglob("*.py")):
        rel = src.relative_to(ROOT)
        if "gui" in rel.parts or "__pycache__" in rel.parts:
            continue  # the desktop launcher is not needed in the browser
        dst = out / "py" / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dst)
        files.append(rel.as_posix())
    stamp = f"{__version__}-{sum(int((out / 'py' / f).stat().st_size) for f in files)}"
    (out / "py" / "manifest.json").write_text(json.dumps({"version": stamp, "files": files}, indent=1))
    if pyodide_dir:  # serve Pyodide locally instead of from the CDN
        shutil.copytree(pyodide_dir, out / "pyodide")
        cfg = (out / "config.js").read_text()
        cfg = cfg.replace('"https://cdn.jsdelivr.net/pyodide/v0.26.4/full/"', '"pyodide/"')
        (out / "config.js").write_text(cfg)
    return out


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("out", nargs="?", default=str(ROOT / "site"))
    ap.add_argument("--pyodide-dir", help="folder with a downloaded Pyodide release to serve locally")
    a = ap.parse_args(argv)
    out = build(Path(a.out), Path(a.pyodide_dir) if a.pyodide_dir else None)
    print(f"Built {out}")


if __name__ == "__main__":
    main()
