"""Round columns off a plan, and the trim a masonry building wears."""

import copy
import json
import math

import numpy as np
import pytest
from shapely.geometry import Point, Polygon, box
from shapely.ops import unary_union

from campus_rover import trimwork
from campus_rover.drawnbuild import build_drawn
from campus_rover.meshkit import Scene
from campus_rover.style import Style
from campus_rover.twin import drawing, drawn, storeys
from campus_rover.twin.config import DEFAULTS

GRADE = 10.0


def arc(x, y, r, start=0.0, sweep=360.0, n=24):
    """An arc as UH's PDFs hold one: a string of short strokes, each end a little rounded."""
    t = np.radians(np.linspace(start, start + sweep, n + 1))
    p = np.round(np.c_[x + r * np.cos(t), y + r * np.sin(t)], 2)
    return [(*a, *b) for a, b in zip(p[:-1], p[1:], strict=True)]


# ---------------------------------------------------------------------------- the reader

def test_a_circle_drawn_in_short_strokes_is_a_column():
    found = drawing.find_rounds(arc(20, 30, 1.2) + [(0, 0, 40, 0), (0, 0, 0, 40)])
    assert len(found) == 1
    assert found[0] == pytest.approx((20, 30, 1.2), abs=0.03)


def test_half_a_circle_is_a_column_sunk_in_a_wall_and_a_door_swing_is_not():
    assert len(drawing.find_rounds(arc(5, 5, 1.2, 0, 180, 12))) == 1
    assert drawing.find_rounds(arc(5, 5, 2.0, 0, 90, 8)) == []


def test_the_front_of_a_toilet_is_not_a_thin_column():
    assert drawing.find_rounds(arc(5, 5, 0.55, 0, 250, 16)) == []
    assert len(drawing.find_rounds(arc(5, 5, 0.55, 0, 360, 16))) == 1      # Bilger's posts


def test_the_dot_a_label_s_line_ends_in_is_not_a_column():
    dot, post = (5.0, 5.0, 0.66), (20.0, 5.0, 0.5)
    lines = [(5.0, 5.0, 5.0, 14.0),                               # out of the dot's middle
             (10.0, 5.5, 19.5, 5.5), (20.5, 5.5, 30.0, 5.5)]      # a rail up to the post
    assert drawing.leader_dots([dot, post], lines) == [dot]
    assert drawing.leader_dots([(5.0, 5.0, 1.5)], lines) == []    # a column on a grid line


def test_of_two_rings_the_inner_is_the_shaft():
    (_, _, r), = drawing.find_rounds(arc(5, 5, 1.5) + arc(5, 5, 1.2))
    assert r == pytest.approx(1.2, abs=0.03)
    (_, _, r), = drawing.find_rounds(arc(5, 5, 1.5) + arc(5, 5, 0.5))      # a pipe in it
    assert r == pytest.approx(1.5, abs=0.03)


def test_a_column_s_own_arc_is_not_a_door():
    column = (5.0, 5.0, 1.2)
    false = (5.0, 3.8, 4.0, 6.1, 6.0, 6.1)
    true = (20.0, 0.0, 23.0, 0.0, 20.0, 3.0)
    assert drawing.real_doors([false, true], [column]) == [true]


def test_a_basin_in_a_room_is_not_a_column():
    rooms = [box(0, 0, 30, 20)]
    kept = drawing.outside_rounds([(15, 10, 1.0), (15, -3, 1.2), (15, -40, 1.2)], rooms, rooms)
    assert kept == [(15, -3, 1.2)]


def test_round_columns_survive_being_placed_and_saved():
    f = drawing.Floor(1, rounds=[(10.0, 0.0, 2.0)])
    f = drawing.to_world(f, (90.0, 100.0, 200.0, 0.3))
    again = drawing.from_json(json.loads(json.dumps(drawing.to_json(f))))
    assert again.rounds[0] == pytest.approx((100.0, 203.0, 0.6), abs=0.01)
    old = {k: v for k, v in drawing.to_json(f).items() if k != "rounds"}
    assert drawing.from_json(old).rounds == []             # a file read before there were any


def test_a_needle_is_taken_off_an_outline_and_a_corner_is_not():
    p = Polygon([(0, 0), (30, 0), (30, 10), (26, 10.3), (30, 10.6), (30, 20), (0, 20)])
    assert len(drawing.despike(p).exterior.coords) - 1 <= 6
    assert drawing.despike(p).area == pytest.approx(600, abs=3)
    square = box(0, 0, 10, 10)
    assert drawing.despike(square).equals(square)


def test_steps_as_wide_as_a_porch_are_read_outside_a_floor_only():
    thin = np.array([(2, -1 - k, 28, -1 - k) for k in range(8)], float)
    assert drawing.find_flights(thin, [], rooms=[box(0, 0, 30, 20)])[0][3] == 8
    assert drawing.find_flights(thin, [box(0, -10, 30, 0)]) == []


# ------------------------------------------------------------------------------ the trim

def scene_of(draw):
    s = Scene()
    m = s.mesh("g", "building", s.color_material("trim", "#ffffff"))
    out = draw(m)
    return m.arrays()[0], out


def test_a_cornice_reaches_as_far_as_it_is_told_and_stands_on_brackets():
    spec = dict(out_m=0.7, deep_m=0.5, drop_m=0.0, bracket_m=0.5)
    pts, brackets = scene_of(lambda m: trimwork.cornice(m, box(0, 0, 20, 10), 12.0, spec))
    assert pts[:, 0].min() == pytest.approx(-0.7) and pts[:, 0].max() == pytest.approx(20.7)
    assert pts[:, 2].max() == pytest.approx(12.0) and pts[:, 2].min() == pytest.approx(11.5)
    assert brackets == 2 * (40 + 20)


def test_the_cornice_runs_straight_over_a_porch_and_round_a_court():
    roof = box(0, 0, 40, 20).difference(box(18, 0, 22, 3)).difference(box(10, 8, 20, 14))
    (p,) = trimwork.crown([roof], [])
    assert p.contains(Point(20, 0.5))                       # over the porch between its walls
    assert not p.contains(Point(15, 11)) and len(p.interiors) == 1
    wide = box(0, 0, 40, 20).difference(box(10, 0, 30, 6))
    (p,) = trimwork.crown([wide], [])
    assert not p.contains(Point(20, 1))                     # a wing's recess is a recess


def test_a_big_pier_carries_the_cornice_out_and_a_stub_does_not():
    roof, pier = box(0, 0, 40, 20), box(10, -0.8, 14, 0)
    (p,) = trimwork.crown([roof], [pier, box(30, -0.5, 30.4, 0)])
    assert p.contains(Point(12, -0.5)) and not p.contains(Point(30.2, -0.3))


def test_columns_on_two_floors_are_one_column():
    got = trimwork.stack([(0, 0, 0.4, 5.0, 8.0), (0.1, 0, 0.4, 2.0, 5.0), (9, 0, 0.4, 2.0, 5.0)])
    assert sorted((c[3], c[4]) for c in got) == [(2.0, 5.0), (2.0, 8.0)]


def test_pilasters_stand_only_between_windows():
    spec = dict(least_m=0.8, out_m=0.1, from_m=0, to_m=5)
    plain = [("wall", 0, 20, [])]
    assert trimwork.pilasters(plain, 20, spec) == []
    runs = [("wall", 0, 2, []), ("glass", 2, 4, []), ("wall", 4, 4.5, []), ("glass", 4.5, 6, []),
            ("wall", 6, 7.5, []), ("glass", 7.5, 9, []), ("wall", 9, 10, [])]
    got = trimwork.pilasters(runs, 10, spec)
    assert len(got) == 3 and got[0][0] == 0.0               # the two corners and one between
    assert all(hi > lo for lo, hi in got)


# -------------------------------------------------------------------------- on a building

def style(**over):
    return Style.from_dict({**dict(
        id="x", name="X", tier="A", sources=["a photo"], corridors="open", notes="photo",
        wall="#cccccc", trim="#888888"), **over})


def hall(tmp_path):
    """Two floors on a basement, a porch with two columns, and steps up to it."""
    main, porch = box(0, 0, 30, 12), box(12, -3, 18, 0)

    def floor(level, p):
        ring = list(p.exterior.coords)[:-1]
        ring = ring if Polygon(ring).exterior.is_ccw else ring[::-1]
        walls = [[("wall", 0, 4, []), ("glass", 4, 6, []),
                  ("wall", 6, math.dist(a, b), [])]
                 for a, b in zip(ring, ring[1:] + ring[:1], strict=True)]
        return drawing.Floor(level, solid=[(ring, walls)], slab=[p])

    f0, f1, f2 = floor(0, main), floor(1, main), floor(2, main)
    f1.air, f1.slab = [porch], [unary_union([main, porch])]
    f1.rounds = f2.rounds = [(13.0, -2.5, 0.4), (17.0, -2.5, 0.4)]
    f1.rails = [[(12.0, -3.0), (18.0, -3.0)]]
    f1.flights = [((13.5, -3.0), (0.0, -2.0), (3.0, 0.0), 9)]
    roofs = [dict(poly=drawn._rings(main), z=9.0, over=2, kind="roof"),
             dict(poly=drawn._rings(porch), z=9.1, over=1, kind="cover")]
    doc = dict(number="9", grade=GRADE, floor_z={"0": -1.0, "1": 1.8, "2": 5.4}, storey_m=3.6,
               fit_iou=0.9, unplaced=[], floors=[drawing.to_json(f) for f in (f0, f1, f2)],
               roofs=roofs)
    path = tmp_path / "drawn.json"
    path.write_text(json.dumps(doc))
    return drawn.load(path)


def built(doc, st):
    scene = Scene()
    report = build_drawn(scene, "buildings/x", doc, st, lambda x, y: np.full(
        np.shape(x), GRADE) if np.ndim(x) else GRADE)
    return scene, report


def points(scene, material):
    got = [m.arrays()[0] for (_, _, mat), m in scene.parts.items()
           if mat.startswith(material) and m.verts]
    return np.vstack(got) if got else np.zeros((0, 3))


TRIM = dict(cornice=dict(out_m=0.6, deep_m=0.5, drop_m=0.4, bracket_m=0.6, frieze_m=1.5),
            parapet_m=0.0, base=dict(to_m=1.8, color="#806040"), railing="balusters",
            window_m={0: [1.6, 2.4], 1: [0.9, 3.0]}, sills_m=0.08, belts=[[1.7, 1.9, 0.1]])


def test_a_hall_wears_what_its_sheet_says(tmp_path):
    scene, report = built(hall(tmp_path), style(**TRIM))
    assert report["columns"] == 2 and report["brackets"] > 100
    base = points(scene, "base")
    assert base[:, 2].max() == pytest.approx(GRADE + 1.8, abs=0.02)
    trim = points(scene, "trim")
    assert trim[:, 0].min() == pytest.approx(-0.6, abs=0.06)
    assert trim[:, 1].min() == pytest.approx(-3.6, abs=0.12)       # out over the porch too
    piers = points(scene, "pier") if len(points(scene, "pier")) else points(scene, "wall")
    column = piers[np.hypot(piers[:, 0] - 13.0, piers[:, 1] + 2.5) < 0.6]
    assert GRADE + 9.0 - 1.5 - 0.6 < column[:, 2].max() <= GRADE + 9.0 - 1.5 + 0.01


def test_each_floor_takes_its_own_window_heights(tmp_path):
    scene, _ = built(hall(tmp_path), style(**TRIM))
    z = points(scene, "glass")[:, 2] - GRADE
    assert ((z > 0.55) & (z < 1.45)).any()                         # the basement's, 1.6-2.4 up
    assert not ((z > 1.45) & (z < 2.65)).any()                     # wall between the two
    assert z[z < 5.4].max() == pytest.approx(1.8 + 3.0, abs=0.03)


def test_the_balustrade_opens_where_the_steps_arrive(tmp_path):
    scene, report = built(hall(tmp_path), style(**TRIM))
    stone = points(scene, "stone")
    assert len(stone) and not ((stone[:, 0] > 13.6) & (stone[:, 0] < 16.4)).any()
    assert report["steps"] == 8


def test_a_sheet_without_trim_gets_none(tmp_path):
    scene, report = built(hall(tmp_path), style())
    assert not report.get("brackets") and not len(points(scene, "base"))
    assert report["columns"] == 2                                  # the plan drew those


def test_trim_fields_are_checked():
    for bad in (dict(cornice=dict(out_m=0.5)), dict(cornice=dict(out_m=9, deep_m=1, drop_m=0)),
                dict(base=dict(to_m=1.0)), dict(belts=[[2, 1, 0.1]]),
                dict(window_m={1: [3, 1]}), dict(pilasters=dict(out_m=0.1)),
                dict(sills_m=2.0), dict(parapet_m=5.0)):
        with pytest.raises(ValueError):
            style(**bad)


# ------------------------------------------------------------------------ the floor levels

def test_floor_levels_read_off_a_photograph_win(tmp_path):
    from test_drawn import grids

    p = box(10, 10, 40, 30)
    g = grids(roof=lambda X, Y: np.where((X > 10) & (X < 40) & (Y > 10) & (Y < 30), 20.4, 10.0))
    cfg = copy.deepcopy(DEFAULTS)
    levels = {"0": p, "1": p, "2": p}
    cfg["heights"]["floor_z"] = [-1.3, 1.9, 6.2]
    out = storeys.heights("t", tmp_path, cfg, g, p, levels)
    assert out["floor_z"] == {"0": -1.3, "1": 1.9, "2": 6.2}
    cfg["heights"]["floor_z"] = [0.0, 4.0]
    with pytest.raises(ValueError, match="2 levels"):
        storeys.heights("t", tmp_path, cfg, g, p, levels)
    cfg["heights"]["floor_z"] = None
    even = storeys.heights("t", tmp_path, cfg, g, p, levels)["floor_z"]
    assert even["2"] == pytest.approx(2 * 10.4 / 3, abs=0.3)       # the basement is a storey too
