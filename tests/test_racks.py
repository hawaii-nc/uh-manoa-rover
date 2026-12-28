"""Bike racks: which way they stand, and bikes that stand in them."""

import math

import numpy as np
from shapely.geometry import LineString, Polygon

from campus_rover import racks
from campus_rover.agents import PARKED_BIKES, parked_bicycle


def _near(a, b):
    return abs((a - b + math.pi / 2) % math.pi - math.pi / 2) < 0.02


def test_a_row_lies_along_itself_and_a_lone_rack_along_the_nearest_edge():
    row = [(i * 1.9, i * 1.9, "hoop") for i in range(3)]
    lone = [(30.0, 0.0, "comb"), (60.0, 0.0, "hoop")]
    edge = [((27.0, 2.0), (33.0, 8.0))]
    out = racks.stands(row + lone, edge)
    assert all(_near(s.yaw, math.pi / 4) for s in out[:3])
    assert _near(out[3].yaw, math.pi / 4) and _near(out[4].yaw, 0.0)


def test_two_rows_side_by_side_stay_two_rows():
    rows = [(i * 2.5, y, "hoop") for y in (0.0, 3.0) for i in range(3)]
    assert all(_near(s.yaw, 0.0) for s in racks.stands(rows))


def test_nothing_stands_in_a_wall_and_no_bike_goes_through_one():
    wall = Polygon([(-5, 0.1), (5, 0.1), (5, 2), (-5, 2)])
    lines = [((-5, 0.1), (5, 0.1))]
    for kind in ("hoop", "comb"):
        stand = racks.stands([(0.0, 0.0, kind)], lines, [wall])[0]
        along, across = racks.footprint(kind, stand.size)
        assert not racks._rect(stand.x, stand.y, stand.yaw, along, across).intersects(wall)
        for x, y, face in stand.slots:
            d = np.array([math.cos(face), math.sin(face)]) * racks.BIKE_HALF_M
            assert LineString([(x, y) - d, (x, y) + d]).distance(wall) >= 0.12


def test_bikes_stand_in_the_rack_close_to_a_tube_and_clear_of_it():
    stand = racks.stands([(0.0, 0.0, "hoop")])[0]
    assert stand.size == 4 and len(stand.slots) == 4
    hoops = [(i - 1.5) * racks.HOOP_PITCH for i in range(4)]
    for x, y, face in stand.slots:
        assert abs(y) < 0.01 and _near(face, math.pi / 2)
        assert min(abs(x - h) for h in hoops) == racks.HOOP_SIDE
    # no corner of any parked bike reaches into a leg of the hoop it leans on
    for n in range(len(PARKED_BIKES)):
        v = np.concatenate([p.verts for p in parked_bicycle(n).prims])
        low = v[(v[:, 2] < 0.6) & (np.abs(np.abs(v[:, 0]) - racks.HOOP_W / 2) < racks.HOOP_R)]
        assert not len(low) or np.abs(low[:, 1]).max() < racks.HOOP_SIDE - racks.HOOP_R + 0.02
    comb = racks.stands([(0.0, 0.0, "comb")])[0]
    assert len(comb.slots) == 4
    bars = racks.asset("comb", comb.size).prims[0].verts
    for x, _y, _face in comb.slots:             # the wheel's place is a gap between two bars
        upright = bars[np.abs(bars[:, 2] - 0.17) < 0.001]
        assert 0.03 < np.abs(upright[:, 0] - x).min() < 0.06


def test_lockers_fit_their_row_and_hold_no_bikes():
    out = racks.stands([(i * 0.76, 0.0, "locker") for i in range(4)] + [(9, 9, "cage")])
    assert all(s.size <= 0.76 and not s.slots for s in out[:4]) and not out[4].slots


def test_every_model_stands_on_the_ground_within_budget():
    for kind, size in (("hoop", 4), ("comb", 4), ("locker", 0.76), ("cage", 0), ("skate", 0)):
        made = racks.asset(kind, size)
        v = np.concatenate([p.verts for p in made.prims])
        assert -0.03 < v[:, 2].min() < 0.01 and 0.3 < v[:, 2].max() < 2.3, kind
        assert sum(len(p.faces) for p in made.prims) <= 1500, kind
        assert len(made.prims) <= 3
    assert racks.kind_of("bike_rack", "rack -move") == "comb"
    assert racks.kind_of("bike_rack", "rack-static") == "hoop"
