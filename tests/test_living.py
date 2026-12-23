"""What moves reaches the page as the page expects it (docs/LIVING_CAMPUS.md)."""

import json
import math
from types import SimpleNamespace

import numpy as np
import pytest

from campus_rover import living

FRAME = SimpleNamespace(ox=1000.0, oy=2000.0, oz=10.0)


@pytest.fixture
def assets(tmp_path):
    """An asset cache with one person who has a skeleton."""
    folder = tmp_path / "assets" / living.RIGS
    folder.mkdir(parents=True)
    (folder / "person_one.glb").write_bytes(b"glTF" + bytes(40))
    (folder / "rigs.json").write_text(json.dumps({"clips": {"walk_a": {"m_per_s": 1.3}}}))
    return folder.parent


def crowd():
    pts = [[1000.0, 2000.0, 10.0], [1010.25, 2004.5, 10.4], [1012.0, 2010.0, 11.0]]
    return [{"who": "walking", "act": "walk", "rig": "one", "yaw": 0.0, "xyz": pts[0], "pts": pts,
             "speed": 1.3, "at": 2.0, "gap": 5.0},
            {"who": "person", "act": "sit", "rig": "one", "yaw": 1.5, "xyz": pts[1], "seat": 0.43}]


def test_a_walk_survives_the_trip_to_the_page():
    walker, sitter = living.people(crowd(), FRAME)
    got = np.cumsum(np.array(walker["pts"]).reshape(-1, 3), axis=0) / 100
    want = [[0, 0, 0], [10.25, 0.4, -4.5], [12, 1.0, -10]]      # x east, y up, z south
    assert got == pytest.approx(np.array(want), abs=0.006)
    assert (walker["speed"], walker["at"], walker["gap"]) == (1.3, 2.0, 5.0)
    assert sitter["seat"] == 0.43 and sitter["yaw"] == 1.5 and "speed" not in sitter
    assert not sitter["bag"]                                    # nobody leans back on a pack


def test_the_page_gets_the_people_it_needs_and_what_they_ride(tmp_path, assets):
    live, files = living.write(crowd(), FRAME, tmp_path, assets)
    assert live["rigs"]["files"] == {"one": "rig_one.glb"}
    assert set(files) == {"rig_one.glb", "rides.glb"} and all(f.exists() for f in files.values())
    from campus_rover.explorer import pack_living

    pack_living(live, files)
    assert live["rigs"]["files"]["one"] == ["rig_one.000.txt"]
    assert all(n.endswith(".txt") and p.exists() for n, p in files.items())


def test_without_people_who_can_move_nothing_changes(tmp_path):
    assert living.rig_names(tmp_path) == [] and living.rig_names(None) == []
    assert living.write(crowd(), FRAME, tmp_path, tmp_path) == ({}, {})


def test_every_ride_stands_on_the_ground_and_faces_east():
    s = living.rides_scene()
    kinds = {}
    for (group, _, _), mesh in s.parts.items():
        v, _ = mesh.arrays()
        kinds.setdefault(group, []).append(v)
    assert {k.split("_")[1] for k in kinds} == {"bicycle", "skateboard", "wheelchair", "cart"}
    for name, vs in kinds.items():
        v = np.vstack(vs)
        assert v[:, 2].min() == pytest.approx(0.0, abs=0.02), name
        assert np.ptp(v[:, 0]) > np.ptp(v[:, 1]), name           # longer than it is wide


def test_animals_and_cars_come_along_without_any_people(tmp_path):
    from campus_rover import wildlife
    from campus_rover.explorer import pack_living

    lawn = __import__("shapely").box(1000, 2000, 1060, 2060)
    fauna = wildlife.plan({"grass": [lawn]}, [], [], np.random.default_rng(3),
                          ground_z=lambda x, y: 10.0, month=wildlife.MONTH)
    assert fauna
    live, files = living.write([{"act": "animal", "animal": a} for a in fauna], FRAME,
                               tmp_path, None)
    assert "rigs" not in live and len(live["animals"]) == len(fauna)
    assert {a["sp"] for a in live["animals"]} <= set(live["animal_models"]["species"])
    pack_living(live, files)
    assert all(files[n].exists() for n in live["animal_models"]["file"])


def test_a_world_built_alive_holds_the_same_crowd_but_moving(tmp_path, assets):
    """On demo_campus: nobody is drawn frozen, everybody is handed over, birds come too."""
    import shutil
    from collections import Counter
    from pathlib import Path

    from campus_rover.agents import Scenario
    from campus_rover.site import load_site
    from campus_rover.world import build_world

    sites = Path(__file__).parents[1] / "sites"
    shutil.copytree(sites / "demo_campus", tmp_path / "demo_campus")
    shutil.copytree(assets, tmp_path / "demo_campus" / "cache" / "assets")
    site = load_site("demo_campus", tmp_path)
    when = Scenario(name="test", time="Mon 09:20")
    still = build_world(site, when, progress=lambda m: None)
    alive = build_world(site, when, progress=lambda m: None, alive=True)
    acts = Counter(m["act"] for m in alive.agents.motion)
    drawn = {key[0] for key in alive.agents.parts}
    assert still.agents.motion == [] and "agents/people" in {k[0] for k in still.agents.parts}
    assert "agents/people" not in drawn and "agents/animals" not in drawn
    assert acts["walk"] > 0


def test_the_page_opens_where_something_moves():
    """On foot on a route, looking at the people, not at the wall they walk behind."""
    from campus_rover.explorer import opening_view

    def walk(x0, z, x1):
        first = [round(v * 100) for v in (x0, 0, z)]
        return {"act": "walk", "pts": [*first, round((x1 - x0) * 100), 0, 0],
                "speed": 1.4, "at": 3.0, "gap": 0.0}

    route = {"legs": [{"pts": [[0, 0, 0], [0, 0, 80]]}]}
    data = {"routes": {"red": route}, "living": {"people": [walk(-12, 60, 12)] * 5
                                                 + [walk(-12, 15, -30)]},
            "buildings": [{"ring": [[-9, 0], [-3, 0], [-3, 30], [-9, 30], [-9, 0]]}]}
    got = opening_view(data)
    ahead = (-math.sin(got["yaw"]), -math.cos(got["yaw"]))      # what the page's camera does
    assert got["x"] == 0 and ahead[1] * (60 - got["z"]) > 0     # towards the five of them
    assert abs(60 - got["z"]) < 30 and got["in_view"] > 1
    data["living"]["people"] = []
    assert opening_view(data) is None
