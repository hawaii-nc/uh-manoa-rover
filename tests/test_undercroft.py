"""A building lifted over a terrace: its level from the lidar, its outline from the survey."""

from dataclasses import replace

import numpy as np
import pytest
from shapely.geometry import Point, box

from campus_rover.buildgen import generate_building
from campus_rover.ground import add_landcover
from campus_rover.lidar import Rasters
from campus_rover.massing import building_massing
from campus_rover.meshkit import Scene
from campus_rover.style import Style
from campus_rover.undercroft import (
    deck_level,
    edge_strips,
    find_undercrofts,
    on_levels,
    raise_ground,
)

HALL = box(10, 10, 50, 40)          # the upper floors
DECK = box(50, 20, 56, 30)          # the same terrace, out past the roof
LEVEL, ROOF = 2.4, 12.0        # under a storey, so surveyed ground at 0 m is still the terrace


def ground():
    """Flat ground at 0 m, a hall roofed at 12 m, and its terrace showing beside it at 2.4 m."""
    n = 160
    dtm, bldg = np.zeros((n, n)), np.full((n, n), np.nan)
    g = (np.arange(n) + 0.5) * 0.5
    x, y = np.meshgrid(g, g)
    bldg[(x > 10) & (x < 50) & (y > 10) & (y < 40)] = ROOF
    bldg[(x > 50) & (x < 56) & (y > 20) & (y < 30)] = LEVEL
    return Rasters(0.0, 0.0, 0.5, dtm, bldg, np.full((n, n), np.nan), np.full((n, n), 0.4),
                   np.ones((n, n), int))


def survey():
    outline = HALL.union(DECK)
    room, column = box(30, 25, 50, 40), box(20, 24, 20.6, 24.6)
    treads = [box(16, 6 + 0.4 * i, 28, 6.4 + 0.4 * i) for i in range(20)]      # 6 m to 14 m
    walked = outline.difference(room).difference(column)
    for t in treads:
        walked = walked.difference(t)
    return outline, [(walked, "walkway", None), (room, "building_slab", None),
                     (column, "building_slab", None), *[(t, "stairs", None) for t in treads]]


def sheet(**kw):
    return Style(id="hall", floors=3, windows="panels", infill="#6b6f5f", bay_m=8.0,
                 walkway_under="open", slots=[1, 0],
                 undercroft={"level_at": [53.0, 25.0], **kw.pop("under", {})}, **kw)


@pytest.fixture()
def hall():
    outline, features = survey()
    r = ground()
    croft, = find_undercrofts([("hall", outline)], {"hall": sheet()}, features, r)
    return outline, features, r, croft


def test_the_level_is_read_where_the_terrace_is_in_the_open(hall):
    _, _, r, croft = hall
    assert deck_level(r, (53.0, 25.0)) == pytest.approx(LEVEL)
    assert deck_level(r, (70.0, 70.0)) is None                 # nothing stands there
    assert croft.z == pytest.approx(LEVEL)
    assert len(croft.rooms) == 1 and len(croft.columns) == 1   # a square under 3 m2 is a column
    assert not find_undercrofts([("hall", HALL)], {"hall": replace(sheet(), undercroft=None)},
                                survey()[1], r)


def test_walking_surface_a_storey_away_keeps_its_own_ground():
    outline, features = survey()
    r = ground()
    r.dtm[:] = LEVEL
    r.dtm[:, 80:] = 0.0                                        # the deck end stands over 0 m
    features.append((box(40, 10, 49, 20), "walkway", None))
    croft, = find_undercrofts([("hall", outline)], {"hall": sheet()},
                              [f for f in features if f[1] != "stairs"], r)
    assert all(f.raised for f in croft.floors)
    far = replace(sheet(), undercroft={"level_at": [30.0, 25.0]})      # the roof, 8 m higher
    croft, = find_undercrofts([("hall", outline)], {"hall": far}, features, r)
    assert not any(f.raised for f in croft.floors)


def test_the_ground_raster_gets_the_terrace_and_the_stairs_climb_to_it(hall):
    _, _, r, croft = hall
    bare = r.dtm
    assert raise_ground(r, [croft]) > 1000
    assert np.all(bare == 0.0)                                 # the roofs keep the bare lidar
    assert r.ground_z(22.0, 30.0) == pytest.approx(LEVEL)
    assert r.ground_z(8.0, 30.0) == pytest.approx(0.0)         # the lawn beside it does not move
    up = [float(r.ground_z(22.0, y)) for y in (9.0, 10.5, 11.5, 12.5, 13.5, 15.0)]
    assert up[0] == pytest.approx(0.0, abs=0.3) and up[-1] == pytest.approx(LEVEL, abs=0.05)
    assert all(a <= b + 1e-6 for a, b in zip(up, up[1:], strict=False))
    assert croft.falls(57.0, 25.0, LEVEL) and not croft.falls(22.0, 13.0, LEVEL)
    assert not croft.falls(40.0, 30.0, LEVEL)                  # a room, not a drop


def test_surveyed_paving_is_cut_at_the_terrace_edge(hall):
    outline, features, r, croft = hall
    raise_ground(r, [croft])
    yard = box(0, 15, 20, 24)                                  # half lawn side, half terrace
    pieces = on_levels(yard, [croft], r.ground_z)
    assert sum(p.area for p, _ in pieces) == pytest.approx(yard.area, abs=0.1)
    levels = sorted(float(z(np.array([p.centroid.x]), np.array([p.centroid.y]))[0])
                    for p, z in pieces)
    assert levels[0] == pytest.approx(0.0) and levels[-1] == pytest.approx(LEVEL)
    scene = Scene()
    add_landcover(scene, features[:1], r, (0, 0, 80, 80), crofts=[croft])
    v = np.vstack([np.vstack(m.verts) for k, m in scene.parts.items() if k[1] == "walkway"])
    inside = v[(v[:, 0] > 20) & (v[:, 0] < 28)]
    assert np.allclose(inside[:, 2], LEVEL)


def test_the_upper_floors_span_the_terrace(hall):
    outline, _, r, croft = hall
    bare = replace(r)
    raise_ground(r, [croft])
    massing = building_massing(outline, bare)
    assert massing.height == pytest.approx(ROOF, abs=0.3)
    scene = Scene()
    info = generate_building(scene, "buildings/hall", massing, sheet(), croft=croft)
    under = info["undercroft"]
    assert under["rooms"] == 1 and under["columns"] == 1 and under["rail_m"] > 10
    walls = [m for (_, _, mat), m in scene.parts.items() if mat.startswith("wall")]
    v = np.vstack([np.vstack(m.verts) for m in walls])
    # on the west side nothing stands between the terrace and the floor above but posts
    west = v[(np.abs(v[:, 0] - 10) < 0.05) & (v[:, 1] > 16) & (v[:, 1] < 34)]
    assert not len(west[(west[:, 2] > LEVEL + 0.1) & (west[:, 2] < 7.5)])
    # the room's walls run from the terrace to that floor
    room = v[(np.abs(v[:, 0] - 30) < 0.05) & (v[:, 1] > 24) & (v[:, 1] < 38)]
    assert room[:, 2].min() < LEVEL and room[:, 2].max() == pytest.approx(8.0, abs=0.2)
    column = v[[Point(p[:2]).distance(box(20, 24, 20.6, 24.6)) < 0.01 for p in v]]
    assert column[:, 2].max() == pytest.approx(8.0, abs=0.2)


def test_a_thin_strip_in_the_open_is_an_edge_and_not_a_room():
    room, strip = box(0, 0, 8, 8), box(8, 3, 20, 3.2)
    solid = room.union(strip)
    edge, = edge_strips([solid], over=box(0, 0, 10, 8))
    assert edge.bounds == pytest.approx((10, 3, 20, 3.2), abs=0.01)     # as far as the roof runs
    assert not edge_strips([solid], over=box(0, 0, 30, 30))             # under a floor: a wall
    assert not edge_strips([room], over=box(50, 50, 51, 51))


def test_an_opening_can_run_up_through_the_next_floor(hall):
    outline, features, r, _ = hall
    tall = sheet(under={"tall_at": [[10.0, 30.0]]})
    croft, = find_undercrofts([("hall", outline)], {"hall": tall}, features, r)
    scene = Scene()
    generate_building(scene, "buildings/hall", building_massing(outline, r), tall, croft=croft)
    v = np.vstack([np.vstack(m.verts) for (_, _, mat), m in scene.parts.items()
                   if mat.startswith("trim")])
    assert np.any(np.abs(v[:, 2] - (ROOF - 1.25)) < 0.3)       # the void's own ceiling


def test_panels_fill_a_frame_and_leave_slots_of_glass():
    r = ground()
    massing = building_massing(HALL, r)
    scene = Scene()
    plain = replace(sheet(), undercroft=None, slots=[0])
    assert generate_building(scene, "buildings/a", massing, plain)["windows"] == 0
    assert any(mat.startswith("infill") for _, _, mat in scene.parts)
    slotted = generate_building(Scene(), "buildings/a", massing, replace(plain, slots=[2]))
    glazed = generate_building(Scene(), "buildings/a", massing,
                               replace(plain, glass_faces=["n", "s", "e", "w"]))
    assert slotted["windows"] > glazed["windows"] > 0
    assert generate_building(Scene(), "buildings/a", massing,
                             replace(plain, guesses=["post width"]))["guesses"] == ["post width"]


@pytest.mark.parametrize("bad", [
    {"windows": "panels"},                                              # no infill colour
    {"undercroft": {"tall_at": [[1, 2]]}, "walkway_under": "open"},     # no level
    {"undercroft": {"level_at": [1, 2]}},                               # no photograph says open
    {"glass_faces": ["up"]},
    {"slots": [9]},
])
def test_a_sheet_that_cannot_be_built_is_refused(bad):
    with pytest.raises(ValueError):
        Style.from_dict({"id": "x", **bad})


def test_walls_that_follow_the_mapped_outline_are_put_on_it():
    from shapely.affinity import rotate

    from campus_rover.massing import Block, building_massing, on_outline

    turned = rotate(HALL, 30, origin=(30, 25))
    r = ground()
    g = (np.arange(160) + 0.5) * 0.5
    x, y = np.meshgrid(g, g)
    import shapely

    r.dsm_bldg[:] = np.where(shapely.contains_xy(turned, x, y), ROOF, np.nan)
    block, = building_massing(turned, r).blocks
    assert len(block.polygon.exterior.coords) - 1 == 4         # four walls, not a staircase
    assert block.polygon.symmetric_difference(turned).area < 0.5
    # a wall between two roofs, and a gap in the outline, stay where they were measured
    west, east = box(10.4, 10.4, 29.0, 39.6), box(34.0, 10.4, 49.6, 39.6)
    a, b = on_outline([Block(west, 8.0), Block(east, 4.0)], HALL)
    assert a.polygon.bounds == pytest.approx((10, 10, 29.9, 40), abs=0.05)
    assert a.polygon.intersection(box(29.05, 12, 34, 38)).area < 0.1
    assert b.polygon.bounds == pytest.approx((33.1, 10, 50, 40), abs=0.05)
