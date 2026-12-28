"""Everybody in the crowd is on their way somewhere, along the surveyed paths."""

import math

import numpy as np
import pytest

from campus_rover import motion
from campus_rover.graph import CampusGraph


def ladder(kind="walkway"):
    """A straight path of six 40 m pieces with a branch up some stairs to a door."""
    nodes = {f"n{k}": {"xy": [40.0 * k, 0.0]} for k in range(7)}
    nodes["top"] = {"xy": [80.0, 60.0]}
    edges = [{"u": f"n{k}", "v": f"n{k + 1}", "kind": kind, "width": 3.0} for k in range(6)]
    edges += [{"u": "n2", "v": "top", "kind": "stairs", "width": 3.0}]
    return CampusGraph.from_dict({"nodes": nodes, "edges": edges})


def walks(clear=None, doors=((0.0, 6.0), (240.0, 6.0), (80.0, 66.0))):
    return motion.Walks(ladder(), doors, lambda x, y: True, lambda x, y: 0.05 * x, clear)


def test_a_walk_runs_from_door_to_door_through_where_the_person_was():
    w = walks().walk("n3", "n4", 0.25, 0.8, "walking", np.random.default_rng(1))
    first, last = w["pts"][0][:2], w["pts"][-1][:2]
    doors = [(0, 6), (240, 6), (80, 66)]
    assert min(math.dist(first, d) for d in doors) < 0.1
    assert min(math.dist(last, d) for d in doors) < 0.1
    x, y, z, yaw = motion.where(w, 0.0)
    assert (x, y) == pytest.approx((130, 0.8), abs=0.2)     # where the scenario had them
    assert z == pytest.approx(0.05 * x, abs=0.05)
    assert abs(yaw) < 0.1                                    # and going on from n3 to n4
    later = motion.where(w, 5.0)
    assert math.dist(later[:2], (x, y)) == pytest.approx(5 * w["speed"], abs=0.1)


def test_wheels_never_take_the_stairs():
    rng = np.random.default_rng(3)
    for who in motion.OFF_STAIRS:
        for _ in range(12):
            w = walks().walk("n1", "n2", 0.5, 0.0, who, rng)
            assert np.array(w["pts"])[:, 1].max() < 10
    assert walks().walk("n2", "top", 0.5, 0.0, "cyclist", rng) is None
    ups = [np.array(walks().walk("n1", "n2", 0.5, 0.0, "walking", rng)["pts"])[:, 1].max()
           for _ in range(25)]
    assert max(ups) > 50                                     # but feet do


def test_nobody_rides_through_a_hall_inside_a_building():
    rng = np.random.default_rng(4)
    w = motion.Walks(ladder(), [(0.0, 6.0), (240.0, 6.0)], lambda x, y: True, lambda x, y: 0.0,
                     indoors=lambda x, y: 120 < x < 160)
    assert w.walk("n3", "n4", 0.5, 0.0, "cart", rng) is None         # not a place to start from
    for who in motion.RIDDEN:
        rides = [np.array(w.walk("n1", "n2", 0.5, 0.0, who, rng)["pts"])[:, 0].max()
                 for _ in range(10)]
        assert max(rides) < 125
    feet = [np.array(w.walk("n1", "n2", 0.5, 0.0, who, rng)["pts"])[:, 0].max()
            for who in ("walking", "wheelchair_user") for _ in range(10)]
    assert max(feet) > 200


def test_people_stay_on_the_path_and_go_round_what_stands_in_it():
    post = (150.0, 1.0)
    w = walks(lambda x, y: math.dist((x, y), post) > 0.6)
    pts = motion.beside([(0, 0), (240, 0)], [1.5], 5.0, w.clear)
    assert pts[:, 1].max() <= 1.5 - motion.KEEP_M + 1e-6
    assert min(math.dist(p, post) for p in pts) > 0.5
    assert np.abs(np.diff(pts[2:-2, 1])).max() < 0.35        # no sidestep in one stride


def test_the_same_seed_gives_the_same_walks_and_a_walk_starts_again():
    a, b = (walks().walk("n3", "n4", 0.5, 0.4, "walking", np.random.default_rng(5))
            for _ in range(2))
    assert a["pts"] == b["pts"] if isinstance(a["pts"], list) else np.allclose(a["pts"], b["pts"])
    long = motion.lengths(a["pts"])[-1]
    trip = long / a["speed"] + a["gap"]
    assert motion.where(a, trip)[:2] == pytest.approx(motion.where(a, 0)[:2], abs=0.01)
    out = (long - a["at"]) / a["speed"] + a["gap"] / 2
    assert motion.where(a, out) is None                      # through the door


def test_thinning_keeps_the_foot_of_a_ramp():
    line = [(x, 0.0, max(0.0, x - 10) * 0.08) for x in range(31)]
    kept = motion.thin(line)
    assert [round(p[0]) for p in kept] == [0, 10, 30]


def test_the_living_crowd_is_the_frozen_one():
    from campus_rover.agents import Scenario, populate
    from campus_rover.meshkit import Scene
    from campus_rover.site import load_site

    site = load_site("demo_campus")
    graph, model = site.load_graph(), site.load_model()
    xs, ys = zip(*[graph.xy(n) for n in graph.g], strict=True)
    box = (min(xs) - 5, min(ys) - 5, max(xs) + 5, max(ys) + 5)
    still, moving = Scene(), Scene()
    args = (site, graph, model, lambda x, y: 0.0, box, Scenario(people_scale=1.0))
    a = populate(still, *args)
    b = populate(moving, *args, alive={"rigs": ["one", "two"], "clear": None})
    # person for person, and bike for bike; the chickens and cats are `wildlife.plan`'s to place
    fauna = ("chicken", "cat")
    assert a == b and [p for p in still.placements if p["key"] not in fauna] == moving.placements
    assert not still.motion
    people = [m for m in moving.motion if m["who"] != "cart"]
    assert len(people) == b["person"]
    assert {m["rig"] for m in people} <= {"one", "two"}
    assert not any("people" in g for g, _, _ in moving.parts)
    for m in moving.motion:
        if m["act"] == "walk":
            assert math.dist(motion.where(m, 0.0)[:2], m["xyz"][:2]) < 2.5


def drawn(*boxes):
    """A scene of upright boxes `(x0, y0, x1, y1)`, 4 m high on ground that rises 5 cm a metre."""
    from campus_rover.meshkit import Scene
    scene = Scene()
    scene.material("wall", (0.8, 0.8, 0.8))
    verts, faces = [], []
    for x0, y0, x1, y1 in boxes:
        ring = [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]
        for (ax, ay), (bx, by) in zip(ring, ring[1:] + ring[:1], strict=True):
            n = len(verts)
            verts += [(ax, ay, 0.05 * ax - 1), (bx, by, 0.05 * bx - 1),
                      (bx, by, 0.05 * bx + 4), (ax, ay, 0.05 * ax + 4)]
            faces += [(n, n + 1, n + 2), (n, n + 2, n + 3)]
    scene.mesh("buildings/a", "building", "wall").add(verts, faces)
    return motion.Walls.of(scene, lambda x, y: 0.05 * np.asarray(x))


def test_no_walk_goes_through_a_wall_that_is_drawn():
    level = (lambda x, y: True, lambda x, y: 0.05 * x)
    shut = drawn((150, -20, 151, 20))
    assert len(shut.cuts) == 8 and shut.near(150, 0) and not shut.near(140, 0)
    w = motion.Walks(ladder(), [(0.0, 6.0), (240.0, 6.0)], *level, walls=shut)
    rng = np.random.default_rng(5)
    far = [np.array(w.walk("n1", "n2", 0.5, 0.0, "walking", rng)["pts"])[:, 0].max()
           for _ in range(10)]
    assert max(far) < 150
    assert ("n3", "n4") in w.sealed and w.walk("n3", "n4", 0.5, 0.0, "walking", rng) is None
    # a column in the middle of the path is walked round, not a wall
    post = drawn((139.8, -0.2, 140.2, 0.2))
    w = motion.Walks(ladder(), [(0.0, 6.0), (240.0, 6.0)], *level, walls=post)
    ways = [np.array(w.walk("n3", "n4", 0.1, 0.0, "walking", rng)["pts"]) for _ in range(10)]
    assert not w.sealed and all(np.ptp(p[:, 0]) > 200 for p in ways)
    assert min(math.dist(q, (140, 0)) for p in ways
               for a, b in zip(p, p[1:], strict=False)
               for q in np.linspace(a[:2], b[:2], 30)) > 0.3


def test_a_room_with_walls_all_round_has_nobody_in_it():
    room = drawn((75, -20, 125, 20))            # n2 and n3 stand in it, 40 m of path between them
    w = motion.Walks(ladder(), [(0.0, 6.0), (240.0, 6.0)], lambda x, y: True,
                     lambda x, y: 0.0, walls=room)
    assert {("n1", "n2"), ("n2", "n3"), ("n3", "n4")} <= w.sealed
    assert ("n4", "n5") not in w.sealed and w.walk("n4", "n5", 0.5, 0.0, "walking",
                                                   np.random.default_rng(6))


def test_a_wall_half_across_a_path_is_gone_round_or_shuts_it():
    level = (lambda x, y: True, lambda x, y: 0.05 * x)
    wing = drawn((140, -20, 140.3, 0.3))          # past the middle; a metre is left on one side
    assert not wing.shut([(120, 0)], [(160, 0)], [3.0])[0]
    assert wing.shut([(120, 0)], [(160, 0)], [1.0])[0]         # a narrower path has no room
    w = motion.Walks(ladder(), [(0.0, 6.0), (240.0, 6.0)], *level, walls=wing)
    rng = np.random.default_rng(7)
    for _ in range(10):
        pts = np.array(w.walk("n1", "n2", 0.5, -1.0, "walking", rng)["pts"])
        assert not wing.crossed(pts).any()
