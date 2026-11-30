import pytest

from rcstruct import loadsetup, webapi
from rcstruct.model.project import Project
from rcstruct.newproject import create_project


def villa(code="BS8110"):
    p, _ = create_project({"name": "Villa", "building_type": "Villa", "code": code})
    return p


def lines(notes, title):
    return next(n for n in notes if n["title"].startswith(title))["lines"]


def test_bs_defaults_and_loads():
    p = villa()
    f = loadsetup.defaults(p)
    pr = f["props"]
    assert pr["code"] == "BS8110" and pr["gamma_c"] == 24.0 and pr["partitions"] == 1.0
    assert [(r["name"], r["use"], r["qk"]) for r in pr["levels"]] == [
        ("Ground Floor", "residential", 1.5), ("First Floor", "residential", 1.5), ("Roof", "roof", 0.6)]
    notes = loadsetup.render_notes(loadsetup.apply(p, pr))
    dead = lines(notes, "Dead load")
    assert any(ln.startswith("g_sw = h·γc = 0.15 × 24 = 3.6 kPa") for ln in dead)
    assert any("gk = " in ln and "5.3 kPa" in ln for ln in dead)
    summ = lines(notes, "Loads per level")
    # 12 m x 10 m villa grid: Gk per level = 5.3 x 120 = 636 kN, Qk floor = (1.5 + 1.0) x 120 = 300 kN
    assert any(ln.startswith("Gk Ground Floor") and "636 kN" in ln for ln in summ)
    assert any(ln.startswith("Qk First Floor") and "300 kN" in ln for ln in summ)
    assert any(ln.startswith("Qk Roof") and "72 kN" in ln for ln in summ)
    assert any("N_Ed = 1.4·ΣGk + 1.6·ΣQk" in ln and "BS 8110-1 Table 2.1" in ln for ln in summ)
    assert set(p.load_cases) == {"DL", "SDL", "LL", "LR"}
    assert p.combinations and all(c.clause for c in p.combinations)
    assert any(c.describe() == "1.4DL + 1.4SDL + 1.6LL + 1.6LR" for c in p.combinations)
    assert not [i for i in p.validate() if "dead load" in i.message]
    assert p.defaults["load_setup"]["code"] == "BS8110"


def test_code_selection_switches_codes_and_factors():
    p = villa()
    loadsetup.apply(p, loadsetup.defaults(p)["props"] | {"slab_thickness": 200, "wind_q": 0.7})
    pr = loadsetup.defaults(p, "EN1992-1-1")["props"]
    assert pr["slab_thickness"] == 200 and pr["wind_q"] == 0.7  # project values carried over
    assert pr["gamma_c"] == 25.0 and pr["levels"][-1]["qk"] == 0.4
    notes = loadsetup.render_notes(loadsetup.apply(p, pr))
    assert p.code_set.concrete == "EN1992-1-1" and p.code_set.loads == "EN1990"
    assert p.load_cases["LL"].occupancy == "A"
    assert any(c.describe().startswith("1.35DL + 1.35SDL + 1.5LL") for c in p.combinations)
    assert any("θi·N" in ln for ln in lines(notes, "Global geometric imperfection"))
    pr = loadsetup.defaults(p, "ACI318-19")["props"]
    loadsetup.apply(p, pr)
    assert p.code_set.loads == "ASCE7-22"
    assert any(c.describe() == "1.2DL + 1.2SDL + 1.6LL + 0.5LR" for c in p.combinations)


def test_wind_forces_and_notional_loads():
    p = villa()
    pr = loadsetup.defaults(p)["props"] | {"wind_q": 0.8, "wind_cp": 1.2}
    notes = loadsetup.render_notes(loadsetup.apply(p, pr))
    wind = lines(notes, "Wind load")
    # First Floor: 0.8 x 1.2 x 10 m x 3.5 m storey = 33.6 kN
    assert any(ln.startswith("Fx First Floor") and "33.6 kN" in ln for ln in wind)
    assert {"WX", "WY"} <= set(p.load_cases)
    assert any("1.2WX" in c.describe() for c in p.combinations)
    notional = lines(notes, "Notional horizontal load")
    assert any(ln.startswith("Hn Roof") and "9.54 kN" in ln for ln in notional)


def test_reapply_replaces_own_cases_and_keeps_others():
    p = villa()
    from rcstruct.model.loads import LoadCase
    p.add_load_case(LoadCase("H", "H", "earth"))
    pr = loadsetup.defaults(p)["props"]
    loadsetup.apply(p, pr)
    n = len(p.loads)
    pr["levels"][0]["use"] = "none"
    loadsetup.apply(p, pr)
    assert "H" in p.load_cases and len(p.loads) < n


@pytest.mark.parametrize("key,value,msg", [
    ("slab_thickness", "0", "Slab thickness"), ("finishes", "abc", "Finishes"), ("wind_cp", "0", None)])
def test_validation(key, value, msg):
    p = villa()
    pr = loadsetup.defaults(p)["props"] | {key: value}
    if msg is None:  # Cp may be 0 when there is no wind
        loadsetup.apply(p, pr)
        return
    with pytest.raises(ValueError, match=msg):
        loadsetup.apply(p, pr)


def test_webapi_round_trip():
    d = villa().to_dict()
    form = webapi.loads_form(d)
    assert form["notes"] == [] and "BS8110" in form["codes"]
    out = webapi.loads_apply(d, form["props"])
    again = webapi.loads_form(out["project"])
    assert again["props"]["code"] == "BS8110" and again["notes"]
    assert Project.from_dict(out["project"]).defaults["load_setup"]["levels"][0]["name"] == "Ground Floor"
