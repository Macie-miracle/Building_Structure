"""Desktop launcher: ``python -m rcstruct gui`` (the Desktop icon).

Builds the web app from this checkout and serves it on
http://127.0.0.1:8765/, then opens it in the default browser. It is the same
app as the hosted site: the engine runs in the browser, and projects are
saved to GitHub or to the browser (Storage button). Standard library only.
"""

from __future__ import annotations

from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import os
from pathlib import Path
import socket
import sys
import tempfile
import threading
import webbrowser

from .. import __version__

PORT = 8765  # fixed so the browser keeps the same saved settings between runs


def site_dir() -> Path:
    from ..webbuild import build
    out = Path(os.environ.get("RCSTRUCT_SITE") or Path(tempfile.gettempdir()) / "building-structure-site")
    return build(out)


class Handler(SimpleHTTPRequestHandler):
    server_version = f"rcstruct/{__version__}"
    extensions_map = {**SimpleHTTPRequestHandler.extensions_map, ".js": "text/javascript",
                      ".mjs": "text/javascript", ".wasm": "application/wasm", ".json": "application/json"}

    def log_message(self, fmt, *args):  # keep the console quiet
        pass

    def end_headers(self):
        self.send_header("Cache-Control", "no-store")
        super().end_headers()


def make_server(port: int, directory: Path) -> ThreadingHTTPServer:
    return ThreadingHTTPServer(("127.0.0.1", port), partial(Handler, directory=str(directory)))


def _port_free(port: int) -> bool:
    with socket.socket() as s:
        try:
            s.bind(("127.0.0.1", port))
            return True
        except OSError:
            return False


def _already_running(port: int) -> bool:
    import urllib.request
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/", timeout=1) as r:
            return r.headers.get("Server", "").startswith("rcstruct/")
    except OSError:
        return False


def run(open_browser: bool = True, port: int | None = None) -> None:
    port = port or PORT
    url = f"http://127.0.0.1:{port}/"
    if _already_running(port):
        # a second click on the Desktop icon just brings up the running app
        if open_browser:
            webbrowser.open(url)
        return
    if not _port_free(port):
        raise SystemExit(f"Port {port} is in use by another program.")
    httpd = make_server(port, site_dir())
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
