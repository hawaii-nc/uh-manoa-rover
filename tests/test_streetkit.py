import json
import math

import numpy as np
import pytest

from campus_rover import streetkit, walkkit
from campus_rover.meshkit import Scene
from campus_rover.physics import collision_for
from campus_rover.traversal import LEVELS

SIZES = {"vending_machine": (0.85, 0.95, 1.83), "parking_kiosk": (1.5, 1.5, 2.5),
         "survey_benchmark": (0.09, 0.09, 0.008)}
HEIGHTS = {"thebus_stop": 2.55, "shuttle_stop": 2.55, "accessible_sign": 2.1, "food_truck": 2.9,
           "emergency_call_box": 3.36, "speed_sign": 1.97, "speed_bump": 0.06, "wheel_stop": 0.1,
           "bollard_black": 1.0, "bollard_concrete": 1.1, "bollard_yellow": 1.0,
           "bollard_green": 1.0, "gate_post": 2.7, "utility_cabinet": 1.75,
           "mailbox": 1.25,
           "water_barrier_red": 1.0, "water_barrier_white": 1.0, "water_barrier_orange": 1.0}


def test_models_are_true_size_on_the_ground_and_labelled():
    for kind, asset in streetkit.models().items():
        if kind in walkkit.models():    # their sizes are tested in test_walkkit
            continue
        low = min(p.verts[:, 2].min() for p in asset.prims)
        assert low == pytest.approx(0.0, abs=0.001), kind
        assert asset.triangles < 1500, kind
        assert asset.cls in LEVELS, kind
        if kind in SIZES:
            assert asset.size == pytest.approx(SIZES[kind], abs=0.005), kind
        else:
            assert asset.size[2] == pytest.approx(HEIGHTS[kind], abs=0.02), kind
    truck = streetkit.food_truck()
    assert truck.size[0] == pytest.approx(6.0, abs=0.08)
    assert collision_for("walkway") == "none"


def _layer(folder, name, *features):
    (folder / f"{name}.geojson").write_text(json.dumps({"features": [
        {"geometry": {"type": "Point", "coordinates": [x, y]}, "properties": attrs}
        for x, y, attrs in features]}))


def test_placed_from_layers_with_indoor_and_closed_ones_left_out(tmp_path):
    _layer(tmp_path, "thebus_stops", (10, 10, {}), (999, 10, {}))
    _layer(tmp_path, "vending_machines", (20, 10, {"FLOOR": "01"}), (60, 10, {"FLOOR": "01"}),
           (22, 10, {"FLOOR": "03"}))
    _layer(tmp_path, "accessible_parking", (30, 20, {"FLOOR": "GroundLevel"}))
    _layer(tmp_path, "food_trucks", (40, 10, {"HOURS": "Mon- Fri: 10 am- 2 pm"}),
           (40, 11, {"HOURS": "Mon: 10 am- 2 pm"}), (40, 30, {"HOURS": "Tue: 10 am- 2 pm"}))
    props = streetkit.street_props(tmp_path, (0, 0, 100, 100))
    assert len(props) == 7          # one outside the box, one upstairs
    scene = Scene()
    facing = streetkit.facing_roads([([(0, 0), (100, 0)], 6.0)])
    counts = streetkit.add_street(scene, props, lambda x, y: 5.0, lambda x, y: x > 50, facing)
    assert counts.pop("guess")
    assert counts == {"thebus_stop": 1, "vending_machine": 1, "accessible_sign": 1,
                      "food_truck": 1, "skipped_indoors": 1, "skipped_closed": 1,
                      "skipped_overlap": 1}
    assert len(scene.instances) == len(scene.placements) == 4
    sign = next(p for p in scene.placements if p["key"] == "accessible_sign")
    assert sign["yaw"] == pytest.approx(-math.pi / 2, abs=1e-3)     # faces the road
    assert sign["xyz"] == pytest.approx([30, 22.75, 5.0])           # behind the stall


def test_open_on_reads_uh_hours():
    assert streetkit.open_on("Tue- Fri: 10 am- 2 pm", "Thu")
    assert not streetkit.open_on("Mon, Wed: 10 am- 2 pm", "Tue")
    assert streetkit.open_on(None, "Mon")


def test_a_sign_post_is_never_put_on_a_path(tmp_path):
    _layer(tmp_path, "accessible_parking", (30, 20, {"FLOOR": "GroundLevel"}))
    props = streetkit.street_props(tmp_path, (0, 0, 100, 100))
    scene = Scene()
    counts = streetkit.add_street(scene, props, lambda x, y: 0.0, lambda x, y: False,
                                  streetkit.facing_roads([([(0, 0), (100, 0)], 6.0)]),
                                  walked=lambda x, y: y > 22)
    assert counts["skipped_on_a_path"] == 1 and not scene.instances


def test_posts_and_barriers_are_drawn_and_a_bad_one_raises():
    made = streetkit.models()
    for name in ("bollard_black", "bollard_concrete", "bollard_yellow", "bollard_green",
                 "gate_post", "utility_cabinet", "water_barrier_red", "water_barrier_white",
                 "water_barrier_orange"):
        assert made[name].triangles > 0, name
    scene = Scene()
    for kind, attrs in (("unicorn", {}), ("bollard", {"style": "pink"}),
                        ("unicorn", {"line": [[0, 0], [1, 0]]})):
        with pytest.raises(KeyError):
            streetkit.add_street(scene, [(kind, 0.0, 0.0, 0.0, attrs)], lambda x, y: 0.0,
                                 lambda x, y: False, lambda x, y: None)


def test_a_line_kind_follows_its_line_and_its_height(tmp_path):
    listed = tmp_path / "street.yaml"
    listed.write_text(
        "objects:\n"
        "- {kind: pipe_rail, line: [[10, 10], [20, 10], [20, 16]], height_m: 1.1}\n"
        "- {kind: hoarding, line: [[0, 0], [12, 0]], color: mint, height_m: 3.5,\n"
        "   temporary: true, seen: 2026-12}\n"
        "- {kind: water_barrier, line: [[0, 5], [9, 5]], color: red}\n")
    props = streetkit.photo_props(listed)
    assert props[0][1:3] == pytest.approx((18.0, 10.0))      # half way along the rail
    scene = Scene()
    counts = streetkit.add_street(scene, props, lambda x, y: 0.1 * x, lambda x, y: False,
                                  lambda x, y: None)
    assert counts["pipe_rail"] == counts["hoarding"] == 1 and counts["water_barrier"] == 5
    for kind, tall, x1 in (("pipe_rail", 1.1, 10.0), ("hoarding", 3.5, 12.0)):
        placed = next(p for p in scene.placements if p["key"] == kind)
        verts = np.vstack([p.verts for p in scene.assets[placed["model"]].prims]) + placed["xyz"]
        assert verts[:, 0].max() == pytest.approx(placed["xyz"][0] + x1, abs=0.1)
        above = verts[:, 2] - 0.1 * verts[:, 0]
        assert above.max() == pytest.approx(tall, abs=0.05)
        assert above.min() == pytest.approx(0.0, abs=0.06)
    fence = next(p for p in scene.placements if p["key"] == "hoarding")
    assert fence["temporary"] is True and fence["seen"] == "2026-12"
