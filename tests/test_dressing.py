"""A building without its floor plan: what of its sheet still counts, and its drawn trim."""

import numpy as np
import pytest
from shapely.geometry import box

from campus_rover import dressing, fronts
from campus_rover.buildgen import generate_building
from campus_rover.lidar import Rasters
from campus_rover.massing import building_massing
from campus_rover.meshkit import Scene
from campus_rover.site import load_site
from campus_rover.style import Style
from campus_rover.world import build_world

HALL, PLANT = box(10, 10, 50, 30), box(28, 18, 34, 24)
CORNICE = {"drop_m": 0.4, "out_m": 0.6, "deep_m": 0.5}


def massing_of(outline=HALL, plant=False):
    n = 120
    bldg = np.full((n, n), np.nan)
    x, y = np.meshgrid((np.arange(n) + 0.5) * 0.5, (np.arange(n) + 0.5) * 0.5)
    bldg[(x > 10) & (x < 50) & (y > 10) & (y < 30)] = 9.0
    if plant:
        bldg[(x > 28) & (x < 34) & (y > 18) & (y < 24)] = 12.5
    r = Rasters(0.0, 0.0, 0.5, np.zeros((n, n)), bldg, np.full((n, n), np.nan),
                np.full((n, n), 0.4), np.ones((n, n), int))
    return building_massing(outline, r)


def drawn(style, **kw):
    scene = Scene()
    return scene, generate_building(scene, "buildings/b", massing_of(**kw), style)


def test_without_its_plan_a_sheet_s_own_block_for_it_counts():
    own = {"line": [0, 0, 5, 0], "parts": [{"kind": "glass", "z": [0, 2]}]}
    more = {"line": [5, 0, 9, 0], "parts": [{"kind": "glass", "z": [0, 2]}]}
    s = Style(id="b", fronts=[own], windows="grid",
              without_plan={"windows": "ribbon", "fronts": [more]})
    p = dressing.plain(s)
    assert p.windows == "ribbon" and p.fronts == [own, more]
    assert s.windows == "grid" and s.fronts == [own]            # the detailed build is as it was
    assert dressing.plain(Style(id="c")).id == "c"
    read_off = {**own, "from_plan": True}
    assert dressing.plain(Style(id="d", fronts=[read_off, own])).fronts == [own]


def test_a_field_nobody_knows_is_refused():
    with pytest.raises(ValueError):
        Style(id="b", sources=["x"], without_plan={"window_colour": "red"}).validate()


def test_trim_goes_round_the_building_and_not_round_what_stands_on_its_roof():
    style = Style(id="b", floors=2, windows="none", cornice=CORNICE,
                  base={"to_m": 0.9, "color": "#8a7262"})
    scene, report = drawn(style, plant=True)
    names = {k[2] for k in scene.parts}
    assert any("base" in str(n) for n in names)
    high = [m for k, m in scene.parts.items() if k[1] == "building"]
    # the cornice stands out over the wall at the main roof and nowhere at the plant room's
    pts = np.vstack([m.arrays()[0] for m in high if m.count])
    out = pts[(pts[:, 0] < 9.6) | (pts[:, 0] > 50.4)]
    assert len(out) and out[:, 2].max() < 9.6
    room = pts[(pts[:, 2] > 10.5) & (np.abs(pts[:, 0] - 31) < 4.5)]
    assert room[:, 0].min() > 27.4 and room[:, 0].max() < 34.6


def test_a_gallery_has_as_many_floors_as_it_says_and_a_rail_on_each():
    front = {"line": [50, 10, 50, 30], "parts": [
        {"kind": "loggia", "s": [2, 18], "z": [0.2, 2.6], "rows": 3, "every_m": 3.0,
         "deep_m": 2.0, "bay_m": 4.0, "rail_m": 1.0}]}
    cuts = fronts.holes([front], (50, 10), (50, 30))
    assert [c[2:] for c in cuts] == [(0.2, 2.6), (3.2, 5.6), (6.2, 8.6)]
    scene, _ = drawn(Style(id="b", floors=3, windows="none", fronts=[front]))
    doors = [m for k, m in scene.parts.items() if k[1] == "door"]
    assert sum(m.count for m in doors) > 0
    inner = np.vstack([m.arrays()[0] for k, m in scene.parts.items() if k[1] == "window"])
    assert np.allclose(inner[:, 0].max(), 48.05, atol=0.1)      # at the back of the gallery


def test_an_opening_with_no_room_behind_it_goes_through():
    front = {"line": [50, 10, 50, 30], "parts": [
        {"kind": "loggia", "s": [2, 8], "z": [1, 2], "deep_m": 0},
        {"kind": "loggia", "s": [10, 18], "z": [1, 2]}]}
    assert len(fronts.holes([front], (50, 10), (50, 30))) == 2
    assert len(fronts.holes([front], (50, 10), (50, 30), through=True)) == 1


def test_a_world_to_share_says_no_plan_was_used():
    world = build_world(load_site("demo_campus"), lite=True, plans=False)
    assert world.report["plans"] is False
    assert not any("plan" in b.get("facts", {}) for b in world.report["buildings"])
