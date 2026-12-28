"""3D world builder: mesh toolkit, lidar gridding, massing, styles, facades, export."""

import json
import math
from pathlib import Path

import numpy as np
import pytest
from shapely.geometry import Polygon, box

from campus_rover.agents import Scenario, add_car, add_person
from campus_rover.buildgen import generate_building
from campus_rover.lidar import Gridder, Rasters, fill_holes
from campus_rover.massing import Block, Massing, box_massing, building_massing
from campus_rover.meshkit import (
    Mesh,
    Scene,
    hex_to_linear,
    hex_to_rgb,
    triangulate_polygon,
    wall_normal,
)
from campus_rover.overture import segments_to_campus_graph
from campus_rover.site import load_site
from campus_rover.style import Style, background_style, load_styles, slug, unverified_style
from campus_rover.world import add_bed, build_world, export_glb, export_usd, write_world


def mesh_area(mesh: Mesh) -> float:
    v, f = mesh.arrays()
    a, b, c = v[f[:, 0]], v[f[:, 1]], v[f[:, 2]]
    return float(np.linalg.norm(np.cross(b - a, c - a), axis=1).sum() / 2)


# ---- mesh toolkit ------------------------------------------------------------------


def test_wall_faces_outward_for_counter_clockwise_ring():
    # South edge of a counter-clockwise square runs west -> east; outside is south.
    assert wall_normal((0, 0), (10, 0)) == pytest.approx((0, -1))
    mesh = Mesh()
    mesh.wall((0, 0), (10, 0), 0, 3)
    v, f = mesh.arrays()
    normal = np.cross(v[f[0, 1]] - v[f[0, 0]], v[f[0, 2]] - v[f[0, 0]])
    assert normal[1] < 0 and mesh_area(mesh) == pytest.approx(30)


def test_polygon_cap_respects_holes():
    ring = box(0, 0, 10, 10).difference(box(4, 4, 6, 6))
    verts, tris = triangulate_polygon(ring)
    mesh = Mesh()
    mesh.polygon_cap(ring, 5.0)
    assert mesh_area(mesh) == pytest.approx(96)
    assert len(tris) > 0 and verts.shape[1] == 2


def test_scene_rejects_unknown_material_and_counts_triangles():
    scene = Scene()
    with pytest.raises(KeyError):
        scene.mesh("g", "building", "nope")
    mat = scene.color_material("wall", "#ff0000")
    scene.mesh("g", "building", mat).box((0, 0, 0), (1, 1, 1))
    assert scene.stats()["by_class"] == {"building": 12}
    assert hex_to_rgb("#ff0000") == (1.0, 0.0, 0.0)


# ---- lidar ------------------------------------------------------------------------


def test_gridder_splits_ground_roofs_and_leaves():
    grid = Gridder((0, 0, 4, 4), res=1.0)
    x = np.array([0.5, 0.5, 2.5, 2.5, 9.0])
    y = np.array([0.5, 0.5, 2.5, 2.5, 9.0])
    z = np.array([10.0, 12.0, 20.0, 18.0, 99.0])
    cls = np.array([2, 2, 1, 1, 2])            # two ground, two unclassified, one outside
    returns = np.array([1, 1, 1, 3, 1])        # the last unclassified one went through leaves
    kept = grid.add(x, y, z, cls, np.array([100, 300, 0, 0, 0]), returns)
    r = grid.finish()
    assert kept == 4
    assert r.dtm[0, 0] == pytest.approx(11.0) and r.intensity[0, 0] == pytest.approx(200)
    assert r.dsm_bldg[2, 2] == pytest.approx(20.0) and r.dsm_veg[2, 2] == pytest.approx(18.0)
    assert np.isfinite(r.dtm).all()            # holes are filled
    assert r.ground_z(0.5, 0.5) == pytest.approx(11.0)


def test_fill_holes_uses_nearest_value():
    grid = np.array([[1.0, np.nan, np.nan, 5.0]])
    out = fill_holes(grid, smooth_passes=0)
    assert out.tolist() == [[1.0, 1.0, 5.0, 5.0]]


def synthetic_rasters(roof) -> Rasters:
    """40 x 40 m of flat ground at z = 100 with `roof(x, y)` heights above it."""
    res, n = 0.5, 80
    xs = (np.arange(n) + 0.5) * res
    gx, gy = np.meshgrid(xs, xs)
    heights = roof(gx, gy)
    dsm = np.where(heights > 0, 100.0 + heights, np.nan)
    return Rasters(0.0, 0.0, res, np.full((n, n), 100.0), dsm, np.full((n, n), np.nan),
                   np.full((n, n), 20000.0), np.ones((n, n), dtype=np.uint16))


def _lawn_rasters(how: str = "split") -> Rasters:
    """40 x 40 m of flat ground with a lidar return strength: weak on one half ("split"),
    the same everywhere ("flat"), or rising steadily west to east ("ramp")."""
    res, n = 0.5, 80
    inten = np.full((n, n), 8000.0)
    if how == "split":
        inten[:, n // 2:] = 24000.0
    elif how == "ramp":
        inten = np.tile(np.linspace(4000.0, 28000.0, n), (n, 1))
    return Rasters(0.0, 0.0, res, np.full((n, n), 100.0), np.full((n, n), np.nan),
                   np.full((n, n), np.nan), inten, np.ones((n, n), dtype=np.uint16))


def test_a_mesh_carries_a_shade_only_once_something_gives_it_one():
    """Per-vertex brightness is optional: a mesh that never gets one costs nothing, and one
    that gets a shade halfway through has the vertices before it at full brightness."""
    m = Mesh()
    m.add([(0, 0, 0), (1, 0, 0), (0, 1, 0)], [(0, 1, 2)])
    assert m.shade_array() is None
    m.add([(2, 0, 0), (3, 0, 0), (2, 1, 0)], [(0, 1, 2)], shade=[0.9, 0.9, 1.1])
    got = m.shade_array()
    assert got is not None and len(got) == 6
    assert list(got[:3]) == [1.0, 1.0, 1.0]
    assert list(got[3:]) == [0.9, 0.9, 1.1]
    m.add([(4, 0, 0), (5, 0, 0), (4, 1, 0)], [(0, 1, 2)])       # back to no shade: full
    assert list(m.shade_array()[6:]) == [1.0, 1.0, 1.0]
    with pytest.raises(ValueError, match="2 values for 3 vertices"):
        m.add([(6, 0, 0), (7, 0, 0), (6, 1, 0)], [(0, 1, 2)], shade=[1.0, 1.0])


def test_the_ground_takes_its_large_scale_variation_from_the_lidar():
    """A 3 m texture tile averages out past a few metres, so a lawn renders as flat plastic
    green however good the photograph is. The lidar measured a return strength for every
    cell it hit; over UH's grass it runs 8,723-26,104 between the 10th and 90th percentile
    and 85 % of that survives averaging over 5 m, which is the scale a real lawn varies at.
    It is not calibrated reflectance, so it only moves brightness, within a named bound."""
    from campus_rover.ground import SHADE_SPREAD, return_shade

    lawn = [(box(2, 2, 38, 38), "grass", None)]
    shade_for = return_shade(lawn, _lawn_rasters())
    shade = shade_for("grass")
    assert shade is not None
    dark, bright = shade(np.array([5.0]), np.array([20.0])), shade(np.array([35.0]),
                                                                   np.array([20.0]))
    assert dark[0] == pytest.approx(1.0 - SHADE_SPREAD)
    assert bright[0] == pytest.approx(1.0 + SHADE_SPREAD)
    # and it never leaves the bound, whatever the strength does
    many = shade(np.linspace(0, 40, 200), np.full(200, 20.0))
    assert many.min() >= 1.0 - SHADE_SPREAD - 1e-9
    assert many.max() <= 1.0 + SHADE_SPREAD + 1e-9

    # each class is normalised against itself: grass returns four times what asphalt does,
    # and the question is how one patch of a lawn differs from the rest of that lawn
    mixed = [(box(2, 2, 20, 38), "grass", None), (box(20, 2, 38, 38), "road", None)]
    both = return_shade(mixed, _lawn_rasters("ramp"))
    assert both("grass") is not None and both("road") is not None
    # the road's own middle reads 1.0 although its strengths are all above the lawn's
    assert both("road")(np.array([29.0]), np.array([20.0]))[0] == pytest.approx(1.0, abs=0.02)
    assert both("grass")(np.array([11.0]), np.array([20.0]))[0] == pytest.approx(1.0, abs=0.02)

    # a class the lidar read the same everywhere is left alone, not given a made-up variation
    flat = return_shade(lawn, _lawn_rasters("flat"))
    assert flat("grass") is None
    assert return_shade(lawn, _lawn_rasters())("stairs") is None   # not a flat surface


def test_massing_finds_tower_on_podium():
    def roof(x, y):
        inside = (x > 10) & (x < 30) & (y > 10) & (y < 30)
        tower = (x > 10) & (x < 20) & (y > 10) & (y < 30)
        return np.where(tower, 20.0, np.where(inside, 8.0, 0.0))

    m = building_massing(box(10, 10, 30, 30), synthetic_rasters(roof))
    heights = sorted(round(b.height) for b in m.blocks)
    assert heights == [8, 20] and not m.pitched
    assert m.base_z == pytest.approx(100.0) and m.height == pytest.approx(20.0, abs=0.5)
    areas = {round(b.height): b.polygon.area for b in m.blocks}
    assert areas[20] == pytest.approx(200, rel=0.15) and areas[8] == pytest.approx(200, rel=0.15)
    assert m.height_at(15, 20) == pytest.approx(20.0) and m.height_at(35, 35) == 0.0


def test_massing_detects_pitched_roof_and_falls_back_without_lidar():
    def gable(x, y):
        inside = (x > 10) & (x < 30) & (y > 10) & (y < 30)
        return np.where(inside, 6.0 + 5.0 * (1 - np.abs(x - 20) / 10), 0.0)

    m = building_massing(box(10, 10, 30, 30), synthetic_rasters(gable))
    assert m.pitched and len(m.blocks) == 1 and 6.0 <= m.eave < 8.0

    empty = synthetic_rasters(lambda x, y: np.zeros_like(x))
    fallback = building_massing(box(10, 10, 30, 30), empty, default_height=9.0)
    assert [b.height for b in fallback.blocks] == [9.0]


def test_a_footprint_with_nothing_standing_on_it_is_not_drawn():
    """A footprint layer carries polygons with no building under them. This one used to
    become a 10 m box: on the real campus the boxes it invented stood on surveyed lawn, a
    surveyed street, a surveyed parking lot, and one walled in 174 m of UH's own surveyed
    walkway and eight stair runs."""
    open_ground = synthetic_rasters(lambda x, y: np.full_like(x, 0.3))   # measured, and flat
    m = building_massing(box(10, 10, 30, 30), open_ground, default_height=10.0)
    assert m.blocks == []                       # a caller drawing the blocks draws nothing
    assert m.height == 0.0
    assert m.solid_share == 0.0


def test_no_lidar_is_not_the_same_as_lidar_saying_nothing_is_there():
    """The footprint is the only source when the lidar does not reach it, so it is still
    drawn. The distinction is the whole point: no evidence is not evidence of absence."""
    no_data = synthetic_rasters(lambda x, y: np.zeros_like(x))           # all NaN in the dsm
    m = building_massing(box(10, 10, 30, 30), no_data, default_height=9.0)
    assert [b.height for b in m.blocks] == [9.0]


def test_a_footprint_mostly_open_is_drawn_only_where_the_building_is():
    """Half a footprint with a building on it and half open ground: the open half stays
    open. It used to be walled in at the height of the solid half."""
    def half(x, y):
        inside = (x > 10) & (x < 30) & (y > 10) & (y < 30)
        return np.where(inside, np.where(x < 20, 9.0, 0.3), 0.0)

    m = building_massing(box(10, 10, 30, 30), synthetic_rasters(half))
    assert m.blocks, "half a building is still a building"
    assert 0.4 < m.solid_share < 0.6, m.solid_share
    drawn = sum(b.polygon.area for b in m.blocks)
    assert 160 < drawn < 260, drawn            # the solid half (200 m2), not all 400
    for b in m.blocks:                         # and all of it on the solid side
        assert b.polygon.centroid.x < 21, b.polygon.centroid


def test_a_sloped_roof_without_a_plan_has_clean_sides_and_gables():
    def gable(x, y):
        inside = (x > 10) & (x < 34) & (y > 10) & (y < 24)
        return np.where(inside, 4.0 + 0.5 * (7 - np.abs(y - 17)), 0.0)

    m = building_massing(box(10, 10, 34, 24), synthetic_rasters(gable))
    assert m.pitched and len(m.slopes) == 2
    scene = Scene()
    generate_building(scene, "buildings/shed", m, Style(id="shed", eave_m=0.5, windows="none"))
    roof = np.vstack([v for k, p in scene.parts.items() if k[1] == "roof" for v in p.verts])
    walls = np.vstack([v for k, p in scene.parts.items() if k[1] == "building" for v in p.verts])
    ridge = m.base_z + 7.5
    assert roof[:, 2].max() == pytest.approx(ridge, abs=0.15)
    assert len(roof) < 40                                      # two planes, not a net of samples
    ends = walls[(np.abs(walls[:, 0] - 10.5) < 0.05) & (np.abs(walls[:, 1] - 17) < 0.6)]
    assert ends[:, 2].max() == pytest.approx(ridge, abs=0.15)  # the gable reaches the ridge
    assert walls[:, 2].max() < ridge + 0.05


def test_a_step_between_two_sides_of_a_roof_is_walled():
    m = box_massing(box(0, 0, 20, 10), 100.0, 4.0)
    high, low = box(0, 0, 12, 10), box(12, 0, 20, 10)
    m.pitched, m.eave = True, 4.0
    m.slopes = [(high, (0.0, 0.1, 7.0)), (low, (0.0, 0.1, 4.0))]
    scene = Scene()
    generate_building(scene, "buildings/house", m, Style(id="house", windows="none"))
    walls = np.vstack([v for k, p in scene.parts.items() if k[1] == "building" for v in p.verts])
    step = walls[np.abs(walls[:, 0] - 12.0) < 0.01]
    assert step[:, 2].max() == pytest.approx(108.0, abs=0.01)      # up to the high side
    assert step[:, 2].min() < 104.0                                # down to the low one


def test_a_tree_over_a_small_roof_is_not_drawn_as_roof():
    def shelter(x, y):
        inside = (x > 10) & (x < 20) & (y > 10) & (y < 18)
        roof = 3.0 + 0.25 * (x - 10)
        crown = (np.hypot(x - 13, y - 16) < 2.6) * (6.0 + np.sin(5 * x) * np.cos(4 * y))
        return np.where(inside, np.maximum(roof, crown), 0.0)

    m = building_massing(box(10, 10, 20, 18), synthetic_rasters(shelter))
    scene = Scene()
    m.slopes, m.pitched = [], True
    m.eave = m.eave or 3.2
    generate_building(scene, "buildings/stop", m, Style(id="stop", windows="none"))
    roof = np.vstack([v for k, p in scene.parts.items() if k[1] == "roof" for v in p.verts])
    assert roof[:, 2].max() < m.base_z + 6.6                   # the crown stood at 7


def test_a_pitched_building_is_drawn_where_its_roof_is_not_over_its_whole_footprint():
    """Two wings with a gap between them. The pitched path drew the whole footprint at eave
    height, which on the real campus walled 71 m of UH's own surveyed walkway in between the
    two wings of osm_593 -- 75 m2 and 72 m2 of roof inside a 557 m2 polygon."""
    def two_wings(x, y):
        inside = (x > 10) & (x < 30) & (y > 10) & (y < 30)
        wing = ((y < 16) | (y > 24)) & inside
        return np.where(wing, 6.0 + 5.0 * (1 - np.abs(x - 10) / 20.0), 0.0)

    m = building_massing(box(10, 10, 30, 30), synthetic_rasters(two_wings))
    assert m.pitched
    drawn = sum(b.polygon.area for b in m.blocks)
    assert 100 < drawn < 260, drawn              # the two wings (~240 m2), not all 400
    gap = [b for b in m.blocks if 18 < b.polygon.centroid.y < 22]
    assert not gap, "the walkway between the wings stayed open"


def test_the_ground_climbing_through_a_footprint_is_not_a_building():
    """A footprint on a hillside: the bare ground at the top stands metres above the base
    elevation, so measuring from one base per footprint counts hillside as building. On the
    real cch_136, 1227 m2 on the Manoa slope, 57.3 % of the footprint cleared the 2.2 m bar
    above the base and 2.0 % cleared it above the ground underneath; the ground climbed
    2.4 m. On the flat-ground buildings the two measures agree to within 0.2 points."""
    res, n = 0.5, 80
    xs = (np.arange(n) + 0.5) * res
    gx, gy = np.meshgrid(xs, xs)
    slope = 100.0 + gx * 0.25                    # ground climbing 0.25 m per metre east
    dsm = np.where((gx > 10) & (gx < 30) & (gy > 10) & (gy < 30), slope, np.nan)
    rising = Rasters(0.0, 0.0, res, slope, dsm, np.full((n, n), np.nan),
                     np.full((n, n), 20000.0), np.ones((n, n), dtype=np.uint16))
    m = building_massing(box(10, 10, 30, 30), rising, default_height=10.0)
    assert m.blocks == [], f"bare hillside drawn as a building, solid {m.solid_share:.0%}"


def test_the_share_that_has_to_be_solid_can_be_set():
    """The threshold is a judgement, so it is a parameter and it is named. Below it the
    footprint is reported rather than drawn."""
    def corner(x, y):
        inside = (x > 10) & (x < 30) & (y > 10) & (y < 30)
        return np.where(inside & (x < 14) & (y < 14), 7.0, np.where(inside, 0.3, 0.0))

    r = synthetic_rasters(corner)
    strict = building_massing(box(10, 10, 30, 30), r, min_solid_share=0.25)
    assert strict.blocks == [] and strict.solid_share < 0.25
    loose = building_massing(box(10, 10, 30, 30), r, min_solid_share=0.01)
    assert loose.blocks
    drawn = sum(b.polygon.area for b in loose.blocks)
    assert drawn < 60, drawn                   # the corner (16 m2), never the whole 400


# ---- the city's surveyed roof type --------------------------------------------------


def part_sloped(fraction: float):
    """A roof where `fraction` of the span slopes and the rest is flat.

    Mixed roofs like this are the only ones the city's statement can change: a plain
    gable or a plain flat slab is decided by the lidar whatever anyone says.
    """
    cut = 10.0 + 20.0 * fraction

    def roof(x, y):
        inside = (x > 10) & (x < 30) & (y > 10) & (y < 30)
        slope = 6.0 + 5.0 * (1 - np.abs(x - 10) / 20.0)
        return np.where(inside, np.where(x < cut, slope, 8.0), 0.0)

    return synthetic_rasters(roof)


def test_the_lidar_alone_decides_a_roof_when_the_city_said_nothing():
    shape = box(10, 10, 30, 30)
    assert not building_massing(shape, part_sloped(0.4)).pitched
    assert building_massing(shape, part_sloped(0.55)).pitched
    for m in (building_massing(shape, part_sloped(0.4)),
              building_massing(shape, part_sloped(0.55))):
        assert m.roof_type == "" and m.roof_type_agrees is None


def test_the_city_saying_pitched_tips_a_roof_the_lidar_left_undecided():
    shape = box(10, 10, 30, 30)
    plain = building_massing(shape, part_sloped(0.4))
    said = building_massing(shape, part_sloped(0.4), roof_type="Pitched")
    assert not plain.pitched and said.pitched
    assert said.roof_type == "Pitched" and said.roof_type_agrees is True
    assert said.pitch_share == plain.pitch_share, "the measurement itself does not move"


def test_the_city_saying_flat_holds_back_a_roof_the_lidar_barely_pitched():
    shape = box(10, 10, 30, 30)
    plain = building_massing(shape, part_sloped(0.55))
    said = building_massing(shape, part_sloped(0.55), roof_type="Flat")
    assert plain.pitched and not said.pitched
    assert said.roof_type_agrees is True
    assert len(said.blocks) > 1, "it goes back to roof levels, as a flat roof should"


def test_a_clear_gable_stays_pitched_even_when_the_city_calls_it_flat():
    # The lidar measured the surface. A classification does not overrule it; the
    # disagreement is recorded so the building can be looked at.
    m = building_massing(box(10, 10, 30, 30), part_sloped(0.8), roof_type="Flat")
    assert m.pitched
    assert m.roof_type == "Flat" and m.roof_type_agrees is False


def test_complex_is_not_scored_for_agreement_because_it_claims_neither():
    m = building_massing(box(10, 10, 30, 30), part_sloped(0.55), roof_type="Complex")
    assert m.roof_type == "Complex"
    assert m.roof_type_agrees is None
    assert m.pitch_share is not None, "the share is still measured and reported"


def test_an_unknown_roof_word_falls_back_to_the_bar_we_always_used():
    shape = box(10, 10, 30, 30)
    odd = building_massing(shape, part_sloped(0.55), roof_type="Sawtooth")
    assert odd.pitched == building_massing(shape, part_sloped(0.55)).pitched
    assert odd.roof_type_agrees is None


def test_our_heights_are_compared_with_the_citys_the_same_way_contours_are():
    from campus_rover.world import _height_agreement

    assert _height_agreement([]) == {"matched": 0}
    out = _height_agreement([0.5, -1.0, 2.0, 9.0])
    assert out["matched"] == 4
    assert out["median_diff_m"] == 1.25
    assert out["median_abs_diff_m"] == 1.5
    assert out["within_3m"] == 0.75, "the 9 m outlier is the one outside"


# ---- styles and facades -------------------------------------------------------------


def test_style_validation_and_auto_style():
    with pytest.raises(ValueError, match="windows"):
        Style.from_dict({"id": "x", "windows": "stained"})
    with pytest.raises(ValueError, match="unknown fields"):
        Style.from_dict({"id": "x", "colour": "#ffffff"})
    with pytest.raises(ValueError, match="colour"):
        Style.from_dict({"id": "x", "wall": "beige"})
    assert slug("QUEEN LILI`UOKALANI CENTER") == "queen_liliuokalani_center"
    assert slug("KŌKO`OLUA 2") == "kokoolua_2" and slug("HALE HĀLĀWAI") == "hale_halawai"


def test_a_sheet_written_for_a_name_the_map_does_not_use_is_named():
    from campus_rover.style import unmatched

    sheets = dict.fromkeys(["malama_3_dive_safety", "music_hall_b", "low_wing", "cch_29", "mlama"])
    assert unmatched(sheets, ["MĀLAMA 3 - DIVE SAFETY", "MUSIC HALL", None],
                     ["low_wing"]) == ["mlama"]
    assert Style.from_dict({"id": "x", "roof": None}).roof is None


def test_buildings_without_evidence_are_never_dressed_up():
    # Near the route: measured shape only. Far away: generic background, no year guessing.
    plain = unverified_style("x")
    assert plain.windows == "none" and plain.shading == "none"
    assert background_style("shed", area_m2=40).windows == "none"
    assert background_style("far", area_m2=900).windows == "grid"
    scene = Scene()
    info = generate_building(scene, "b", box_massing(box(0, 0, 30, 15), 0.0, 12.0), plain)
    classes = {cls for (_, cls, _), m in scene.parts.items() if m.count}
    assert classes == {"building", "roof"} and info["windows"] == 0 and info["doors"] == 0


def test_an_opened_ground_floor_stands_on_columns_and_keeps_the_rest_walled():
    """A photograph says the ground is open and which wall; the storey above spans the gap.

    Nothing changes for a building with no face read, which is every building until one
    has been: the point of the rule is that it does nothing without evidence.
    """
    massing = box_massing(box(0, 0, 30, 15), 0.0, 12.0)
    style = Style(id="t", floors=3, walkway_under="open", bay_m=4.0)

    closed = generate_building(Scene(), "b", massing, style)
    assert "open_ground_m2" not in closed

    scene = Scene()
    info = generate_building(scene, "b", massing, style, open_faces=["s"], open_depth=4.0)
    assert info["open_ground_faces"] == ["s"]
    assert info["open_ground_m2"] == pytest.approx(30 * 4.0, abs=2.0)   # one wall, 4 m in
    assert info["open_ground_columns"] >= 8                             # 30 m on a 4 m bay
    assert info["doors"] == 0, "an open wall is not a place to put a door"

    trim = next(m for (g, cls, mat), m in scene.parts.items() if mat.startswith("trim"))
    v = trim.arrays()[0]
    foot = v[(np.abs(v[:, 1]) < 0.4) & (v[:, 2] < 3.9)]     # they stand on the ground, and
    assert foot[:, 2].min() < 0.0 and v[:, 2].max() < 12.5  # reach the floor above
    round_ones = Scene()
    wide = Style(id="t", floors=3, walkway_under="open", bay_m=4.0, round_piers=True,
                 open_ground_faces=["s"], open_ground_bay_m=10.0)
    got = generate_building(round_ones, "b", massing, wide, open_faces=["s"], open_depth=4.0)
    assert got["open_ground_columns"] < info["open_ground_columns"] / 2 + 2

    # the south wall no longer reaches the ground; the north one still does
    walls = next(m for (g, cls, mat), m in scene.parts.items()
                 if cls == "building" and mat.startswith("wall") and m.count)
    v, f = walls.arrays()

    def lowest_on(plane_y):
        """The lowest point of any wall face lying wholly in that plane."""
        got = [v[tri][:, 2].min() for tri in f
               if abs(v[tri][:, 1] - plane_y).max() < 0.01]
        return min(got) if got else None

    assert lowest_on(0.0) > 3.0, "the opened wall starts at the floor above"
    assert lowest_on(15.0) < 0.0, "the walled sides still reach below the base"


def test_a_u_shaped_plate_caps_every_piece_of_its_soffit():
    """The band in from one wall can meet the apron in more than one piece -- a court, a
    notch, a wing set back -- and each piece needs its own soffit. Caught on the real UH
    build, where a MultiPolygon reached `polygon_cap` and stopped the world."""
    from shapely.geometry import Polygon

    from campus_rover.buildgen import _open_apron, _soffit_strip

    # two bars one behind the other: both have a south wall, and the band in from the
    # front one reaches across the gap to the back one's
    from campus_rover.massing import Block, Massing

    front = Polygon([(0, 0), (30, 0), (30, 20), (0, 20)])
    back = Polygon([(0, 30), (30, 30), (30, 50), (0, 50)])
    massing = Massing(0.0, 12.0, [Block(front, 12.0), Block(back, 12.0)])
    apron, why = _open_apron(massing, Style(id="t", bay_m=4.0), ["s"], 4.0, None)
    assert why == ""
    pieces = _soffit_strip(apron, (0, 0), (30, 0), 0.0, -1.0)
    assert len(pieces) == 2, [round(g.area) for g in pieces]

    info = generate_building(Scene(), "b", massing, Style(id="t", floors=3, bay_m=4.0),
                             open_faces=["s"], open_depth=4.0)
    assert info["open_ground_m2"] == pytest.approx(2 * 30 * 4.0, abs=2.0)


def test_a_building_the_evidence_would_put_on_stilts_is_refused_and_says_so():
    """A portico is a band along a wall. Where the walls read open would take more than
    half the ground plate, nothing in the evidence says the building stands on stilts, so
    it is left closed and the reason is recorded -- the model is then wrong by a portico
    it did not build, which is the safe way round."""
    massing = box_massing(box(0, 0, 20, 7), 0.0, 12.0)      # 7 m deep: 4 m from n and s
    info = generate_building(Scene(), "b", massing, Style(id="t", floors=3, bay_m=4.0),
                             open_faces=["n", "s"], open_depth=4.0)
    assert "open_ground_m2" not in info
    assert "stilts" in info["open_ground_refused"]


def test_the_opening_is_clipped_to_where_uh_surveyed_people_walking():
    """Without a floor plan the band alone would open rooms too. UH's survey says which
    part of it is walked on."""
    from shapely.geometry import box as sbox

    massing = box_massing(box(0, 0, 30, 20), 0.0, 12.0)
    style = Style(id="t", floors=3, bay_m=4.0)
    wide = generate_building(Scene(), "b", massing, style, open_faces=["s"], open_depth=4.0)
    walked = generate_building(Scene(), "b", massing, style, open_faces=["s"],
                               open_depth=4.0, open_region=sbox(0, 0, 10, 20))
    assert wide["open_ground_m2"] == pytest.approx(30 * 4.0, abs=2.0)
    assert walked["open_ground_m2"] == pytest.approx(10 * 4.0, abs=3.0)
    none = generate_building(Scene(), "b", massing, style, open_faces=["s"], open_depth=4.0,
                             open_region=sbox(100, 100, 110, 110))
    assert "open_ground_m2" not in none
    assert "surveyed walking surface" in none["open_ground_refused"]
    read = Style(id="t", floors=3, bay_m=4.0, open_ground_depth_m=4.0)     # off a photograph
    said = generate_building(Scene(), "b", massing, read, open_faces=["s"], open_depth=4.0,
                             open_region=sbox(100, 100, 110, 110))
    assert said["open_ground_m2"] == wide["open_ground_m2"]


def test_a_single_storey_building_is_not_opened():
    """There has to be a floor above to span the gap."""
    low = box_massing(box(0, 0, 20, 10), 0.0, 3.0)
    info = generate_building(Scene(), "b", low, Style(id="t", floors=1, walkway_under="open"),
                             open_faces=["s"], open_depth=3.0)
    assert info.get("open_ground_m2") == 0.0


def test_doors_only_where_a_door_is_mapped():
    massing = box_massing(box(0, 0, 30, 15), 0.0, 12.0)
    style = Style(id="t", floors=3)
    none = generate_building(Scene(), "b", massing, style)
    assert none["doors"] == 0
    scene = Scene()
    # One door mapped just outside the south wall, one far away from any wall.
    info = generate_building(scene, "b", massing, style, door_points=[(12.0, -1.0), (90, 90)])
    assert info["doors"] == 1
    v, _ = scene.parts[("b", "door", "door_4a3b2e")].arrays()
    assert v[:, 0].mean() == pytest.approx(12.0) and v[:, 1].max() < 0.01   # on the south wall


def test_roof_colour_comes_from_sheet_or_measurement():
    massing = box_massing(box(0, 0, 30, 15), 0.0, 12.0)
    scene = Scene()
    generate_building(scene, "a", massing, Style(id="a", roof="#aa3322"), roof_color="#777777")
    generate_building(scene, "b", massing, Style(id="b"), roof_color="#777777")
    roofs = {g: m for (g, cls, m) in scene.parts if cls == "roof"}
    assert roofs == {"a": "roof_aa3322", "b": "roof_777777"}


def test_uh_style_sheets_are_valid_and_cite_sources():
    site = load_site("uh_manoa")
    styles = load_styles(site.root / "buildings")
    assert {"holmes_hall", "campus_center", "architecture_building"} <= set(styles)
    for style in styles.values():
        assert style.sources, f"{style.id} has no source"
        # UH's map has no photograph of its dormitories: those come from the page that has one
        assert style.sources[0].startswith((
            "https://map.hawaii.edu/images/", "https://manoa.hawaii.edu/housing/",
            "https://sah-archipedia.org/")), style.id


def test_the_jogs_of_a_pier_are_walls_and_not_slits():
    # piers 0.4 m deep on a roof grid of 1 m: the cell beside a jog is the pier's own roof
    pts = [(0, 0)]
    for x in range(2, 18, 4):
        pts += [(x, 0), (x, -0.4), (x + 1, -0.4), (x + 1, 0)]
    outline = Polygon([*pts, (20, 0), (20, 12), (0, 12)])
    roof = np.full((16, 24), 12.0)
    massing = Massing(0.0, 12.0, [Block(outline, 12.0)], roof=roof, x0=-2.0, y0=-2.0, res=1.0)
    scene = Scene()
    generate_building(scene, "b", massing, Style(id="b", windows="none"))
    v = np.vstack([np.vstack(m.verts) for (_, _, mat), m in scene.parts.items()
                   if mat.startswith("wall")])
    for x in range(2, 18, 4):
        for side in (x, x + 1):
            jog = v[(np.abs(v[:, 0] - side) < 0.01) & (np.abs(v[:, 1] + 0.4) < 0.01)]
            back = v[(np.abs(v[:, 0] - side) < 0.01) & (np.abs(v[:, 1]) < 0.01)]
            assert len(jog) >= 4 and len(back) >= 4         # its own face and its neighbour's


@pytest.mark.parametrize("windows,shading,ground", [
    ("grid", "fins", "solid"), ("ribbon", "eyebrows", "arcade"),
    ("curtain", "none", "storefront"), ("slit", "lanai", "solid"), ("none", "none", "solid"),
])
def test_generate_building_makes_labelled_parts(windows, shading, ground):
    scene = Scene()
    style = Style(id="t", windows=windows, shading=shading, ground_floor=ground, floors=3)
    info = generate_building(scene, "buildings/t", box_massing(box(0, 0, 30, 15), 0.0, 12.0),
                             style)
    classes = {cls for (_, cls, _), m in scene.parts.items() if m.count}
    assert {"building", "roof"} <= classes and "door" not in classes
    assert info["floors"] == 3 and info["doors"] == 0
    has_glass = windows != "none" and shading != "lanai" or ground == "storefront"
    assert ("window" in classes) == has_glass
    v, _ = scene.parts[("buildings/t", "roof", "roof_8c8c88")].arrays()
    assert v[:, 2].max() == pytest.approx(12.0 - 0.45)        # roof sits below the parapet


def test_taller_block_hides_shared_wall():
    # Two blocks side by side: the low block's wall against the tower must not be built.
    def roof(x, y):
        inside = (x > 10) & (x < 30) & (y > 10) & (y < 30)
        return np.where(inside & (x < 20), 20.0, np.where(inside, 8.0, 0.0))

    m = building_massing(box(10, 10, 30, 30), synthetic_rasters(roof))
    scene = Scene()
    generate_building(scene, "b", m, Style(id="b", windows="none"))
    wall = scene.parts[("b", "building", "wall_c9c2b2")]
    # Outside walls: 80 m around x up to 8 m high (plus foundation) + the tower's extra height.
    assert mesh_area(wall) < 80 * (8 + 2.5) + 50 * 12 + 400


# ---- walkway import -----------------------------------------------------------------


def test_overture_segments_become_a_connected_graph():
    segs = [
        {"coords": [(0, 0), (10, 0), (20, 0)], "class": "footway", "subclass": None},
        {"coords": [(10, 0), (10, 10)], "class": "steps", "subclass": None},
        {"coords": [(20, 0), (30, 0)], "class": "service", "subclass": "parking_aisle"},
        {"coords": [(0, 0), (0, 50)], "class": "motorway", "subclass": None},      # not walkable
        {"coords": [(500, 500), (510, 500)], "class": "footway", "subclass": None},  # stray
    ]
    g = segments_to_campus_graph(segs).g
    assert g.number_of_nodes() == 5 and g.number_of_edges() == 4
    kinds = sorted(d["kind"] for _, _, d in g.edges(data=True))
    assert kinds == ["stairs", "walkway", "walkway", "walkway"]
    zones = [d["zone"] for _, _, d in g.edges(data=True)]
    assert zones.count("roadside") == 1


# ---- whole world on the demo campus (no lidar, no network) ---------------------------


@pytest.fixture(scope="module")
def demo_world():
    return build_world(load_site("demo_campus"), Scenario(name="test", time="Mon 09:20"))


def test_demo_world_builds_without_lidar(demo_world):
    r = demo_world.report
    assert r["lidar"] is False and len(r["buildings"]) >= 5 and r["trees"] > 0
    classes = set(r["mesh"]["by_class"])
    assert {"grass", "walkway", "building", "window", "roof", "tree"} <= classes
    assert r["surface_share"]["walkway"] > 0.01
    assert r["route"]["length_m"] > 100 and any(b["tier"] == "A" for b in r["buildings"])
    assert r["agents"]["person"] > 0
    # Looks come from a style sheet, or the building stays plain: nothing is guessed nearby.
    by_id = {b["id"]: b for b in r["buildings"]}
    assert by_id["engineering_hall"]["style_source"] == "sheet"
    assert by_id["engineering_hall"]["windows"] == 0 and by_id["student_center"]["windows"] > 0
    for b in r["buildings"]:
        if b["style_source"] == "unverified":
            assert b["tier"] in "AB" and b["windows"] == 0 and b["doors"] == 0
        if b["style_source"] == "procedural":
            assert b["tier"] == "C"


def test_agents_are_a_separate_layer(demo_world):
    static = {cls for (_, cls, _) in demo_world.scene.parts}
    moving = {cls for (_, cls, _) in demo_world.agents.parts}
    assert "person" in moving and not ({"person", "car", "bicycle"} & static)


def test_person_and_car_have_real_world_sizes():
    scene = Scene()
    rng = np.random.default_rng(0)
    add_person(scene, "a", 0, 0, 0, 0.0, rng)
    add_car(scene, "c", 10, 0, 0, math.pi / 2, rng)
    person = np.vstack([m.arrays()[0] for (g, _, _), m in scene.parts.items() if g == "a"])
    car = np.vstack([m.arrays()[0] for (g, _, _), m in scene.parts.items() if g == "c"])
    assert 1.45 < person[:, 2].max() < 2.0
    assert 4.0 < np.ptp(car[:, 1]) < 5.0 and 1.6 < np.ptp(car[:, 0]) < 2.2   # turned 90°


def test_exports_keep_labels(demo_world, tmp_path):
    import trimesh

    files = write_world(demo_world, tmp_path)
    assert {"world.glb", "world.usd", "agents.glb", "world.json", "viewer"} <= set(files)
    loaded = trimesh.load(files["world.glb"])
    names = list(loaded.geometry)
    assert any(n.split("|")[1] == "window" for n in names)
    report = json.loads(files["world.json"].read_text())
    assert report["agents_file"] == "agents_test.glb"

    from pxr import Usd, UsdGeom, UsdPhysics, UsdSemantics

    stage = Usd.Stage.Open(str(files["world.usd"]))
    assert UsdGeom.GetStageUpAxis(stage) == UsdGeom.Tokens.z
    labels = set()
    for prim in stage.Traverse():
        if prim.IsA(UsdGeom.Mesh):
            cls = UsdSemantics.LabelsAPI(prim, "class").GetLabelsAttr().Get()
            labels.update(cls)
            # Only things a rover can touch collide: not roofs, windows, doors or crowns.
            solid = prim.HasAPI(UsdPhysics.CollisionAPI)
            from campus_rover.physics import collision_for

            assert solid == bool(collision_for(cls[0], prim.GetName().split("__")[-1])), \
                prim.GetPath()
    assert {"building", "window", "walkway", "grass", "tree"} <= labels


def test_the_ground_s_shade_reaches_the_glb_and_nothing_else_does(tmp_path):
    """glTF multiplies COLOR_0 into the base colour, so a grey carries brightness and
    nothing else and the photographed albedo still says what colour the surface is. Only
    the flat ground keeps its own vertices through the export; everything else is rebuilt
    one vertex per face corner, where a shade written for the original vertices would land
    on the wrong ones, so it is dropped rather than scrambled."""
    import json
    import struct

    from campus_rover.ground import SHADE_SPREAD, drape, return_shade

    scene = Scene(origin=(0.0, 0.0, 0.0))
    lawn = box(2, 2, 38, 38)
    rasters = _lawn_rasters()
    shade = return_shade([(lawn, "grass", None)], rasters)("grass")
    drape(scene.mesh("ground", "grass", scene.material("ground_grass", (0.4, 0.6, 0.2),
                                                       texture="grass")),
          lawn, rasters.ground_z, shade=shade)
    scene.mesh("structures", "building", scene.color_material("wall", "#808080")).box(
        (10, 10, 100), (2, 4, 10))
    export_glb(scene, tmp_path / "t.glb")
    with (tmp_path / "t.glb").open("rb") as f:
        f.read(12)
        ln, _ = struct.unpack("<II", f.read(8))
        doc = json.loads(f.read(ln))
        blen, _ = struct.unpack("<II", f.read(8))
        blob = f.read(blen)
    by_name = {m["name"]: m["primitives"][0]["attributes"] for m in doc["meshes"]}
    ground = next(a for n, a in by_name.items() if n.startswith("ground|grass"))
    wall = next(a for n, a in by_name.items() if "building" in n)
    assert "COLOR_0" in ground and "COLOR_0" not in wall
    acc = doc["accessors"][ground["COLOR_0"]]
    view = doc["bufferViews"][acc["bufferView"]]
    off = view.get("byteOffset", 0) + acc.get("byteOffset", 0)
    rgb = np.frombuffer(blob[off:off + acc["count"] * 12], dtype=np.float32).reshape(-1, 3)
    assert acc["type"] == "VEC3" and acc["count"] == ground_vertex_count(scene)
    assert (rgb[:, 0] == rgb[:, 1]).all() and (rgb[:, 1] == rgb[:, 2]).all()   # grey only
    assert rgb.min() >= 1.0 - SHADE_SPREAD - 1e-6 and rgb.max() <= 1.0 + SHADE_SPREAD + 1e-6
    assert rgb.min() < 0.95 < 1.05 < rgb.max(), "the dark half and the bright half both there"


def ground_vertex_count(scene) -> int:
    key = next(k for k in scene.parts if k[0] == "ground")
    return len(scene.parts[key].arrays()[0])


def test_glb_is_y_up_and_recentred(tmp_path):
    import trimesh

    scene = Scene(origin=(1000.0, 2000.0, 50.0))
    scene.mesh("g", "building", scene.color_material("wall", "#808080")).box(
        (1000, 2000, 50), (2, 4, 10))
    export_glb(scene, tmp_path / "t.glb")
    export_usd(scene, tmp_path / "t.usda")
    mesh = next(iter(trimesh.load(tmp_path / "t.glb").geometry.values()))
    lo, hi = mesh.bounds
    assert hi[1] - lo[1] == pytest.approx(10) and lo[1] == pytest.approx(0)   # height on Y
    assert hi[2] - lo[2] == pytest.approx(4)
    assert "campus:originOffset" in (tmp_path / "t.usda").read_text()


# ---- official open data: checks ------------------------------------------------------


def test_contour_check_measures_the_offset():
    from campus_rover.opendata import FT, contour_check, contour_lines

    rasters = synthetic_rasters(lambda x, y: np.zeros_like(x))        # ground at 100 m
    feats = [{"properties": {"ELEVATION": 300}, "geometry": {
        "type": "MultiLineString", "coordinates": [[[5, 5], [20, 20], [35, 5]], [[900, 900]]]}},
        {"properties": {"ELEVATION": None}, "geometry": {"type": "LineString",
                                                         "coordinates": [[1, 1], [2, 2]]}}]
    lines = contour_lines(feats, "elevation", FT)
    assert len(lines) == 2 and lines[0][1] == pytest.approx(91.44)
    check = contour_check(rasters, lines)
    assert check["points"] == 3 and check["mean_diff_m"] == pytest.approx(100 - 91.44, abs=0.01)
    rasters.shift_z(-8.56)
    assert contour_check(rasters, lines)["median_abs_diff_m"] == pytest.approx(0, abs=0.01)


def test_height_check_and_footprint_height():
    from campus_rover.opendata import footprint_height, height_check

    holmes = footprint_height({"gis_height": 65.718, "maxht_m": None})     # feet -> meters
    assert holmes == pytest.approx(20.03, abs=0.01)
    assert footprint_height({"maxht_m": 12.0, "gis_height": 99}) == 12.0
    assert footprint_height({"gis_height": "None"}) is None
    ours = [(box(0, 0, 20, 20), 21.0), (box(100, 100, 120, 120), 9.0)]
    official = [(box(1, 1, 19, 19), 20.0), (box(500, 500, 510, 510), 5.0)]
    check = height_check(ours, official)
    assert check == {"matched": 1, "median_diff_m": 1.0, "median_abs_diff_m": 1.0, "within_3m": 1.0}


def test_gridder_records_roof_brightness():
    grid = Gridder((0, 0, 2, 2), res=1.0)
    grid.add(np.array([0.5, 0.5]), np.array([0.5, 0.5]), np.array([10.0, 12.0]),
             np.array([1, 1]), np.array([400, 600]), np.array([1, 1]))
    r = grid.finish()
    assert r.roof_intensity[0, 0] == pytest.approx(500) and np.isnan(r.roof_intensity[1, 1])


def test_query_layer_can_filter_by_box():
    from campus_rover.arcgis import query_layer

    seen = {}

    def fake(url, params):
        if url.endswith("/query"):
            seen.update(params)
            return {"features": []}
        return {"maxRecordCount": 100}

    query_layer("https://x/FeatureServer/0", "EPSG:32604", fetch=fake, bbox=(1, 2, 3, 4))
    assert seen["geometry"] == "1,2,3,4" and seen["geometryType"] == "esriGeometryEnvelope"
    assert seen["inSR"] == 32604


# ---- ground detail: surfaces, curbs, stairs, walls, textures --------------------------


def sloped_rasters(slope: float = 0.1) -> Rasters:
    """40 x 40 m of ground rising along +y: z = 100 + slope * y."""
    r = synthetic_rasters(lambda x, y: np.zeros_like(x))
    ys = (np.arange(r.shape[0]) + 0.5) * r.res
    r.dtm = 100.0 + slope * np.repeat(ys[:, None], r.shape[1], axis=1)
    return r


def test_split_by_grid_keeps_area_and_limits_piece_size():
    from campus_rover.ground import split_by_grid

    ring = box(1, 1, 21, 12).difference(box(8, 4, 12, 8))
    pieces = split_by_grid(ring, cell=3.0)
    assert sum(p.area for p in pieces) == pytest.approx(ring.area)
    assert all(p.bounds[2] - p.bounds[0] <= 3.0 + 1e-9 for p in pieces)
    assert split_by_grid(box(0, 0, 1, 1), cell=3.0)[0].area == 1.0


def test_draped_surface_follows_the_slope_and_curb_stands_above_it():
    from campus_rover.ground import CURB_HEIGHT_M, drape, raise_polygon

    rasters = sloped_rasters(0.1)
    flat, curb = Mesh(), Mesh()
    drape(flat, box(5, 5, 15, 30), rasters.ground_z)
    v, _ = flat.arrays()
    assert np.allclose(v[:, 2], 100 + 0.1 * v[:, 1], atol=0.03)
    assert mesh_area(flat) == pytest.approx(250 * math.hypot(1, 0.1), rel=0.01)
    raise_polygon(curb, box(20, 5, 20.3, 30), rasters.ground_z, CURB_HEIGHT_M)
    v, _ = curb.arrays()
    top = v[:, 2] - (100 + 0.1 * v[:, 1])
    assert top.max() == pytest.approx(CURB_HEIGHT_M, abs=0.03) and top.min() < 0


def test_stair_treads_come_out_as_flat_steps():
    from campus_rover.ground import add_stair_tread

    rasters = sloped_rasters(0.5)           # a 1-in-2 flight
    mesh, heights = Mesh(), []
    for i in range(6):                      # six treads, 0.3 m deep, climbing along +y
        tread = box(10, 10 + 0.3 * i, 12, 10 + 0.3 * (i + 1))
        heights.append(add_stair_tread(mesh, tread, rasters.ground_z))
    rises = np.diff(heights)
    assert np.allclose(rises, 0.15, atol=0.02)          # 0.3 m tread x 0.5 slope
    v, f = mesh.arrays()
    up = np.cross(v[f[:, 1]] - v[f[:, 0]], v[f[:, 2]] - v[f[:, 0]])[:, 2] > 1e-9
    tops = v[f[up]][:, :, 2]
    assert np.allclose(tops.max(axis=1), tops.min(axis=1))     # every tread is level


def test_wall_height_is_measured_or_left_flat():
    from campus_rover.ground import add_landcover, measured_height

    rasters = synthetic_rasters(lambda x, y: np.zeros_like(x))
    low = np.full(rasters.shape, np.nan)
    low[20:40, 20:24] = 100.9                # a 0.9 m wall the lidar saw
    low[20:40, 60:64] = 112.0                # tree canopy over the second wall: not a wall top
    rasters.dsm_low = low
    seen, hidden = box(10, 10, 12, 20), box(30, 10, 32, 20)
    assert measured_height(seen, rasters) == pytest.approx(0.9)
    assert measured_height(hidden, rasters) is None
    scene = Scene()
    report = add_landcover(scene, [(seen, "wall", None), (hidden, "rock_wall", None),
                                   (box(0, 0, 9, 9), "walkway", None),
                                   (box(0, 20, 5, 20.3), "curb", "red"),
                                   (box(0, 30, 5, 35), "not_a_class", None)],
                           rasters, rasters.bounds)
    assert report["walls"] == {"measured": 1, "assumed_curb_height": 1,
                               "why_assumed": {"under something taller": 1}}
    assert report["polygons"] == {"wall": 2, "walkway": 1, "curb": 1}
    classes = {(cls, mat) for (_, cls, mat), m in scene.parts.items() if m.count}
    assert ("curb", "paint_red_concrete") in classes and ("walkway", "ground_walkway") in classes
    # a red kerb is painted concrete: the paint colour, over concrete's own grain and relief
    red = scene.materials["paint_red_concrete"]
    assert red["paint"] and red["texture"] == "concrete"
    wall_top = max(m.arrays()[0][:, 2].max() for (_, c, _), m in scene.parts.items() if c == "wall")
    assert wall_top == pytest.approx(100.9)


def test_coarse_grid_and_painted_lines():
    from campus_rover.ground import add_painted_lines, coarse_grid

    rasters = synthetic_rasters(lambda x, y: np.zeros_like(x))
    feats = [(box(0, 0, 40, 20), "road", None), (box(10, 5, 20, 10), "walkway", None),
             (box(0, 20, 20, 40), "grass", None)]
    grid, covered = coarse_grid(feats, rasters)
    assert grid[4, 4] == 2 and grid[14, 30] == 1 and grid[60, 10] == 0
    assert covered[4, 4] and not covered[70, 70]
    scene = Scene()
    n = add_painted_lines(scene, [([(5, 5), (15, 5), (15, 9)], "white"),
                                  ([(500, 500), (510, 500)], "orange")], rasters, rasters.bounds)
    assert n == 2 and ("ground", "road_marking", "paint_white_asphalt") in scene.parts
    assert scene.materials["paint_white_asphalt"]["paint"]


def test_landcover_config_maps_source_types_to_classes(tmp_path):
    from campus_rover.world import load_ground_lines, load_landcover

    square = {"type": "Polygon", "coordinates": [[[0, 0], [2, 0], [2, 2], [0, 2], [0, 0]]]}
    path = tmp_path / "lc.json"
    path.write_text(json.dumps([
        {"properties": {"SURFACE_TYPE": "Curbs", "NOTES": "Red - Faded"}, "geometry": square},
        {"properties": {"SURFACE_TYPE": "Stairs", "NOTES": None}, "geometry": square},
        {"properties": {"SURFACE_TYPE": "Poles"}, "geometry": square}]))
    cfg = {"field": "SURFACE_TYPE", "paint_field": "NOTES",
           "classes": {"Curbs": "curb", "Stairs": "stairs"}}
    feats = load_landcover(path, cfg)
    assert [(c, p) for _, c, p in feats] == [("curb", "red"), ("stairs", None)]
    lines = tmp_path / "lines.json"
    lines.write_text(json.dumps([
        {"properties": {"CAT": "ParkingLotLines", "D": "orange"},
         "geometry": {"type": "LineString", "coordinates": [[0, 0], [1, 0]]}},
        {"properties": {"CAT": "FencesGates", "D": None},
         "geometry": {"type": "LineString", "coordinates": [[0, 0], [1, 0]]}}]))
    got = load_ground_lines(lines, {"category_field": "CAT", "categories": ["ParkingLotLines"],
                                    "colour_field": "D"})
    assert got == [([(0.0, 0.0), (1.0, 0.0)], "orange")]


def test_textures_are_shared_and_carried_by_both_exports(tmp_path):
    import struct

    from pxr import Usd, UsdGeom

    scene = Scene()
    for name, hex_color in (("a", "#cc8866"), ("b", "#6688cc")):       # two tints, one texture
        mat = scene.color_material("wall", hex_color, texture="plaster")
        scene.mesh(f"buildings/{name}", "building", mat).box((0, 0, 0), (4, 2, 3))
    scene.mesh("ground", "walkway", scene.material("ground_walkway", (0.8, 0.8, 0.8),
                                                   texture="concrete")).quad(
        (0, 0, 0), (6, 0, 0), (6, 6, 0), (0, 6, 0))
    export_glb(scene, tmp_path / "t.glb")
    raw = (tmp_path / "t.glb").read_bytes()
    doc = json.loads(raw[20:20 + struct.unpack("<I", raw[12:16])[0]])
    assert len(doc["images"]) == 2 and len(doc["materials"]) == 3      # plaster stored once
    assert all("TEXCOORD_0" in m["primitives"][0]["attributes"] for m in doc["meshes"])
    by_name = {m["name"]: m for m in doc["meshes"]}
    wall = by_name["buildings/a|building|wall_cc8866"]["primitives"][0]["attributes"]
    assert doc["accessors"][wall["POSITION"]]["count"] == 36           # one vertex per corner
    ground = by_name["ground|walkway|ground_walkway"]["primitives"][0]["attributes"]
    assert doc["accessors"][ground["POSITION"]]["count"] == 4          # ground keeps its 4
    assert "NORMAL" in wall and "NORMAL" in ground

    export_usd(scene, tmp_path / "t.usda")
    assert (tmp_path / "textures" / "plaster.jpg").exists()
    stage = Usd.Stage.Open(str(tmp_path / "t.usda"))
    mesh = stage.GetPrimAtPath("/World/ground/walkway__ground_walkway")
    st = UsdGeom.PrimvarsAPI(mesh).GetPrimvar("st").Get()
    assert len(st) == 4 and max(v[0] for v in st) == pytest.approx(2.0)   # 6 m / 3 m tile


def test_bundled_textures_are_all_cc0_with_a_source():
    from campus_rover.world import texture_file, texture_info

    info = texture_info()
    assert {"asphalt", "concrete", "grass", "plaster", "bark"} <= set(info)
    for name, entry in info.items():
        assert texture_file(name).exists()
        if entry["source"] == "drawn for this project":      # our own work: no third party
            assert entry["licence"].startswith("own work")
        else:
            assert entry["licence"] == "CC0"
            assert entry["source"].startswith("https://polyhaven.com/a/")


# ---- free 3D models placed as shared instances ---------------------------------------


def tiny_asset(name="bench", cls="bench"):
    import io

    import trimesh
    from PIL import Image

    from campus_rover.assets import from_trimesh

    mesh = trimesh.creation.box(extents=(2.0, 1.0, 0.5))           # Y-up source: 1 m tall
    mesh.visual = trimesh.visual.TextureVisuals(
        uv=np.random.default_rng(0).random((len(mesh.vertices), 2)),
        material=trimesh.visual.material.PBRMaterial(
            baseColorTexture=Image.new("RGB", (64, 64), (200, 120, 60))))
    asset = from_trimesh(name, cls, [mesh], meta={"licence": "CC0", "source": "test"})
    assert io.BytesIO(asset.prims[0].image).read(2) == b"\xff\xd8"    # a JPEG
    return asset


def test_asset_is_turned_z_up_and_survives_the_cache(tmp_path):
    from campus_rover.assets import Asset, load_assets

    asset = tiny_asset()
    assert asset.size.tolist() == pytest.approx([2.0, 0.5, 1.0])     # height now on Z
    assert asset.prims[0].verts[:, 2].min() == 0.0 and asset.triangles == 12
    asset.save(tmp_path)
    back = Asset.load(tmp_path, "bench")
    assert back.triangles == 12 and back.meta["licence"] == "CC0" and back.prims[0].image
    assert set(load_assets(tmp_path)) == {"bench"} and load_assets(tmp_path / "none") == {}
    assert Asset.load(tmp_path, "missing") is None


def test_big_models_are_simplified_and_flat_coloured():
    import trimesh
    from PIL import Image

    from campus_rover.assets import from_trimesh

    ball = trimesh.creation.icosphere(subdivisions=4)                # 5,120 triangles
    ball.visual = trimesh.visual.TextureVisuals(
        uv=np.zeros((len(ball.vertices), 2)),
        material=trimesh.visual.material.PBRMaterial(
            baseColorTexture=Image.new("RGB", (8, 8), (255, 0, 0))))
    asset = from_trimesh("lamp", "street_light", [ball], max_tris=400)
    assert asset.triangles <= 450 and asset.prims[0].image is None
    assert asset.prims[0].color == pytest.approx((1.0, 0.0, 0.0), abs=0.02)


def test_instances_share_one_mesh_in_glb_and_one_prototype_in_usd(tmp_path):
    import struct

    from pxr import Usd, UsdSemantics

    scene = Scene(origin=(100.0, 200.0, 10.0))
    asset = tiny_asset()
    for i in range(3):
        scene.place(asset, "props", 100.0 + 5 * i, 200.0, 10.0, yaw=math.pi / 2, scale=2.0)
    assert scene.stats()["by_class"] == {"bench": 36} and scene.stats()["instances"] == 3
    export_glb(scene, tmp_path / "t.glb")
    raw = (tmp_path / "t.glb").read_bytes()
    doc = json.loads(raw[20:20 + struct.unpack("<I", raw[12:16])[0]])
    assert len(doc["meshes"]) == 1 and len(doc["nodes"]) == 3 and len(doc["images"]) == 1
    node = doc["nodes"][1]
    assert node["name"] == "props|bench|bench" and node["translation"] == [5.0, 0.0, 0.0]
    assert node["rotation"] == pytest.approx([0, math.sin(math.pi / 4), 0, math.cos(math.pi / 4)])
    assert node["scale"] == [2.0, 2.0, 2.0]

    export_usd(scene, tmp_path / "t.usda")
    stage = Usd.Stage.Open(str(tmp_path / "t.usda"))
    from pxr import Gf, UsdGeom

    # In USD the three placements are one point instancer over one shared prototype.
    pi = UsdGeom.PointInstancer(stage.GetPrimAtPath("/World/props/bench_group"))
    assert pi.GetPrim().IsValid()
    assert UsdSemantics.LabelsAPI(pi.GetPrim(), "class").GetLabelsAttr().Get() == ["bench"]
    positions = pi.GetPositionsAttr().Get()
    assert len(positions) == 3
    assert tuple(positions[1]) == pytest.approx((5.0, 0.0, 0.0))
    assert tuple(pi.GetScalesAttr().Get()[1]) == pytest.approx((2.0, 2.0, 2.0))
    assert pi.GetOrientationsAttr().Get()[1] == Gf.Quath(
        math.cos(math.pi / 4), 0.0, 0.0, math.sin(math.pi / 4))
    # The geometry is stored once: the instancer's prototype only references the shared mesh.
    target = pi.GetPrototypesRel().GetTargets()[0]
    assert stage.GetPrimAtPath(target).HasAuthoredReferences()
    assert stage.GetPrimAtPath("/World/Prototypes/bench/part_0").IsValid()
    assert list((tmp_path / "textures").glob("*.jpg"))      # shared textures are written once


def test_pole_height_comes_from_lidar_or_is_refused():
    from campus_rover.world import pole_height

    rasters = synthetic_rasters(lambda x, y: np.zeros_like(x))
    assert pole_height(rasters, 10, 10) is None                # no low-surface grid at all
    low = np.full(rasters.shape, np.nan)
    low[20, 20] = 106.5                                        # a 6.5 m lamp head at (10, 10)
    low[60, 60] = 100.6                                        # a 0.6 m bollard at (30, 30)
    rasters.dsm_low = low
    assert pole_height(rasters, 10.2, 10.2) == pytest.approx(6.5)
    assert pole_height(rasters, 30.2, 30.2) is None and pole_height(rasters, 5, 35) is None


def test_listed_models_have_a_permitted_source():
    """CC0, or a licence the project allows: Rocketbox's people are MIT."""
    from campus_rover.assets import ASSETS
    from campus_rover.people import LICENCE

    for name, spec in ASSETS.items():
        assert spec["source"] in ("polyhaven", "kenney", "rocketbox"), name
        assert spec["cls"], name
    assert LICENCE["licence"] == "MIT" and "microsoft" in LICENCE["source"].lower()
    # every person model says which pose it is in, so the crowd can ask for one
    people = [s for s in ASSETS.values() if s["source"] == "rocketbox"]
    assert people and all(s["pose"] in ("walk", "stand", "sit") for s in people)


def test_cars_use_real_models_when_the_library_has_them(demo_world):
    from campus_rover.agents import populate

    site = load_site("demo_campus")
    car = tiny_asset("car_sedan", "car")
    scene = Scene()
    counts = populate(scene, site, site.load_graph(), site.load_model(),
                      demo_world.rasters.ground_z, demo_world.bbox,
                      Scenario(name="t", parked_share=1.0), library={"car_sedan": car})
    placed = [i for i in scene.instances if i.asset == "car_sedan"]
    assert counts["car"] == len(placed) > 0
    assert not any(cls == "car" for (_, cls, _) in scene.parts)      # no box stand-ins left


def test_a_driven_car_stays_on_the_surveyed_road(demo_world):
    """The centrelines cars follow come from another map than the road surface does."""
    from campus_rover.agents import CAR_SIZE_M, populate

    site = load_site("demo_campus")
    x0, y0, x1, y1 = demo_world.bbox
    my, mid = (y0 + y1) / 2, (x0 + x1) / 2
    lane = [{"class": "service", "coords": [(x0 + 5, my), (x1 - 5, my)]}]
    road = box(x0, my - 4, mid, my + 4)

    def cars(pavement):
        scene = Scene()
        populate(scene, site, site.load_graph(), site.load_model(), demo_world.rasters.ground_z,
                 demo_world.bbox, Scenario(name="t", parked_share=0.0, moving_car_every_m=8.0),
                 road_segments=lane, library={"car_sedan": tiny_asset("car_sedan", "car")},
                 pavement=pavement)
        return [i.at if hasattr(i, "at") else (i.x, i.y) for i in scene.instances
                if i.asset == "car_sedan"]

    free, kept = cars(None), cars(road)
    assert max(p[0] for p in free) > mid                      # the line runs on past the road
    assert kept and all(p[0] < mid - CAR_SIZE_M[0] / 2 + 0.01 for p in kept)
    along = sorted(p[0] for p in kept if p[1] < my)           # and nobody drives into another
    assert all(b - a >= CAR_SIZE_M[0] - 0.01 for a, b in zip(along, along[1:], strict=False))


def test_the_crowd_is_not_only_people_walking_along_the_path(demo_world):
    """A rover that only ever meets walkers heading up and down the path is not ready for a
    campus: it also meets a knot of people standing still across it, someone sitting at the
    edge of it, and a wheelchair, which is the case the ramps exist for."""
    from campus_rover.agents import populate

    site = load_site("demo_campus")
    graph, model = site.load_graph(), site.load_model()

    def run(**kw):
        scene = Scene()
        counts = populate(scene, site, graph, model, demo_world.rasters.ground_z,
                          demo_world.bbox, Scenario(name="t", **kw))
        return scene, counts

    # Shares mean what they say: all of them, and nothing else, when one is turned up to 1.
    scene, counts = run(wheelchair_share=1.0, group_share=0.0, seated_share=0.0,
                        min_people_per_100m=8.0)
    assert counts["wheelchair"] > 0
    # Bikes parked at racks still exist; nobody is *riding* when every walker is in a chair.
    assert not [p for p in scene.placements if p.get("activity") == "riding"]
    chairs = [p for p in scene.placements if p["key"] == "wheelchair_user"]
    assert len(chairs) == counts["wheelchair"]
    assert all(c["cls"] == "wheelchair" and c["activity"] == "rolling" for c in chairs)

    scene, _ = run(wheelchair_share=0.0, group_share=1.0, seated_share=0.0,
                   min_people_per_100m=8.0)
    standing = [p for p in scene.placements if p.get("activity") == "standing"]
    assert standing, "no groups were placed"
    by_group: dict = {}
    for p in standing:
        by_group.setdefault(p["group"], []).append(p)
    assert all(2 <= len(g) <= 4 for g in by_group.values())
    for members in by_group.values():
        if len(members) < 2:
            continue
        # turned towards each other, so no two in a group share a heading
        yaws = sorted(round(m["yaw"], 2) for m in members)
        assert len(set(yaws)) == len(yaws)

    # Seats are data: people sit where the survey maps seating, and nowhere else.
    scene, _ = run(wheelchair_share=0.0, group_share=0.0, seated_share=1.0,
                   min_people_per_100m=0.0)
    seats = [p for p in scene.placements if p.get("activity") == "seated"]
    benches = [(p.xy[0], p.xy[1]) for p in model.props if p.cls == "bench"]
    assert len(seats) == 2 * len(benches), "two places on each mapped bench"
    for seat in seats:
        x, y, z = seat["xyz"]
        assert min(math.dist((x, y), b) for b in benches) < 1.2
        assert seat["on"] == "bench"
        # A sitter stands on the bench's own ground height, not the ground under the seat:
        # on a slope those differ and the person would float above the bench or sink into it.
        bench = min(benches, key=lambda b: math.dist((x, y), b))
        assert z == pytest.approx(float(demo_world.rasters.ground_z(*bench)), abs=1e-3)


# ---- floor counts from published floor plans ------------------------------------------


def test_floor_plan_sheet_codes_give_the_floor_count():
    from campus_rover.floorplans import levels_from_codes, sheet_codes

    pages = ["Holmes Hall Summary 1163-S", "Basement 1163-000E", "1163-100E 100 Level East",
             "1163-100ME Mezzanine", "1163-200W x 1163-200E", "1163-500W", "other 9999-700"]
    codes = sheet_codes(pages, "1163")
    assert codes == ["000E", "100E", "100ME", "200E", "200W", "500W", "S"]
    assert levels_from_codes(codes) == {"floors": 3, "top_level": 5, "basement": True,
                                        "mezzanine": True}
    assert levels_from_codes(["100", "200", "1300"])["top_level"] == 13
    assert levels_from_codes(["S", "ROOF"])["floors"] == 0


def test_plan_floor_count_is_matched_to_the_roof_level_it_explains():
    from campus_rover.buildgen import floor_height
    from campus_rover.massing import Block, Massing

    # A 7-floor tower (28 m) beside a larger 4-floor wing (16 m): floors are 4 m, not 2.3 m.
    tower_and_wing = Massing(0.0, 28.0, [Block(box(0, 0, 40, 30), 16.0),
                                         Block(box(40, 0, 60, 30), 28.0)])
    assert floor_height(tower_and_wing, Style(id="k", floors=7)) == (7, pytest.approx(4.0))
    # A penthouse must not stretch the floors: 5 floors belong to the 20 m main roof.
    with_penthouse = Massing(0.0, 25.6, [Block(box(0, 0, 60, 40), 20.3),
                                         Block(box(0, 0, 20, 15), 25.6)])
    assert floor_height(with_penthouse, Style(id="h", floors=5))[1] == pytest.approx(4.06)
    # A small 4 m annex of a 4-floor building keeps one floor.
    annex = Massing(0.0, 4.1, [Block(box(0, 0, 10, 10), 4.1)])
    assert floor_height(annex, Style(id="m", floors=4))[0] == 1
    assert floor_height(annex, Style(id="n"))[0] == 1


def test_uh_sheets_cite_a_floor_plan_where_one_exists():
    site = load_site("uh_manoa")
    styles = load_styles(site.root / "buildings")
    from_plans = [s for s in styles.values() if any("/planning/Public/PDF/" in u
                                                    for u in s.sources)]
    assert len(from_plans) >= 60 and all(s.floors for s in from_plans)
    assert styles["holmes_hall"].floors == 5 and styles["kuykendall_hall"].floors == 7


def test_sun_matches_honolulu_and_the_light_points_the_right_way():
    """The sun's angle comes from the date and Manoa's latitude, not from a guess."""
    import datetime as dt

    from campus_rover.isaac import SITE_LAT, solar_position, sun_rotation

    # Summer solstice noon: Manoa is inside the tropics, so the sun is nearly overhead.
    el, _ = solar_position(dt.datetime(2026, 6, 21, 12, 30))
    assert 80.0 < el < 90.0
    # Winter solstice noon is lower by about twice the tilt of the Earth's axis.
    el_dec, _ = solar_position(dt.datetime(2026, 12, 21, 12, 30))
    assert 40.0 < el_dec < 50.0

    def highest(date):
        return max(solar_position(dt.datetime(date.year, date.month, date.day, h, m))[0]
                   for h in range(24) for m in (0, 30))

    # Highest point of each day. Manoa sits inside the tropics, so in June the sun passes
    # NORTH of straight up and the elevation folds back below 90 instead of reaching it:
    # 90 - |latitude - declination| on each solstice, not a full 2 x 23.44 swing.
    tilt = 23.44
    assert highest(dt.date(2026, 6, 21)) == pytest.approx(90 - abs(SITE_LAT - tilt), abs=1.0)
    assert highest(dt.date(2026, 12, 21)) == pytest.approx(90 - abs(SITE_LAT + tilt), abs=1.0)
    # Morning sun in the east, afternoon sun in the west.
    _, az_am = solar_position(dt.datetime(2026, 3, 21, 8, 0))
    _, az_pm = solar_position(dt.datetime(2026, 3, 21, 16, 0))
    assert 60 < az_am < 120 and 240 < az_pm < 300
    # At night the elevation goes negative, which is what silences the sun light.
    el_night, _ = solar_position(dt.datetime(2026, 3, 21, 23, 0))
    assert el_night < 0
    assert sun_rotation(90.0, 0.0)[0] == pytest.approx(0.0)   # overhead: shining straight down
    assert SITE_LAT == pytest.approx(21.3, abs=0.1)


def test_normals_smooth_curves_but_keep_the_curb_edge_sharp():
    """Authored normals stop everything looking faceted, without rounding off a curb."""
    from campus_rover.isaac import vertex_normals

    # A box, wound consistently outward: every edge is 90 degrees, so no corner may be
    # smoothed away or the curbs and stair nosings would lose their edge.
    pts = np.array([(x, y, z) for x in (0, 1) for y in (0, 1) for z in (0, 1)], dtype=float)
    quads = [(0, 1, 3, 2), (4, 6, 7, 5), (0, 4, 5, 1),
             (2, 3, 7, 6), (0, 2, 6, 4), (1, 5, 7, 3)]
    faces = np.array([t for a, b, c, d in quads for t in ([a, b, c], [a, c, d])])
    centre = pts.mean(axis=0)
    for f in faces:                        # make every triangle face outward
        tri = pts[f]
        if np.dot(np.cross(tri[1] - tri[0], tri[2] - tri[0]), tri.mean(axis=0) - centre) < 0:
            f[1], f[2] = f[2], f[1]
    n = vertex_normals(pts, faces, 45.0)
    assert n.shape == (len(faces) * 3, 3)
    assert np.allclose(np.linalg.norm(n, axis=1), 1.0)
    # Every normal stays axis-aligned: the corners were not averaged into diagonals.
    assert np.allclose(np.sort(np.abs(n), axis=1)[:, 2], 1.0, atol=1e-6)

    # A many-sided cylinder: its facets are gentle, so the sides must shade smoothly.
    k = 24
    ang = np.linspace(0, 2 * np.pi, k, endpoint=False)
    ring = np.c_[np.cos(ang), np.sin(ang)]
    cyl_pts = np.vstack([np.c_[ring, np.zeros(k)], np.c_[ring, np.ones(k)]])
    side = []
    for i in range(k):
        j = (i + 1) % k
        side += [[i, j, k + j], [i, k + j, k + i]]
    cn = vertex_normals(cyl_pts, np.array(side), 45.0)
    assert np.allclose(cn[:, 2], 0.0, atol=1e-6)              # side normals point outward
    flat = vertex_normals(cyl_pts, np.array(side), 1.0)       # a tiny angle = flat shading
    assert not np.allclose(cn, flat)


def test_gltf_normals_keep_an_edge_sharp_without_splitting_vertices():
    """glTF has no face-varying normals, so a surface that must break repeats the vertex —
    which is how these meshes are already built. Writing one normal per vertex therefore
    keeps a box sharp and a tube smooth, and adds no vertices: welding by normal instead
    more than doubled the UH objects file, because a scanned tree is mostly loose triangles.
    Before this, nothing in the glTF carried normals at all and the viewer flat-shaded the
    whole campus."""
    from campus_rover.world import gltf_normals

    # A box as `Mesh.box` builds one: its own four corners per face.
    quads = [((0, 0, 0), (1, 0, 0), (1, 1, 0), (0, 1, 0)),
             ((0, 0, 1), (0, 1, 1), (1, 1, 1), (1, 0, 1)),
             ((0, 0, 0), (0, 0, 1), (1, 0, 1), (1, 0, 0))]
    pts = np.array([p for q in quads for p in q], dtype=float)
    faces = np.array([[i * 4 + a, i * 4 + b, i * 4 + c]
                      for i in range(len(quads)) for a, b, c in ([0, 1, 2], [0, 2, 3])])
    n = gltf_normals(pts, faces)
    assert len(n) == len(pts), "no vertex may be added or removed"
    assert np.allclose(np.linalg.norm(n, axis=1), 1.0)
    # Every normal stays on an axis: no corner was averaged into a diagonal.
    assert np.allclose(np.sort(np.abs(n), axis=1)[:, 2], 1.0, atol=1e-6)

    k = 24                           # a tube with a shared ring must shade smoothly instead
    ang = np.linspace(0, 2 * np.pi, k, endpoint=False)
    ring = np.c_[np.cos(ang), np.sin(ang)]
    cyl = np.vstack([np.c_[ring, np.zeros(k)], np.c_[ring, np.ones(k)]])
    side = np.array([t for i in range(k)
                     for t in ([i, (i + 1) % k, k + (i + 1) % k],
                               [i, k + (i + 1) % k, k + i])])
    cn = gltf_normals(cyl, side)
    assert np.allclose(cn[:, 1], 0.0, atol=1e-6)        # glTF is Y up: the side faces out
    # each ring normal points at its own vertex, so the facets disappear
    assert np.allclose(np.c_[cn[:k, 0], -cn[:k, 2]], ring, atol=1e-6)


def test_usd_is_isaac_ready(tmp_path):
    """The exported stage carries what a physics renderer needs: units, gravity, lights,
    labelled geometry, collision, and crowds as point instancers rather than a prim each."""
    pytest.importorskip("pxr")
    import datetime as dt

    from pxr import Usd, UsdGeom, UsdLux, UsdPhysics, UsdSemantics

    from campus_rover.site import load_site
    from campus_rover.world import build_world, export_usd

    world = build_world(load_site("demo_campus"), lite=True)
    out = tmp_path / "world.usdc"
    report = export_usd(world.scene, out, when=dt.datetime(2026, 6, 21, 14, 0))
    stage = Usd.Stage.Open(str(out))

    assert UsdGeom.GetStageUpAxis(stage) == "Z"
    assert UsdGeom.GetStageMetersPerUnit(stage) == 1.0

    scene = UsdPhysics.Scene(stage.GetPrimAtPath(report["physics_scene"]))
    assert scene.GetGravityMagnitudeAttr().Get() == pytest.approx(9.80665)
    assert tuple(scene.GetGravityDirectionAttr().Get()) == (0, 0, -1)

    # A stage with no lights renders black, so both must be there, and the sun must be up.
    assert UsdLux.DomeLight(stage.GetPrimAtPath("/World/Lighting/Sky")).GetPrim().IsValid()
    sun = UsdLux.DistantLight(stage.GetPrimAtPath("/World/Lighting/Sun"))
    assert sun.GetIntensityAttr().Get() > 0
    assert report["lighting"]["sun_elevation_deg"] > 0

    meshes = [p for p in stage.Traverse() if p.IsA(UsdGeom.Mesh)]
    assert meshes
    for m in meshes:
        assert UsdGeom.Mesh(m).GetNormalsAttr().HasAuthoredValue(), m.GetPath()
    labelled = [m for m in meshes
                if UsdSemantics.LabelsAPI(m, "class").GetLabelsAttr().Get()]
    assert len(labelled) == len(meshes)
    assert any(p.HasAPI(UsdPhysics.CollisionAPI) for p in meshes)

    # Crowds: one instancer per prototype, every instance accounted for, ids for Replicator,
    # and a prototype that actually resolves and is visible (an invisible one hides them all).
    instancers = [p for p in stage.Traverse() if p.IsA(UsdGeom.PointInstancer)]
    assert len(instancers) == report["point_instancers"] > 0
    total = 0
    for prim in instancers:
        pi = UsdGeom.PointInstancer(prim)
        positions = pi.GetPositionsAttr().Get()
        total += len(positions)
        assert len(pi.GetIdsAttr().Get()) == len(positions)
        assert len(pi.GetOrientationsAttr().Get()) == len(positions)
        assert UsdSemantics.LabelsAPI(prim, "class").GetLabelsAttr().Get()
        target = pi.GetPrototypesRel().GetTargets()[0]
        proto = stage.GetPrimAtPath(target)
        assert proto.IsValid(), target
        assert UsdGeom.Imageable(proto).ComputeVisibility() == UsdGeom.Tokens.inherited
    assert total == report["instances"] == len(world.scene.instances)


def test_usd_textures_resolve_beside_the_stage(tmp_path):
    """A texture path that does not resolve renders as plain grey in Isaac Sim and says
    nothing about it, so every file a shader asks for has to be there after an export."""
    pytest.importorskip("pxr")
    import json as _json

    from PIL import Image
    from pxr import Sdf, Usd, UsdShade

    from campus_rover.meshkit import Scene
    from campus_rover.world import export_usd

    pbr = tmp_path / "assets" / "pbr"
    pbr.mkdir(parents=True)
    for suffix, colour in (("albedo", (160, 150, 140)), ("normal", (128, 128, 255)),
                           ("arm", (255, 200, 0))):
        Image.new("RGB", (16, 16), colour).save(pbr / f"concrete_{suffix}.jpg")
    (pbr / "concrete.json").write_text(_json.dumps(
        {"name": "concrete", "source": "https://example.invalid", "licence": "CC0",
         "tile_m": 3.0, "maps": {k: f"concrete_{k}.jpg" for k in ("albedo", "normal", "arm")}}))

    scene = Scene()
    walk = scene.material("ground_walkway", (0.8, 0.78, 0.73), texture="concrete")
    scene.mesh("ground", "walkway", walk).quad((0, 0, 0), (6, 0, 0), (6, 6, 0), (0, 6, 0))
    kerb = scene.material("paint_red_concrete", (0.72, 0.12, 0.10), texture="concrete",
                          paint=True)
    scene.mesh("ground", "curb", kerb).box((0, 0, 0), (6, 0.3, 0.15))

    out = tmp_path / "world.usdc"
    export_usd(scene, out, assets=tmp_path / "assets")
    stage = Usd.Stage.Open(str(out))
    asked = []
    for prim in stage.Traverse():
        if not prim.IsA(UsdShade.Shader):
            continue
        file_input = UsdShade.Shader(prim).GetInput("file")
        if file_input:
            asked.append(file_input.Get())
    assert asked, "the fetched set was never bound"
    for path in asked:
        resolved = Sdf.ComputeAssetPathRelativeToLayer(stage.GetRootLayer(), path.path)
        assert Path(resolved).exists(), f"{path.path} does not resolve beside the stage"

    # The kerb is painted: a flat colour, but still concrete's relief underneath.
    shader = UsdShade.Shader(stage.GetPrimAtPath("/World/Looks/paint_red_concrete/Shader"))
    assert not shader.GetInput("diffuseColor").HasConnectedSource()
    assert tuple(shader.GetInput("diffuseColor").Get()) == pytest.approx((0.72, 0.12, 0.10))
    assert shader.GetInput("normal").HasConnectedSource()


def test_camera_prim_matches_the_rover_camera_file(tmp_path):
    """The camera in the stage is the one the dataset uses: same height and field of view."""
    pytest.importorskip("pxr")
    from pxr import Usd, UsdGeom

    from campus_rover.dataset import CameraSpec
    from campus_rover.site import load_site
    from campus_rover.world import build_world, export_usd

    camera = CameraSpec(height_m=0.45, hfov_deg=78.0, width=1280, height=720, placeholder=False)
    world = build_world(load_site("demo_campus"), lite=True)
    out = tmp_path / "world.usdc"
    report = export_usd(world.scene, out, camera=camera, camera_start=(3.0, 4.0, 1.0))
    stage = Usd.Stage.Open(str(out))
    prim = stage.GetPrimAtPath(report["camera"]["path"])
    assert prim.IsValid()
    cam = UsdGeom.Camera(prim)

    # Focal length and aperture have to reproduce the field of view the dataset renders with.
    import math

    aperture = cam.GetHorizontalApertureAttr().Get()
    focal = cam.GetFocalLengthAttr().Get()
    hfov = 2 * math.degrees(math.atan((aperture / 2) / focal))
    assert hfov == pytest.approx(camera.hfov_deg, abs=0.1)
    assert cam.GetVerticalApertureAttr().Get() / aperture == pytest.approx(720 / 1280, abs=1e-3)

    # The lens sits at the rover's eye height above the point it was placed at.
    pos = UsdGeom.Xformable(prim).ComputeLocalToWorldTransform(0).ExtractTranslation()
    assert pos[2] == pytest.approx(1.0 + camera.height_m, abs=1e-5)
    assert (pos[0], pos[1]) == pytest.approx((3.0, 4.0), abs=1e-5)
    assert prim.GetAttribute("campus:placeholder").Get() is False
    assert tuple(prim.GetAttribute("campus:resolution").Get()) == (1280, 720)


def test_the_isaac_randomiser_agrees_with_the_exporter_about_the_sun():
    """The Replicator script carries its own copy of the solar maths, because it runs inside
    Isaac Sim where this package is not installed. The two must not drift apart."""
    import datetime as dt
    import importlib.util
    from pathlib import Path

    from campus_rover import isaac

    path = Path(isaac.__file__).parent / "isaac_scripts" / "randomize.py"
    spec = importlib.util.spec_from_file_location("campus_randomize", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)

    for when in (dt.datetime(2026, 1, 15, 8, 0), dt.datetime(2026, 6, 21, 12, 30),
                 dt.datetime(2026, 9, 2, 17, 45), dt.datetime(2026, 12, 21, 6, 30)):
        mine = isaac.solar_position(when)
        theirs = module.solar_position(when, isaac.SITE_LAT, isaac.SITE_LON,
                                       isaac.SITE_UTC_OFFSET)
        assert mine[0] == pytest.approx(theirs[0], abs=0.05), when
        assert mine[1] == pytest.approx(theirs[1], abs=0.05), when


def test_a_prop_uh_maps_but_nothing_can_draw_is_counted_not_dropped():
    """`add_prop` returns False for a class with no shape, which is the honest answer --
    but the mapped point then vanished without trace. UH maps seven parking kiosks and
    publishes no photograph of one, so the gap has to show up in the report."""
    import pathlib

    import campus_rover
    src = (pathlib.Path(campus_rover.__file__).parent / "world.py").read_text()
    assert "props_not_modelled" in src
    assert 'no_model[prop.cls] = no_model.get(prop.cls, 0) + 1' in src


def _paint_spans(widths):
    """x-extent of the bars drawn either side of each crossing's centre line."""
    from campus_rover.ground import add_crosswalk_paint
    from campus_rover.meshkit import Scene

    rasters = synthetic_rasters(lambda x, y: np.zeros_like(x))
    # Two crossings running north, 20 m apart; both 15 m long.
    pair = [((10.0, 5.0), (10.0, 20.0)), ((30.0, 5.0), (30.0, 20.0))]
    scene = Scene()
    bars = add_crosswalk_paint(scene, pair, rasters, (0.0, 0.0, 40.0, 40.0),
                               width=3.0, widths=widths)
    verts = np.vstack([m.arrays()[0] for m in scene.parts.values()])
    out = []
    for cx in (10.0, 30.0):
        near = verts[np.abs(verts[:, 0] - cx) < 9.0]
        out.append(round(float(near[:, 0].max() - near[:, 0].min()), 2))
    return bars, out


def test_crosswalk_paint_is_drawn_at_the_assumed_width_when_nothing_was_surveyed():
    bars, spans = _paint_spans([])
    assert bars > 0
    assert spans == [3.0, 3.0], "both crossings get the assumed 3 m"


def test_a_surveyed_crossing_is_painted_at_its_measured_width():
    _, spans = _paint_spans([6.0, None])
    assert spans[0] == 6.0, "the surveyed crossing uses the measured width"


def test_a_measured_width_does_not_leak_onto_a_crossing_nobody_surveyed():
    # The bug this guards: assigning to the `width` parameter inside the loop would
    # carry the first crossing's measurement onto every later one.
    _, spans = _paint_spans([6.0, None])
    assert spans[1] == 3.0, "the unsurveyed crossing keeps the assumption"


def test_a_blocked_route_says_why_and_where_not_only_that_it_is_blocked(demo_world, tmp_path):
    """`passable: false` on its own is not an answer; the rule is to name the stretch.

    The real campus hangs on this: Campus Center to the School of Architecture is
    blocked only by one 9 m unverified crossing of Campus Rd, and the passable way
    round is 1279 m instead of 198 m. A reader of `world.json` has to be able to see
    which stretch to go and look at.
    """
    report = json.loads(write_world(demo_world, tmp_path)["world.json"].read_text())
    route = report["route"]
    assert isinstance(route["blocked"], list)
    # the two must agree: a route is passable exactly when nothing blocks it
    assert bool(route["blocked"]) == (not route["passable"])
    for st in route["blocked"]:
        assert len(st["leg"]) == 2                      # which waypoints it sits between
        assert st["reason"]                             # why a rover cannot use it
        if "from" in st:                                # a stretch, not a whole missing leg
            assert len(st["from"]) == 2 and len(st["to"]) == 2      # where to go and look
            assert st["length_m"] > 0

    # demo_campus is passable, so the branch above only sees the empty case. The record
    # is a spread of what `blockers` returns, so pin the fields it has to carry.
    import networkx as nx

    from campus_rover.crossings import Crossing
    from campus_rover.graph import EDGE_DEFAULTS, CampusGraph
    from campus_rover.planner import RoutePlanner
    from campus_rover.site import PlannerParams

    g = nx.Graph()
    for n, x in {"a": 0, "b": 10, "c": 20}.items():
        g.add_node(n, x=float(x), y=0.0, label=None)
    g.add_edge("a", "b", **{**EDGE_DEFAULTS, "length": 10.0})
    # an unverified crossing: exactly what blocks Campus Center from Architecture
    g.add_edge("b", "c", **{**EDGE_DEFAULTS, "length": 9.0, "kind": "crosswalk",
                            "tier": "candidate", "road": "Campus Rd"})
    info = RoutePlanner(CampusGraph(g), None, PlannerParams()).blockers(["a"], ["c"])
    assert len(info["stretches"]) == 1
    st = {"leg": ["campus_center", "architecture"], **info["stretches"][0]}
    assert st["reason"] == "unverified crossing" and st["kind"] == "crosswalk"
    assert st["from"] == (10.0, 0.0) and st["to"] == (20.0, 0.0)
    assert st["length_m"] == 9.0 and len(st["leg"]) == 2
    assert Crossing((0, 0), (1, 0), 1.0, "candidate").tier == "candidate"


def test_a_wall_under_a_tree_is_measured_at_its_own_top_not_the_canopy():
    """A wall is a strip a cell or two wide, so its footprint collects whatever stands over
    it. Letting the canopy outvote the wall read 307 of UH's 830 walls as taller than 3.5 m
    and so as unmeasurable; only the returns that could be a wall top are counted."""
    from campus_rover.ground import wall_reading

    rasters = synthetic_rasters(lambda x, y: np.zeros_like(x))
    low = np.full(rasters.shape, np.nan)
    r0, c0 = rasters.cell(10.0, 10.0)
    r1, c1 = rasters.cell(14.0, 24.0)
    low[r0:r1 + 1, c0:c1 + 1] = 112.0               # canopy over most of the footprint
    low[r0 + 2:r0 + 6, c0:c1 + 1] = 101.2           # the wall itself, 1.2 m, in a few cells
    rasters.dsm_low = low
    h, why = wall_reading(box(10, 10, 14, 24), rasters)
    assert why == "measured" and h == pytest.approx(1.2)


def test_a_wall_the_lidar_cannot_measure_is_still_something_the_camera_can_see():
    """Draped flat, a surveyed wall the planner blocks is invisible in the camera image, so
    the label says impassable where the picture shows open pavement. It is drawn at the
    assumed curb height instead, and counted with the reason."""
    from campus_rover.ground import UNMEASURED_WALL_M, add_landcover, wall_reading
    from campus_rover.meshkit import Scene

    rasters = synthetic_rasters(lambda x, y: np.zeros_like(x))
    rasters.dsm_low = np.full(rasters.shape, np.nan)
    r0, c0 = rasters.cell(10.0, 10.0)
    r1, c1 = rasters.cell(14.0, 24.0)
    rasters.dsm_low[r0:r1 + 1, c0:c1 + 1] = 100.03      # a kerb-high edge, below the grid
    low = box(10, 10, 14, 24)
    assert wall_reading(low, rasters) == (None, "nothing standing")
    scene = Scene()
    report = add_landcover(scene, [(low, "wall", None)], rasters, rasters.bounds)
    assert report["walls"]["assumed_curb_height"] == 1
    assert report["walls"]["why_assumed"] == {"nothing standing": 1}
    zs = np.concatenate([m.arrays()[0][:, 2] for (_, cls, _), m in scene.parts.items()
                         if cls == "wall" and m.count])
    top = float(rasters.ground_z(12.0, 17.0)) + UNMEASURED_WALL_M
    assert zs.max() == pytest.approx(top, abs=1e-6)        # a step, not a painted strip
    assert UNMEASURED_WALL_M > 0.1, "a 2 cm strip is not something a camera can see"


def test_an_unnamed_footprint_is_checked_against_uhs_own_survey():
    """UH surveys its own buildings' slabs in the land-cover layer. That is the only evidence
    for whether a city or OSM footprint UH's map does not name is one of UH's buildings."""
    from shapely.strtree import STRtree

    from campus_rover.world import _slab_share

    slabs = [box(10, 10, 30, 30), box(100, 100, 110, 110)]
    tree = STRtree(slabs)
    assert _slab_share((tree, slabs), box(12, 12, 28, 28)) == 1.0      # inside a UH slab
    assert _slab_share((tree, slabs), box(10, 10, 30, 50)) == 0.5      # half on, half off
    assert _slab_share((tree, slabs), box(50, 50, 70, 70)) == 0.0      # a neighbour's
    # a clipped corner: 1 m2 of 400, well under the share the explorer asks about
    assert _slab_share((tree, slabs), box(29, 29, 49, 49)) == pytest.approx(0.0025, abs=6e-4)


def test_a_sheet_cannot_say_where_the_ground_is_open_without_saying_that_it_is():
    """`open_ground_faces` bounds the opening, so it only means anything on a sheet whose
    photograph already answered the ground. Eight bearings, no repeats, and a depth only
    where there is a face to measure it from."""
    from campus_rover.style import Style

    ok = Style(id="x", walkway_under="open", open_ground_faces=["w", "sw"],
               open_ground_depth_m=4.5)
    ok.validate()
    Style(id="x", walkway_under="open", open_ground_faces=["n"]).validate()
    Style(id="x").validate()            # saying nothing is always allowed

    for bad, why in (
        (Style(id="x", open_ground_faces=["w"]), "no ground reading"),
        (Style(id="x", walkway_under="blocked", open_ground_faces=["w"]), "walled in"),
        (Style(id="x", walkway_under="open", open_ground_faces=["up"]), "not a bearing"),
        (Style(id="x", walkway_under="open", open_ground_faces=["w", "w"]), "repeats"),
        (Style(id="x", open_ground_depth_m=4.0), "a depth with no face"),
        (Style(id="x", walkway_under="open", open_ground_faces=["w"],
               open_ground_depth_m=40.0), "deeper than any portico"),
    ):
        with pytest.raises(ValueError):
            bad.validate()
        assert why


def test_every_uh_sheet_that_says_where_the_ground_is_open_also_says_that_it_is():
    """The real sheets, not a made-up one."""
    from campus_rover.style import load_styles

    for sid, style in load_styles(Path("sites/uh_manoa/buildings")).items():
        if style.open_ground_faces:
            assert style.walkway_under == "open", sid


def test_the_ground_floor_and_the_corridors_above_are_two_different_questions():
    """`corridors` says whether the circulation above is open to the air; `walkway_under`
    says whether UH's surveyed walking surface inside the footprint runs under an open
    ground level. Both can be true at once -- the Art Building has enclosed galleries over a
    wing standing on piers -- so the ground has its own field, read from its own photograph,
    and it wins where it has been read."""
    import pytest

    from campus_rover.style import Style

    def passage(corridors, under):
        s = Style(id="x", corridors=corridors, walkway_under=under)
        s.validate()
        return s.ground_passage()

    # with no reading of its own, an open corridor still means an open ground floor
    assert passage("open", None) == "open"
    assert passage("enclosed", None) == "enclosed"
    assert passage(None, None) is None                 # no evidence is not a no

    # a photograph of the ground overrides the corridors above, either way
    assert passage("enclosed", "open") == "open"
    assert passage("open", "blocked") == "enclosed"
    assert passage(None, "open") == "open"
    assert passage(None, "blocked") == "enclosed"

    with pytest.raises(ValueError, match="walkway_under"):
        Style(id="x", walkway_under="maybe").validate()


def test_every_uh_sheet_that_answers_the_ground_cites_a_photograph():
    """`walkway_under` moves what the planner calls blocked, so it is not a field anyone
    gets to set from a hunch: the sheet has to carry the photograph it was read off."""
    from pathlib import Path

    from campus_rover.style import load_styles

    sheets = Path("sites/uh_manoa/buildings")
    if not sheets.exists():                            # not shipped with the package
        return
    answered = {k: s for k, s in load_styles(sheets).items() if s.walkway_under}
    assert answered, "the UH site records at least one reading"
    for key, style in answered.items():
        photos = [u for u in style.sources if "building_images" in str(u)]
        assert photos, f"{key}: walkway_under with no photograph in sources"
        assert "Walkway under:" in style.notes, f"{key}: no note saying what the photo shows"


def test_the_report_carries_every_field_the_page_decides_the_ground_from():
    """`mapped_facts` hands the style sheet on as a plain dict, and the explorer works out
    from it whether a walkway runs under the building. A field left out of that dict does
    not read as missing on the page -- it reads as the older answer, silently."""
    from shapely.geometry import box as shapely_box

    from campus_rover.explorer import _ground_passage
    from campus_rover.style import Style
    from campus_rover.world import mapped_facts

    style = Style(id="x", name="X", corridors="enclosed", walkway_under="open")
    style.validate()
    row = mapped_facts("x", "X", "A", {}, shapely_box(0, 0, 10, 10), None, style)
    assert row["style"]["walkway_under"] == "open"
    assert _ground_passage(row) == style.ground_passage() == "open"


# ---- wheels ------------------------------------------------------------------------


def _scene_triangles(scene: Scene) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Every triangle in a scene, as three (n, 3) corner arrays."""
    a, b, c = [], [], []
    for mesh in scene.parts.values():
        v, f = mesh.arrays()
        a.append(v[f[:, 0]])
        b.append(v[f[:, 1]])
        c.append(v[f[:, 2]])
    return np.vstack(a), np.vstack(b), np.vstack(c)


def _ray_hits(tris, origin, direction) -> bool:
    """Moller-Trumbore, vectorised over every triangle: does the ray hit anything?"""
    a, b, c = tris
    e1, e2 = b - a, c - a
    d = np.asarray(direction, float)
    h = np.cross(d, e2)
    det = np.einsum("ij,ij->i", e1, h)
    ok = np.abs(det) > 1e-12
    inv = np.zeros_like(det)
    inv[ok] = 1.0 / det[ok]
    s = np.asarray(origin, float) - a
    u = np.einsum("ij,ij->i", s, h) * inv
    q = np.cross(s, e1)
    v = (q @ d) * inv
    t = np.einsum("ij,ij->i", e2, q) * inv
    return bool((ok & (u >= 0) & (u <= 1) & (v >= 0) & (u + v <= 1) & (t > 1e-6)).any())


def _open_share(scene: Scene, cx: float, cz: float, radius: float) -> float:
    """What share of a wheel's disc a camera looking along the axle sees straight through."""
    tris = _scene_triangles(scene)
    through = 0
    angles = np.linspace(0, 2 * math.pi, 97, endpoint=False)
    rings = (0.35, 0.55, 0.75)
    for a in angles:
        for frac in rings:
            px = cx + radius * frac * math.cos(a)
            pz = cz + radius * frac * math.sin(a)
            if not _ray_hits(tris, (px, -5.0, pz), (0.0, 1.0, 0.0)):
                through += 1
    return through / (len(angles) * len(rings))


def test_a_bicycle_wheel_is_mostly_the_ground_seen_behind_it():
    """A bicycle wheel is a thin ring on 2 mm spokes: three quarters of the disc is the
    pavement behind it. Drawn as a solid disc -- which is how every wheel in the world
    used to be drawn -- a parked bike hands the camera an opaque 0.68 m circle, puts the
    wheel in the depth label where the ground is, and labels the pavement `bicycle`."""
    from campus_rover.agents import add_bicycle

    scene = Scene()
    add_bicycle(scene, "g", 0.0, 0.0, 0.0, 0.0, np.random.default_rng(0), rider=False)
    for hub_x in (0.52, -0.52):
        share = _open_share(scene, hub_x, 0.34, 0.34)
        assert share > 0.75, f"wheel at {hub_x:+.2f} m is only {share:.0%} open"


def test_a_wheelchair_wheel_and_its_hand_rim_are_open_too():
    """The 24 in rear wheel is 36 spokes and the hand rim outside it is a tube: a rover
    coming up behind a wheelchair sees the pavement through both."""
    from campus_rover.agents import add_wheelchair

    scene = Scene()
    add_wheelchair(scene, "g", 0.0, 0.0, 0.0, 0.0, np.random.default_rng(0))
    assert _open_share(scene, -0.10, 0.30, 0.30) > 0.70


def test_a_car_wheel_is_still_the_solid_disc_a_car_wheel_is():
    """The ring is asked for, not assumed: a car wheel, a castor and a cart wheel really
    are solid, and `band` left at None leaves them that way."""
    from campus_rover.agents import wheel

    scene = Scene()
    mesh = scene.mesh("g", "car", scene.material("rubber", (0.06, 0.06, 0.06)))
    wheel(mesh, 0.0, 0.0, 0.33, 0.0, 0.33, 0.22)
    assert _open_share(scene, 0.0, 0.33, 0.33) == 0.0


# ---- a measured colour and a stock photograph ---------------------------------------


def _fake_pbr_set(root: Path, name: str, rgb, spread: float = 0.08) -> Path:
    """A one-material asset cache on disk, the shape `fetch-pbr` leaves behind.

    `spread` is how far the photograph varies either side of its own mean, as a fraction
    of it in linear light -- which is what a tint map is made of. A wall photograph is
    gentle: the poured-concrete set this project uses puts 1 % of its pixels past 1.2x
    its mean. A floor photograph is not, which is the reason walls stopped wearing one."""
    from PIL import Image

    from campus_rover.pbr import _to_linear, _to_srgb

    out = root / "pbr"
    out.mkdir(parents=True, exist_ok=True)
    lin = np.repeat(np.repeat(_to_linear(np.array(rgb, float))[None, None], 32, 0), 32, 1)
    step = np.full((32, 32, 1), 1.0 - spread)
    step[::2, ::2] = 1.0 + spread
    img = np.round(_to_srgb(lin * step) * 255).astype(np.uint8)
    Image.fromarray(img).save(out / f"{name}_albedo.jpg", "JPEG", quality=95)
    (out / f"{name}.json").write_text(json.dumps(
        {"name": name, "tile_m": 2.0, "maps": {"albedo": f"{name}_albedo.jpg"}}))
    return root


def _glb_materials(path: Path) -> dict:
    """material name -> (base colour image name, base colour factor)."""
    import struct

    blob = path.read_bytes()
    doc = json.loads(blob[20:20 + struct.unpack("<I", blob[12:16])[0]])
    names = [i.get("name", "?") for i in doc.get("images", [])]
    out = {}
    for m in doc["materials"]:
        slot = m["pbrMetallicRoughness"].get("baseColorTexture")
        out[m["name"]] = (names[doc["textures"][slot["index"]]["source"]] if slot else None,
                          m["pbrMetallicRoughness"].get("baseColorFactor"))
    return out


def _tint_mean(folder: Path, name: str) -> float:
    from PIL import Image

    from campus_rover.pbr import _to_linear

    return float(_to_linear(np.asarray(
        Image.open(folder / "pbr" / f"{name}_tint.jpg").convert("L"))).mean())


def test_a_tint_map_is_the_photographs_variation_and_nothing_else(tmp_path):
    """A tint map has to multiply to 1, or it darkens whatever colour it is laid over."""
    from campus_rover.pbr import write_tint

    _fake_pbr_set(tmp_path, "wall", (90, 86, 70))
    rec = write_tint(tmp_path / "pbr", "wall", tmp_path / "pbr" / "wall_albedo.jpg")
    assert rec["linear_mean"] < 0.2, "the stock photograph is a long way below white"
    assert rec["clipped"] < 0.01, "a wall photograph barely reaches the headroom"
    assert _tint_mean(tmp_path, "wall") * rec["headroom"] == pytest.approx(1.0, rel=0.02)


def test_a_wall_colour_read_off_a_photograph_survives_the_stock_texture(tmp_path):
    """The wall colour in a style sheet was measured off UH's own photograph of the
    building. Multiplying it by the whole stock albedo -- which is what the facade used
    to do -- renders the wall at a fifth of its brightness, in the stock photo's own
    grey. The tint carries the variation; the colour stays the measurement."""
    from campus_rover.pbr import load_pbr

    _fake_pbr_set(tmp_path, "plaster", (90, 86, 70))
    scene = Scene()
    wall = scene.color_material("wall", "#B0ADA6", texture="plaster", tint=True)
    scene.mesh("b", "building", wall).box((0, 0, 0), (4, 4, 4))
    out = tmp_path / "w.glb"
    export_glb(scene, out, assets=tmp_path)
    image, factor = _glb_materials(out)[wall]
    assert image == "plaster_tint", "a measured colour takes the tint, not the albedo"
    measured = hex_to_linear("#B0ADA6")
    rec = load_pbr(tmp_path)["plaster"]["tint"]
    assert factor[:3] == pytest.approx([c * rec["headroom"] for c in measured], rel=1e-3)
    tint = _tint_mean(tmp_path, "plaster")
    for got, want in zip(factor[:3], measured, strict=True):
        assert got * tint == pytest.approx(want, rel=0.03), "it has to multiply back"


def test_a_colour_too_light_to_take_the_headroom_is_held_at_white(tmp_path):
    """glTF caps a base colour factor at 1, so a white wall cannot take the whole headroom
    and comes out a little under its measurement rather than over. The headroom is set so
    the brightest colour any sheet here measures, #EBE7DC, still just fits."""
    _fake_pbr_set(tmp_path, "plaster", (90, 86, 70))
    scene = Scene()
    wall = scene.color_material("wall", "#FFFFFF", texture="plaster", tint=True)
    pale = scene.color_material("wall", "#EBE7DC", texture="plaster", tint=True)
    for mat in (wall, pale):
        scene.mesh("b", "building", mat).box((0, 0, 0), (4, 4, 4))
    out = tmp_path / "w.glb"
    export_glb(scene, out, assets=tmp_path)
    image, factor = _glb_materials(out)[wall]
    assert image == "plaster_tint"
    assert max(factor[:3]) == 1.0
    for got in (c * _tint_mean(tmp_path, "plaster") for c in factor[:3]):
        assert 0.80 <= got <= 1.0, f"{got} is not just under white"
    assert max(_glb_materials(out)[pale][1][:3]) < 1.0, "the palest measured wall fits"


def test_a_photographs_colour_is_written_as_linear_light(tmp_path):
    """glTF and USD take base colours as linear light and a colour picked off a photograph
    is sRGB. Written in as it stood, mid grey rendered at 0.50 instead of 0.22 and every
    pale wall clipped to white."""
    from pxr import Usd, UsdShade

    assert hex_to_linear("#808080") == pytest.approx([0.2159] * 3, abs=1e-3)
    assert hex_to_linear("#000000") == (0.0, 0.0, 0.0)
    assert hex_to_linear("#ffffff") == pytest.approx([1.0] * 3)
    scene = Scene()
    door = scene.color_material("door", "#808080")
    scene.mesh("b", "door", door).box((0, 0, 0), (1, 1, 1))
    export_glb(scene, tmp_path / "d.glb")
    assert _glb_materials(tmp_path / "d.glb")[door][1][:3] == pytest.approx([0.2159] * 3, abs=1e-3)
    export_usd(scene, tmp_path / "d.usda")
    stage = Usd.Stage.Open(str(tmp_path / "d.usda"))
    shader = UsdShade.Shader(stage.GetPrimAtPath(f"/World/Looks/{door}/Shader"))
    assert tuple(shader.GetInput("diffuseColor").Get()) == pytest.approx([0.2159] * 3, abs=1e-3)


def test_a_measured_colour_survives_the_committed_tile_too(tmp_path):
    """Without the photographed sets a wall takes a greyscale tile averaging about 0.7. A
    measured colour is raised by what the tile takes away, in both exports."""
    from campus_rover.world import tile_mean

    scene = Scene()
    wall = scene.color_material("wall", "#8c8880", texture="plaster", tint=True)
    scene.mesh("b", "building", wall).box((0, 0, 0), (4, 4, 4))
    export_glb(scene, tmp_path / "w.glb")
    image, factor = _glb_materials(tmp_path / "w.glb")[wall]
    assert image == "plaster"
    assert 0.5 < tile_mean("plaster") < 0.9
    for got, want in zip(factor[:3], hex_to_linear("#8c8880"), strict=True):
        assert got * tile_mean("plaster") == pytest.approx(want, rel=1e-3)


def test_the_ground_still_takes_its_colour_from_the_photograph(tmp_path):
    """Only a measured colour is defended. A lawn's colour is the lawn photograph's, and
    a material that does not ask for the tint keeps taking the albedo whole."""
    _fake_pbr_set(tmp_path, "grass", (60, 90, 40))
    scene = Scene()
    lawn = scene.material("grass", (0.33, 0.47, 0.22), texture="grass")
    scene.mesh("terrain", "grass", lawn).box((0, 0, 0), (4, 4, 0.1))
    out = tmp_path / "g.glb"
    export_glb(scene, out, assets=tmp_path)
    image, factor = _glb_materials(out)[lawn]
    assert image == "grass_albedo"
    assert factor[:3] == [1.0, 1.0, 1.0]


def test_someone_in_a_wheelchair_is_a_person_not_a_stand_in(tmp_path):
    """Sitting in a chair is a pose the posed Rocketbox avatars have, and a bench already
    uses it. A wheelchair was still drawing the procedural stand-in, so a crowd of real
    people had a blocky figure in the one chair the rover most has to recognise. A cyclist
    and a skateboarder stay procedural: nothing in Rocketbox's animations rides anything,
    and a chair-sit on a bicycle would be a worse answer than an honest stand-in."""
    from campus_rover.agents import add_wheelchair
    from campus_rover.assets import Asset, Primitive

    verts = np.array([[0, 0, 0], [0.4, 0, 0], [0.2, 0.3, 1.2]], float)
    sitter = Asset("person_test_sit", "person",
                   [Primitive(verts, np.array([[0, 1, 2]]), None, (0.5, 0.4, 0.4))],
                   meta={"pose": "sit"})
    rng = np.random.default_rng(0)

    def drawn_in_place(scene):
        return [key for key in scene.parts if key[1] == "person"]

    plain = Scene()
    add_wheelchair(plain, "g", 0, 0, 0, 0.0, rng)
    assert not plain.instances and drawn_in_place(plain), "with no library, the stand-in"

    posed = Scene()
    add_wheelchair(posed, "g", 0, 0, 0, 0.0, rng, library={sitter.name: sitter})
    assert len(posed.instances) == 1, "with one, the avatar is placed"
    assert not drawn_in_place(posed), "and the stand-in is not drawn as well"


# ---- facades read off one building's photographs ------------------------------------------


def _drawn(**style):
    scene = Scene(origin=(0, 0, 0))
    sheet = Style.from_dict({"id": "b", "floors": 4, "bay_m": 6.0, **style})
    info = generate_building(scene, "b", box_massing(box(0, 0, 24, 12), 0.0, 16.0), sheet)
    return scene, info


def _points(scene, name):
    got = [m.arrays()[0] for k, m in scene.parts.items() if k[2].startswith(name)]
    return np.vstack(got) if got else np.zeros((0, 3))


def test_a_framed_facade_has_bars_a_dark_row_and_pipes_only_when_the_sheet_says_so():
    scene, _ = _drawn(windows="framed", frame="#7E969C", dark_row="#34374B",
                      pane_rows=[0.2, 0.5, 0.3], downpipes_every=2, ground_floor="bays")
    assert len(_points(scene, "frame_")) and len(_points(scene, "pipe_"))
    blind = _points(scene, "panel_")
    assert blind[:, 2].min() > 4.0                       # the blind row is an upper-floor thing
    plain, _ = _drawn(windows="framed")
    assert not len(_points(plain, "frame_")) and not len(_points(plain, "pipe_"))
    with pytest.raises(ValueError, match="pane_rows"):
        Style.from_dict({"id": "b", "windows": "framed", "pane_rows": [0.2, 0.2]})


def test_a_side_the_photo_shows_blank_gets_panels_and_no_windows_upstairs():
    scene, _ = _drawn(windows="framed", panel_faces=[180], ground_floor="piers")
    glass = _points(scene, "glass_")
    south = glass[np.abs(glass[:, 1] + 0.04) < 0.02]
    north = glass[np.abs(glass[:, 1] - 12.04) < 0.02]
    assert south[:, 2].max() < 4.0 < north[:, 2].max()   # glazed at the ground, blank above


def test_an_overhanging_roof_stands_out_over_walls_set_in_from_the_mapped_outline():
    """The footprint of such a building is its roof's: what the lidar and the city trace."""
    scene, _ = _drawn(windows="none", eave_m=1.2, reveal_m=1.0)
    wall = np.vstack([m.arrays()[0] for k, m in scene.parts.items()
                      if k[1] == "building" and "c" in k[2] and "joint" not in k[2]
                      and m.arrays()[0][:, 2].min() < 0.5])
    roof = np.vstack([m.arrays()[0] for k, m in scene.parts.items() if k[1] == "roof"])
    assert wall[:, 0].min() == pytest.approx(1.2, abs=0.02)
    assert roof[:, 0].min() == pytest.approx(0.0, abs=0.02)


def test_a_sun_screen_slopes_from_the_wall_to_its_measured_edge():
    canopy = {"out_m": 4.0, "inner_z": 15.0, "outer_z": 17.0}
    scene, _ = _drawn(windows="framed", canopy=canopy)
    p = _points(scene, "sunpanel_")
    assert p[:, 0].min() == pytest.approx(-4.0, abs=0.25) and p[:, 2].max() < 17.05
    assert p[p[:, 0] > -0.5][:, 2].min() == pytest.approx(15.0, abs=0.2)
    with pytest.raises(ValueError, match="canopy"):
        Style.from_dict({"id": "b", "canopy": {"out_m": 4.0}})


def test_a_lamp_the_lidar_missed_takes_its_own_types_median_height(monkeypatch):
    from campus_rover import world

    heights = {0.0: 7.0, 1.0: 7.5, 2.0: 9.0, 3.0: None}
    monkeypatch.setattr(world, "pole_height", lambda r, x, y: heights.get(x))

    class Everywhere:
        shape = (10, 10)

        def cell(self, x, y):
            return 1, 1

    lamps = [{"geometry": {"type": "Point", "coordinates": [x, 0.0]},
              "properties": {"TYPE": "Square"}} for x in heights]
    assert world._usual_heights(lamps, "TYPE", {"Square": "shoebox"}, Everywhere()) == {
        "Square": 7.5}
    assert world._usual_heights(lamps, "TYPE", {}, Everywhere()) == {}       # no photograph
    assert world._usual_heights(lamps[:2], "TYPE", {"Square": "s"}, Everywhere()) == {}


def test_a_persons_pose_is_read_from_the_avatar_name():
    from campus_rover.people import AVATARS, POSES, asset_name, pose_of

    got = {pose: pose_of(asset_name(AVATARS[0], pose)) for pose in POSES}
    assert got["walk_a"] == got["walk_b"] == "walk"      # what the crowd asks for
    assert set(got.values()) == {"walk", "stand", "sit"}


def test_grid_cells_join_into_the_same_shape_row_by_row():
    import shapely

    from campus_rover.massing import cells_shape

    rng = np.random.default_rng(4)
    mask = rng.uniform(size=(30, 40)) > 0.35
    rr, cc = np.nonzero(mask)
    shuffled = rng.permutation(len(rr))
    got = cells_shape(rr[shuffled], cc[shuffled], 10.0, 20.0, 0.5)
    want = shapely.union_all(shapely.box(10 + cc * 0.5, 20 + rr * 0.5, 10 + (cc + 1) * 0.5,
                                         20 + (rr + 1) * 0.5))
    assert got.symmetric_difference(want).area < 1e-9


def test_the_ground_has_dark_earth_just_under_it_and_never_above():
    """Two surveyed pieces that meet leave a hairline now and then, and the sky showed through."""
    y, x = np.mgrid[0:80, 0:80]
    rasters = synthetic_rasters(lambda gx, gy: np.zeros(gx.shape))
    rasters.dtm = np.where(x < 40, 0.0, 0.04 * (x - 40)) + 0.02 * y            # a bank
    scene, half = Scene(), x < 60
    add_bed(scene, rasters, half)
    (group, cls, _), mesh = next(iter(scene.parts.items()))
    assert (group, cls) == ("terrain", "background")
    v, f = mesh.arrays()[:2]
    under = rasters.ground_z(v[:, 0], v[:, 1]) - v[:, 2]
    assert under.min() > 0.05 and under.max() < 0.6
    assert v[:, 0].max() <= rasters.x0 + 60 * rasters.res
    n = np.cross(v[f[:, 1]] - v[f[:, 0]], v[f[:, 2]] - v[f[:, 0]])
    assert (n[:, 2] > 0).all()


def test_a_roof_on_posts_covers_a_terrace_and_the_wall_stands_back():
    """The Warrior Recreation Center: its footprint is the roof's edge, not the glass."""
    from dataclasses import replace

    plate = box(0, 0, 30, 20)
    tower = box(8, 1, 16, 8)                       # a plant room close to the front
    heights = np.full((40, 60), 5.0)
    heights[2:16, 16:32] = 8.0
    massing = Massing(0.0, 8.0, [Block(plate.difference(tower), 5.0), Block(tower, 8.0)],
                      roof=heights, res=0.5)
    style = replace(background_style("rec", "", 600), windows="curtain", ground_floor="solid",
                    generic=None, frame="#808080", blank_faces=["n"],
                    porch={"face": "s", "depth_m": 4.0, "post_m": 6.0, "soffit": "#a9673f"})
    style.validate()
    scene = Scene()
    got = generate_building(scene, "buildings/b", massing, style)
    parts = {k[2]: m.arrays()[0] for k, m in scene.parts.items() if len(m.arrays()[0])}
    wood = next(v for k, v in parts.items() if k.startswith("soffit"))
    assert np.ptp(wood[:, 1]) == pytest.approx(4.0, abs=0.05) and wood[:, 2].max() < 5.0
    posts = next(v for k, v in parts.items() if k.startswith("post"))
    assert len(posts) and posts[:, 1].max() < 1.0 and posts[:, 2].max() < 5.0
    glass = np.vstack([v for k, v in parts.items() if k.startswith("glass")])
    low = glass[glass[:, 2] < 4.5]
    assert low[:, 1].min() == pytest.approx(4.0, abs=0.2)       # nothing at the roof's edge
    front = low[np.abs(low[:, 1] - 4.0) < 0.2]
    assert front[:, 0].min() < 2 and front[:, 0].max() > 28     # unbroken under the plant room
    assert not (np.abs(low[:, 1] - 20.0) < 0.2).any()           # the blank side has no window
    assert got["windows"] > 0


@pytest.mark.parametrize("bad", [{"porch": {"face": "up", "depth_m": 4, "post_m": 5}},
                                 {"porch": {"face": "s"}}, {"blank_faces": ["left"]},
                                 {"roof_form": "round"}])
def test_a_sheet_with_a_nonsense_porch_is_refused(bad):
    with pytest.raises(ValueError):
        Style.from_dict({"id": "x", "name": "X", "sources": ["a photograph"], **bad})


def test_a_line_round_several_buildings_is_not_one_more_building():
    """OpenStreetMap draws one outline round Bachman Annexes 9-12; drawn as a building it was a
    17 m box over all of them. One building inside a larger one is not enough to say so."""
    from campus_rover.world import is_group_outline

    group = box(0, 0, 30, 90)
    annexes = [box(1, 1, 28, 9), box(1, 20, 28, 28), box(1, 40, 28, 48)]
    assert is_group_outline(group, annexes)
    assert not is_group_outline(group, annexes[:1])
    assert not is_group_outline(group, [box(25, 0, 60, 40), box(25, 50, 60, 90)])   # neighbours
    assert not is_group_outline(group, [box(1, 1, 4, 4), box(6, 1, 9, 4)])          # two sheds


def test_reviewed_footprints_say_what_was_looked_at(tmp_path):
    from campus_rover.world import reviewed_footprints

    assert reviewed_footprints(tmp_path) == []
    path = tmp_path / "footprints.yaml"
    path.write_text("footprints:\n- {at: [1, 2], not_a_building: a court, source: a photo}\n"
                    "- {at: [3, 4], part_of: hall, source: a photo}\n"
                    "- {at: [5, 6], sheet: shed, source: a photo}\n")
    assert [r.get("part_of") for r in reviewed_footprints(tmp_path)] == [None, "hall", None]
    for bad in ("{at: [1, 2], not_a_building: a court}",                   # no source
                "{at: [1, 2], source: a photo}",                           # says nothing
                "{at: [1], part_of: hall, source: a photo}",               # nowhere
                "{at: [1, 2], part_of: hall, not_a_building: x, source: a photo}"):
        path.write_text(f"footprints:\n- {bad}\n")
        with pytest.raises(ValueError):
            reviewed_footprints(tmp_path)


def test_isaac_keeps_the_colour_of_each_crown(tmp_path):
    """The page dyes every copy of a tree as the aerial photograph shows it. An instancer
    cannot, so the export sorts the colours into a few prototypes of one shape."""
    pytest.importorskip("pxr")
    from pxr import Usd, UsdGeom, UsdShade

    from campus_rover.assets import Asset, Primitive
    from campus_rover.meshkit import Scene
    from campus_rover.turf import blades_png
    from campus_rover.world import export_usd

    v, f = np.array([[0, 0, 0], [1, 0, 0], [0, 0, 1.0]]), np.array([[0, 1, 2]])
    crown = Asset("crown_x", "canopy", [
        Primitive(v, f, v[:, :2], (0.5, 0.5, 0.5), blades_png(), alpha=True),
        Primitive(v, f, None, (0.3, 0.2, 0.1))])
    scene = Scene()
    for i, tint in enumerate(([1.4, 1.0, 0.6], [0.5, 0.8, 0.5], None, [1.4, 1.0, 0.6])):
        scene.place(crown, "trees", float(i), 0.0, 0.0)
        scene.instances[-1].tint = tint
    out = tmp_path / "world.usda"
    export_usd(scene, out)
    stage = Usd.Stage.Open(str(out))
    pi = UsdGeom.PointInstancer(stage.GetPrimAtPath("/World/trees/crown_x_group"))
    protos, which = pi.GetPrototypesRel().GetTargets(), list(pi.GetProtoIndicesAttr().Get())
    assert len(protos) == 3 and which[0] == which[3] and len(set(which)) == 3
    for i, tint in ((0, (1.4, 1.0, 0.6)), (1, (0.5, 0.8, 0.5)), (2, (1, 1, 1))):
        at = str(protos[which[i]])
        leaf = UsdShade.Shader(stage.GetPrimAtPath(f"{at}/Looks/part_0/Texture"))
        assert list(leaf.GetInput("scale").Get())[:3] == pytest.approx([0.5 * t for t in tint],
                                                                       abs=0.02)
        mesh = stage.GetPrimAtPath(f"{at}/part_0")          # the shape is the shared one
        assert len(UsdGeom.Mesh(mesh).GetPointsAttr().Get()) == 3
        bound = UsdShade.MaterialBindingAPI(mesh).GetDirectBinding().GetMaterialPath()
        assert str(bound).startswith(at)                    # and wears its own leaves


def test_a_crown_the_lidar_took_for_a_roof_comes_down_on_a_plain_building_too():
    from campus_rover.buildgen import _under_top

    roof, tree = Block(box(0, 0, 11, 24), 5.2), Block(box(2, 2, 6, 6), 11.2)
    got = _under_top(Massing(0.0, 11.2, [tree, roof]), 5.4)
    assert [b.height for b in got.blocks] == [5.2, 5.2]
    alone = Massing(0.0, 11.2, [tree])                # nothing lower to go by: left as measured
    assert _under_top(alone, 5.4) is alone


def test_every_nameless_buildings_sheet_is_there():
    """`footprints.yaml` ties a sheet to a place, so a wrong name would leave it plain grey."""
    root = Path(__file__).parents[1] / "sites" / "uh_manoa"
    from campus_rover.world import reviewed_footprints

    for row in reviewed_footprints(root):
        name = row.get("sheet") or row.get("part_of")
        assert name is None or (root / "buildings" / f"{name}.yaml").exists(), name


def test_a_wall_in_a_narrow_notch_is_not_left_out():
    """Kennedy Theatre's stair drum stands 0.4 m from a pier; one saw through the hall there."""
    from dataclasses import replace

    hall = box(0, 0, 20, 12).difference(box(8, -1, 8.4, 1.5))
    massing = Massing(0.0, 9.0, [Block(hall, 9.0)], roof=np.full((24, 40), 9.0), res=0.5)
    scene = Scene()
    style = replace(background_style("hall", "", 600), windows="none", ground_floor="solid",
                    generic=None)
    generate_building(scene, "buildings/b", massing, style)
    walls = np.vstack([m.arrays()[0] for k, m in scene.parts.items() if k[2].startswith("wall")])
    for x in (8.0, 8.4):
        side = walls[(np.abs(walls[:, 0] - x) < 0.01) & (walls[:, 1] < 1.6)]
        assert len(side) and np.ptp(side[:, 1]) == pytest.approx(1.5) and np.ptp(side[:, 2]) > 8.9


def test_a_porch_without_posts_and_a_building_that_takes_the_lidars_shape():
    from dataclasses import replace

    style = replace(background_style("t", "", 600), windows="none", lidar_shape=True,
                    porch={"face": "e", "depth_m": 4.0})
    style.validate()
    scene = Scene()
    generate_building(scene, "buildings/b", Massing(
        0.0, 9.0, [Block(box(0, 0, 20, 12), 9.0)], roof=np.full((24, 40), 9.0), res=0.5), style)
    assert not [k for k, m in scene.parts.items() if k[2].startswith("post") and len(m.arrays()[0])]
    assert [k for k in scene.parts if k[2].startswith("soffit")]


def test_a_box_keeps_its_edges_and_a_curve_stays_round():
    """Normals shared round a corner shade a flat wall like a pillow."""
    import trimesh

    from campus_rover.meshkit import crease

    box = trimesh.creation.box((2.0, 1.0, 3.0))
    source, normals, faces = crease(np.asarray(box.vertices), np.asarray(box.faces))
    assert len(source) == 24 and len(faces) == 12
    assert np.allclose(np.sort(np.abs(normals), axis=1), [0.0, 0.0, 1.0], atol=1e-6)
    ball = trimesh.creation.icosphere(subdivisions=3)
    source, normals, _ = crease(np.asarray(ball.vertices), np.asarray(ball.faces))
    assert len(source) == len(ball.vertices)
    assert (np.sum(normals * np.asarray(ball.vertices)[source], axis=1) > 0.99).all()


def test_a_photograph_can_say_a_roof_is_low_sheds_or_a_raked_stand():
    from shapely.geometry import box

    from campus_rover.massing import RAKE_M, building_massing

    def grids(roof):
        bare = np.zeros(roof.shape)
        return Rasters(0.0, 0.0, 0.5, bare, roof, np.full(roof.shape, np.nan), bare, bare + 1)

    hall = box(5, 5, 25, 17)
    x = (np.arange(60) + 0.5) * 0.5
    y = (np.arange(44) + 0.5) * 0.5
    gx, gy = np.meshgrid(x, y)
    inside = (gx > 5) & (gx < 25) & (gy > 5) & (gy < 17)
    shed = np.where(inside, 4.0 + 0.11 * (gy - 5), np.nan)          # too gentle to be a pitch
    r = grids(shed)
    assert not building_massing(hall, r).pitched
    got = building_massing(hall, r, form="planes")
    assert got.pitched and got.slopes
    z = max(a * 25 + b * 17 + c for _, (a, b, c) in got.slopes)
    assert z == pytest.approx(4.0 + 0.11 * 12, abs=0.15)

    stand = np.where(inside, 1.0 + 0.75 * (gy - 5), np.nan)
    r = grids(stand)
    rows = sorted({b.height for b in building_massing(hall, r, form="raked").blocks})
    assert len(rows) > 7 and max(np.diff(rows)) < 1.5 * RAKE_M
