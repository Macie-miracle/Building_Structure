import json
import threading
import urllib.request
from http.server import ThreadingHTTPServer

import pytest

from rcstruct.gui import server


@pytest.fixture
def app(tmp_path, monkeypatch):
    monkeypatch.setenv("RCSTRUCT_PROJECTS", str(tmp_path))
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{httpd.server_address[1]}"
    httpd.shutdown()


def call(url, body=None):
    req = urllib.request.Request(url, data=json.dumps(body).encode() if body is not None else None,
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req) as r:
        return r.status, r.read()


def test_pages_and_api(app, tmp_path):
    assert call(app + "/")[0] == 200
    assert call(app + "/vendor/three.module.min.js")[0] == 200
    codes = json.loads(call(app + "/api/codes")[1])
    assert "BS8110" in codes["grades"]
    summary = json.loads(call(app + "/api/sample", {"code": "BS"})[1])
    assert summary["elements"]["column"] == 120 and summary["issues"] == []
    assert len(summary["geometry"]["elements"]) == 515
    assert (tmp_path / summary["name"]).exists()
    listed = json.loads(call(app + "/api/projects")[1])
    assert listed[0]["name"] == summary["name"]
    imp = json.loads(call(app + "/api/units", {"name": summary["name"], "system": "Imperial"})[1])
    assert imp["units"] == "Imperial" and "ft" in imp["levels"][1]["elevation"]
    mat = json.loads(call(app + "/api/material", {"code": "EN1992-1-1", "fc": 30, "fy": 500})[1])
    assert any("fcd" in ln for ln in mat[0]["lines"])
    det = json.loads(call(app + "/api/detailing", {"code": "BS8110", "element": "beam", "exposure": "mild",
                                                     "fc": 35, "fy": 500, "bar": 16})[1])
    assert det[0]["lines"][-1].startswith("c_nom")


def test_bad_request_returns_error(app):
    with pytest.raises(urllib.error.HTTPError) as e:
        call(app + "/api/material", {"code": "NOPE", "fc": 30})
    assert e.value.code == 400


def test_project_names_are_sanitised():
    assert server._safe_name("../../evil") == "evil.rcs.json"
