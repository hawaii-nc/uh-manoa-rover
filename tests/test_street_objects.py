"""Mopeds, emergency towers, containers, Biki docks, banners and the photo-placed things."""

import json
import math

import pytest
from shapely.geometry import box

from campus_rover import furniture, streetkit
from campus_rover.meshkit import Scene
from campus_rover.traversal import LEVELS
from campus_rover.vehicles import MOPED_PAINTS, moped


def _assets():
    mopeds = [moped(p, c) for p in MOPED_PAINTS for c in (False, True)]
    return mopeds + list(streetkit.bin_models().values()) + [
        furniture.call_box(), furniture.biki_bike(), furniture.banner_cloth(),
        streetkit.speed_sign()]


def test_assets_are_bounded_and_stand_on_the_ground():
    for asset in _assets():
        assert 100 <= asset.triangles <= 1500, asset.name
        assert asset.cls in LEVELS, asset.name
        assert min(p.verts[:, 2].min() for p in asset.prims) == pytest.approx(0, abs=0.005)


@pytest.mark.parametrize("asset,low,high", [
    (moped(), (1.55, 0.6, 1.0), (1.75, 0.75, 1.2)),
    (moped("tan", True), (1.65, 0.6, 1.0), (1.9, 0.75, 1.2)),
    (furniture.call_box(), (0.5, 0.25, 3.3), (0.8, 0.35, 3.6)),
    (furniture.slotted_trash_can(), (0.6, 0.6, 0.95), (0.7, 0.7, 1.1)),
    (furniture.wheeled_cart(), (0.6, 0.65, 1.05), (0.75, 0.75, 1.15)),
    (furniture.dumpster(), (0.95, 1.5, 1.2), (1.2, 1.7, 1.4)),
    (furniture.biki_bike(), (1.65, 0.5, 1.0), (1.8, 0.65, 1.15)),
])
def test_sizes(asset, low, high):
    assert all(lo <= v <= hi for lo, v, hi in zip(low, asset.size, high, strict=True)), asset.size


def test_banner_material_and_only_where_surveyed():
    assert furniture.banner_cloth().name == "banner"          # materials are banner_<n>
    scene = Scene()
    assert streetkit.hang_banner(scene, {"BANNER": "Y"}, 0, 0, 10.0, 0.0, 6.0)
    assert min(i.z for i in scene.instances) >= 12.2
    assert not streetkit.hang_banner(scene, {"BANNER": "N"}, 0, 0, 10.0, 0.0, 6.0)
    assert not streetkit.hang_banner(scene, {"BANNER": "Y"}, 0, 0, 10.0, 0.0, 3.0)
    assert len(scene.instances) == 2


def test_container_shape_follows_the_survey():
    of = streetkit.bin_model
    assert of("recycling_bin", {"CONTAINERTYPE": "Cart"}) == "cart_recycling"
    assert of("trash_can", {"CONTAINERTYPE": "Cart"}) == "cart_refuse"
    assert of("trash_can", {"CONTAINERTYPE": "Barrel"}) == "trash_can_slotted"
    assert of("trash_can", {"CONTAINERTYPE": "Box"}) == "dumpster"
    assert of("recycling_bin", {"CONTAINERTYPE": "Other"}) == "recycling_tote"
    assert of("trash_can", {}) in streetkit.bin_models()


def _layers(tmp_path, **rows):
    for name, features in rows.items():
        (tmp_path / f"{name}.geojson").write_text(json.dumps({"features": [
            {"geometry": {"type": "Point", "coordinates": [x, y]} if x is not None else None,
             "properties": attrs} for x, y, attrs in features]}))


def test_every_layer_row_is_handled(tmp_path):
    two = {"CONTAINERTYPE": "2in1"}
    _layers(tmp_path,
            recycling=[(10, 10, two), (30, 10, {"CONTAINERTYPE": "Cart"}), (None, None, {})],
            refuse=[(10, 10, two), (30, 10, {"CONTAINERTYPE": "Barrel"})],
            emergency_call_boxes=[(50, 10, {"TYPE": "Tower", "FLR": "GroundLevel"}),
                                  (52, 10, {"TYPE": "Wall", "FLR": "GroundLevel"}),
                                  (54, 10, {"TYPE": "Wall", "FLR": "03"})],
            biki_stops=[(70, 30, {"CAPACITY": "17"})],
            moped_parking=[(20, 60, {})])
    props = streetkit.street_props(tmp_path, (0, 0, 100, 100))
    scene = Scene()
    road = [(box(17, 55, 23, 65), "road", None)]
    counts = streetkit.add_street(scene, props, lambda x, y: 0.0, lambda x, y: False,
                                  streetkit.facing_roads([([(0, 0), (100, 0)], 6.0)]),
                                  paved=road)
    assert counts["recycling_bin"] == 2 and counts["trash_can"] == 1    # the 2-in-1 once
    assert counts["emergency_call_box"] == 1 and counts["skipped_wall_unit"] == 1
    assert 1 <= counts["moped"] <= 8 and counts["bike_share_dock"] == 1
    names = [i.asset for i in scene.instances]
    assert names.count("biki_post") == 17 and 0 < names.count("biki_bike") < 17
    assert "beacon" in names and "bins_on_asphalt" not in counts
    bins = [p for p in scene.placements if p["cls"] in ("recycling_bin", "trash_can")]
    assert min(math.dist(a["xyz"], b["xyz"]) for i, a in enumerate(bins) for b in bins[:i]) > .6
    assert all(box(17, 55, 23, 65).contains(box(*p["xyz"][:2] * 2))
               for p in scene.placements if p["key"].startswith("moped_"))


def test_a_bin_on_asphalt_is_reported_and_not_moved(tmp_path):
    _layers(tmp_path, refuse=[(10, 10, {"CONTAINERTYPE": "Can"})])
    scene = Scene()
    counts = streetkit.add_street(
        scene, streetkit.street_props(tmp_path, (0, 0, 100, 100)), lambda x, y: 0.0,
        lambda x, y: False, streetkit.facing_roads([]), paved=[(box(0, 0, 20, 20), "road", None)])
    assert counts["bins_on_asphalt"] == 1
    assert scene.placements[0]["xyz"][:2] == [10, 10]


def test_photo_placed_things_come_from_the_site_file(tmp_path):
    layers = tmp_path / "cache" / "layers"
    layers.mkdir(parents=True)
    (tmp_path / "street.yaml").write_text(
        "objects:\n- {kind: speed_bump, at: [10, 10], bearing: 90, length_m: 9, sources: [x]}\n"
        "- {kind: wheel_stop, at: [500, 10], bearing: 0, sources: [x]}\n")
    props = streetkit.street_props(layers, (0, 0, 100, 100))
    scene = Scene()
    counts = streetkit.add_street(scene, props, lambda x, y: 0.0, lambda x, y: False,
                                  streetkit.facing_roads([]))
    assert counts["speed_bump"] == 1 and len(scene.instances) == 9
    assert sorted(round(i.y) for i in scene.instances) == list(range(6, 15))
