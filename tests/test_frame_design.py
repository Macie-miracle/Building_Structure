import json
import math

import pytest

from rcstruct import diagrams, drawing, framegen, loadsetup, rcdesign, webapi
from rcstruct.analysis import Analysis, continuous_beam
from rcstruct.newproject import create_project

CODES = ("BS8110", "EN1992-1-1", "ACI318-19")


def frame_project(code="BS8110", **frame):
    p, _ = create_project({"name": "Villa", "building_type": "Villa", "code": code})
    framegen.generate(p, frame)
    loadsetup.apply(p, loadsetup.defaults(p, code)["props"] | {"wind_q": 0.7})
    return p


def test_continuous_beam_closed_form():
    EI = 30e9 * 0.25 * 0.5 ** 3 / 12
    (s,) = continuous_beam([5.0], [10e3], [10e3], EI)
    assert max(s["M"]) == pytest.approx(10e3 * 25 / 8)
    assert max(s["d"]) == pytest.approx(5 * 10e3 * 5 ** 4 / (384 * EI), rel=0.01)
    a, b = continuous_beam([4.0, 4.0], [10e3] * 2, [10e3] * 2, EI)
    assert a["M"][-1] == pytest.approx(-10e3 * 16 / 8)  # −wL²/8 over the middle support
    assert a["R"][0] == pytest.approx(3 / 8 * 10e3 * 4)


def test_frame_generation_counts_and_regeneration():
    p = frame_project()
    n = {k: len(p.by_kind(k)) for k in ("column", "beam", "slab", "footing")}
    assert n == {"column": 24, "beam": 34, "slab": 12, "footing": 12}
    framegen.generate(p, {"ground_beams": True})
    assert len(p.by_kind("beam")) == 51 and len(p.by_kind("column")) == 24


def test_vertical_equilibrium_of_live_load():
    p = frame_project()
    a = Analysis(p)
    r = a.result("LL")
    base = list(p.levels)[0]  # ground-bearing slab: carried by the ground, not the frame
    qk = sum(ld.pressure * 120 for ld in p.loads if ld.case == "LL" and ld.level != base)  # 12 m × 10 m plan
    assert qk > 0
    assert sum(v[2] for v in r.reactions.values()) == pytest.approx(qk, rel=1e-6)


def test_diagrams_default_to_gravity_uls():
    p = frame_project()
    d = diagrams.diagrams(p)
    assert d["result"] in d["combinations"]
    assert d["max"]["M"] > 0 and d["max"]["N"] > 0 and d["reactions"]
    json.dumps(d)


@pytest.mark.parametrize("code", CODES)
def test_every_element_is_designed_and_drawn(code):
    p = frame_project(code)
    a = Analysis(p)
    kinds = set()
    for e in rcdesign.elements(p):
        d = rcdesign.design(p, e["id"], a)
        kinds.add(d["kind"])
        assert d["schedule"], e
        for row in d["schedule"]:
            assert row["length"] > 0 and row["mass"] > 0 and row["shape"] in ("00", "11", "21", "51")
        if d["kind"] in ("beam", "column", "footing"):
            assert d["status"] == "OK", [c for c in d["checks"] if not c["ok"]]
    assert kinds == {"beam", "column", "slab", "footing"}
    sheet = drawing.detail_sheet(rcdesign.design(p, p.by_kind("beam")[0].id, a))
    assert sheet.svg().startswith("<svg") and "BAR BENDING SCHEDULE" in sheet.svg()


def test_bs8110_beam_flexure_matches_hand_calculation():
    p = frame_project()
    ctx = rcdesign.Ctx(p, p.by_kind("beam")[0])
    As, As2, _ = rcdesign.flexure(ctx, 100e3, 0.25, 0.4, 0.05)
    K = 100e3 / (0.25 * 0.4 ** 2 * 30e6)
    z = min(0.4 * (0.5 + math.sqrt(0.25 - K / 0.9)), 0.95 * 0.4)
    assert As == pytest.approx(100e3 / (500e6 / 1.05 * z)) and As2 == 0


def test_bs8666_shape_lengths():
    p = frame_project()
    ctx = rcdesign.Ctx(p, p.by_kind("beam")[0])
    s = rcdesign.Schedule(ctx, "B1")
    bar = next(b for b in ctx.main if round(b.diameter * 1000) == 16)
    s.add(bar, 2, "11", {"A": 1.0, "B": 0.3}, "L-bar")
    assert s.rows[0]["length"] == 1275  # 1000 + 300 − 0.5·32 − 16 = 1268 → 1275
    assert s.rows[0]["r"] == 32


def test_dxf_is_valid_r12():
    p = frame_project()
    d = rcdesign.design(p, p.by_kind("column")[0].id)
    txt = drawing.detail_sheet(d).dxf()
    assert txt.startswith("0\nSECTION\n2\nHEADER") and txt.rstrip().endswith("EOF")
    assert "%%c" in txt and "LINE" in txt and "TEXT" in txt
    txt.encode("ascii")


def test_webapi_detail_round_trip():
    pd = frame_project().to_dict()
    els = json.loads(webapi.call("detail_elements", json.dumps({"project": pd})))["result"]
    slab = next(e for e in els if e["kind"] == "slab")
    r = json.loads(webapi.call("detail", json.dumps({"project": pd, "element": slab["id"]})))
    assert "result" in r and r["result"]["svg"].startswith("<svg")
    r = json.loads(webapi.call("detail_dxf", json.dumps({"project": pd, "element": slab["id"]})))
    assert r["result"]["name"].endswith(".dxf")


def test_design_needs_loads():
    p, _ = create_project({"name": "Villa", "building_type": "Villa"})
    framegen.generate(p, {})
    with pytest.raises(ValueError, match="Loads tab"):
        rcdesign.design(p, p.by_kind("beam")[0].id)
