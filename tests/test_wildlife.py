import json
import struct

import numpy as np
import pytest
from shapely.geometry import Point, box

from campus_rover import wildlife

GROUND = {"grass": [box(0, 0, 80, 60), box(100, 0, 160, 60)], "planter": [box(20, 20, 26, 26)],
          "road": [box(85, -10, 95, 70)]}
WALLS = [box(40, 40, 60, 75)]
TREES = [{"xyz": [x, y, 0.0], "height_m": 9.0, "crown_radius_m": 4.0}
         for x, y in ((12, 12), (30, 45), (120, 30), (140, 10))]


def plan(seed=3, month=12):
    return wildlife.plan(GROUND, TREES, [(70, 20), (110, 40)], np.random.default_rng(seed),
                         ground_z=lambda x, y: 1.0, buildings=WALLS,
                         month=month)


def test_species_have_sources_and_sizes():
    for key, s in wildlife.SPECIES.items():
        assert s["sources"] and all(u.startswith("https://") for u in s["sources"]), key
        assert 0.15 < s["length"] < 0.7 and 0.2 < s["span"] < 1.0, key
        assert set(s["assumed"]) <= {"length", "span"}, key
    assert abs(sum(s["share"] for s in wildlife.SPECIES.values()) - 1) < 1e-9
    assert wildlife.CAT_SOURCE.startswith("https://")


def test_plan_keeps_off_roads_and_buildings():
    animals = plan()
    hard = [*GROUND["road"], *WALLS]
    ground_birds = 0
    for a in animals:
        if a["act"] == "rest":
            points = [(a["at"], 0.0)]
        elif a["act"] == "forage":
            points = [(s[:3], s[3]) for s in a["stops"] if not s[4]]
        else:
            assert a["act"] in ("circle", "cross")
            assert (a["at"] if "at" in a else a["a"])[2] > 5       # overhead
            continue
        for p, r in points:
            here = Point(p[0], p[1])                               # site coordinates
            ground_birds += 1
            assert min(g.distance(here) for g in hard) >= max(r, 0.5) - 0.02
    assert ground_birds > 20
    assert sum(a["sp"] in ("hen", "rooster") for a in animals) == wildlife.CHICKENS
    assert sum(a["sp"].startswith("cat_") for a in animals) == wildlife.CATS_N


def test_plan_is_repeatable_and_seasonal():
    assert json.dumps(plan()) == json.dumps(plan())
    assert json.dumps(plan()) != json.dumps(plan(seed=4))
    assert any(a["sp"] == "kolea" for a in plan(month=1))
    assert not any(a["sp"] == "kolea" for a in plan(month=6))


def test_for_page_turns_site_coordinates():
    class Frame:
        ox, oy, oz = 10.0, 20.0, 1.0

    animals = plan()
    for a, b in zip(animals, wildlife.for_page(animals, Frame()), strict=True):
        if "stops" in a:
            (x, y, z), got = a["stops"][0][:3], b["stops"][0][:3]
            assert got == pytest.approx([x - 10, z - 1, 20 - y], abs=0.011)
            assert b["stops"][0][3:] == a["stops"][0][3:]
    assert json.dumps(animals) == json.dumps(plan())        # the plan itself is left alone


def test_shapes_are_light_and_the_right_size():
    scene, meta = wildlife.models()
    total, lo, hi = {}, {}, {}
    for (_, cls, material), mesh in scene.parts.items():
        assert cls in ("bird", "chicken", "cat")
        key = material.rsplit("-", 1)[0]
        verts, faces = mesh.arrays()
        total[key] = total.get(key, 0) + len(faces)
        assert mesh.shade_array().shape == verts.shape
        lo[key] = np.minimum(lo.get(key, verts.min(0)), verts.min(0))
        hi[key] = np.maximum(hi.get(key, verts.max(0)), verts.max(0))
    assert set(total) == set(meta)
    for key, n in total.items():
        assert 150 <= n <= 500, (key, n)
        assert abs(lo[key][2]) < 0.02, key                          # it stands on the ground
    for key, s in wildlife.SPECIES.items():
        assert abs((hi[key][1] - lo[key][1]) - s["span"]) < 0.02, key
        assert 0.8 * s["length"] < hi[key][0] - lo[key][0] < 1.45 * s["length"], key
    # a myna is shin high on a person
    assert 0.12 < hi["myna"][2] < 0.25


def test_export_names_and_colours(tmp_path):
    kit = wildlife.export_models(tmp_path / "animals.glb")
    raw = (tmp_path / "animals.glb").read_bytes()
    doc = json.loads(raw[20:20 + struct.unpack("<I", raw[12:16])[0]])
    names = [n["name"] for n in doc["nodes"]]
    assert "agents/animals|bird|myna-wing_l" in names
    assert all("COLOR_0" in m["primitives"][0]["attributes"] for m in doc["meshes"])
    assert kit["file"] == "animals.glb"
    for key, info in kit["species"].items():
        for part in info["parts"]:
            assert f"agents/animals|{info['cls']}|{key}-{part}" in names
