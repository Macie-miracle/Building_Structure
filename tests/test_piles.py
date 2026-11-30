import json

import pytest

from rcstruct import framegen, loadsetup, piledrawing, piles, webapi
from rcstruct.model.project import Project
from rcstruct.newproject import create_project

CODES = ("BS8110", "EN1992-1-1", "ACI318-19")


def villa(code="BS8110"):
    p, _ = create_project({"name": "Villa", "building_type": "Villa", "code": code})
    framegen.generate(p, {})
    loadsetup.apply(p, loadsetup.defaults(p, code)["props"] | {"wind_q": 0.7})
    return p


def four_pile_inputs(p, N=3000.0, M=150.0):
    inp = piles.form(p)["inputs"]
    inp["loads"]["custom"] = [{"name": "U1", "kind": "ULS", "N": N, "Mx": M, "My": M / 2, "Hx": 60, "gG": 1.4},
                              {"name": "S1", "kind": "SLS", "N": N / 1.43, "Mx": M / 1.43, "My": M / 2.86, "Hx": 40}]
    inp["layout"] = {"mode": "manual", "count": 4}
    return inp


@pytest.mark.parametrize("code", CODES)
def test_auto_design_every_code(code):
    p = villa(code)
    f = piles.form(p)
    assert f["has_loads"] and len(f["supports"]) == 12
    r = piles.design(p, f["inputs"])
    assert r["status"] in ("PASS", "INCOMPLETE")
    assert r["options"] and r["selected"] in [o["key"] for o in r["options"]]
    assert all(c["ok"] for c in r["checks"])
    assert [s["title"][:2] for s in r["note"][:8]] == ["1.", "2.", "3.", "4.", "5.", "6.", "7.", "8."]
    assert any(c["kind"] == "SLS" for c in r["combos"])  # service combinations derived when the model has none
    json.dumps(r)


def test_four_pile_cap_acceptance():
    p = villa()
    r = piles.design(p, four_pile_inputs(p))
    lay = r["layout"]
    assert [q["id"] for q in lay["piles"]] == ["P1", "P2", "P3", "P4"]
    # rigid-cap distribution: reactions sum to the column load plus the factored cap weight
    u1 = next(c for c in r["combos"] if c["name"] == "U1")
    assert sum(u1["P"]) == pytest.approx(3000e3 + 1.4 * lay["W_cap"], rel=1e-6)
    # the cap thickness was iterated until the cap check is satisfied with its own weight
    assert r["cap"]["h_req"] <= lay["h"] + 1e-9
    # drawing marks match the schedule
    marks = {b["mark"] for b in r["bbs"]}
    assert set(r["cap"]["layout"]["bars"][k]["mark"] for k in ("Bx", "By", "Tx", "Ty")) <= marks
    g = r["cages"]["groups"][0]
    assert g["mark_main"] in marks and g["mark_sp_head"] in marks
    # pile schedule
    assert [s["id"] for s in r["schedule_piles"]] == ["P1", "P2", "P3", "P4"]
    svg = piledrawing.pile_sheet(r).svg()
    for txt in ("SETTING-OUT PLAN", "SECTION A-A", "PILE CAGE", "PILE-TO-CAP CONNECTION", "PILE SCHEDULE",
                "BAR BENDING SCHEDULE"):
        assert txt in svg
    assert all(f">{q}<" in svg for q in ("P1", "P2", "P3", "P4"))
    assert "Section through P3, P4" in svg  # the section through one row shows two piles


def test_revised_cage_is_scheduled_separately():
    """P4 carries more load than the others: 3 standard cages + 1 revised cage."""
    p = villa()
    inp = piles.form(p)["inputs"]
    inp["soil"]["layers"][-1]["thickness"] = 4.0
    inp["soil"]["layers"].append({"name": "Sandstone", "type": "rock", "thickness": 15, "gamma": 23,
                                  "gamma_sat": 23, "cu": None, "phi": None, "spt_n": None, "ucs": 20, "E": None,
                                  "nsf": False})
    inp["soil"]["investigation_depth"] = 35
    inp["pile"]["sizes"] = "600"
    inp["constraints"].update(max_length=40, settlement_limit=60)
    inp["loads"]["custom"] = [{"name": "U1", "kind": "ULS", "N": 12000, "Mx": 2200, "My": 2200, "gG": 1.4},
                              {"name": "S1", "kind": "SLS", "N": 8300, "Mx": 1500, "My": 1500}]
    inp["layout"] = {"mode": "manual", "count": 4}
    r = piles.design(p, inp)
    groups = {tuple(g["piles"]): g for g in r["cages"]["groups"]}
    assert set(groups) == {("P1", "P2", "P3"), ("P4",)}
    std, rev = groups[("P1", "P2", "P3")], groups[("P4",)]
    main = {b["member"]: b for b in r["bbs"] if b["mark"] in (std["mark_main"], rev["mark_main"])}
    assert main[std["ref"]]["n_mbr"] == 3 and main[rev["ref"]]["n_mbr"] == 1
    assert main[std["ref"]]["total"] == 3 * std["n"]
    cage_of = {s["id"]: s["cage"] for s in r["schedule_piles"]}
    assert cage_of["P4"] == rev["ref"] and cage_of["P1"] == std["ref"]
    svg = piledrawing.pile_sheet(r).svg()
    assert "P1, P2, P3 (3 No.)" in svg and "P4 (1 No.)" in svg


def test_soil_edits_and_missing_data_are_flagged():
    p = villa()
    inp = piles.form(p)["inputs"]
    inp["soil"]["layers"][1]["cu"] = None  # estimated from SPT N and flagged
    r = piles.design(p, inp)
    assert any("SPT" in f for f in r["flags"])
    inp["standards"]["geotech"] = "custom"
    r = piles.design(p, inp)
    assert r["status"] == "INCOMPLETE"


def test_apply_revision_stale_and_hide_piles():
    p = villa()
    inp = four_pile_inputs(p)
    inp["foundation_id"] = "PF1"
    r = piles.design(p, inp)
    info = piles.apply_to_model(p, inp, r)
    assert info["revision"] == 1 and len(p.by_kind("pile")) == 4 and len(p.by_kind("pile_cap")) == 1
    assert not piles.stale(p, "PF1") and piles.connectivity(p) == []
    q = Project.from_dict(p.to_dict())
    assert len(q.by_kind("pile")) == 4 and not piles.stale(q, "PF1")
    # changing an input means the saved revision needs recalculation
    inp2 = json.loads(json.dumps(inp))
    inp2["soil"]["layers"][1]["cu"] = 80
    assert piles.input_hash(p, inp2) != p.defaults["pile_foundations"]["PF1"]["input_hash"]
    # re-applying replaces the elements and bumps the revision
    assert piles.apply_to_model(p, inp, r)["revision"] == 2 and len(p.by_kind("pile")) == 4
    # the 3D viewer marks connectivity; hiding piles is a view setting, so quantities are unaffected
    geo = webapi.summary(p.to_dict())["geometry"]
    pls = [e for e in geo["elements"] if e["kind"] == "pile"]
    assert len(pls) == 4 and not any(e["disconnected"] for e in pls)


def test_webapi_pile_round_trip():
    pd = villa().to_dict()
    f = json.loads(webapi.call("pile_form", json.dumps({"project": pd})))["result"]
    assert f["soil_svg"].startswith("<svg")
    r = json.loads(webapi.call("pile_design", json.dumps({"project": pd, "inputs": f["inputs"]})))["result"]
    assert r["svg"].startswith("<svg") and not r["saved"]
    a = json.loads(webapi.call("pile_apply", json.dumps({"project": pd, "inputs": f["inputs"]})))["result"]
    r = json.loads(webapi.call("pile_design", json.dumps({"project": a["project"], "inputs": f["inputs"]})))["result"]
    assert r["saved"] and r["revision"] == 1
    d = json.loads(webapi.call("pile_dxf", json.dumps({"project": a["project"], "inputs": f["inputs"]})))["result"]
    assert d["dxf"].startswith("0\nSECTION") and d["dxf"].rstrip().endswith("EOF")
    d["dxf"].encode("ascii")


@pytest.mark.parametrize("shape,extra", [("square", {}), ("rectangular", {"h": 0.6}),
                                         ("hollow_circular", {"t": 0.1}), ("steel", {})])
def test_other_pile_shapes(shape, extra):
    p = villa()
    inp = piles.form(p)["inputs"]
    inp["pile"].update(shape=shape, sizes="400, 500", **extra)
    if shape == "steel":
        inp["pile"].update(material="steel", installation="driven")
    r = piles.design(p, inp)
    assert r["pile"]["geo"]["shape"] == shape
    assert piledrawing.pile_sheet(r).svg().startswith("<svg")
