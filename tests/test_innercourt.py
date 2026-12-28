"""The open hall inside a building over a terrace: where it is, what hangs in it, who can walk."""

import math

import networkx as nx
import numpy as np
import pytest
from shapely.geometry import LineString, Point, Polygon, box

from campus_rover import fronts
from campus_rover.buildgen import generate_building
from campus_rover.graph import CampusGraph
from campus_rover.innercourt import Beams, Court, check, hall_seats
from campus_rover.lidar import Rasters
from campus_rover.massing import building_massing
from campus_rover.meshkit import Mesh, Scene
from campus_rover.style import Style
from campus_rover.undercroft import find_undercrofts, raise_ground

HALL, DECK, LEVEL, ROOF = box(10, 10, 50, 40), box(50, 20, 56, 30), 2.4, 12.0
ROOMS = [box(10, 10, 14, 40), box(14, 10, 26, 14)]       # round the court's outer sides
WELL, COLUMN = box(18, 24, 22, 27), box(25, 31, 25.6, 31.6)
SPEC = {
    "level_at": [53.0, 25.0],
    "beams": {"through": [20.0, 20.0], "along": [20.0, 20.0, 30.0, 20.0], "every_m": 3.0},
    "inside": {"wall": "#d9d0bb"},
    "court": {"edge": [26.0, 10.0, 26.0, 40.0], "skylights": [[20.0, 20.0]], "flags_m": 0.5,
              "opening": [20.0, 25.5]},
}


@pytest.fixture()
def hall():
    """A hall over a terrace. West of x = 26 its floor is left out; the roof stops at x = 14."""
    n = 160
    dtm, bldg = np.zeros((n, n)), np.full((n, n), np.nan)
    g = (np.arange(n) + 0.5) * 0.5
    x, y = np.meshgrid(g, g)
    bldg[(x > 10) & (x < 50) & (y > 10) & (y < 40)] = ROOF
    bldg[(x > 10) & (x < 14) & (y > 10) & (y < 40)] = 8.0
    bldg[(x > 50) & (x < 56) & (y > 20) & (y < 30)] = LEVEL
    r = Rasters(0.0, 0.0, 0.5, dtm, bldg, np.full((n, n), np.nan), np.full((n, n), 0.4),
                np.ones((n, n), int))
    outline, walked = HALL.union(DECK), HALL.union(DECK)
    for solid in (*ROOMS, WELL, COLUMN):
        walked = walked.difference(solid)
    features = [(walked, "walkway", None), *[(s, "building_slab", None)
                                             for s in (*ROOMS, WELL, COLUMN)]]
    style = Style(id="hall", floors=3, windows="panels", infill="#6b6f5f", bay_m=8.0,
                  walkway_under="open", undercroft=SPEC)
    croft, = find_undercrofts([("hall", outline)], {"hall": style}, features, r)
    massing = building_massing(outline, r)
    raise_ground(r, [croft])
    return croft, style, massing, r


def test_the_court_is_the_survey_s_floor_beyond_the_edge(hall):
    court = Court(hall[0], SPEC["court"])
    assert court.region.area == pytest.approx(12 * 26, rel=0.03)        # its rooms are not in it
    assert court.hole.equals(WELL) and len(court.columns) == 1
    assert court.gallery.bounds[0] == pytest.approx(26.0)               # on the building's side


def test_beams_keep_one_grid_wherever_they_are_drawn():
    beams = Beams(SPEC["beams"])
    assert [tuple(round(v, 6) for v in p) for p in beams.cells(box(19, 19, 24, 21))] == [
        (20.0, 20.0), (23.0, 20.0)]
    assert beams.draw(Mesh(), box(20, 20, 26, 26), 5.0, 0.5, 0.3) == pytest.approx(4 * 6.0)


def test_the_hall_is_built_and_what_hides_it_is_not(hall):
    croft, style, massing, r = hall
    scene = Scene()
    info = generate_building(scene, "buildings/hall", massing, style, croft=croft,
                             ground_z=r.ground_z)
    court = info["undercroft"]["court"]
    assert court["flags"] > 40 and court["height_m"] > 7 and info["undercroft"]["ceiling_lamps"]
    # no ceiling of the low part hangs in the court: the first thing over a head is the roof
    middle = Point(17.0, 32.0)
    for (_, cls, _), mesh in scene.parts.items():
        v, f = mesh.arrays()
        if cls != "building" or not len(f):
            continue
        for tri in v[f]:
            z = tri[:, 2]
            if np.ptp(z) < 1e-6 and 3.0 < z[0] < 10.0:
                assert not Polygon(tri[:, :2]).buffer(-1e-3).contains(middle)


def test_tables_keep_clear_of_walkers_walls_and_the_stairs(hall):
    croft = hall[0]
    g = nx.Graph()
    g.add_node("a", x=16.0, y=16.0)
    g.add_node("b", x=24.0, y=38.0)
    g.add_edge("a", "b")
    walk = LineString([(16, 16), (24, 38)])
    seats = hall_seats(croft, SPEC, CampusGraph(g))
    assert len(seats) >= 6
    for x, y, _ in seats:
        p = Point(x, y)
        assert walk.distance(p) >= 1.4 and WELL.distance(p) >= 1.4 and COLUMN.distance(p) >= 1.4
        assert all(room.distance(p) >= 1.4 for room in ROOMS)
    assert not hall_seats(croft, {"level_at": [0, 0]}, None)


@pytest.mark.parametrize("wrong", [
    {"beams": SPEC["beams"]}, {"level_at": [1, 2], "court": SPEC["court"]},
    {"level_at": [1, 2], "beams": {"through": [0, 0]}}, {"level_at": [1, 2], "inside": {"a": "b"}},
])
def test_a_sheet_that_says_it_wrong_is_told_so(wrong):
    assert check(wrong) and not check(SPEC)


def test_a_loggia_opens_the_wall_and_stands_a_room_behind_it():
    front = {"line": [0, 0, 10, 0], "parts": [
        {"kind": "loggia", "s": [2, 6], "z": [4, 6], "deep_m": 3.0}]}
    assert fronts.check(front) is None
    assert fronts.holes([front], (0.0, 0.0), (10.0, 0.0)) == [(2.0, 6.0, 4, 6)]
    assert fronts.holes([front], (10.0, 0.0), (0.0, 0.0)) == [(4.0, 8.0, 4, 6)]
    assert fronts.holes([front], (4.0, 0.0), (4.0, 0.5)) == [(0.0, 0.5, 4, 6)]      # a jog in it
    assert not fronts.holes([front], (0.0, 5.0), (10.0, 5.0))

    mesh = Mesh()
    p, q = (0.0, 0.0), (10.0, 0.0)
    fronts.Cut(mesh, p, q, 100.0, [(2.0, 6.0, 4, 6)]).wall(p, q, 100.0, 109.0)
    v, f = mesh.arrays()
    area = sum(np.linalg.norm(np.cross(b - a, c - a)) / 2 for a, b, c in v[f])
    assert area == pytest.approx(10 * 9 - 4 * 2)

    scene = Scene()
    fronts.build(scene, "buildings/b", 0.0, [front],
                 {"glass": "#333333", "trim": "#dddddd", "frame": "#222222"}, lambda x, y: 0.0)
    pts = np.vstack([m.arrays()[0] for m in scene.parts.values()])
    assert pts[:, 1].max() == pytest.approx(3.0) and math.isclose(pts[:, 1].min(), 0.0)
