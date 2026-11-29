import pytest

from rcstruct import Modeller, Project
from rcstruct.model import GridSystem, RectangularSection, CircularSection


@pytest.fixture
def model():
    p = Project()
    p.add_grid(GridSystem.from_spacings([6.0, 6.0], [5.0]))
    for n, z in [("GF", 0.0), ("L1", 3.5), ("L2", 7.0), ("L3", 10.5)]:
        p.add_level(n, z)
    p.add_section(RectangularSection("C400", 0.4, 0.4))
    p.add_section(RectangularSection("B300x500", 0.3, 0.5))
    p.add_section(CircularSection("P450", D=0.45))
    return p, Modeller(p)


def test_grid_labels_and_points(model):
    p, _ = model
    assert [ln.label for ln in p.grid.x_lines] == ["1", "2", "3"]
    assert [ln.label for ln in p.grid.y_lines] == ["A", "B"]
    assert p.grid.point("3", "B") == (12.0, 5.0)


def test_rotated_grid():
    g = GridSystem.from_spacings([10.0], [5.0], angle_deg=90.0, origin=(1.0, 1.0))
    x, y = g.point("2", "A")
    assert (x, y) == pytest.approx((1.0, 11.0))
    assert g.snap(x, y) == ("2", "A")


def test_parametric_grid_move(model):
    p, m = model
    c = m.column("2", "A", "GF", "L1", "C400")
    b = m.beam(("1", "A"), ("2", "A"), "L1", "B300x500")
    p.grid.move_line("2", 7.5)
    assert p.xy(c.base) == (7.5, 0.0)
    assert p.xy(b.end) == (7.5, 0.0)


def test_storey_height_change_moves_levels_above(model):
    p, m = model
    c = m.column("1", "A", "L1", "L2", "C400")
    m.set_storey_height("L1", 4.0)
    assert p.z(c.bottom) == 4.0 and p.z(c.top) == 7.5
    assert p.levels["L3"].elevation == 11.0


def test_copy_snaps_to_grid(model):
    p, m = model
    c = m.column("1", "A", "GF", "L1", "C400")
    (c2,) = m.copy([c.id], dx=6.0)
    assert (c2.base.x_label, c2.base.y_label) == ("2", "A")
    (c3,) = m.copy([c.id], dx=1.0)
    assert (c3.base.x_label, c3.base.dx) == ("1", 1.0)  # off-grid keeps the parametric link + offset
    assert c2.id != c.id and c2.mark == c2.id


def test_mirror_about_grid_line(model):
    p, m = model
    b = m.beam(("1", "A"), ("2", "A"), "L1", "B300x500")
    (mb,) = m.mirror([b.id], x_line="2")
    assert {mb.start.x_label, mb.end.x_label} == {"3", "2"}


def test_array_and_copy_to_levels(model):
    p, m = model
    c = m.column("1", "A", "GF", "L1", "C400")
    arr = m.array([c.id], 2, dx=6.0)
    assert [e.base.x_label for e in arr] == ["2", "3"]
    up = m.copy_to_levels([c.id], ["L2", "L3"])
    assert [(e.bottom.level, e.top.level) for e in up] == [("L1", "L2"), ("L2", "L3")]
    with pytest.raises(ValueError):
        m.copy([c.id], dz_levels=5)


def test_bulk_placement(model):
    p, m = model
    assert len(m.columns_at_all_intersections("GF", "L1", "C400")) == 6
    assert len(m.beams_on_grid("L1", "B300x500")) == 2 * 2 + 3 * 1
    assert len(m.slab_panels("L1", 0.2)) == 2


def test_pile_group_and_copy_relinks_piles(model):
    p, m = model
    cap = m.pile_group("1", "A", "GF", 2, 2, 1.35, "P450", 15.0, 0.9)
    assert len(cap.piles) == 4
    xs = sorted({round(p.xy(p.elements[i].head)[0], 3) for i in cap.piles})
    assert xs == [-0.675, 0.675]
    copies = m.copy([cap.id] + cap.piles, dx=6.0)
    new_cap = next(e for e in copies if e.kind == "pile_cap")
    assert len(new_cap.piles) == 4 and not set(new_cap.piles) & set(cap.piles)


def test_edit_rename_select(model):
    p, m = model
    c = m.column("1", "A", "GF", "L1", "C400")
    m.edit([c.id], rotation_deg=45.0, exposure="XC1")
    assert c.rotation_deg == 45.0
    with pytest.raises(AttributeError):
        m.edit([c.id], nonsense=1)
    m.rename(c.id, "C-A1")
    assert "C-A1" in p.elements
    assert m.select(kind="column", level="GF") == ["C-A1"]
