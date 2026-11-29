import pytest

from rcstruct import webapi
from rcstruct.newproject import create_project, preview

VILLA = {"name": "Villa", "floors_above": 2, "basements": 0, "ground_height": 3.5, "typical_height": 3.5,
         "x_spans": 3, "y_spans": 2, "x_span": 4, "y_span": 5}


def test_acceptance_example_villa():
    pv = preview(VILLA)
    assert pv["valid"], pv["errors"]
    floors = [(r["name"], r["elevation"]) for r in pv["floors"]]
    assert floors == [("Ground Floor", 0.0), ("First Floor", 3.5), ("Roof", 7.0)]
    g = pv["grid"]
    assert (g["x_total"], g["y_total"]) == (12.0, 10.0)
    assert [ln["label"] for ln in g["x_lines"]] == ["A", "B", "C", "D"]
    assert [ln["label"] for ln in g["y_lines"]] == ["1", "2", "3"]
    assert [(s["from"], s["to"]) for s in g["x_spans"]] == [("A", "B"), ("B", "C"), ("C", "D")]
    p, _ = create_project(VILLA)
    assert list(p.levels) == ["Ground Floor", "First Floor", "Roof"]
    assert p.levels["Roof"].elevation == pytest.approx(7.0)
    assert p.grid.point("D", "3") == (12.0, 10.0)


def test_basements_and_overrides_recalculate():
    pv = preview({**VILLA, "basements": 2, "floors_above": 3, "ground_height": 4.5, "ground_elevation": 1.2,
                  "floors": [{"key": "F1", "height": 3.0}, {"key": "B1", "name": "Car park", "height": 3.2}]})
    rows = {r["key"]: r for r in pv["floors"]}
    assert [r["key"] for r in pv["floors"]] == ["B2", "B1", "GF", "F1", "F2", "ROOF"]
    assert rows["GF"]["elevation"] == pytest.approx(1.2)
    assert rows["B1"]["name"] == "Car park" and rows["B1"]["elevation"] == pytest.approx(1.2 - 3.2)
    assert rows["B2"]["elevation"] == pytest.approx(1.2 - 3.2 - 3.5)
    assert rows["F1"]["elevation"] == pytest.approx(5.7)
    assert rows["F2"]["elevation"] == pytest.approx(8.7)
    assert rows["ROOF"]["elevation"] == pytest.approx(12.2)


def test_custom_spans_labels_origin_units():
    pv = preview({**VILLA, "length_unit": "mm", "x_mode": "custom", "x_custom": [3000, 4500, 6000],
                  "y_labels": "R1, R2, R3", "origin_x": 1000, "origin_y": -500, "x_span": 4000, "y_span": 5000,
                  "ground_height": 3500, "typical_height": 3000})
    assert pv["valid"], pv["errors"]
    assert pv["grid"]["x_total"] == 13500
    assert [ln["position"] for ln in pv["grid"]["x_lines"]] == [1000, 4000, 8500, 14500]
    p, _ = create_project({**VILLA, "length_unit": "mm", "x_mode": "custom", "x_custom": [3000, 4500, 6000],
                           "y_labels": "R1, R2, R3", "origin_x": 1000, "origin_y": -500, "x_span": 4000,
                           "y_span": 5000, "ground_height": 3500, "typical_height": 3000})
    assert p.grid.point("D", "R3") == pytest.approx((14.5, 9.5))
    assert p.levels["Roof"].elevation == pytest.approx(6.5)


@pytest.mark.parametrize("change,field", [
    ({"name": " "}, "name"), ({"floors_above": 0}, "floors_above"), ({"floors_above": "2.5"}, "floors_above"),
    ({"basements": "x"}, "basements"), ({"x_spans": 0}, "x_spans"), ({"y_span": -5}, "y_span"),
    ({"typical_height": 0}, "typical_height"), ({"x_labels": "A,B"}, "x_labels"),
    ({"x_mode": "custom", "x_custom": [4, 0, 4]}, "x_custom.1"),
    ({"floors": [{"key": "GF", "height": "-1"}]}, "floors.GF"),
])
def test_validation_identifies_field(change, field):
    pv = preview({**VILLA, **change})
    assert not pv["valid"] and field in pv["errors"]
    assert create_project({**VILLA, **change})[0] is None


def test_webapi_round_trip():
    res = webapi.new_project_create(VILLA)
    s = webapi.summary(res["project"])
    assert s["info"]["name"] == "Villa"
    assert [lv["elevation"] for lv in s["levels"]] == ["0.00 m", "+3.50 m", "+7.00 m"]
    assert s["grid"][0]["x"] == ["A", "B", "C", "D"]
    sm = webapi.summary(webapi.sample("BS"))
    assert sm["elements"]["column"] == 120
    assert webapi.material("BS8110", 35, 500)[1]["lines"]


def test_design_code_defaults_to_bs8110():
    p, _ = create_project({"name": "V"})
    assert p.code_set.concrete == "BS8110"
    p, _ = create_project({"name": "V", "code": "EN1992-1-1"})
    assert p.code_set.concrete == "EN1992-1-1"
    assert preview({"name": "V", "code": "XYZ"})["errors"]["code"]
