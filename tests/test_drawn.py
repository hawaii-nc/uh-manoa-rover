"""Buildings read off a floor plan's own line work: the reader, the roofs, the geometry."""

import json
import math

import numpy as np
import pytest
from shapely.geometry import LineString, Point, Polygon, box
from shapely.ops import unary_union

from campus_rover.drawnbuild import build_drawn, window_heights
from campus_rover.meshkit import Scene
from campus_rover.style import Style
from campus_rover.twin import drawing, drawn, planes, posts
from campus_rover.twin.data import Grids


def grids(size=(60.0, 40.0), res=0.5, roof=None, ground=10.0):
    """Flat ground at `ground` with whatever `roof(x, y)` says over it (NaN = nothing)."""
    cols, rows = int(size[0] / res), int(size[1] / res)
    x = (np.arange(cols) + 0.5) * res
    y = size[1] - (np.arange(rows) + 0.5) * res
    X, Y = np.meshgrid(x, y)
    dtm = np.full(X.shape, ground)
    dsm = np.full(X.shape, np.nan) if roof is None else np.asarray(roof(X, Y), float)
    return Grids(0.0, size[1], res, dtm, dsm, np.nan_to_num(dsm - dtm))


def on(p: Polygon, X, Y):
    x0, y0, x1, y1 = p.bounds
    return (X > x0) & (X < x1) & (Y > y0) & (Y < y1)


def room(level, p, runs=None):
    ring = list(p.exterior.coords)[:-1]
    if not Polygon(ring).exterior.is_ccw:
        ring = ring[::-1]
    f = drawing.Floor(level)
    walls = [[("wall", 0.0, math.dist(a, b), [])]
             for a, b in zip(ring, ring[1:] + ring[:1], strict=True)]
    for i, r in (runs or {}).items():
        walls[i] = r
    f.solid = [(ring, walls)]
    f.slab = [p]
    return f


# ---------------------------------------------------------------------------- the reader

def test_the_wall_pen_is_the_heaviest_one_that_draws_much():
    assert drawing.wall_pen({0.36: 9000, 0.6: 4000, 2.5: 60}) == 0.6     # a title rule is heavy
    assert drawing.wall_pen({}) == 1.2


def test_a_wall_drawn_with_a_window_reads_as_one():
    a, b = (0.0, 0.0), (20.0, 0.0)                       # feet, room on the left
    thick = np.array([(0, -0.5, 6, -0.5), (14, -0.5, 20, -0.5)], float)
    thin = np.array([(6, -0.4, 14, -0.4), (6, -0.6, 14, -0.6)], float)
    runs = drawing.edge_runs(a, b, thick, thin, [])
    kinds = [k for k, *_ in runs]
    assert kinds == ["wall", "glass", "wall"]
    lo, hi = next((lo, hi) for k, lo, hi, _ in runs if k == "glass")
    assert lo == pytest.approx(6, abs=0.3) and hi == pytest.approx(14, abs=0.3)


def test_steps_outside_the_door_are_found_and_those_in_a_room_are_not():
    rooms = [box(0, 0, 30, 20)]
    outside = [(10, -1 - k, 15, -1 - k) for k in range(6)]
    inside = [(3, 5 + k, 8, 5 + k) for k in range(8)]
    thin = np.array(outside + inside, float)
    assert drawing.find_flights(thin, []) == []          # nothing open to look in
    found = drawing.find_flights(thin, [], rooms=rooms)
    assert len(found) == 1 and found[0][3] == 6


def test_a_wandering_outline_is_straightened():
    ragged = Polygon([(0, 0), (20, 0.2), (40, 0), (40, 25), (22, 25.3), (0, 25)])
    straight = drawing.true_up(ragged, [0.0])
    assert straight.symmetric_difference(box(0, 0, 40, 25)).area < 12
    xs, ys = np.array(straight.exterior.coords).T
    turn = np.degrees(np.arctan2(np.diff(ys), np.diff(xs))) % 90
    assert np.all((turn < 0.5) | (turn > 89.5))


# ----------------------------------------------------------------------------- the roofs

def test_a_gable_is_two_planes_meeting_on_its_ridge():
    p = box(10, 10, 40, 22)
    g = grids(roof=lambda X, Y: np.where(on(p, X, Y), 16.0 - 0.4 * np.abs(Y - 16), np.nan))
    found = planes.fit(p, g)
    assert len(found) == 2
    cut = planes.facets(p, found, g)
    assert len(cut) == 2 and unary_union([q for q, _ in cut]).area == pytest.approx(p.area, rel=.01)
    shared = cut[0][0].intersection(cut[1][0])
    assert abs(shared.centroid.y - 16) < 0.15 and shared.area < 0.05
    assert shared.bounds[2] - shared.bounds[0] == pytest.approx(30, abs=0.3)
    assert planes.miss(cut, g) < 0.05


def test_a_hip_roof_has_four_sides_and_a_flat_one_none():
    p = box(10, 10, 40, 22)

    def hip(X, Y):
        edge = np.minimum.reduce([X - 10, 40 - X, Y - 10, 22 - Y])
        return np.where(on(p, X, Y), 13 + 0.45 * edge, np.nan)

    g = grids(roof=hip)
    assert len(planes.facets(p, planes.fit(p, g), g)) == 4
    flat = grids(roof=lambda X, Y: np.where(on(p, X, Y), 14.0, np.nan))
    assert planes.fit(p, flat) is None


def test_a_roof_side_never_runs_up_past_the_ridge():
    # Hemenway Hall: a corner line that stopped short of the ridge left two sides as one, and
    # the roof rose 20 m too high at its far end; here a tree hides where the lines meet
    p = box(6, 6, 46, 26)

    def lidar(X, Y):
        sides = np.minimum.reduce([X - 6, 46 - X, Y - 6, 26 - Y])
        z = np.where(on(p, X, Y), 16 + 0.5 * sides, np.nan)
        return np.where(np.hypot(X - 16, Y - 16) < 5, 27 + np.sin(3 * X) * np.cos(2 * Y), z)
    g = grids((52.0, 32.0), roof=lidar)
    cut = planes.facets(p, planes.fit(p, g), g)
    assert len(cut) == 4 and sum(q.area for q, _ in cut) == pytest.approx(p.area, rel=0.01)
    assert max(a * x + b * y + c for q, (a, b, c) in cut for x, y in q.exterior.coords) < 21.3


def test_a_low_wing_beside_a_slope_is_not_part_of_it():
    roof, wing = box(10, 10, 30, 24), box(30, 13, 34, 21)

    def lidar(X, Y):
        z = np.where(on(roof, X, Y), 20 - 0.5 * np.abs(Y - 17), np.nan)
        return np.where(on(wing, X, Y), 13.0, z)
    g = grids((45.0, 35.0), roof=lidar)
    p = unary_union([roof, wing])
    sides = [(0.0, 0.5, 11.5), (0.0, -0.5, 28.5)]
    # the floor above stops at x = 30, so the roof may step there
    cut = planes.facets(p, sides, g, [LineString([(30, 10), (30, 24)])])
    assert sum(q.area for q, _ in cut) == pytest.approx(p.area, rel=0.01)
    low = [q for q, _ in cut if q.contains(Point(32, 15)) or q.contains(Point(32, 19))]
    assert low and all(q.bounds[0] > 29.9 for q in low)


def test_a_tree_over_one_corner_does_not_make_a_roof_side():
    p = box(10, 10, 40, 22)
    rng = np.random.default_rng(1)

    def roof(X, Y):
        z = np.where(on(p, X, Y), 16.0 - 0.4 * np.abs(Y - 16), np.nan)
        crown = np.hypot(X - 14, Y - 13) < 3.0
        return np.where(crown, 19 + 2 * rng.random(X.shape), z)

    g = grids(roof=roof)
    assert len(planes.facets(p, planes.fit(p, g), g)) == 2


def test_a_flat_roof_stands_out_as_far_as_the_lidar_says():
    walls, eaves = box(10, 10, 40, 22), box(10, 7.5, 40, 22)          # out to the south only
    g = grids(roof=lambda X, Y: np.where(on(eaves, X, Y), 14.0, np.nan))
    out = drawn.overhangs([walls], Polygon(), g, 10.0, 4.0)
    assert len(out) == 1
    x0, y0, x1, y1 = out[0].bounds
    assert y1 == pytest.approx(10, abs=0.1) and y0 == pytest.approx(7.5, abs=0.5)


def test_a_sloped_roof_carries_its_slope_past_the_walls():
    walls, eaves = box(10, 10, 40, 22), box(8.0, 8.0, 42, 24)
    g = grids(roof=lambda X, Y: np.where(on(eaves, X, Y), 14.0 + 0.1 * (Y - 10), np.nan))
    f = room(1, walls)
    heights = dict(grade=10.0, floor_z={"1": 0.0}, regions={}, floor_to_floor_m=4.0)
    found = drawn.roofs({1: f}, heights, g, walls)
    slope = [r for r in found if r["kind"] == "slope"]
    assert len(slope) == 1 and slope[0]["poly"].area > walls.area * 1.2
    a, b, x, y, z = slope[0]["plane"]
    assert b == pytest.approx(0.1, abs=0.01) and abs(a) < 0.01
    assert z + b * (10 - y) == pytest.approx(4.0, abs=0.05)
    assert not [r for r in found if r["kind"] in ("roof", "eave")]


def test_a_dome_is_draped_not_flattened():
    p = Polygon([(30 + 15 * math.cos(t), 20 + 15 * math.sin(t))
                 for t in np.linspace(0, 2 * math.pi, 49)[:-1]])
    g = grids(roof=lambda X, Y: np.where(np.hypot(X - 30, Y - 20) < 15,
                                         24 - 0.03 * np.hypot(X - 30, Y - 20) ** 2, np.nan))
    assert planes.sloped(p, g)
    pts, tri = planes.drape(p, g)
    assert pts[:, 2].max() - pts[:, 2].min() > 4
    a, b, c = (pts[tri[:, i]] for i in range(3))
    assert (np.cross(b - a, c - a)[:, 2] > 0).all()                     # all face the sky


def test_a_room_with_nothing_under_it_is_dropped_and_named():
    ground, upper = room(1, box(0, 0, 20, 10)), room(2, box(0, 0, 20, 10))
    stray = box(40, 0, 46, 5)
    upper.slab.append(stray)
    upper.solid.append((list(stray.exterior.coords)[:-1], []))
    floors = {1: ground, 2: upper}
    said = drawn.supported(floors)
    assert len(floors[2].slab) == 1 and len(floors[2].solid) == 1
    assert said == ["level 2: 30 m2 with nothing under it"]


def test_a_wall_left_blank_on_one_sheet_takes_the_next_floors_windows():
    p = box(0, 0, 20, 10)
    lit = {1: [("wall", 0, 4, []), ("glass", 4, 16, [10]), ("wall", 16, 20, [])]}
    floors = {1: room(1, p), 2: room(2, p, lit), 3: room(3, p)}
    lent = drawn.lend_windows(floors)
    assert lent == {3: 12.0}                                # the ground floor is left alone
    assert [k for k, *_ in floors[3].solid[0][1][1]] == ["wall", "glass", "wall"]


def saved(tmp_path, **over):
    p = box(10, 10, 40, 22)
    doc = dict(number="9", grade=10.0, floor_z={"1": 0.0}, storey_m=4.0, fit_iou=0.9,
               unplaced=[], floors=[drawing.to_json(room(1, p))],
               roofs=[dict(poly=drawn._rings(p), z=4.0, over=1, kind="roof")])
    path = tmp_path / "drawn.json"
    path.write_text(json.dumps({**doc, **over}))
    return path


def test_a_plan_that_did_not_fit_is_not_built(tmp_path):
    assert drawn.load(saved(tmp_path))["floors"][1].slab
    assert drawn.load(saved(tmp_path, fit_iou=0.5)) is None
    assert drawn.load(saved(tmp_path, unplaced=["B"])) is None
    assert drawn.load(tmp_path / "missing.json") is None


# -------------------------------------------------------------------------- the geometry

def style(**over):
    base = dict(id="x", name="X", tier="A", sources=["a photo"], corridors="open",
                notes="photo", wall="#cccccc", trim="#888888")
    return Style.from_dict({**base, **over})


def built(doc, st):
    scene = Scene()
    report = build_drawn(scene, "buildings/x", doc, st,
                         lambda x, y: np.full(np.shape(x), 10.0) if np.ndim(x) else 10.0)
    return scene, report


def extent(scene, material):
    got = [m.arrays()[0] for (_, _, mat), m in scene.parts.items()
           if mat.startswith(material) and m.verts]
    return np.vstack(got) if got else np.zeros((0, 3))


def doc_of(tmp_path, runs=None, roof=None, air=None, flights=None):
    p = box(10, 10, 40, 22)
    f = room(1, p, runs)
    if air is not None:
        f.air, f.slab = [air], [unary_union([p, air])]
        f.rails = [[(10.0, 8.0), (40.0, 8.0)]]
    f.flights = flights or []
    roofs = [dict(poly=drawn._rings(p), z=4.0, over=1, kind="roof")] if roof is None else roof
    return drawn.load(saved(tmp_path, floors=[drawing.to_json(f)], roofs=roofs))


def test_a_window_is_cut_where_the_plan_has_it(tmp_path):
    runs = {1: [("wall", 0, 10, []), ("glass", 10, 20, []), ("wall", 20, 30, [])]}
    doc = doc_of(tmp_path, runs)
    side = next(i for i, runs in enumerate(doc["floors"][1].solid[0][1])
                if any(k == "glass" for k, *_ in runs))
    scene, report = built(doc, style())
    assert report["windows"] == 1 and "0.18" in report["guesses"]
    glass = extent(scene, "glass")
    ring = doc["floors"][1].solid[0][0]
    a, b = np.array(ring[side]), np.array(ring[(side + 1) % 4])
    along = (glass[:, :2] - a) @ ((b - a) / np.hypot(*(b - a)))
    assert along.min() == pytest.approx(10, abs=0.05) and along.max() == pytest.approx(20, abs=.05)


def test_a_gable_end_wall_rises_to_the_ridge(tmp_path):
    south, north = box(10, 10, 40, 16), box(10, 16, 40, 22)
    roof = [dict(poly=drawn._rings(south), plane=(0.0, 0.4, 25, 13, 4.2), z=4.2, over=1,
                 kind="slope"),
            dict(poly=drawn._rings(north), plane=(0.0, -0.4, 25, 19, 4.2), z=4.2, over=1,
                 kind="slope")]
    scene, _ = built(doc_of(tmp_path, roof=roof), style())
    walls = extent(scene, "wall")
    end = walls[np.abs(walls[:, 0] - 10) < 0.01]
    assert end[:, 2].max() == pytest.approx(10 + 5.4 - 0.1, abs=0.1)     # the ridge
    long = walls[(np.abs(walls[:, 1] - 10) < 0.01) & (walls[:, 0] > 12) & (walls[:, 0] < 38)]
    assert not len(long) or long[:, 2].max() < 10 + 3.2                  # the eave


def test_a_ridge_that_ends_over_a_hip_gets_its_gable(tmp_path):
    """Two sides rise to a ridge and stop at x = 16, over a hip that comes up from the west."""
    def side(p, plane):
        return dict(poly=drawn._rings(p), plane=plane, z=4.2, over=1, kind="slope")

    roof = [side(box(16, 10, 40, 16), (0.0, 0.4, 25, 13, 4.2)),
            side(box(16, 16, 40, 22), (0.0, -0.4, 25, 19, 4.2)),
            side(box(10, 10, 16, 22), (0.1, 0.0, 10, 16, 3.0))]
    for vents in (False, True):
        scene, _ = built(doc_of(tmp_path, roof=roof), style(gable_louvres=vents))
        walls = extent(scene, "wall")
        end = walls[(np.abs(walls[:, 0] - 16) < 0.01) & (walls[:, 2] > 13.55)]
        assert end[:, 2].max() == pytest.approx(15.4, abs=0.01)             # up to the ridge
        assert end[:, 2].min() == pytest.approx(13.6, abs=0.05)             # off the hip
        trim = extent(scene, "trim")
        slats = trim[(np.abs(trim[:, 0] - 15.93) < 0.01) & (trim[:, 2] > 13.6)]
        assert bool(len(slats)) is vents


def test_a_raised_floor_stands_on_posts_with_steps_and_a_rail(tmp_path):
    steps = [((20.0, 7.9), (0.0, -1.8), (1.5, 0.0), 6)]
    doc = doc_of(tmp_path, air=box(10, 8, 40, 10), flights=steps)
    scene, report = built(doc, style(raised_m=1.0, railing="mesh", rail="#665544"))
    walls = extent(scene, "wall")
    assert walls[:, 2].min() == pytest.approx(10 + 1.0 - 0.35, abs=0.02)  # nothing hangs lower
    assert extent(scene, "floor")[:, 2].min() < 10                       # the posts reach down
    assert report["steps"] == 5 and report["rail_m"] > 25
    flat, _ = built(doc_of(tmp_path), style())
    assert extent(flat, "wall")[:, 2].min() < 10


def test_new_style_fields_are_checked():
    for bad in (dict(raised_m=9), dict(raised="stilts"), dict(panel={"color": "red", "share": .5}),
                dict(panel={"color": "#ffffff"}), dict(hood_m=5), dict(railing="rope"),
                dict(ledges=[[1, 0, .2]]), dict(fixtures=[{"kind": "louvre"}]), dict(tables="x")):
        with pytest.raises(ValueError):
            style(**bad)
    ok = style(panel={"color": "#ffffff", "share": 0.6, "back": "#eeeeee"}, raised_m=1.2)
    assert ok.panel["share"] == 0.6


def test_window_heights_stay_inside_the_storey():
    for kind in ("grid", "ribbon", "slit", "curtain"):
        sill, head = window_heights(style(windows=kind), 3.6, False)
        assert 0 < sill < head < 3.6


# ------------------------------------------------------- sheets of a building in parts

def two_sheets(east=(0, 0)):
    """A 200 x 60 ft building on two sheets, the east half 40 ft shorter than the west."""
    west, short = box(0, 0, 100, 60), box(*east, east[0] + 100, east[1] + 30)
    return {"levels": {"1": {"parts": {"A": west.wkt, "B": short.wkt}}},
            "groups": {"A": {"1": 1}, "B": {"1": 2}}, "unplaced_groups": ["B"]}


def test_sheets_with_no_match_line_are_laid_out_inside_the_footprint():
    from campus_rover.twin.place import FT, puzzle

    foot = Polygon([(0, 0), (200, 0), (200, 30), (100, 30), (100, 60), (0, 60)])
    foot = Polygon([(500 + x * FT, 900 + y * FT) for x, y in foot.exterior.coords])
    over, pose, shifts = puzzle(two_sheets(), foot, prior=0.0, aligned=(0.0, 180.0))
    assert over > 0.93 and pose[0] == 0.0
    assert shifts["B"] == pytest.approx([100, 0], abs=3)


def test_a_key_plan_puts_a_part_that_would_fit_in_two_places():
    from campus_rover.twin.place import FT, puzzle

    stacked = {"levels": {"1": {"parts": {n: box(0, 0, 100, 60).wkt for n in "AB"}}},
               "groups": {"A": {"1": 1}, "B": {"1": 2}}, "unplaced_groups": ["A", "B"]}
    foot = box(0, 0, 200 * FT, 60 * FT)
    for keys, sign in (({"A": [0.25, 0.5], "B": [0.75, 0.5]}, 1),
                       ({"A": [0.75, 0.5], "B": [0.25, 0.5]}, -1)):
        _, _, shifts = puzzle(stacked, foot, prior=0.0, aligned=(0.0,), keys=keys)
        assert sign * (shifts["B"][0] - shifts["A"][0]) == pytest.approx(100, abs=4)


def test_a_plan_that_overlaps_little_is_used_only_when_the_lidar_or_somebody_backs_it():
    good = dict(fit_iou=0.62, covers=0.95, standing=0.9)
    assert drawn.fits(dict(fit_iou=0.8)) and drawn.fits(good)
    assert not drawn.fits({**good, "standing": 0.2})             # past the outline: open ground
    assert not drawn.fits(dict(fit_iou=0.62)) and not drawn.fits({**good, "fit_iou": 0.5})
    assert drawn.fits(dict(fit_iou=0.62, accepted="looked at against the lidar"))
    assert not drawn.fits(dict(fit_iou=0.9, unplaced=["B"]))


def test_the_thumbnail_of_the_whole_building_is_found_with_its_red_box():
    pymupdf = pytest.importorskip("pymupdf")
    from campus_rover.twin.sheets import key_box, key_plan

    page = pymupdf.open().new_page(width=1200, height=800)
    assert key_box(page) is None
    for x in range(1000, 1100, 20):
        page.draw_rect(pymupdf.Rect(x, 600, x + 20, 640), color=None, fill=(0.7, 0.8, 0.9))
    for x0, y0, x1, y1 in ((1060, 600, 1100, 600), (1060, 640, 1100, 640),
                           (1060, 600, 1060, 640), (1100, 600, 1100, 640)):
        for t in (0.0, 0.5):                                     # dashes
            page.draw_line((x0 + t * (x1 - x0), y0 + t * (y1 - y0)),
                           (x0 + (t + 0.4) * (x1 - x0), y0 + (t + 0.4) * (y1 - y0)),
                           color=(1, 0, 0))
    share, whole = key_plan(page)
    assert share == pytest.approx([0.8, 0.5], abs=0.06)
    assert whole == pytest.approx((1000, 600, 1100, 640), abs=3)


def test_columns_take_the_wall_s_colour_unless_a_photograph_says_otherwise():
    f = room(1, box(10, 10, 30, 20))
    f.piers = [box(8, 14, 8.5, 14.5)]
    f.slab = [box(7, 10, 30, 20)]
    doc = dict(floors={1: f}, grade=10.0, storey_m=4.0, floor_z={}, stairs=[], fit_iou=0.9,
               roofs=[dict(over=1, kind="roof", z=14.0, poly=box(7, 10, 30, 20))])
    for style, dark in ((Style(id="a", trim="#101010", wall="#f0f0f0"), False),
                        (Style(id="b", trim="#f0f0f0", wall="#f0f0f0", pier="#101010"), True)):
        scene = Scene()
        build_drawn(scene, "g", doc, style, lambda x, y: np.full(np.shape(x), 10.0))
        near = [m for (g, _, m), mesh in scene.parts.items() if g == "g" and mesh.verts and (
            np.abs(np.vstack(mesh.verts)[:, :2] - (8, 14)).max(axis=1) < 0.02).any()]
        assert near
        assert any(max(scene.materials[m]["color"]) < 0.1 for m in near) == dark


# --------------------------------------------------------- columns standing free of the walls

def square(x, y, w=2.0):
    c = [(x, y), (x + w, y), (x + w, y + w), (x, y + w)]
    return [(*p, *q) for p, q in zip(c, c[1:] + c[:1], strict=True)]


def test_columns_repeat_bay_after_bay_and_a_table_does_not():
    grid = [line for x in (0, 28, 56) for y in (0, 28) for line in square(x, y)]
    lines = grid + square(13, 9) + square(40, 11, w=2.6) + [(0, 40, 60, 40)]
    found = posts.find_squares(lines)
    assert len(found) == 8
    kept = posts.on_a_grid(found)
    assert sorted((round(x), round(y)) for x, y, *_ in kept) == [
        (x + 1, y + 1) for x in (0, 28, 56) for y in (0, 28)]


def test_only_columns_that_show_and_carry_something_are_kept():
    found = [(1.0, 1.0, 2.0, 0.0), (29.0, 1.0, 2.0, 0.0), (57.0, 1.0, 2.0, 0.0)]
    shapes = posts.clear_of_rooms(found, [box(20, -10, 40, 10)], [box(56, 0, 58, 2)])
    assert [p.centroid.x for p in shapes] == [1.0]     # one is in a room, one a pier already
    low, up = drawing.Floor(1), drawing.Floor(2)
    low.slab, up.slab = [box(20, -10, 40, 10)], [box(0, -10, 40, 10)]
    low.posts = [box(0, 0, 2, 2), box(-30, 0, -28, 2)]        # the grid drawn on past the edge
    assert [p.bounds[0] for p in posts.carried({1: low, 2: up})[1]] == [0.0]


def test_a_free_column_reaches_the_floor_over_it(tmp_path):
    low, up = room(1, box(10, 10, 30, 22)), room(2, box(10, 10, 40, 22))
    low.posts = [box(38, 20, 38.6, 20.6)]
    roofs = [dict(poly=drawn._rings(box(10, 10, 40, 22)), z=8.0, over=2, kind="roof")]
    doc = drawn.load(saved(tmp_path, floors=[drawing.to_json(low), drawing.to_json(up)],
                           floor_z={"1": 0.0, "2": 4.0}, roofs=roofs))
    assert len(doc["floors"][1].posts) == 1
    scene, report = built(doc, style(pier="#112233"))
    got = np.vstack([m.arrays()[0] for m in scene.parts.values() if m.verts])
    column = got[(np.abs(got[:, 0] - 38.3) < 0.31) & (np.abs(got[:, 1] - 20.3) < 0.31)]
    assert column[:, 2].min() <= 10.0 and column[:, 2].max() == pytest.approx(13.6, abs=0.05)
    assert report["piers"] >= 1


def test_a_plan_building_takes_a_portal_and_a_ledge_over_its_windows(tmp_path):
    runs = {0: [("wall", 0, 2, []), ("glass", 2, 6, []), ("wall", 6, 7, []),
                ("glass", 7, 11, []), ("wall", 11, 12, [])]}
    front = dict(line=[18, 22, 12, 22], parts=[
        dict(kind="panel", z=[0, 3.0], s=[1, 2], out_m=0.85, color="#b9b2a6")])
    doc = doc_of(tmp_path, runs)
    assert any(k == "glass" for r in doc["floors"][1].solid[0][1] for k, *_ in r)
    bare, _ = built(doc, style(shading="none"))
    dressed, _ = built(doc, style(shading="ledges", fronts=[front]))
    assert len(extent(dressed, "trim")) > len(extent(bare, "trim"))
    everything = np.vstack([m.arrays()[0] for m in dressed.parts.values() if m.verts])
    assert everything[:, 1].max() == pytest.approx(22.85, abs=0.02)


def test_reading_one_sheet_leaves_the_next_one_drawn_as_smoothly():
    pymupdf = pytest.importorskip("pymupdf")
    from campus_rover.twin.sheets import smoothing

    before = pymupdf.TOOLS.show_aa_level()["graphics"]
    with pytest.raises(RuntimeError), smoothing(0):
        assert pymupdf.TOOLS.show_aa_level()["graphics"] == 0
        raise RuntimeError
    assert pymupdf.TOOLS.show_aa_level()["graphics"] == before


def test_the_better_of_two_readings_of_a_plan_is_kept():
    pick = drawn.better_fit
    assert pick({0: dict(iou=0.93), 8: dict(iou=0.81)}) == 0
    assert pick({0: dict(iou=0.87), 8: dict(iou=0.93)}) == 8
    assert pick({0: dict(iou=0.9592, stranded_ft={"8": [13.3, -28.7]}), 8: dict(iou=0.9601)}) == 8
    assert pick({0: dict(iou=0.90001), 8: dict(iou=0.90002)}) == 0
    # half a bay out where the sheets join, however well it covers the outline
    assert pick({0: dict(iou=0.938), 8: dict(iou=0.948)}, {0: 0.0, 8: 0.45}) == 0


def test_a_join_half_a_bay_out_breaks_the_beat_of_the_columns():
    west = [(9.14 * i, y) for i in range(7) for y in (0.0, 36.6)]
    good = west + [(9.14 * i, y) for i in range(7, 14) for y in (0.0, 36.6)]
    bad = west + [(9.14 * i - 4.85, y) for i in range(7, 14) for y in (0.0, 36.6)]
    assert posts.out_of_step(good, 0.0) == pytest.approx(0.0)
    assert posts.out_of_step(bad, 0.0) > 0.4
    c, s = math.cos(math.radians(2.5)), math.sin(math.radians(2.5))
    turned = [(c * x - s * y + 6e5, s * x + c * y + 2e6) for x, y in good]
    assert posts.out_of_step(turned, 2.5) == pytest.approx(0.0)
    assert posts.out_of_step(good[:5], 0.0) == 0.0            # too few to have a beat


def test_a_terrace_gets_its_rail_where_the_storey_above_steps_back(tmp_path):
    low, up = room(1, box(10, 10, 40, 22)), room(2, box(10, 16, 40, 22))
    roofs = [dict(poly=drawn._rings(box(10, 10, 40, 16)), z=4.0, over=1, kind="roof"),
             dict(poly=drawn._rings(box(10, 16, 40, 22)), z=8.0, over=2, kind="roof")]
    doc = drawn.load(saved(tmp_path, floors=[drawing.to_json(low), drawing.to_json(up)],
                           floor_z={"1": 0.0, "2": 4.0}, roofs=roofs))
    look = dict(railing="piped", rail="#eeeeee")
    scene, report = built(doc, style(terraces=[1], **look))
    assert report["rail_m"] == pytest.approx(30 + 2 * 5.1, abs=1.0)     # not along the wall
    pipe = extent(scene, "pipe")
    assert pipe[:, 1].max() < 15.5 and pipe[:, 1].min() < 10.2
    assert pipe[:, 2].max() == pytest.approx(14.0 + 1.07 - 0.45, abs=0.02)   # over the edge
    _, bare = built(doc, style(**look))
    assert bare["rail_m"] == 0
    with pytest.raises(ValueError):
        style(terraces=["2"])


def test_a_roof_the_lidar_took_off_a_tree_comes_down_to_the_buildings_own():
    from shapely.geometry import box

    from campus_rover.drawnbuild import under

    roofs = [dict(kind="roof", over=1, z=3.7, poly=box(0, 0, 30, 30)),
             dict(kind="roof", over=1, z=3.0, poly=box(30, 0, 33, 3)),
             dict(kind="cover", over=1, z=12.8, poly=box(0, 30, 5, 48)),
             dict(kind="house", over=1, z=9.8, poly=box(3, 40, 5, 43))]
    assert [(r["kind"], r["z"]) for r in under(roofs, 5.0)] == [
        ("roof", 3.7), ("roof", 3.0), ("cover", 3.7)]
    assert roofs[2]["z"] == 12.8                             # the reading itself is untouched
