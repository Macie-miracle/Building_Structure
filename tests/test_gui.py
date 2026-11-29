import json
import threading
import urllib.request

import pytest

from rcstruct import webbuild
from rcstruct.gui import server


@pytest.fixture
def app(tmp_path):
    site = webbuild.build(tmp_path / "site")
    httpd = server.make_server(0, site)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{httpd.server_address[1]}", site
    httpd.shutdown()


def get(url):
    with urllib.request.urlopen(url) as r:
        return r.status, r.headers, r.read()


def test_site_is_served(app):
    url, site = app
    st, hdr, body = get(url + "/")
    assert st == 200 and b"New Project" in body
    assert hdr["Server"].startswith("rcstruct/")
    assert get(url + "/vendor/three.module.min.js")[1]["Content-Type"].startswith("text/javascript")
    man = json.loads(get(url + "/py/manifest.json")[2])
    assert "rcstruct/webapi.py" in man["files"] and "rcstruct/newproject.py" in man["files"]
    assert not any("/gui/" in f for f in man["files"])
    for f in man["files"]:
        assert (site / "py" / f).exists()


def test_built_sources_run_the_web_api(app, monkeypatch):
    _, site = app
    import subprocess
    import sys
    code = ("from rcstruct.webapi import call; import json;"
            "print(json.loads(call('new_project_preview', json.dumps({'props': {'name': 'V'}})))['result']['valid'])")
    out = subprocess.run([sys.executable, "-I", "-c", f"import sys; sys.path.insert(0, {str(site / 'py')!r}); " + code],
                         capture_output=True, text=True, check=True)
    assert out.stdout.strip() == "True"
