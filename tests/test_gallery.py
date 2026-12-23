"""Beams and window strips of an open gallery, facings, flared columns and the bands of windows."""

from __future__ import annotations

import numpy as np
import pytest
from shapely.geometry import box
from shapely.ops import unary_union
from test_drawn import built, extent, room, saved, style

from campus_rover import gallery, wallstrips
from campus_rover.twin import drawing, drawn

NORTH = {1: [("wall", 0, 5, []), ("glass", 5, 25, []), ("wall", 25, 30, [])]}    # so the plan
                                                       # counts as one that draws its windows


def galleries(tmp_path, runs=None):
    """Two storeys, each with a gallery 2.4 m deep along the south and columns every 6 m."""
    runs = {**NORTH, **(runs or {})}
    inside, walk = box(10, 10, 40, 22), box(10, 7.6, 40, 10)
    floors = []
    for n in (1, 2):
        f = room(n, inside, runs)
        f.air, f.slab = [walk], [unary_union([inside, walk])]
        f.rails = [[(10.0, 7.6), (40.0, 7.6)]]
        f.piers = [box(x - 0.2, 9.5, x + 0.2, 9.9) for x in (10.5, 16.5, 22.5, 28.5, 34.5)]
        floors.append(drawing.to_json(f))
    roof = drawn._rings(unary_union([inside, walk]))
    return drawn.load(saved(tmp_path, floors=floors, floor_z={"1": 0.0, "2": 4.0},
                            roofs=[dict(poly=roof, z=8.0, over=2, kind="roof")]))


def test_a_beam_runs_from_each_column_to_the_edge_under_the_floor_above(tmp_path):
    doc = galleries(tmp_path)
    scene, report = built(doc, style(pier="#aabbcc", cantilevers={"deep_m": 0.9, "tip_m": 0.3}))
    assert report["cantilevers"] == 10                       # five columns on two floors
    got = extent(scene, "pier_aabbcc")
    tips = got[got[:, 1] < 7.8]
    assert tips[:, 1].min() == pytest.approx(7.7, abs=0.02)
    first = tips[tips[:, 2] < 14.0]
    assert first[:, 2].max() == pytest.approx(13.6, abs=0.01)      # the slab's underside
    assert first[:, 2].min() == pytest.approx(13.3, abs=0.01)      # and it is thin at the edge
    _, bare = built(doc, style())
    assert "cantilevers" not in bare


def test_the_window_strip_stands_between_columns_and_leaves_drawn_windows_alone(tmp_path):
    plain = galleries(tmp_path)
    strip = dict(clerestory={"z": [2.25, 2.8]})
    scene, report = built(plain, style(**strip))
    assert report["windows"] == 2 + 4             # the north's, and four bays upstairs
    panes = extent(scene, "glass")
    panes = panes[panes[:, 1] < 12.0]
    assert panes[:, 2].min() == pytest.approx(16.25) and panes[:, 2].max() == pytest.approx(16.8)
    assert panes[:, 0].min() > 10.6 and panes[:, 0].max() < 34.4
    # the south wall is the last of the ring: a window drawn in its second bay stays
    base = {3: [("wall", 0, 8, []), ("glass", 8, 11, []), ("wall", 11, 30, [])]}
    _, mixed = built(galleries(tmp_path, base), style(**strip))
    assert mixed["windows"] == 4 + 3 + 2          # drawn ones, three bays, both ends of another
    _, cooled = built(plain, style(clerestory={"z": [2.25, 2.8],
                                               "cooler": {"share": 1.0, "color": "#c0c0c0"}}))
    assert "air conditioner" in cooled["guesses"] and "air cond" not in report["guesses"]


def test_a_rail_changes_kind_with_the_side_it_runs_along(tmp_path):
    doc = galleries(tmp_path)
    b = type("B", (), {"slab": {1: unary_union(doc["floors"][1].slab)},
                       "style": style(railing="piped", rail_faces={"e": "bars"})})()
    line = [(10.0, 7.6), (40.0, 7.6), (40.0, 22.0)]
    kinds = gallery.rail_runs(b, 1, line)
    assert [k for k, _ in kinds] == ["piped", "bars"] and kinds[1][1] == line[1:]
    assert gallery.rail_runs(b, 1, line[::-1])[0][0] == "bars"      # whichever way it is drawn
    scene, _ = built(doc, style(railing="panel", rail="#aabbcc"))
    sheet = extent(scene, "sheet_aabbcc")
    assert sheet[:, 2].min() == pytest.approx(13.65)                # it hangs past the slab


def test_part_of_a_wall_is_faced_in_something_else(tmp_path):
    runs = {3: [("wall", 0, 8, []), ("glass", 8, 11, []), ("wall", 11, 30, [])],
            0: [("wall", 0, 4, []), ("glass", 4, 7, []), ("wall", 7, 12, [])]}
    doc = drawn.load(saved(tmp_path, floors=[drawing.to_json(room(1, box(10, 10, 40, 22), runs))]))
    clad = dict(levels=[1], box=[30, 5, 45, 25], color="#54565b", texture="rock_wall",
                ribs=dict(every_m=1.25, wide_m=0.1, color="#b9b9b6"))
    scene, report = built(doc, style(clad=[clad]))
    face = extent(scene, "clad_rock_wall")
    assert face[:, 0].min() > 39.0 and report["windows"] == 2       # only the east wall is in it
    assert len(extent(scene, "batten_b9b9b6"))
    _, blind = built(doc, style(clad=[{**clad, "blank": ["e"]}]))
    assert blind["windows"] == 1
    scene, _ = built(doc, style(clad=[{**clad, "faces": ["n"]}]))
    assert not len(extent(scene, "clad"))


def test_a_break_as_wide_as_a_column_is_a_column(tmp_path):
    runs = {**NORTH, 3: [("wall", 0, 5, []), ("glass", 5, 5.46, []), ("wall", 5.46, 12, []),
                         ("glass", 12, 13.2, []), ("wall", 13.2, 30, [])]}
    doc = drawn.load(saved(tmp_path, floors=[drawing.to_json(room(1, box(10, 10, 40, 22), runs))]))
    flared = dict(levels=[1], foot_m=[0.6, 0.2], head_m=[1.2, 0.8], to_m=3.4, color="#9c7b5f")
    _, plain = built(doc, style())
    scene, report = built(doc, style(wall_columns=dict(under_m=0.6, flared=flared)))
    assert plain["windows"] == 3 and report["windows"] == 2
    pier = extent(scene, "flared_9c7b5f")
    assert pier[:, 1].min() == pytest.approx(9.2) and pier[:, 2].max() == pytest.approx(13.4)
    assert (pier[:, 0].min(), pier[:, 0].max()) == pytest.approx((14.63, 15.83))


def test_bands_run_beside_windows_and_never_over_them(tmp_path):
    runs = {**NORTH, 3: [("wall", 0, 5, []), ("glass", 5, 6.2, []), ("wall", 6.2, 6.5, []),
                         ("glass", 6.5, 7.7, []), ("wall", 7.7, 30, [])]}
    floors = [drawing.to_json(room(n, box(10, 10, 40, 22), runs)) for n in (1, 2)]
    doc = drawn.load(saved(tmp_path, floors=floors, floor_z={"1": 0.0, "2": 4.0},
                           roofs=[dict(poly=drawn._rings(box(10, 10, 40, 22)), z=8.0, over=2,
                                       kind="roof")]))
    scene, _ = built(doc, style(jambs=dict(wide_m=0.3, out_m=0.05, color="#b3b2a0"),
                                spandrel="#aab6bf"))
    band = extent(scene, "jamb_b3b2a0")
    band = band[band[:, 1] < 12.0]
    assert band[:, 2].min() == pytest.approx(14.0)                  # not on the ground floor
    xs = sorted({round(float(x), 2) for x in band[:, 0]})
    assert xs == [14.7, 15.0, 16.2, 16.5, 17.7, 18.0]
    sheet = extent(scene, "spandrel_aab6bf")
    sheet = sheet[sheet[:, 1] < 12.0]
    assert sheet[:, 0].min() == pytest.approx(15.0) and sheet[:, 0].max() == pytest.approx(17.7)


@pytest.mark.parametrize("wrong", [
    dict(cantilevers={"deep_m": 0.3, "tip_m": 0.9}), dict(clerestory={"z": [2.8, 2.2]}),
    dict(clerestory={"z": [2.2, 2.8], "cooler": {}}), dict(rail_faces={"up": "bars"}),
    dict(clad=[{"levels": [1], "box": [0, 0, 1], "color": "#000000"}]), dict(kerb_m=2.0),
    dict(wall_columns={"under_m": 3}), dict(jambs={"wide_m": 0.3}), dict(wall_texture="marble"),
    dict(wall_columns={"under_m": 0.5, "flared": {"levels": [1]}}), dict(spandrel="blue")])
def test_a_wrong_entry_is_named(wrong):
    with pytest.raises(ValueError):
        style(**wrong)


def test_columns_far_apart_are_not_a_bay():
    cols = [(0.0, 0.5, 0.4), (17.0, 0.5, 0.4)]
    assert not gallery.bays(cols, (0.0, 0.0), (1.0, 0.0), (0.0, -1.0), 17.0)
    assert wallstrips.check(style()) is None
    assert np.isclose(gallery.bays([(0, 0, .4), (6, 0, .4)], (0, 0), (1, 0), (0, -1), 6)[0][0], .25)


def test_sun_blades_stand_before_the_windows(tmp_path):
    doc = drawn.load(saved(tmp_path, floors=[drawing.to_json(room(1, box(10, 10, 40, 22), NORTH))]))
    look = dict(every_m=0.25, color="#dcdbd6", gone=0.0)
    scene, report = built(doc, style(blades=dict(look, shut=1.0)))
    flat = extent(scene, "blade")
    assert report["blades_m"] == pytest.approx(20.0) and "sun blades" in report["guesses"]
    assert flat[:, 1].min() > 22.0 and flat[:, 1].max() < 22.1
    assert (flat[:, 0].min(), flat[:, 0].max()) == pytest.approx((15.0, 35.0))
    scene, _ = built(doc, style(blades=dict(look, shut=0.0)))
    assert extent(scene, "blade")[:, 1].max() == pytest.approx(22.0 + 0.02 + 0.183, abs=0.01)
    scene, _ = built(doc, style(blades=dict(look, shut=0.0, gone=1.0, cooler="#c9cac6")))
    assert not len(extent(scene, "blade")) and len(extent(scene, "cooler"))
    for wrong in (dict(look), dict(look, shut=0.8, gone=0.4), dict(look, shut=0.5, every_m=2.0)):
        with pytest.raises(ValueError):
            style(blades=wrong)


def test_piers_run_through_a_storey_that_leaves_them_out(tmp_path):
    floors = [room(n, box(10, 10, 40, 22), NORTH) for n in (1, 2, 3)]
    pier = box(20, 9, 20.4, 9.4)
    floors[0].piers, floors[2].piers = [pier, box(30, 9, 30.4, 9.4)], [box(20.2, 9, 20.6, 9.4)]
    doc = drawn.load(saved(tmp_path, floors=[drawing.to_json(f) for f in floors],
                           floor_z={"1": 0.0, "2": 4.0, "3": 8.0},
                           roofs=[dict(poly=drawn._rings(box(10, 10, 40, 22)), z=12.0, over=3,
                                       kind="roof")]))
    found = wallstrips.run_through(doc["floors"], [1, 2, 3])
    assert list(found) == [2] and len(found[2]) == 1        # the one with nothing over it stops
    assert built(doc, style(piers_run=True))[1]["piers"] == built(doc, style())[1]["piers"] + 1


def test_a_ground_floor_takes_another_storeys_windows_only_when_told():
    glass = {3: [("wall", 0, 5, []), ("glass", 5, 25, []), ("wall", 25, 30, [])]}
    door = {3: [("wall", 0, 10, []), ("door", 10, 11, []), ("wall", 11, 30, [])]}

    def floors():
        return {1: room(1, box(10, 10, 40, 22), door), 2: room(2, box(10, 10, 40, 22), glass)}

    alone = floors()
    assert drawn.lend_windows(alone) == {} and alone[1].solid[0][1][3] == door[3]
    told = floors()
    assert drawn.lend_windows(told, like={1: 2}) == {1: 19.0}    # the door keeps its metre
    assert [(k, lo, hi) for k, lo, hi, _ in told[1].solid[0][1][3]] == [
        ("wall", 0, 5), ("glass", 5, 10), ("door", 10, 11), ("glass", 11, 25), ("wall", 25, 30)]


def test_a_pier_before_the_wall_runs_on_where_the_next_sheet_draws_it(tmp_path):
    floors = [room(n, box(10, 10, 40, 22), NORTH) for n in (1, 2)]
    for f in floors:
        f.piers = [box(20, 9, 21, 9.6)]
    floors[0].piers.append(box(30, 9, 31, 9.6))          # this one stops at the first storey
    doc = drawn.load(saved(tmp_path, floors=[drawing.to_json(f) for f in floors],
                           floor_z={"1": 0.0, "2": 5.0}, storey_m=4.0,
                           roofs=[dict(poly=drawn._rings(box(10, 10, 40, 22)), z=9.0, over=2,
                                       kind="roof")]))
    got = extent(built(doc, style(pier="#aabbcc"))[0], "pier_aabbcc")
    heights = {round(z, 2) for x, _, z in got if x < 25}
    assert 15.0 in heights and 14.0 not in heights       # no gap at the floor
    assert max(z for x, _, z in got if x > 25) == pytest.approx(14.0)


def test_a_column_can_be_placed_where_the_sheet_draws_only_its_plinth(tmp_path):
    doc = drawn.load(saved(tmp_path, floors=[drawing.to_json(room(1, box(10, 10, 40, 22),
                                                                 NORTH))]))
    one = dict(at=[20.0, 8.0], r_m=0.34, z=[0.9, 3.8], plinth_m=0.95)
    scene, report = built(doc, style(pier="#aabbcc", columns_at=[one]))
    shaft = extent(scene, "pier_aabbcc")
    assert report["columns"] == 1
    assert np.abs(shaft[:, :2] - [20.0, 8.0]).max() == pytest.approx(0.34, abs=0.02)
    assert 10.9 < shaft[:, 2].min() < shaft[:, 2].max() < 13.8
    with pytest.raises(ValueError):
        style(columns_at=[dict(at=[20.0, 8.0], z=[0, 3])])


def test_a_ledge_runs_round_every_wall_that_stands_at_its_height(tmp_path):
    # Johnson Hall A: a small stair tower is the top storey, and the sunshade over the windows
    # of the storey below it was drawn round the tower alone
    whole, tower = box(10, 10, 40, 22), box(20, 10, 24, 14)
    doc = drawn.load(saved(tmp_path, floors=[drawing.to_json(room(1, whole, NORTH)),
                                             drawing.to_json(room(2, tower))],
                           floor_z={"1": 0.0, "2": 3.2}, storey_m=3.2,
                           roofs=[dict(poly=drawn._rings(whole.difference(tower)), z=4.0, over=1,
                                       kind="roof"),
                                  dict(poly=drawn._rings(tower), z=6.5, over=2, kind="roof")]))
    for low, reach in ((2.9, 40.0), (5.0, 24.0)):       # under the main roof's edge, above it
        got = extent(built(doc, style(belts=[[low, low + 0.2, 0.3, "#aabbcc"]]))[0], "belt_aabbcc")
        assert max(x for x, _, _ in got) == pytest.approx(reach + 0.3, abs=0.05)


def test_a_wall_rises_to_every_piece_of_the_floor_above():
    """Shidler's upper floor stands in several towers on one low roof."""
    from types import SimpleNamespace

    from shapely.geometry import MultiPolygon, box

    from campus_rover.drawnbuild import Builder
    from campus_rover.meshkit import Mesh

    towers = MultiPolygon([box(0, 0, 5, 5), box(20, 0, 25, 5)])
    it = SimpleNamespace(floors={1: 1, 2: 2}, slab={2: towers}, z={1: 0.0, 2: 3.3}.get,
                         walls=Mesh())
    Builder.upstand(it, box(5, 0.6, 20, 4.4), 2.0, 1)
    verts, faces = it.walls.arrays()
    assert len(faces) == 4                               # a wall at each tower's foot
    assert {round(x) for x in verts[:, 0]} == {5, 20}
