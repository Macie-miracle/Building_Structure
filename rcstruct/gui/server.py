"""Local app server: ``python -m rcstruct gui`` (or ``rcstruct-gui``).

Serves a single-page app on 127.0.0.1 and opens it in the default browser.
Standard library only. Projects are stored in
``~/Documents/Building Structure Projects`` (override with RCSTRUCT_PROJECTS).
"""

from __future__ import annotations

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import re
import socket
import sys
import threading
import webbrowser
from urllib.parse import parse_qs, urlparse

from .. import DISCLAIMER, __version__, units as U
from ..codes import default_registry
from ..io import load, save
from ..viewer import geometry

STATIC = Path(__file__).with_name("static")


def projects_dir() -> Path:
    d = Path(os.environ.get("RCSTRUCT_PROJECTS") or Path.home() / "Documents" / "Building Structure Projects")
    d.mkdir(parents=True, exist_ok=True)
    return d


def _safe_name(name: str) -> str:
    name = re.sub(r"[^A-Za-z0-9 _.-]", "", name).strip().lstrip(".") or "project"
    return name if name.endswith(".rcs.json") else name + ".rcs.json"


def _trace(t, system: str) -> dict:
    return {"title": t.title, "code": t.code_id, "lines": [ln.render(system) for ln in t.lines],
            "checks": [c.render(system) for c in t.checks], "passed": t.passed}


def _summary(p, name: str) -> dict:
    from collections import Counter
    issues = p.validate()
    return {
        "name": name,
        "info": dict(p.info.__dict__),
        "units": p.unit_system,
        "codes": p.code_set.to_dict(),
        "levels": [{"name": lv.name, "elevation": U.fmt(lv.elevation, "length", p.unit_system)}
                   for lv in p.levels.values()],
        "elements": dict(Counter(e.kind for e in p.elements.values())),
        "load_cases": [{"name": c.name, "category": c.category.value, "description": c.description}
                       for c in p.load_cases.values()],
        "combinations": [{"name": c.name, "limit_state": c.limit_state.value, "clause": c.clause,
                          "text": c.describe()} for c in p.combinations],
        "issues": [{"severity": i.severity, "element": i.element, "message": i.message} for i in issues],
        "geometry": geometry(p),
    }


class Handler(BaseHTTPRequestHandler):
    server_version = f"rcstruct/{__version__}"

    def log_message(self, fmt, *args):  # keep the console quiet
        pass

    # -- helpers --------------------------------------------------------------
    def _send(self, code: int, body: bytes, ctype: str) -> None:
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _json(self, obj, code: int = 200) -> None:
        self._send(code, json.dumps(obj).encode(), "application/json")

    def _body(self) -> dict:
        n = int(self.headers.get("Content-Length") or 0)
        return json.loads(self.rfile.read(n) or b"{}")

    # -- routes ---------------------------------------------------------------
    def do_GET(self):  # noqa: N802
        url = urlparse(self.path)
        q = {k: v[0] for k, v in parse_qs(url.query).items()}
        try:
            if url.path in ("/", "/index.html"):
                return self._send(200, (STATIC / "index.html").read_bytes(), "text/html; charset=utf-8")
            if url.path == "/icon.svg":
                return self._send(200, (STATIC / "icon.svg").read_bytes(), "image/svg+xml")
            if url.path in ("/vendor/three.module.min.js", "/vendor/OrbitControls.js"):
                return self._send(200, (STATIC / url.path.lstrip("/")).read_bytes(), "text/javascript")
            if url.path == "/api/info":
                return self._json({"version": __version__, "disclaimer": DISCLAIMER,
                                   "projects_dir": str(projects_dir())})
            if url.path == "/api/codes":
                reg = default_registry()
                cat = reg.catalogue()
                grades = {cid: [g for g, _ in reg.get(cid).concrete_grades()]
                          for cid in reg.available("concrete")}
                expo = {cid: reg.get(cid).exposure_classes() for cid in reg.available("concrete")}
                return self._json({"catalogue": cat, "grades": grades, "exposures": expo})
            if url.path == "/api/projects":
                files = sorted(projects_dir().glob("*.rcs.json"), key=lambda f: f.stat().st_mtime, reverse=True)
                return self._json([{"name": f.name, "modified": f.stat().st_mtime} for f in files])
            if url.path == "/api/project":
                name = _safe_name(q.get("name", ""))
                return self._json(_summary(load(projects_dir() / name), name))
            return self._json({"error": "not found"}, 404)
        except Exception as exc:  # report errors to the page
            return self._json({"error": f"{type(exc).__name__}: {exc}"}, 400)

    def do_POST(self):  # noqa: N802
        url = urlparse(self.path)
        try:
            d = self._body()
            system = d.get("units", "SI")
            if url.path == "/api/material":
                code = default_registry().get(d["code"])
                out = [_trace(code.concrete_properties(U.to_si(float(d["fc"]), "MPa")), system)]
                if d.get("fy"):
                    out.append(_trace(code.rebar_properties(U.to_si(float(d["fy"]), "MPa")), system))
                return self._json(out)
            if url.path == "/api/detailing":
                code = default_registry().get(d["code"])
                fc, fy = U.to_si(float(d["fc"]), "MPa"), U.to_si(float(d["fy"]), "MPa")
                bar = float(d["bar"]) / 1000
                kw = {"fck": fc, "fcu": fc}
                out = [_trace(code.min_cover(d["element"], d["exposure"], bar, **kw), system),
                       _trace(code.min_clear_spacing(bar), system),
                       _trace(code.development_length(bar, fc, fy), system),
                       _trace(code.lap_length(bar, fc, fy), system)]
                return self._json(out)
            if url.path == "/api/sample":
                from ..samples import build_sample_project
                p = build_sample_project(d.get("code", "BS"))
                name = _safe_name(d.get("name") or f"Sample 5-storey ({d.get('code', 'BS')})")
                save(p, projects_dir() / name)
                return self._json(_summary(p, name))
            if url.path == "/api/units":
                name = _safe_name(d["name"])
                p = load(projects_dir() / name)
                p.unit_system = d["system"]
                save(p, projects_dir() / name)
                return self._json(_summary(p, name))
            if url.path == "/api/regenerate":
                name = _safe_name(d["name"])
                p = load(projects_dir() / name)
                p.generate_combinations()
                save(p, projects_dir() / name)
                return self._json(_summary(p, name))
            if url.path == "/api/open-folder":
                folder = projects_dir()
                if sys.platform.startswith("win"):
                    os.startfile(folder)  # type: ignore[attr-defined]
                elif sys.platform == "darwin":
                    os.system(f'open "{folder}"')
                else:
                    os.system(f'xdg-open "{folder}" >/dev/null 2>&1 &')
                return self._json({"ok": True})
            if url.path == "/api/quit":
                self._json({"ok": True})
                threading.Thread(target=self.server.shutdown, daemon=True).start()
                return None
            return self._json({"error": "not found"}, 404)
        except Exception as exc:
            return self._json({"error": f"{type(exc).__name__}: {exc}"}, 400)


def _free_port(preferred: int = 8765) -> int:
    for port in (preferred, 0):
        with socket.socket() as s:
            try:
                s.bind(("127.0.0.1", port))
                return s.getsockname()[1]
            except OSError:
                continue
    raise RuntimeError("no free port")


def _already_running(port: int) -> bool:
    import urllib.request
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/info", timeout=1) as r:
            return b"disclaimer" in r.read()
    except OSError:
        return False


def run(open_browser: bool = True, port: int | None = None) -> None:
    if port is None and _already_running(8765):
        # a second click on the Desktop icon just brings up the running app
        if open_browser:
            webbrowser.open("http://127.0.0.1:8765/")
        return
    port = port or _free_port()
    httpd = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    url = f"http://127.0.0.1:{port}/"
    if sys.stdout is not None:  # pythonw (Desktop icon) has no console
        print(f"Building Structure {__version__} running at {url}  (press Ctrl+C to stop)")
    if open_browser:
        threading.Timer(0.5, lambda: webbrowser.open(url)).start()
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        httpd.server_close()


def main() -> None:
    run(open_browser="--no-browser" not in sys.argv)


if __name__ == "__main__":
    main()
