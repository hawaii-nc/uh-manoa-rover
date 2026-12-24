"""Routes somebody drew on the map: read, matched to the walkways, never over a limit."""

import math

import networkx as nx
import numpy as np
import pytest
import yaml
from shapely.geometry import box
from test_traversability import BBOX, ground

from campus_rover.crossings import load_painted
from campus_rover.dataset import default_coverage, rover_keys, rover_legs
from campus_rover.graph import EDGE_DEFAULTS, CampusGraph
from campus_rover.planner import NoRouteError, RoutePlanner, drawn_planner, route_legs, smooth_path
from campus_rover.site import PlannerParams, Route, load_site
from campus_rover.walknet import build_walk_graph

# Two ways from a to z: a street-side path (y = 0) and a garden path (y = 14), a cut-through
# between them half way, and steps on the garden path's far half.
NODES = {"a": (0, 0), "m": (50, 0), "z": (100, 0), "b": (0, 14), "n": (50, 14), "y": (100, 14)}
EDGES = [("a", "m", {}), ("m", "z", {}), ("a", "b", {}), ("b", "n", {}), ("m", "n", {}),
         ("n", "y", {"kind": "stairs"}), ("y", "z", {})]


class FakeSite:
    def __init__(self, routes):
        self.routes = {k: Route.from_dict(k, v) for k, v in routes.items()}
        self.landmarks = {}

    def landmark_label(self, key):
        return key


def planner(edges=EDGES):
    g = nx.Graph()
    for n, (x, y) in NODES.items():
        g.add_node(n, x=float(x), y=float(y))
    for u, v, d in edges:
        length = math.dist(NODES[u], NODES[v])
        g.add_edge(u, v, **{**EDGE_DEFAULTS, "length": length, **d})
    return RoutePlanner(CampusGraph(g), None, PlannerParams())


def test_the_route_is_the_walkway_beside_the_line_not_the_shortest_way():
    p = planner()
    assert p.blockers("a", "m")["path"] == ["a", "m"]                    # left to itself
    info = p.follow([(2, 1), (3, 13), (48, 13), (52, 1)])                # drawn by the garden
    assert info["path"] == ["a", "b", "n", "m"]
    assert info["stretches"] == [] and info["strays"] == []


def test_a_line_over_steps_goes_round_them_and_says_how_far_off_it_is():
    info = planner().follow([(0, 14), (50, 14), (100, 14)])
    assert info["path"][:4] == ["b", "n", "m", "z"] and info["stretches"] == []
    assert sum(s["length_m"] for s in info["strays"]) > 20
    assert max(s["off_m"] for s in info["strays"]) == pytest.approx(14, abs=1)


def test_with_no_way_round_the_steps_are_named_and_not_hidden():
    only = [e for e in EDGES if e[:2] not in (("m", "z"),)]
    info = planner(only).follow([(0, 14), (50, 14), (100, 14)])
    assert info["path"] == ["b", "n", "y"]
    assert [s["reason"] for s in info["stretches"]] == ["stairs"]


def test_an_alternate_leaves_its_route_and_comes_back_to_it():
    site = FakeSite({
        "main": {"follow": [[[0, 0], [100, 0]]], "color": "#ff0000"},
        "other": {"follow": [[[3, 4], [2, 14], [46, 14], [47, 4]]], "alternate_of": "main"},
        "spur": {"follow": [[[52, 4], [50, 14]]], "branch_of": "main"}})
    p = planner()
    legs = {k: route_legs(site, p, r, goals={}) for k, r in site.routes.items()}
    assert legs["main"][0]["info"]["path"] == ["a", "m", "z"]
    assert legs["other"][0]["info"]["path"] == ["a", "b", "n", "m"]      # both ends on `main`
    assert legs["spur"][0]["info"]["path"] == ["m", "n"]                 # only its start
    kept, nodes = drawn_planner(site, p, site.routes["main"])
    assert nodes == ["a", "z"]
    # the main line and the dashed one cost about the same to be on; anything else costs more
    assert kept.stray("a", "m") == 1.0 and kept.stray("b", "n") < 1.3
    assert kept.stray("y", "z") > 3


def test_two_drawn_legs_are_one_continuous_ride():
    site = FakeSite({"r": {"follow": [[[0, 0], [50, 0]], [[50, 0], [50, 14]]]}})
    one, two = route_legs(site, planner(), site.routes["r"], goals={})
    assert one["info"]["path"][-1] == two["info"]["path"][0]
    assert one["id"] != two["id"]


def test_a_line_that_reaches_no_map_says_so():
    cut = planner([("a", "m", {}), ("n", "y", {})])
    with pytest.raises(NoRouteError, match="different pieces"):
        cut.follow([(0, 0), (100, 14)])


def test_the_ride_is_smooth_and_keeps_its_ends_and_its_length():
    zigzag = [(i, 0.3 * (i % 2)) for i in range(0, 41)] + [(40, y) for y in range(1, 21)]
    ride = np.array(smooth_path(zigzag))
    assert tuple(ride[0]) == zigzag[0] and tuple(ride[-1]) == zigzag[-1]
    heading = np.unwrap(np.arctan2(*np.diff(ride, axis=0).T[::-1]))
    assert np.abs(np.diff(heading)).max() < 0.7                          # no jerks, one bend
    assert min(math.dist(p, (40, 0)) for p in ride) < 1.0                # the corner is not cut
    assert smooth_path([(1, 1)]) == [(1, 1)]


def test_routes_are_checked_when_a_site_is_read(tmp_path, sites_dir):
    base = {"name": "x", "graph": {"source": "file", "path": "g.yaml"},
            "landmarks": {"p": {"node": "a"}, "q": {"node": "z"}}, "routes": "routes.yaml"}
    (tmp_path / "site.yaml").write_text(yaml.safe_dump(base))
    line = [[0, 0], [1, 1]]

    def read(routes):
        (tmp_path / "routes.yaml").write_text(yaml.safe_dump(routes))
        return load_site(str(tmp_path))

    site = read({"dash": {"follow": [line], "alternate_of": "r"},
                 "r": {"waypoints": ["p", "q"], "follow": [line], "color": "#123456"},
                 "plain": {"waypoints": ["q", "p"]}})
    assert site.rover_routes == ["r", "dash"]                            # main ones first
    assert site.routes["r"].color == "#123456" and site.routes["r"].follow == [[(0, 0), (1, 1)]]
    for bad in ({"r": {}}, {"r": {"follow": [[[0, 0]]]}},
                {"r": {"waypoints": ["p", "q"], "follow": [line, line]}},
                {"r": {"follow": [line], "alternate_of": "nope"}},
                {"r": {"follow": [line], "alternate_of": "r"}}):
        with pytest.raises(ValueError):
            read(bad)
    assert load_site("demo_campus", sites_dir).rover_routes == ["AB"]


def test_the_owners_routes_at_uh(sites_dir):
    site = load_site("uh_manoa", sites_dir)
    assert site.rover_routes[:3] == ["red", "blue", "yellow"]
    assert site.routes["red"].waypoints == ["holmes_hall", "campus_center", "architecture"]
    assert {r.alternate_of for r in site.routes.values()} == {None, "red"}
    for r in site.routes.values():
        for line in r.follow:                       # site metres, near the campus, no jumps
            assert all(622300 < x < 622900 and 2355400 < y < 2355900 for x, y in line)


def test_the_dataset_trains_on_the_drawn_routes():
    leg = {"pts": [[0, 0, 0], [5, 0, 0]]}
    data = {"routes": {"r": {"legs": [leg], "drawn": True}, "d": {"legs": [leg, {"pts": []}]},
                       "old": {"legs": [leg]}}, "rover_routes": ["r", "d"]}
    assert rover_keys(data) == ["r", "d"] and len(rover_legs(data)) == 2
    assert default_coverage(data) == "route"
    older = {"routes": {"A": {"legs": [leg]}, "AB": {"legs": [leg, leg]}}}
    assert rover_keys(older) == ["AB"] and default_coverage(older) == "network"


def test_paint_seen_from_the_air_marks_a_crossing_and_says_nothing_about_the_curb(tmp_path):
    f = tmp_path / "crossings.yaml"
    f.write_text("crossings: []\npainted:\n"
                 "  - {from: [0, 0], to: [0, 9], road: R, width_m: 4, source: a photo}\n")
    (c,) = load_painted(f)
    assert c.tier == "marked" and c.curb_cut is None and c.paint_width_m == 4
    assert c.note == "a photo" and c.length_m == pytest.approx(9)
    f.write_text("painted:\n  - {from: [0, 0], to: [0, 9], source: two pictures, "
                 "photos: [1_2, 2_1], curb_cut: true}\n")
    (c,) = load_painted(f)                               # at eye level the curb can be seen
    assert c.tier == "marked" and c.curb_cut is True and "walk photographs" in c.evidence[0]
    f.write_text("painted:\n  - {from: [0, 0], to: [0, 9]}\n")
    with pytest.raises(ValueError, match="source"):
        load_painted(f)
    assert load_painted(tmp_path / "none.yaml") == []


# ---- a dead end beside more pavement ---------------------------------------------------------

LANE = box(38.0, 14.6, 40.6, 60)        # a path that stops 0.6 m short of a plaza's corner
PLAZA = box(41.2, 6, 60, 16)
FAR = [box(10, 57, 38, 60), box(10, 6, 13, 60), box(10, 6, 41.2, 8)]     # a long way round


def _joined(curb):
    by = {"walkway": [LANE, PLAZA, *FAR], "curb": curb}
    graph, rep = build_walk_graph(by, ground(), BBOX)
    p = RoutePlanner(graph, None, PlannerParams())
    top = min(graph.g, key=lambda n: math.dist(graph.xy(n), (39.3, 50)))
    end = min(graph.g, key=lambda n: math.dist(graph.xy(n), (52, 11)))
    return rep, p.blockers(top, end)["length_m"]


def test_a_path_that_stops_at_a_seam_carries_on_round_the_end_of_a_curb():
    rep, length = _joined([])
    assert rep.seams_closed >= 1 and length < 70
    # a curb under the lane's end, but not across the corner beside it: bend round it
    rep, length = _joined([box(36, 14.2, 40.2, 14.35)])
    assert rep.seams_closed >= 1 and length < 70


def test_a_curb_across_the_whole_seam_keeps_the_path_a_dead_end():
    rep, length = _joined([box(40.8, 9, 40.95, 62)])
    assert length > 100
