import json

import pytest

from rcstruct import CodeProfile, Modeller, Project
from rcstruct import io as rio
from rcstruct import units as U
from rcstruct.codes import CodeSet
from rcstruct.model import AreaLoad, GridSystem, LoadCase, RectangularSection
from rcstruct.samples import build_sample_project


@pytest.mark.parametrize("code", ["BS", "EC2", "ACI"])
def test_sample_project_builds_clean(code):
    p = build_sample_project(code)
    kinds = {e.kind for e in p.elements.values()}
    assert {"column", "beam", "slab", "pile", "pile_cap", "retaining_wall", "water_tank"} <= kinds
    assert p.validate() == []
    assert len(p.combinations) > 20
    for pile_cap in p.by_kind("pile_cap"):
        assert len(pile_cap.piles) == 4
    # kind-specific defaults win over the "*" defaults
    assert all(c.concrete == p.defaults["column"]["concrete"] and c.fire_rating == 120 for c in p.by_kind("column"))
    assert all(b.fire_rating == 90 for b in p.by_kind("beam"))


def test_round_trip_is_lossless(tmp_path):
    p = build_sample_project("EC2")
    path = tmp_path / "sample.rcs.json"
    rio.save(p, path)
    q = rio.load(path)
    assert q.to_dict() == p.to_dict()
    assert json.loads(path.read_text())["format"] == "rcstruct-project"


def test_history_and_autosave(tmp_path):
    p = build_sample_project("ACI")
    path = tmp_path / "x.rcs.json"
    rio.save(p, path)
    p.info.name = "changed"
    rio.save(p, path)
    assert len(rio.history(path)) == 1
    assert rio.restore(path, rio.history(path)[0]).info.name.startswith("Sample")
    auto = rio.Autosaver(p, path, interval=0.0)
    assert not auto.tick()
    p.info.number = "RC-0002"
    assert auto.dirty and auto.tick()
    assert rio.load(rio.autosave_path(path)).info.number == "RC-0002"
    rio.save(p, path)
    assert not rio.autosave_path(path).exists()


def test_rejects_newer_schema():
    d = Project().to_dict()
    d["schema_version"] = 999
    with pytest.raises(ValueError):
        Project.from_dict(d)


def test_unit_switch_does_not_change_model():
    p = build_sample_project("EC2")
    before = p.to_dict()
    p.unit_system = "Imperial"
    after = p.to_dict()
    after["unit_system"] = "SI"
    assert before == after
    assert U.fmt(p.levels["Roof"].elevation, "length", "Imperial") == "59.055 ft"


def test_user_profile_with_audit_trail_and_element_override():
    p = Project(code_set=CodeSet(concrete="EN1992-1-1"))
    p.add_profile(CodeProfile("ACME standard", "EN1992-1-1", "Company standard: Δc_dev 5 mm with QA"))
    p.set_profile_value("ACME standard", "dc_dev", 0.005, user="checker", reason="QA system per 4.4.1.3(3)")
    with pytest.raises(KeyError):
        p.set_profile_value("ACME standard", "no_such_param", 1, user="x")
    prof = p.profiles["ACME standard"]
    assert prof.audit[-1].user == "checker" and prof.audit[-1].new == 0.005

    p.add_grid(GridSystem.from_spacings([6.0], [6.0]))
    p.add_level("GF", 0.0)
    p.add_level("L1", 3.5)
    p.add_section(RectangularSection("B", 0.3, 0.5))
    m = Modeller(p)
    b1 = m.beam(("1", "A"), ("2", "A"), "L1", "B")
    b2 = m.beam(("1", "B"), ("2", "B"), "L1", "B", code_overrides={"concrete": "ACME standard"})
    c1 = p.concrete_code(b1).min_cover("beam", "XC1", 0.016).value("c_nom")
    c2 = p.concrete_code(b2).min_cover("beam", "XC1", 0.016).value("c_nom")
    assert c1 == pytest.approx(0.026) and c2 == pytest.approx(0.021)

    # profile survives save/load with its audit trail
    q = Project.from_dict(json.loads(json.dumps(p.to_dict())))
    assert q.profiles["ACME standard"].audit[-1].reason.startswith("QA")
    assert q.concrete_code(q.elements[b2.id]).p("dc_dev") == 0.005


def test_locked_builtin_profile():
    from rcstruct.codes import default_registry
    with pytest.raises(PermissionError):
        default_registry().profiles["EN1990+UK-NA"].set("xi", 1.0, "x")


def test_validation_flags_problems():
    p = Project()
    p.add_grid(GridSystem.from_spacings([6.0], [6.0]))
    p.add_level("GF", 0.0)
    p.add_level("L1", 3.5)
    m = Modeller(p)
    m.column("1", "A", "L1", "GF", "missing")  # inverted + unknown section + no materials
    m.beam(("1", "A"), ("1", "A"), "L1", "missing")
    p.add_load_case(LoadCase("SDL", "SD"))
    msgs = [i.message for i in p.validate()]
    assert "top is not above bottom" in msgs
    assert "zero-length member" in msgs
    assert any("unknown section" in s for s in msgs)
    assert "no dead load case defined" in msgs
    assert any("has no loads" in s for s in msgs)


def test_regenerate_keeps_user_edited_combinations():
    p = build_sample_project("EC2")
    n = len(p.combinations)
    p.combinations[0].user_edited = True
    p.combinations[0].factors["LL"] = 1.6
    p.generate_combinations()
    assert len(p.combinations) == n + 1
    assert p.combinations[-1].factors["LL"] == 1.6


def test_add_load_validates_references():
    p = Project()
    p.add_load_case(LoadCase("L", "L"))
    with pytest.raises(KeyError):
        p.add_load(AreaLoad("X", None, pressure=1.0))
    with pytest.raises(KeyError):
        p.add_load(AreaLoad("L", "S99", pressure=1.0))
