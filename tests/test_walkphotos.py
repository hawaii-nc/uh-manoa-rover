"""The owner's photographs beside the model: where the camera stands, and what is read off both."""
import json
import math

import numpy as np
import pytest

from campus_rover.walkphotos import lab, load_spots, pair_of, summarise, surfaces, view_of

OFFSET = (100.0, 200.0)


def test_the_camera_stands_at_the_first_spot_and_looks_at_the_second(tmp_path):
    path = tmp_path / "spots.json"
    path.write_text(json.dumps({"spots": {"1": [110, 205], "2": [110, 225], "3": [130, 205]}}))
    spots = load_spots(path)
    north = view_of("1_2", spots, OFFSET)
    assert (north["x"], north["z"]) == (10, -5)                # the page's z runs south
    assert north["yaw"] == pytest.approx(0) and north["far_m"] == pytest.approx(20)
    east = view_of("1_3_again", spots, OFFSET)
    # three.js looks along (-sin yaw, -cos yaw) in (x, z)
    assert (-math.sin(east["yaw"]), -math.cos(east["yaw"])) == pytest.approx((1, 0), abs=1e-9)


def test_a_photograph_whose_name_or_spot_says_nothing_is_left_out():
    spots = {"1": (0, 0), "2": (1, 1)}
    assert view_of("IMG_2041", spots, OFFSET) is None
    assert view_of("1_9", spots, OFFSET) is None
    assert view_of("1_1", spots, OFFSET) is None
    assert pair_of("31_32(1)") is None


def test_lab_of_known_colours():
    assert lab([255, 255, 255]) == pytest.approx([100, 0, 0], abs=0.05)
    assert lab([119, 119, 119]) == pytest.approx([50, 0, 0], abs=0.2)
    assert lab([255, 0, 0]) == pytest.approx([53.24, 80.09, 67.20], abs=0.1)


def test_a_surface_is_read_where_the_model_says_it_is_and_the_ground_only_close_by():
    classes = np.zeros((100, 60), dtype=np.uint8)              # sky, a wall, a walk
    classes[30:70] = 4
    classes[70:] = 1
    photo = np.zeros((100, 60, 3), dtype=np.uint8)
    photo[:30], photo[30:70], photo[70:] = (90, 140, 230), (200, 190, 170), (150, 140, 125)
    drawn = np.full((100, 60, 3), 128, dtype=np.uint8)
    got = surfaces(photo, drawn, classes, {1: "walkway", 4: "building"})
    assert set(got) == {"sky", "building", "walkway"}
    assert np.ptp(got["building"][0], axis=0).max() < 1e-6     # nothing of its neighbours
    table = summarise([got] * 3)
    assert table["walkway"]["photo"]["ab_light"][1] > 5
    assert table["walkway"]["model"]["L"][1] == pytest.approx(54, abs=1)
    assert table["sky"]["photo"]["ab_dark"][1] < -40
    assert summarise([got]) == {}                              # one picture says nothing


def test_the_committed_spots_lie_on_the_campus():
    from pathlib import Path

    for file in Path(__file__).parents[1].glob("sites/*/photo_spots.json"):
        xy = np.array(list(load_spots(file).values()))
        assert np.ptp(xy, axis=0).max() < 2000
