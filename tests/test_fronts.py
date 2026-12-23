"""Cast concrete fronts, a screen held off the glass, and walls put together off a photograph."""

import math

import numpy as np
import pytest
from shapely.geometry import LineString, Polygon, box
from test_trimwork import built, hall, points, style

from campus_rover import castframe, fronts, sunscreen
from campus_rover.buildgen import generate_building
from campus_rover.massing import Block, Massing
from campus_rover.meshkit import Scene
from campus_rover.style import Style
from campus_rover.twin import drawing
from campus_rover.twin.place import cut_to_above, shift_level, stranded

COLORS = {"glass": "#334455", "frame": "#222222", "trim": "#888888"}


def flat(x, y):
    return 0.0


# ------------------------------------------------------------------ reading the plan

def cross(x, y, w=2.0, a=0.6, turn=0.0):
    c = castframe._cross(x, y, w, a, turn)
    return [(*p, *q) for p, q in zip(c, c[1:] + c[:1], strict=True)]


def test_a_cross_shaped_column_is_found_however_it_is_turned():
    lines = cross(10, 5) + cross(40, 5, turn=30.0) + [(0, 0, 60, 0), (0, 0, 0, 30)]
    found = sorted(drawing.find_crosses(lines))
    assert [f[:2] for f in found] == [pytest.approx((10, 5), abs=0.05),
                                      pytest.approx((40, 5), abs=0.05)]
    assert found[0][2:4] == pytest.approx((2.0, 0.6), abs=0.05)
    assert found[1][4] == pytest.approx(30.0, abs=1.0)


def test_a_square_pier_and_a_cross_with_an_arm_missing_are_not_crosses():
    square = [(0, 0, 2, 0), (2, 0, 2, 2), (2, 2, 0, 2), (0, 2, 0, 0)]
    assert drawing.find_crosses(square) == []
    assert drawing.find_crosses(cross(10, 5)[:-1]) == []


def plan_lines(dx=0.0, dy=0.0):
    rng = np.random.default_rng(2)
    a = rng.uniform(0, 90, (40, 2))
    b = a + rng.uniform(-9, 9, (40, 2))
    return np.c_[a, b] + [dx, dy, dx, dy]


@pytest.mark.parametrize("by", [(1.0, -2.0), (8.5, 3.0)])
def test_a_floor_is_slid_onto_the_one_below_even_from_far_off(by):
    move = drawing.line_up(plan_lines(), plan_lines(-by[0], -by[1]))
    assert move == pytest.approx(by, abs=0.3)


class Roofs:
    """A roof 28 m up over the left third of a building and 16 m over the rest, in feet."""

    def values(self, geom):
        left = geom.intersection(box(0, 0, 60, 100)).area / geom.area
        return np.array([16.0 + 12.0 * left])


def stack_of(tower_at):
    low, high = box(0, 0, 180, 60), box(tower_at, 10, tower_at + 50, 50)
    levels = {str(n): dict(plate_wkt=(low if n < 4 else high).wkt) for n in range(1, 6)}
    return dict(levels=levels, groups={"A": {"5": 7}}, page_shift={"7": [1.0, 0.0]})


def test_a_tower_drawn_in_the_middle_of_its_sheet_goes_under_the_high_roof():
    pose = [0.0, 0.0, 0.0, 1.0]
    moved = stranded(stack_of(100), pose, Roofs())
    assert set(moved) == {"4", "5"} and moved["4"] == moved["5"]
    assert moved["5"][0] < -85                          # all of it under the high part
    assert stranded(stack_of(5), pose, Roofs()) == {}   # it is there already
    placed = stack_of(405)                             # a part its own move brings home
    for level in ("4", "5"):
        placed["levels"][level]["parts"] = {"T": placed["levels"][level]["plate_wkt"]}
    assert stranded(placed, pose, Roofs(), {"T": (-400.0, 0.0)}) == {}
    assert stranded(placed, pose, Roofs(), {"T": (-300.0, 0.0)})["5"][0] < -85


def test_a_moved_floor_takes_its_page_along_and_a_roof_is_cut_from_its_sheet():
    doc = stack_of(100)
    shift_level(doc, "5", -95.0, 2.0)
    assert doc["page_shift"]["7"] == [-94.0, 2.0]
    from shapely import wkt
    assert wkt.loads(doc["levels"]["5"]["plate_wkt"]).bounds[0] == pytest.approx(5.0)
    doc = stack_of(5)
    doc["levels"]["4"]["plate_wkt"] = box(0, 0, 180, 60).wkt      # with the wing's roof
    assert cut_to_above(doc, "4") and not cut_to_above(doc, "5")
    assert wkt.loads(doc["levels"]["4"]["plate_wkt"]).area == pytest.approx(53 * 43)


# ---------------------------------------------------------------- the cast frame

def test_windows_of_one_width_fill_a_plain_wall_and_leave_the_doors():
    runs = [("wall", 0.0, 12.0, []), ("door", 12.0, 13.0, []), ("wall", 13.0, 14.0, [])]
    got = castframe.strips(runs, dict(wide_m=2.6, gap_m=0.4))
    glass = [b - a for k, a, b, _ in got if k == "glass"]
    assert glass == pytest.approx([2.6] * 4)
    assert ("door", 12.0, 13.0, []) in got and got[-1] == ("wall", 13.0, 14.0, [])
    assert all(a[2] == pytest.approx(b[1]) for a, b in zip(got[:-1], got[1:], strict=True))


def test_a_cross_column_tapers_to_its_neck_and_carries_a_cap():
    s = Scene()
    m = s.mesh("g", "building", s.color_material("wall", "#ffffff"))
    castframe.cross_column(m, (0, 0, 1.4, 0.4, 0.0), 0.0, 4.0,
                           dict(neck=0.6, cap_m=1.6, cap_deep_m=0.5))
    p = m.arrays()[0]
    assert p[:, 2].min() == 0.0 and p[:, 2].max() == pytest.approx(4.0)
    assert np.abs(p[p[:, 2] < 0.1][:, :2]).max() == pytest.approx(0.7)
    assert np.abs(p[np.isclose(p[:, 2], 3.5)][:, :2]).max() == pytest.approx(0.42)
    assert np.abs(p[np.isclose(p[:, 2], 4.0)][:, :2]).max() == pytest.approx(0.8)


def test_louvres_run_between_the_fins():
    left = castframe.clear_of([(0, 0), (10, 0)], [box(4, -0.2, 4.4, 0.4)])
    assert sorted(round(LineString(v).length, 2) for v in left) == [3.92, 5.52]


def test_a_cast_front_is_drawn_on_the_part_it_names(tmp_path):
    spec = dict(top=2, bay_m=3.0, window=[0.6, 2.8], rows=[0.5, 0.5],
                panel=dict(share=0.4, color="#446688"), cooler=dict(share=1.0, color="#c9cbca"),
                edge=dict(out_m=0.8, deep_m=0.25, every_m=2.0))
    scene, report = built(hall(tmp_path), style(cast=[spec]))
    assert len(points(scene, "leaf")) and len(points(scene, "cooler"))
    assert castframe.GUESS in report["guesses"]
    other, _ = built(hall(tmp_path), style(cast=[{**spec, "top": 7}]))
    assert not len(points(other, "leaf"))


# ---------------------------------------------------------- a screen and a glass canopy

VEIL = dict(floors=[1, 2], faces=["e"], out_m=1.3, bay_m=2.5, blades=5, span=[0.2, 0.8],
            color="#e9e7dd")


def test_a_screen_hangs_clear_of_the_side_it_names_and_past_a_narrow_recess():
    room = box(0, 0, 20, 10).difference(box(18, 4, 20, 6))
    lines = sunscreen.veil_lines(room, VEIL)
    assert len(lines) == 1
    (a, b), = lines
    assert a[0] == pytest.approx(21.3) and b[0] == pytest.approx(21.3) and b[1] > a[1]
    s = Scene()
    total = sunscreen.veil(s, "g", {1: room, 2: room}, lambda n: 4.0 * n, VEIL)
    p = points(s, "screen")
    assert total == pytest.approx(2 * math.dist(a, b))
    assert p[:, 2].max() == pytest.approx(12.13) and p[:, 0].min() >= 19.9


def test_a_glass_canopy_lies_on_its_line_and_its_posts_reach_the_ground():
    spec = dict(z=[4.7, 4.2], line=[[0, 0, 0, -3], [9, 0, 9, -3]], post_m=4.5)
    assert sunscreen.check_canopy(spec) is None
    s = Scene()
    assert sunscreen.canopy(s, "g", spec, 0.0, flat) == 2
    glass, pipe = points(s, "frosted"), points(s, "pipe")
    assert glass[:, 1].min() == pytest.approx(-3.0) and glass[:, 2].max() == pytest.approx(4.7)
    assert pipe[:, 2].min() < 0.0
    # nothing to stand on: the ground is not known there, so no post is made up
    assert sunscreen.canopy(Scene(), "g", spec, 0.0, lambda x, y: math.nan) == 0


# --------------------------------------------------------- a wall off a photograph

def plain_box(**over):
    st = Style.from_dict({**dict(id="x", name="X", tier="A", sources=["a photo"], notes="photo",
                                 wall="#cccccc", trim="#888888", windows="grid", bay_m=3.0,
                                 window_ratio=0.5, floors=1), **over})
    scene = Scene()
    m = Massing(0.0, 6.0, [Block(box(0, 0, 20, 10), 6.0)])
    return scene, generate_building(scene, "buildings/x", m, st, ground_z=flat)


SOUTH = [0, 0, 20, 0]            # outward to the right: south


def test_a_front_replaces_the_windows_the_generator_would_draw_on_that_wall_only():
    parts = [dict(kind="glass", z=[1.0, 3.0], at=[5.0, 15.0], wide_m=1.4, bay_m=0.7, rows=2)]
    scene, _ = plain_box(fronts=[dict(line=SOUTH, parts=parts)])
    glass = points(scene, "glass")
    south = glass[np.abs(glass[:, 1]) < 0.3]
    assert set(np.round(south[:, 0]).astype(int)) <= {4, 5, 6, 14, 15, 16}
    assert (glass[:, 1] > 9.5).any()                    # the other walls keep theirs


@pytest.mark.parametrize("part, reach, top", [
    (dict(kind="box", s=[2, 12], z=[3.0, 5.5], out_m=2.0, rows=2), -2.0, 5.5),
    (dict(kind="panel", z=[0, 4.0], out_m=0.12), -0.12, 4.0),
    (dict(kind="ledge", z=[3.0, 3.3], deep_m=0.9), -0.9, 3.3),
    (dict(kind="fins", z=[1, 4], out_m=0.8, every_m=1.0), -0.8, 4.0),
    (dict(kind="blades", z=[1, 3], out_m=1.0, count=5), -1.0, 3.1),
    (dict(kind="ribs", z=[1, 3], out_m=0.3), -0.3, 3.0),
    (dict(kind="awning", z=[3, 3], out_m=2.5), -2.5, 3.0)])
def test_each_part_stands_out_as_far_and_as_high_as_it_is_told(part, reach, top):
    s = Scene()
    fronts.build(s, "g", 0.0, [dict(line=SOUTH, parts=[part])], COLORS, flat)
    p = np.vstack([m.arrays()[0] for m in s.parts.values() if m.verts])
    assert p[:, 1].min() == pytest.approx(reach, abs=0.13)
    assert p[:, 2].max() == pytest.approx(top, abs=0.06)


def test_a_roof_carried_out_stands_on_its_posts():
    part = dict(kind="roof", z=[10.0, 9.8], out_m=8.0, posts=3, post_in_m=1.0)
    s = Scene()
    fronts.build(s, "g", 0.0, [dict(line=SOUTH, parts=[part])], COLORS, flat)
    p = points(s, "metal")
    feet = p[p[:, 2] < 0.0]
    assert sorted({round(x) for x in feet[:, 0]}) == [1, 10, 19]
    assert feet[:, 1].mean() == pytest.approx(-7.0, abs=0.1)


def facing(mesh):
    """Each face's middle and its normal."""
    v, f = mesh.arrays()[:2]
    a, b, c = (v[f[:, i]] for i in range(3))
    n = np.cross(b - a, c - a)
    return (a + b + c) / 3, n / np.linalg.norm(n, axis=1)[:, None]


def test_a_porch_roof_can_slope_on_three_sides():
    part = dict(kind="roof", z=[11.0, 10.0], out_m=2.0, hip=True, top="#a66759")
    s = Scene()
    fronts.build(s, "g", 0.0, [dict(line=SOUTH, parts=[part])], COLORS, flat)
    p = points(s, "roof_top")
    ridge = p[p[:, 2] > 10.9]
    assert (ridge[:, 0].min(), ridge[:, 0].max()) == pytest.approx((2.0, 18.0))
    assert p[p[:, 2] < 10.1][:, 0].min() == pytest.approx(0.0)
    mesh = next(m for (_, _, k), m in s.parts.items() if k.startswith("roof_top"))
    _, n = facing(mesh)
    assert (n[:, 2] > 0).all()                                 # every slope is seen from above
    assert n[:, 0].min() < -0.3 and n[:, 0].max() > 0.3 and n[:, 1].min() < -0.3


def test_a_pediment_rises_to_the_middle_of_its_stretch():
    part = dict(kind="pediment", s=[4, 12], z=[10.0, 11.2], deep_m=0.4, color="#ece8dc",
                top="#d2bd9c", wide_m=1.2)
    s = Scene()
    fronts.build(s, "g", 0.0, [dict(line=SOUTH, parts=[part])], COLORS, flat)
    p = points(s, "front_ece8dc")
    peak = p[p[:, 2].argmax()]
    assert peak[0] == pytest.approx(8.0) and peak[2] == pytest.approx(11.2)
    assert (p[:, 0].min(), p[:, 0].max()) == pytest.approx((4.0, 12.0))
    mesh = next(m for (_, _, k), m in s.parts.items() if k.startswith("front_ece8dc"))
    middle, n = facing(mesh)
    assert (n[middle[:, 1] > -0.2][:, 1] != 0).all() and len(n) == 2 and n[:, 1].sum() == 0
    cope = points(s, "front_d2bd9c")
    assert cope[:, 2].max() == pytest.approx(11.47, abs=0.01)  # the block at the peak


def test_a_front_is_drawn_clear_of_a_wall_standing_past_its_line():
    front = [dict(line=SOUTH, parts=[dict(kind="panel", z=[0, 4], out_m=0.1)])]
    reach = {}
    assert fronts.covers(front, (2, -0.7), (18, -0.7), reach) and reach == {0: pytest.approx(0.7)}
    assert not fronts.covers(front, (20, 0), (20, 10))          # another side
    assert not fronts.covers(front, (2, -5.0), (18, -5.0))      # another wall
    s = Scene()
    fronts.build(s, "g", 0.0, front, COLORS, flat, reach)
    assert points(s, "panel")[:, 1].min() == pytest.approx(-0.8)


LIGHTS = dict(foot_m=9.0, color="#c0c4c4", profile=[[0, 11.0], [1.5, 10.6], [4, 9.0]],
              lines=[[1, 18, 19, 18], [1, 10, 19, 10]])


def test_curved_roof_lights_replace_the_steps_the_lidar_makes_of_them():
    # two raised strips under the lights, a slit of nothing beside each, a stair tower apart
    blocks = [Block(box(0, 5, 20, 13.8), 9.5), Block(box(0, 14, 20, 20), 10.8),
              Block(box(20, 5, 24, 10), 13.0)]
    got = fronts.flatten(Massing(0.0, 13.0, blocks), LIGHTS)
    assert sorted(b.height for b in got.blocks) == [9.0, 13.0]
    hall_ = next(b for b in got.blocks if b.height == 9.0)
    assert hall_.polygon.area == pytest.approx(300, rel=0.01)       # the slit is closed
    s = Scene()
    assert fronts.lights(s, "g", 0.0, LIGHTS, "#334455") == 2
    skin, glass = points(s, "light"), points(s, "glass")
    assert skin[:, 2].max() == pytest.approx(11.0)
    assert skin[:, 1].min() == pytest.approx(6.0)               # the back falls to the south
    assert set(np.round(glass[:, 1], 2)) == {10.0, 18.0}        # the glass stands on the lines


def test_a_jog_in_a_wall_is_closed_and_not_left_as_a_slit():
    def walls(poly):
        s = Scene()
        st = Style.from_dict(dict(id="x", name="X", tier="A", sources=["a photo"], notes="photo",
                                  wall="#cccccc", trim="#888888", windows="none", floors=1))
        generate_building(s, "buildings/x", Massing(0.0, 6.0, [Block(poly, 6.0)]), st)
        v = [m for (_, _, mat), m in s.parts.items() if mat.startswith("wall")][0]
        p, f = v.arrays()
        return p[f]
    # 0.2 m back halfway along the south wall: the return faces east
    t = walls(box(0, 0, 10, 10).union(box(10, 0.2, 20, 10)))
    at = np.all(np.abs(t[:, :, 0] - 10.0) < 1e-6, axis=1)
    assert at.any() and t[at][:, :, 2].max() > 5.9


def test_new_sheet_fields_are_checked():
    good = [dict(line=SOUTH, parts=[dict(kind="glass", z=[1, 2])])]
    assert style(fronts=good, veil=VEIL, cast=[dict(top=2)], roof_lights=LIGHTS,
                 shutters=[dict(line=SOUTH, doors=[[1, 2, 2.1, "#334455"]])])
    for bad in (dict(fronts=[dict(line=SOUTH)]),
                dict(fronts=[dict(line=SOUTH, parts=[dict(kind="wing", z=[1, 2])])]),
                dict(fronts=[dict(line=SOUTH, parts=[dict(kind="box", z=[1, 2])])]),
                dict(fronts=[dict(line=SOUTH, parts=[dict(kind="glass", z=[1, 2], at=[3])])]),
                dict(cast=[dict(bay_m=3.0)]), dict(cast=[dict(top=2, window=[3, 1])]),
                dict(cast=[dict(top=2, strips=dict(wide_m=2, gap_m=1))]),
                dict(veil={**VEIL, "faces": ["up"]}), dict(veil={**VEIL, "span": [0.8, 0.2]}),
                dict(glass_canopy=[dict(z=[4, 4])]), dict(roof_lights=dict(foot_m=9)),
                dict(shutters=[dict(line=SOUTH, doors=[[2, 1, 2.1, "#334455"]])])):
        with pytest.raises(ValueError):
            style(**bad)


# ----------------------------------------------- beams on fins, and a storey standing back

def test_a_beam_reaches_the_fins_and_stays_behind_a_big_pier():
    fins = [box(3, -1.0, 3.3, 0), box(6, -1.0, 6.3, 0)]
    assert castframe.reach((0, 0), (10, 0), fins) == pytest.approx(1.03)
    assert castframe.reach((0, 0), (10, 0), [box(4, -1.4, 5.2, 0)]) == pytest.approx(1.1)
    assert castframe.reach((0, 0), (10, 0), [box(4, 2, 5, 3)]) == 0.0         # inside
    assert castframe.reach((0, 0), (10, 0), [box(14, -1, 14.3, 0)]) == 0.0    # past its end


def test_a_fin_one_sheet_forgot_runs_past_every_floor():
    from types import SimpleNamespace
    fin, odd = box(3, -1.0, 3.3, 0), box(8, -1.0, 8.3, 0)
    floors = {2: SimpleNamespace(piers=[fin, odd]), 3: SimpleNamespace(piers=[fin]),
              4: SimpleNamespace(piers=[])}
    rooms = {n: box(0, 0, 10, 10) for n in floors}
    got = castframe.steady(floors, rooms, [2, 3, 4])
    assert got == {2: [], 3: [], 4: [fin]}
    assert castframe.steady(floors, {**rooms, 4: box(0, 3, 10, 10)}, [2, 3, 4])[4] == []


def test_a_storey_moves_back_to_where_the_lidar_finds_its_wall():
    from campus_rover.twin.data import Grids
    from campus_rover.twin.setback import set_back

    res, n = 0.5, 120
    x = (np.arange(n) + 0.5) * res
    gx, gy = np.meshgrid(x, 60.0 - x)
    dsm = np.where((gx > 10) & (gx < 40) & (gy > 10) & (gy < 30), 20.0, 0.0)
    dsm = np.where((dsm > 0) & (gy > 13), 24.0, dsm)              # 3 m back on the south
    grids = Grids(x0=0.0, y1=60.0, res=res, dtm=np.zeros_like(dsm), dsm=dsm, ndsm=dsm)
    ring = [(10.0, 10.0), (40.0, 10.0), (40.0, 30.0), (10.0, 30.0)]
    runs = [[("wall", 0, 5, []), ("glass", 5, 25, [15]), ("wall", 25, 30, [])],
            [("glass", 0, 20, [])], [("wall", 0, 30, [])], [("wall", 0, 20, [])]]
    f = drawing.Floor(7, solid=[(ring, runs)], slab=[box(10, 10, 40, 30)],
                      piers=[box(20, 9.6, 20.3, 10.6), box(20, 30, 20.3, 31)])
    moved = set_back(f, grids, 20.0)
    assert list(moved.values()) == [pytest.approx(3.0, abs=0.3)]
    (got, edges), = f.solid
    assert min(y for _, y in got) == pytest.approx(13.0, abs=0.3)
    south = next(e for (a, b, e) in zip(got, got[1:] + got[:1], edges, strict=True)
                 if abs(a[1] - b[1]) < 0.1 and a[1] < 20)
    assert [(k, round(lo), round(hi)) for k, lo, hi, _ in south] == [
        ("wall", 0, 5), ("glass", 5, 25), ("wall", 25, 30)]
    assert len(f.piers) == 1 and f.slab[0].bounds[1] == pytest.approx(13.0, abs=0.3)
    assert set_back(f, grids, 20.0) == {}                         # and it is there now


def test_a_brace_crosses_between_its_limits():
    part = dict(kind="brace", s=[2, 8], z=[1.0, 3.5], out_m=0.1, deep_m=0.2, bar_m=0.25)
    assert fronts.check(dict(line=SOUTH, parts=[part])) is None
    s = Scene()
    fronts.build(s, "g", 0.0, [dict(line=SOUTH, parts=[{**part, "count": 2}])], COLORS, flat)
    p = points(s, "brace")
    assert p[:, 0].min() == pytest.approx(2) and p[:, 0].max() == pytest.approx(8)
    assert p[:, 2].min() == pytest.approx(1.0) and p[:, 2].max() == pytest.approx(3.5)
    assert p[:, 1].min() == pytest.approx(-0.1) and p[:, 1].max() == pytest.approx(0.1)
    assert np.isclose(p[:, 0], 5.0).any()                 # two of them, meeting half way


def test_a_covered_walk_stands_free_and_follows_the_ground_without_taking_the_windows():
    part = dict(kind="walk_roof", z=[2.6, 2.75], out_m=3.0, every_m=4.0)
    front = dict(line=[0, -1, 20, -1], keep=True, parts=[part])
    assert fronts.check(front) is None and "out_m" in fronts.check(
        dict(line=SOUTH, parts=[dict(kind="walk_roof", z=[2, 3])]))
    assert not fronts.covers([front], (0, 0), (20, 0))
    s = Scene()
    fronts.build(s, "g", 0.0, [front], COLORS, lambda x, y: x * 0.05)
    roof, posts = points(s, "walk_roof"), points(s, "metal")
    assert roof[:, 1].min() == pytest.approx(-4.0) and roof[:, 1].max() == pytest.approx(-1.0)
    assert roof[:, 2].max() == pytest.approx(2.75 + 1.0)   # 20 m along a one in twenty slope
    assert posts[:, 2].min() == pytest.approx(-0.3) and posts[:, 1].max() < -1.0


def test_a_panel_with_a_depth_stands_free_of_the_wall():
    """A beam or a column in front of a portico, not a slab from the wall out to there."""
    scene = Scene()
    fronts.build(scene, "buildings/x", 0.0, [{"line": [0, 0, 10, 0], "keep": True, "parts": [
        {"kind": "panel", "z": [3, 4], "out_m": 5.0, "deep_m": 1.0}]}], COLORS, lambda x, y: 0.0)
    pts = np.vstack([m.arrays()[0] for m in scene.parts.values()])
    assert pts[:, 1].min() == pytest.approx(-5.0) and pts[:, 1].max() == pytest.approx(-4.0)


def test_a_storey_the_lidar_sees_a_lower_roof_in_place_of_comes_off():
    """Bilger Hall's east end: the sheet draws the outline of the roof below as rooms. A court
    where the lidar reaches the ground is no roof, and a wall that stays keeps its windows."""
    from types import SimpleNamespace

    from campus_rover.twin.drawing import Floor
    from campus_rover.twin.setback import not_there

    ring = [(0.0, 0.0), (60.0, 0.0), (60.0, 20.0), (0.0, 20.0)]
    court = [(5.0, 5.0), (5.0, 15.0), (15.0, 15.0), (15.0, 5.0)]
    runs = [[("glass", 0.0, 30.0, []), ("wall", 30.0, 60.0, [])], [("wall", 0.0, 20.0, [])],
            [("wall", 0.0, 60.0, [])], [("wall", 0.0, 20.0, [])]]

    def floor(n):
        return Floor(level=n, solid=[(ring, runs), (court, [[("wall", 0.0, 10.0, [])]] * 4)],
                     slab=[Polygon(ring, [court])])

    dsm = np.full((80, 160), 10.0)                        # half-metre cells, grade 10 m
    dsm[20:60, 20:140] = 18.0                             # two storeys of 4 m
    dsm[20:60, 100:140] = 14.2                            # and one, from x = 40
    dsm[30:50, 30:50] = 10.0
    grids = SimpleNamespace(dsm=dsm, x0=-10.0, y1=30.0, res=0.5)
    floors = {1: floor(1), 2: floor(2)}
    gone = not_there(floors, {1: 0.0, 2: 4.0}, grids, 10.0)
    assert list(gone) == [2] and gone[2] == pytest.approx(400, abs=30)
    assert sum(p.area for p in floors[1].slab) == pytest.approx(1100)
    assert sum(p.area for p in floors[2].slab) == pytest.approx(700, abs=30)      # court still open
    outer, edges = next((r, e) for r, e in floors[2].solid if Polygon(r).exterior.is_ccw)
    assert max(x for x, _ in outer) == pytest.approx(40, abs=1.0)
    assert any(k == "glass" and h - w > 28 for e in edges for k, w, h, _ in e)
    assert not_there(floors, {1: 0.0, 2: 4.0}, grids, 10.0) == {}
