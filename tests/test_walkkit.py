"""The free-standing things read off the walk photographs, and how `add_street` places them."""

import json

import pytest

from campus_rover import furniture, streetkit, walkkit
from campus_rover.meshkit import Scene
from campus_rover.traversal import LEVELS


def test_models_stand_on_the_ground_and_are_labelled():
    for name, asset in walkkit.models().items():
        assert asset.cls in LEVELS, name
        assert asset.triangles < 2500, name
        if not name.startswith(("banner", "build_panels")):   # hung on a wall or post
            assert min(p.verts[:, 2].min() for p in asset.prims) == pytest.approx(0, abs=0.02), name
    assert walkkit.event_tent().size[2] == pytest.approx(3.6, abs=0.05)


def test_a_banner_takes_the_place_of_the_plain_cloth_or_is_hung_new():
    scene = Scene()
    assert streetkit.hang_banner(scene, {"BANNER": "Y"}, 0, 0, 10.0, 0.0, 6.0)
    z = scene.instances[0].z
    streetkit.dress_banner(scene, "h_white", 0.2, 0.0, 99.0, 1.0)
    streetkit.dress_banner(scene, "sea_grant", 30.0, 0.0, 2.7, 1.0)
    assert [i.asset for i in scene.instances] == ["banner_h_white", "banner_sea_grant"]
    assert [p["key"] for p in scene.placements] == ["banner_h_white", "banner_sea_grant"]
    assert scene.instances[0].z == z and scene.instances[0].yaw == 0.0
    assert furniture.banner_cloth().name == "banner"


def test_listed_things_stand_under_a_roof_and_replace_the_mapped_ones(tmp_path):
    layers = tmp_path / "cache" / "layers"
    layers.mkdir(parents=True)
    (layers / "vending_machines.geojson").write_text(json.dumps({"features": [
        {"geometry": {"type": "Point", "coordinates": [10, 10]}, "properties": {}}]}))
    (tmp_path / "street.yaml").write_text(
        "objects:\n"
        "- {kind: vending_machine, at: [10.2, 10], bearing: 0, style: red, under_roof: true,\n"
        "   replaces_m: 1.0}\n"
        "- {kind: notice_board, at: [20, 10], bearing: 0}\n"
        "- {kind: planter_wall, line: [[0, 0], [3, 1]]}\n")
    props = streetkit.street_props(layers, (-5, -5, 50, 50))
    scene = Scene()
    counts = streetkit.add_street(scene, props, lambda x, y: 0.0, lambda x, y: True,
                                  lambda x, y: 0.0)
    assert counts["vending_machine"] == 1 and counts["skipped_indoors"] == 1
    assert counts["planter_wall"] == 1
    assert "vending_red" in [i.asset for i in scene.instances]


def test_machines_and_boards_have_their_parts():
    """Not blank blocks: several colours, and the machines keep their size."""
    for asset in (walkkit.atm(), walkkit.notice_board(), walkkit.vending("red"),
                  walkkit.vending("blue"), walkkit.news_box(), streetkit.vending_machine(),
                  streetkit.utility_cabinet(), streetkit.parking_booth(), streetkit.mailbox()):
        assert len(asset.prims) >= 4, asset.name
    assert walkkit.vending("red").size == pytest.approx((0.867, 0.95, 1.83), abs=0.02)
    assert walkkit.notice_board().size[2] == pytest.approx(1.95, abs=0.01)
