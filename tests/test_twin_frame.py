"""The exposed-frame builder, and the reader that finds columns and doors on a plan.

Everything here is synthetic: a made-up block at a UTM-sized offset and an odd angle, so
nothing depends on UH's drawings and rounding shows up the way it does on a real building.
"""

from __future__ import annotations

import math

import numpy as np
import pytest
from shapely import affinity
from shapely.geometry import Point, Polygon, box
from shapely.ops import unary_union

from campus_rover.twin import facade as fc
from campus_rover.twin import frame, marks
from campus_rover.twin.config import DEFAULTS, merge
from campus_rover.twin.into_world import CLASS

EAST, NORTH, TURN = 622800.0, 2355470.0, 12.0


def place(geom):
    return affinity.translate(affinity.rotate(geom, TURN, origin=(0, 0)), EAST, NORTH)


def swing(hinge, r=3.0, start=90.0, end=0.0, n=6):
    """A door drawn open: the leaf, then the arc from its tip to the far jamb."""
    at = [(hinge[0] + r * math.cos(math.radians(a)), hinge[1] + r * math.sin(math.radians(a)))
          for a in np.linspace(start, end, n + 1)]
    return [(*hinge, *at[0])] + [(*p, *q) for p, q in zip(at[:-1], at[1:], strict=True)]


# ------------------------------------------------------------------ reading the plan

def test_a_column_is_a_filled_square_of_a_column_size():
    rects = [(0, 0, 2, 2), (0.05, 0, 2.05, 2),        # one column, drawn twice
             (30, 0, 32.6, 2.6), (60, 0, 66, 2),      # a second one; a wall
             (90, 0, 90.5, 0.5), (120, 0, 140, 20)]   # a bolt; a room
    got = marks.find_columns(rects)
    assert [(round(c[0], 1), round(c[2], 1)) for c in got] == [(1.0, 2.0), (31.3, 2.6)]


def test_a_door_is_a_leaf_with_the_arc_it_swings_through():
    walls = [(-20, 0, 0, 0), (3, 0, 20, 0), (0, 0, 0, -0.5)]
    doors = marks.find_doors(walls + swing((0.0, 0.0)))
    assert len(doors) == 1
    hinge, far, tip = doors[0][:2], doors[0][2:4], doors[0][4:]
    assert hinge == pytest.approx((0, 0), abs=0.05)
    assert far == pytest.approx((3, 0), abs=0.05)
    assert tip == pytest.approx((0, 3), abs=0.05)


def test_walls_and_a_flight_of_stairs_are_not_doors():
    treads = [(k * 0.9, 0, k * 0.9, 3.0) for k in range(12)]
    assert marks.find_doors([(-20, 0, 20, 0), (0, 0, 0, 3.0), *treads]) == []


def test_a_pair_of_leaves_becomes_one_opening():
    left, right = marks.find_doors(swing((0, 0)) + swing((6, 0), start=90, end=180))
    spans = frame.door_spans((-10, 0), (1, 0), (0, -1), 30.0, [left, right])
    assert len(spans) == 1
    assert spans[0] == pytest.approx((10, 16), abs=0.1)


# ----------------------------------------------------------------- squaring the walls

def test_small_steps_go_and_real_corners_stay():
    ring = [(0, 0), (20, 0), (20, 10), (12, 10), (12, 10.2), (8, 10.2), (8, 10), (0, 10)]
    square = Polygon(frame.drop_jogs(ring, 0.6))
    assert len(square.exterior.coords) == 5
    assert square.area == pytest.approx(200, rel=0.02)
    ell = [(0, 0), (20, 0), (20, 10), (8, 10), (8, 15), (0, 15)]
    assert Polygon(frame.drop_jogs(ell, 0.6)).symmetric_difference(Polygon(ell)).area < 1e-9


@pytest.mark.parametrize("turn", range(8))
def test_dropping_a_step_does_not_depend_on_where_the_ring_starts(turn):
    """The step can fall across the ring's seam, which swaps x for y if it is not watched."""
    ring = [(0, 0), (20, 0), (20, 10), (12, 10), (12, 10.2), (8, 10.2), (8, 10), (0, 10)]
    square = Polygon(frame.drop_jogs(ring[turn:] + ring[:turn], 0.6))
    assert square.is_valid
    assert square.symmetric_difference(box(0, 0, 20, 10)).area < 4.0


# -------------------------------------------------- what is walkway and what is a room

def block():
    """60 x 30 m: a walkway on the north, a lobby round a court, rooms to the south wall."""
    plate = box(0, 0, 60, 30).difference(box(26, 10, 36, 20))
    walk = unary_union([box(0.6, 25, 59.4, 29.4), box(22, 0.6, 40, 25.0)])
    return plate, walk.difference(box(26, 10, 36, 20))


def test_walkway_court_and_rooms_come_apart():
    plate, walk = block()
    outline, courts, solid = frame.open_parts(place(plate), place(walk), TURN)
    assert outline.area == pytest.approx(1800, rel=0.01)
    assert [round(c.area) for c in courts] == [pytest.approx(100, abs=6)]
    assert sorted(round(s.area) for s in solid) == [pytest.approx(500, abs=25),
                                                    pytest.approx(550, abs=25)]
    for s in [outline, *courts, *solid]:             # and every one of them is square
        assert len(s.exterior.coords) == 5
    west = min(solid, key=lambda s: s.centroid.x)     # and where the plan has it
    assert west.symmetric_difference(place(box(0, 0, 22, 25))).area < 12
    assert west.centroid.distance(place(Point(11, 12.5))) < 0.12


def test_a_door_gap_does_not_open_the_room_behind_it():
    plate, walk = block()
    leak = unary_union([walk, box(5, 8, 15, 20), box(9, 19, 10.8, 25.5)])
    _, _, solid = frame.open_parts(place(plate), place(leak), TURN)
    assert max(s.area for s in solid) > 480
    assert any(s.contains(place(Point(10, 14))) for s in solid)


def test_lettering_over_a_corridor_is_corridor_and_in_a_room_is_not():
    walk = box(0, 0, 40, 5).difference(box(18, 1, 21, 4))
    over = [(18, 1), (21, 1), (21, 4), (18, 4)]
    inside = [(18, 11), (21, 11), (21, 14), (18, 14)]
    filled = frame.fill_marks(walk, [over, inside])
    assert filled.contains(Point(19.5, 2.5))
    assert not filled.intersects(Point(19.5, 12.5))


def test_a_door_swing_is_filled_on_its_own_side_of_the_wall_only():
    walk = box(0, 0, 40, 3).difference(box(17.9, 1.9, 19.1, 3))
    door = (18.0, 3.0, 19.0, 3.0, 18.0, 2.0)          # hung in the wall at y = 3
    filled = frame.fill_marks(walk, [], [door])
    assert filled.contains(Point(18.5, 2.2))
    assert not filled.intersects(Point(18.5, 3.3)), "opened the room behind the door"


def test_a_stair_tower_stands_on_every_floor():
    tower, room = box(40, 0, 45, 5), box(0, 0, 20, 20)
    parts = {"1": (None, [], [room]), "2": (None, [], [room, tower])}
    frame.stand_towers(parts)
    assert parts["1"][2] == [room, tower]
    assert parts["2"][2] == [room, tower]


# ------------------------------------------------------------------- the frame itself

def test_a_shelf_runs_from_each_column_to_the_post_beside_it():
    posts, spans = frame.bays([4.6, 13.7, 22.8, 31.9], 36.5, 0.6)
    assert posts == pytest.approx([0.0, 9.15, 18.25, 27.35, 36.5])
    assert len(spans) == 8, "two to a bay, and one to each corner"
    assert frame.bays([10.0], 30.0, 0.6) == ([], []), "one column is not a colonnade"


def built(**over):
    plate, walk = block()
    level = {str(k): place(plate) for k in (1, 2, 3)}
    non = {str(k): place(walk) for k in (1, 2, 3)}
    columns = [[*place(Point(x, y)).coords[0], 0.61, 0.61]
               for x in np.arange(4.6, 58, 9.15) for y in (0.3, 29.7)]
    door = [c for p in ((10, 25), (11, 25), (10, 26)) for c in place(Point(p)).coords[0]]
    seen = {k: dict(columns=columns, doors=[door], labels=[]) for k in level}
    storeys = dict(grade=22.0, ground_low=21.5, floor_z={"1": 0.0, "2": 7.5, "3": 11.8},
                   regions={"3": dict(roof_used=16.1)})
    south = (180 - TURN) % 360
    cfg = merge(DEFAULTS, {"facade": {"frame": {"glazed_faces": [south], "dado_m": 3.3,
                                                "lights": True, **over}}})
    return frame.frame_building(level, storeys, non, seen, cfg), cfg


def centres(spec, kind):
    out = []
    for (k, _), m in spec.meshes.items():
        if k == kind:
            v = np.asarray(m.verts)
            out += [v[f].mean(0) for f in m.faces]
    return out


def local(p):
    return affinity.rotate(affinity.translate(Point(p[0], p[1]), -EAST, -NORTH), -TURN,
                           origin=(0, 0))


def test_glass_only_where_a_photograph_showed_it():
    spec, _ = built()
    panes = [local(p) for p in centres(spec, fc.GLASS)]
    assert panes
    assert all(p.y < 1.5 for p in panes), "glazed a wall no photograph shows glazed"
    assert not [p for p in panes if 23 < p.x < 39], "glazed across the open lobby"
    assert min(p[2] for p in centres(spec, fc.GLASS)) > 22 + 7.5, "glazed the ground floor"
    bare, _ = built(glazed_faces=[])
    assert not centres(bare, fc.GLASS)


def test_the_back_wall_stands_behind_the_walkway_with_its_door_in_it():
    spec, _ = built()
    leaves = [local(p) for p in centres(spec, fc.LEAF)]
    assert len(leaves) == 3, "one on each floor"
    assert all(p.x == pytest.approx(10.5, abs=0.3) and p.y == pytest.approx(25, abs=0.4)
               for p in leaves)


def test_rails_follow_the_open_edges_and_stop_at_the_rooms():
    spec, _ = built()
    rails = [(local(p), p[2]) for p in centres(spec, fc.RAIL)]
    floor = [p for p, z in rails if z < 22 + 15]
    assert [p for p in floor if p.y > 29], "no rail on the walkway"
    assert not [p for p in floor if p.y < 1 and p.x < 20], "a rail across an office window"
    assert [p for p, z in rails if z > 22 + 16.5 and p.y < 1 and p.x < 20], "none on the roof"


def test_columns_stand_where_they_were_drawn():
    spec, _ = built()
    drawn = [Point(x, y) for x in np.arange(4.6, 58, 9.15) for y in (0.3, 29.7)]
    ground = [local(p) for p in centres(spec, fc.COLUMN) if p[2] < 22 + 6]
    assert ground
    assert all(min(p.distance(d) for d in drawn) < 0.5 for p in ground)


def test_every_surface_has_a_material_and_a_class():
    spec, cfg = built(penthouse="corrugated")
    kinds = {k for k, _ in spec.meshes}
    assert {fc.PANEL, fc.DADO, fc.JOINT, fc.RAIL, fc.LEAF, fc.SHADE, fc.FIXTURE} <= kinds
    assert kinds <= set(fc.material_table(cfg))
    assert kinds <= set(CLASS)


def test_guesses_travel_with_the_building():
    spec, _ = built(guesses=["door pulls"])
    assert spec.notes["guesses"] == ["door pulls"]


def test_ceilings_face_down_and_floors_face_up():
    spec, _ = built()
    m = spec.mesh(fc.DECK, fc.DECK)
    v = np.asarray(m.verts)
    for f in m.faces:
        a, b, c = v[f[:3]]
        nz = np.cross(b - a, c - a)[2]
        low = min(abs(a[2] - z) for z in (22 + 7.5 - 0.25, 22 + 11.8 - 0.25, 22 + 16.1 - 0.25))
        assert (nz < 0) == (low < 1e-6)


# --------------------------------------------------------------------- handing it over

def test_a_spec_is_saved_finer_than_a_float_can_hold_a_northing(tmp_path):
    """At 2,355,470 m north a 32-bit float steps by 0.25 m: an 8 mm joint, a handrail and a
    0.22 m window reveal all landed on the wall they stood off, on every plan building."""
    spec = fc.Spec()
    spec.prism(fc.JOINT, fc.JOINT, box(EAST, NORTH, EAST + 1.025, NORTH + 0.008), 22.0, 25.0)
    fc.save_spec(spec, tmp_path, {fc.JOINT: {}})
    v = np.load(tmp_path / "spec.npz")["m0_v"]
    assert np.ptp(v[:, 0]) == pytest.approx(1.025, abs=1e-6)
    assert np.ptp(v[:, 1]) == pytest.approx(0.008, abs=1e-6)

