"""What the walk photographs asked of the builder: walls that are not there, rounded and flared
columns, bracket arms, split block."""
import numpy as np
import pytest
from shapely.geometry import Polygon, box

from campus_rover import castframe, fronts
from campus_rover.drawnbuild import rounded, without
from campus_rover.meshkit import Scene
from campus_rover.style import Style
from campus_rover.twin.drawing import Floor


def _ring(b):
    ring = [list(c) for c in box(*b).exterior.coords[:-1]]
    return (ring, [[("wall", 0.0, 1.0, [])]] * 4)


def test_a_wall_a_photograph_does_not_show_is_taken_out_of_its_own_floor_only():
    floors = {1: Floor(1, solid=[_ring((0, 0, 20, 10)), _ring((30, 0, 34, 4))],
                       piers=[box(25, 0, 25.5, 3)]),
              2: Floor(2, solid=[_ring((30, 0, 34, 4))])}
    left, gone = without(floors, [dict(level=1, at=[32, 2], low_m=0.6),
                                  dict(level=1, at=[25.2, 1])])
    assert len(left[1].solid) == 1 and left[1].piers == [] and len(left[2].solid) == 1
    assert [round(p.area, 1) for _, p in gone] == [16.0, 1.5]
    assert len(floors[1].solid) == 2                    # the plan itself is left as it was
    with pytest.raises(ValueError):                     # a room is not taken out by its middle
        without(floors, [dict(level=1, at=[10, 5])])


def test_rounded_corners_keep_the_column_where_and_as_wide_as_it_was():
    p = box(0, 0, 1.1, 0.55)
    q = rounded(p, 0.2)
    assert q.bounds == pytest.approx(p.bounds, abs=1e-6) and 0.9 * p.area < q.area < p.area
    assert len(q.exterior.coords) > 9
    assert rounded(box(0, 0, 0.2, 0.2), 0.5).area > 0.02     # no more than the column allows
    assert isinstance(rounded(p, 0.0), Polygon)


def test_a_post_with_a_head_widens_to_its_top():
    s = Scene()
    colors = dict(glass="#111111", trim="#ffffff", wall="#ffffff", frame="#444444")
    fronts.build(s, "g", 0.0, [dict(line=[10, 0, 0, 0], parts=[
        dict(kind="panel", s=[4.75, 5.25], z=[0, 3], out_m=0.0, deep_m=0.4, head_m=[1.0, 0.5])])],
        colors, lambda x, y: 0.0)
    v = np.concatenate([m.arrays()[0] for m in s.meshes()]) if callable(
        getattr(s, "meshes", None)) else np.concatenate([m.arrays()[0] for m in s.parts.values()])
    low, high = v[v[:, 2] < 0.01], v[v[:, 2] > 2.99]
    assert np.ptp(low[:, 0]) == pytest.approx(0.5) and np.ptp(high[:, 0]) == pytest.approx(1.0)
    assert np.ptp(high[:, 1]) > np.ptp(low[:, 1])


def test_bracket_arms_reach_out_and_thin_towards_their_tips():
    s = Scene()
    m = s.mesh("g", "building", s.color_material("wall", "#ffffff"))
    castframe.cross_column(m, (0, 0, 1.4, 0.4, 0.0), 0.0, 4.0,
                           dict(neck=0.6, cap_m=2.0, cap_deep_m=0.4, arms=True))
    v = m.arrays()[0]
    tip = v[np.abs(v[:, 0]) > 0.99]
    assert np.abs(v[:, :2]).max() == pytest.approx(1.0, abs=0.02)
    assert tip[:, 2].min() == pytest.approx(3.86) and tip[:, 2].max() == pytest.approx(4.0)
    assert np.abs(v[(v[:, 0] > 0.5) & (v[:, 2] > 3.6)][:, 1]).max() < 0.2     # an arm, no plate


def test_a_sheet_may_ask_for_split_block_and_not_for_a_wall_it_cannot_name():
    Style(id="t", floors=2, wall_texture="split_block", pier_corner_m=0.2).validate()
    with pytest.raises(ValueError):
        Style(id="t", floors=2, not_walls=[dict(at=[1, 2])]).validate()
