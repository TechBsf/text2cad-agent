import math

import pytest

from text2cad import cad_tools


def test_box_measure():
    m = cad_tools.measure(cad_tools.create_box(100, 60, 10))
    assert m["valid"] and m["n_solids"] == 1
    assert m["bbox"] == [100, 60, 10]
    assert m["volume"] == pytest.approx(60_000)


def test_through_holes_remove_volume():
    part = cad_tools.add_holes(cad_tools.create_box(100, 60, 10), 8, [(-30, 0), (30, 0)])
    m = cad_tools.measure(part)
    assert m["volume"] == pytest.approx(60_000 - 2 * math.pi * 16 * 10, rel=1e-4)
    assert m["circle_edges_by_radius"]["4.0"] == 4  # 2 holes x (top + bottom)


def test_fillet_then_holes_is_valid():
    part = cad_tools.fillet_edges(cad_tools.create_box(120, 80, 10), 5, "vertical")
    part = cad_tools.add_holes(part, 8, [(-40, -20), (40, 20)])
    assert cad_tools.measure(part)["valid"]


def test_export_step(tmp_path):
    path = cad_tools.export(cad_tools.create_cylinder(20, 5), tmp_path / "disc.step")
    assert (tmp_path / "disc.step").stat().st_size > 1000 and path.endswith(".step")
