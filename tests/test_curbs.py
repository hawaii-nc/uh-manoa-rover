"""The lidar laid on the survey, and the step at a road's edge measured off its points."""

import numpy as np
import pytest
import shapely
from scipy.spatial import cKDTree

from campus_rover.align import ground_shift, roof_shift
from campus_rover.crossings import Crossing
from campus_rover.curbs import Sides, curb_levels, measure_steps, split_sides, step_at
from campus_rover.ground import CURB_HEIGHT_M, add_landcover, add_lips
from campus_rover.lidar import Rasters, fill_holes
from campus_rover.meshkit import Scene

ROAD = shapely.box(0, 0, 40, 10)
WALK = shapely.box(0, 10.15, 40, 13)
CURB = shapely.box(0, 10, 40, 10.15)
LAWN = shapely.box(0, 13, 40, 24)
RISE = 0.12
GATE = (18.0, 24.0)                              # a driveway: no step between these


def surface(x, y):
    """A hill, a road along it and a sidewalk a curb higher, but for one driveway."""
    step = np.where((y > 10.05) & ~((x > GATE[0]) & (x < GATE[1])), RISE, 0.0)
    return 5.0 + 0.03 * x + 0.02 * y + step


@pytest.fixture(scope="module")
def street():
    rng = np.random.default_rng(3)
    p = np.c_[rng.uniform(-2, 42, 26000), rng.uniform(-2, 26, 26000)]
    z = surface(p[:, 0], p[:, 1]) + rng.normal(0, 0.008, len(p))
    points = np.c_[p, z]
    res, rows, cols = 0.5, 56, 88
    r, c = ((p[:, 1] + 2) / res).astype(int), ((p[:, 0] + 2) / res).astype(int)
    total, n = np.zeros((rows, cols)), np.zeros((rows, cols))
    np.add.at(total, (r, c), z)
    np.add.at(n, (r, c), 1)
    none = np.full((rows, cols), np.nan)
    dtm = fill_holes(np.where(n > 0, total / np.maximum(n, 1), np.nan))
    grids = Rasters(-2.0, -2.0, res, dtm, none, none.copy(),
                    np.ones((rows, cols)), n)
    return points, grids


def test_the_step_at_an_edge_is_measured_and_a_driveway_has_none(street):
    points, _ = street
    tree = cKDTree(points[:, :2])
    # the end named may be a foot off the edge: it is looked for
    assert step_at(points, tree, (8.0, 10.3), (0, -1)) == pytest.approx(RISE, abs=0.02)
    assert step_at(points, tree, (21.0, 10.1), (0, -1)) == pytest.approx(0.0, abs=0.02)
    assert step_at(points, tree, (500.0, 10.0), (0, -1)) is None


def test_a_crossing_records_the_step_at_each_end_and_claims_nothing_from_it(street):
    points, _ = street
    c = Crossing((8.0, 10.1), (8.0, 0.0), 10.1, "candidate")
    far = Crossing((500.0, 0.0), (500.0, 9.0), 9.0, "candidate")
    assert measure_steps([c, far], points) == 1
    assert c.steps_m[0] == pytest.approx(RISE, abs=0.02)
    assert c.steps_m[1] == pytest.approx(0.0, abs=0.02)       # nothing raised on that side
    assert far.steps_m is None and far.to_dict()["steps_m"] is None
    assert c.tier == "candidate" and c.curb_cut is None       # a measurement, not a verdict


def test_the_road_and_the_sidewalk_each_keep_their_own_height(street):
    points, grids = street
    sides = split_sides(points, grids, [ROAD])
    x = np.array([6.0, 9.0, 30.0])
    y = np.full(3, 10.0)
    flat = grids.ground_z(x, y)
    grids.sides = sides
    try:
        road, beside = grids.ground_z(x, y, "road"), grids.ground_z(x, y, "beside")
        true = 5.0 + 0.03 * x + 0.02 * y
        assert np.allclose(road, true, atol=0.02)
        assert np.allclose(beside, true + RISE, atol=0.02)
        assert np.all((flat > road) & (flat < beside))        # what one grid makes of the two
        assert abs(float(grids.ground_z(21.0, 10.0, "beside")
                         - grids.ground_z(21.0, 10.0, "road"))) < 0.03
        # a point says which side it is on, and away from the road nothing changes
        assert float(grids.ground_z(8.0, 9.9)) < float(grids.ground_z(8.0, 10.4)) - 0.08
        assert float(sides.lift(8.0, 20.0)) == 0.0 == float(sides.lift(900.0, 0.0))
    finally:
        grids.sides = None


def test_a_curb_is_drawn_at_its_measured_height_and_dropped_at_a_driveway(street, tmp_path):
    points, grids = street
    split_sides(points, grids, [ROAD]).save(tmp_path / "s.npz")
    grids.sides = Sides.load(tmp_path / "s.npz")
    assert Sides.load(tmp_path / "none.npz") is None
    try:
        low, top, kind = curb_levels(grids, [WALK])([8.0, 21.0], [10.07, 10.07])
        assert list(kind) == ["measured", "dropped"]
        assert top[0] - low[0] == pytest.approx(RISE, abs=0.025)
        assert top[1] - low[1] < 0.04
        # the same level ground, but a lawn behind: a low lawn does not mean a dropped curb
        low, top, kind = curb_levels(grids, [])([21.0], [10.07])
        assert kind[0] == "assumed" and top[0] - low[0] == pytest.approx(CURB_HEIGHT_M, abs=0.03)
        scene = Scene()
        done = add_landcover(scene, [(ROAD, "road", None), (WALK, "walkway", None),
                                     (CURB, "curb", None), (LAWN, "grass", None)], grids,
                             (1, 1, 39, 23))
        assert done["curb_edge_m"]["measured"] > 20 and done["curb_edge_m"]["dropped"] > 3
        tops = np.vstack([v for (_g, cls, _m), mesh in scene.parts.items() if cls == "road"
                          for v in mesh.verts])
        near = tops[np.abs(tops[:, 1] - 10.0) < 0.01]
        assert np.allclose(near[:, 2], 5.0 + 0.03 * near[:, 0] + 0.2, atol=0.05)
    finally:
        grids.sides = None


def test_without_a_reading_the_ground_and_the_curb_are_as_they_were(street):
    _, grids = street
    low, top, kind = curb_levels(grids, [WALK])([8.0], [10.07])
    assert kind[0] == "assumed" and top[0] - low[0] == pytest.approx(CURB_HEIGHT_M)
    assert float(grids.ground_z(8.0, 10.0, "road")) == float(grids.ground_z(8.0, 10.0))


def test_the_lidar_is_laid_on_the_survey_by_its_ground_and_by_its_roofs():
    rows, cols, res = 240, 240, 0.5
    x, y = np.meshgrid((np.arange(cols) + 0.5) * res, (np.arange(rows) + 0.5) * res)
    lawn, path = shapely.box(20, 20, 60, 100), shapely.box(60, 20, 90, 100)
    house = shapely.Polygon([(30, 30), (60, 30), (60, 45), (45, 45), (45, 60), (30, 60)])
    off = (1.0, -1.0)                              # how far the lidar lies from the survey
    grass = shapely.contains_xy(shapely.affinity.translate(lawn, *off), x, y)
    roof = shapely.contains_xy(shapely.affinity.translate(house, *off), x, y)
    rng = np.random.default_rng(1)
    grids = Rasters(0.0, 0.0, res, np.zeros((rows, cols)), np.where(roof, 9.0, np.nan),
                    np.full((rows, cols), np.nan),
                    np.where(grass, 200.0, 60.0) + rng.normal(0, 25, x.shape),
                    np.ones((rows, cols)))
    for found in (ground_shift(grids, [lawn], [path]), roof_shift(grids, [house])):
        assert found["move_m"] == [-1.0, 1.0]
    grids.shift_xy(-1.0, 1.0)
    assert ground_shift(grids, [lawn], [path])["move_m"] == [0.0, 0.0]
    assert roof_shift(grids, [house])["move_m"] == [0.0, 0.0]
    assert roof_shift(grids, [])["buildings"] == 0


@pytest.mark.parametrize("road,beside,facing", [(0.0, 0.15, 1.0), (0.15, 0.0, -1.0)])
def test_the_face_between_road_and_lawn_is_drawn_once_toward_the_lower_side(road, beside, facing):
    from types import SimpleNamespace

    level = {"road": road, "beside": beside}
    rasters = SimpleNamespace(sides=object(),
                              ground_z=lambda x, y, side: np.full(np.shape(x), level[side]))
    scene = Scene()
    lawn = shapely.box(10, 0, 20, 10)
    add_lips(scene, [(shapely.box(0, 0, 10, 10), "road", None), (lawn, "grass", None)], rasters,
             (5, 1, 15, 9))
    v, f = next(iter(scene.parts.values())).arrays()
    n = np.cross(v[f[:, 1]] - v[f[:, 0]], v[f[:, 2]] - v[f[:, 0]])
    at = v[f].mean(axis=1)
    shared = np.abs(at[:, 0] - 10) < 0.01               # the road lies west of the lawn
    assert shared.any() and np.all(np.sign(n[shared, 0]) == -facing)
