"""A covered walk along a building, its columns in the way, and a plan moved onto the survey."""

from types import SimpleNamespace

import numpy as np
import pytest
from shapely.geometry import Point, Polygon, box

from campus_rover import arcade, fronts, standing
from campus_rover.meshkit import Scene
from campus_rover.twin import survey
from campus_rover.walknet import blocked_surface

COLORS = {"glass": "#224455", "frame": "#445566", "trim": "#ccbbaa"}
LINE = [0.0, 10.0, 0.0, 0.0]            # a west wall: outward is -x


def drawn(part):
    scene = Scene()
    assert fronts.check({"line": LINE, "keep": True, "parts": [part]}) is None
    fronts.build(scene, "b", 0.0, [{"line": LINE, "keep": True, "parts": [part]}], COLORS,
                 lambda x, y: 0.0)
    return scene


def extent(scene):
    v = np.vstack([m.arrays()[0] for m in scene.parts.values()])
    return v.min(0), v.max(0)


@pytest.mark.parametrize("part, low, high", [
    ({"kind": "roll", "s": [1, 9], "z": [0, 0.56], "out_m": 0.45}, (-0.45, 1, 0), (0.05, 9, 0.56)),
    ({"kind": "seat", "s": [1, 5], "z": [0, 0.45], "out_m": 4.0, "deep_m": 0.9},
     (-4.0, 5, 0), (-3.1, 9, 0.45)),
    ({"kind": "pier", "at": [5], "wide_m": 1.8, "z": [0, 3.5], "out_m": 4.7, "deep_m": 1.3,
      "nose": [0.7, 0.13]}, (-4.7, 4.1, 0), (-3.27, 5.9, 3.5)),
    ({"kind": "coffer", "s": [1, 5], "z": [3.3, 3.5], "out_m": 3.0, "deep_m": 2.5,
      "every_m": 0.3}, (-3.0, 5, 3.3), (-0.5, 9, 3.5)),
])
def test_each_part_stands_where_the_sheet_puts_it(part, low, high):
    lo, hi = extent(drawn(part))
    assert lo == pytest.approx(low, abs=0.02) and hi == pytest.approx(high, abs=0.02)


def test_a_solid_part_faces_outward():
    """The volume a closed shape encloses is positive only when its faces look out of it."""
    scene = drawn({"kind": "seat", "s": [1, 5], "z": [0, 0.45], "out_m": 4.0, "deep_m": 0.9})
    v, f = next(iter(scene.parts.values())).arrays()
    a, b, c = (v[f[:, i]] - v.mean(0) for i in range(3))
    volume = float(np.einsum("ij,ij->i", a, np.cross(b, c)).sum() / 6)
    assert volume == pytest.approx(4 * 0.9 * 0.225 + 2 * 0.45 * 0.74 * 0.225, rel=0.08)


def test_a_lamp_or_a_pier_needs_its_size():
    for part in ({"kind": "lamp", "s": [1, 2], "z": [2, 2.3], "out_m": 0.4},
                 {"kind": "pier", "s": [1, 2], "z": [0, 3], "out_m": 0.4}):
        assert "wide_m" in fronts.check({"line": LINE, "parts": [part]})


def test_a_seat_is_not_drawn_twice():
    sheet = [{"line": LINE, "keep": True, "parts": [
        {"kind": "seat", "s": [1, 5], "z": [0, 0.45], "out_m": 4.0, "deep_m": 0.9}]}]
    seat, other = box(-4.0, 5.0, -3.1, 9.0), box(3, 3, 4, 8)
    walk = box(-5, 0, 0, 10)
    left = arcade.without_seats([(seat, "wall", None), (other, "wall", None),
                                 (walk, "walkway", None)], [sheet])
    assert [g for g, _, _ in left] == [other, walk]


def test_a_column_in_a_walk_blocks_it():
    """The survey's own columns first; a plan's only where the survey drew none."""
    walk = box(0, 0, 4, 20)
    plan = {"floors": {1: SimpleNamespace(
        posts=[box(1.7, 4.7, 2.3, 5.3), box(8, 8, 8.5, 8.5)],
        piers=[box(0, 9, 4, 10)], rounds=[(1.0, 2.0, 0.3)], crosses=[])}}
    found = standing.in_the_walk([(walk, plan)], [walk])
    assert [c for _, c, _ in found] == ["column", "column"]
    blocked = blocked_surface({"column": [g for g, _, _ in found]})
    assert blocked.contains(Point(2, 5)) and blocked.contains(Point(1, 2))
    assert not blocked.intersects(Point(2, 9.5))      # that one is a wall, the building's own

    surveyed = [box(1, y, 1.3, y + 0.3) for y in (3, 7, 11, 15)]
    found = standing.in_the_walk([(walk, plan)], [walk], [*surveyed, box(10, 0, 20, 20)])
    assert [g for g, _, _ in found] == surveyed


def grid_of_columns(dx=0.0, dy=0.0):
    return [(x + dx, y + dy) for x, y in ((0, 0), (6, 0), (12, 0), (0, 9), (6, 9), (14, 9))]


def test_a_plan_is_moved_onto_the_surveyed_columns():
    found = survey.offset(grid_of_columns(), grid_of_columns(0.4, -0.9), [], None)
    assert found["by"] == "columns" and found["move_m"] == pytest.approx([0.4, -0.9], abs=0.01)
    assert survey.offset(grid_of_columns(), grid_of_columns(3.0, 0), [], None) is None
    assert survey.offset(grid_of_columns()[:3], grid_of_columns()[:3], [], None) is None


def test_a_plan_without_columns_is_moved_by_its_walls():
    ring = [(0, 0), (12, 0), (12, 5), (8, 5), (8, 9), (0, 9)]
    slab = Polygon([(x + 0.5, y + 1.0) for x, y in ring])
    found = survey.offset([], [], [ring], slab)
    assert found["by"] == "walls" and found["move_m"] == pytest.approx([0.5, 1.0], abs=0.1)


def test_a_row_of_close_columns_needs_the_walls_to_agree():
    """Columns 1.5 m apart fit one place along as well, so alone they say nothing."""
    row = [(x * 1.5, 0.0) for x in range(12)]
    seen = [(x + 0.7, y + 0.1) for x, y in row]
    assert survey.offset(row, seen, [], None) is None
    ring = [(0, 1), (6, 1), (6, 3), (8, 3), (8, 1), (14, 1), (14, 8), (9, 8), (9, 6), (0, 6)]
    slab = Polygon([(x + 0.7, y + 0.1) for x, y in ring])
    found = survey.offset(row, seen, [ring], slab)
    assert found["by"] == "columns and walls"
    assert found["move_m"] == pytest.approx([0.7, 0.1], abs=0.05)
