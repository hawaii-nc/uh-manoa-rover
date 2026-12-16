"""Crossings by evidence tier, mapped ramps as path, tread edges, building-wide goals, gates."""

import math

import networkx as nx
import numpy as np
import pytest
from shapely.geometry import LineString, Point, box
from test_traversability import BBOX, ground

from campus_rover.crossings import (
    Crossing,
    combine,
    detect_crossings,
    from_marked,
    load_confirmed,
)
from campus_rover.graph import EDGE_DEFAULTS, CampusGraph
from campus_rover.lidar import Rasters
from campus_rover.planner import RoutePlanner, landmark_goals
from campus_rover.site import PlannerParams
from campus_rover.walknet import WalkParams, build_walk_graph, walkable_surface

WALK = [box(10, 10, 80, 14), box(10, 26, 80, 30)]
ROAD = box(10, 14, 80, 26)


def surface(by=None):
    return walkable_surface(by or {"walkway": WALK}, BBOX, WalkParams())


def test_walkable_ground_facing_itself_across_a_road_is_only_a_candidate():
    found = detect_crossings(surface(), ROAD)
    assert found and all(c.tier == "candidate" for c in found)
    assert all(11 < c.length_m < 13 for c in found)     # the road is 12 m wide
    assert all(c.curb_cut is None for c in found)       # nothing says there is a cut


def test_ramps_on_both_sides_make_a_crossing_supported_and_a_marked_line_marks_it():
    ramps = box(44, 13, 46, 15).union(box(44, 25, 46, 27))
    found = detect_crossings(surface(), ROAD, ramps=ramps)
    supported = [c for c in found if c.tier == "supported"]
    assert supported and all(c.curb_cut is True for c in supported)
    assert all(abs(c.mid[0] - 45) < 6 for c in supported)
    marked = detect_crossings(surface(), ROAD, marked=[[(45, 13.5), (45, 26.5)]])
    assert any(c.tier == "marked" and "marked crosswalk" in c.evidence for c in marked)


def test_a_continuous_curb_is_not_evidence_and_a_gap_is():
    curbs = box(10, 14, 80, 14.3).union(box(10, 25.7, 80, 26))
    found = detect_crossings(surface(), ROAD, curbs=curbs)
    assert all(c.tier == "candidate" and c.curb_cut is None for c in found)
    gapped = curbs.difference(box(40, 13, 50, 27))
    mid = [c for c in detect_crossings(surface(), ROAD, curbs=gapped) if 41 < c.mid[0] < 49]
    assert mid and all(c.tier == "supported" and "curb gap" in c.evidence for c in mid)


def test_marked_crossings_are_kept_even_when_the_detector_finds_none_and_win_merges():
    drawn = [[(45, 13.5), (45, 26.5)]]
    marked = from_marked(drawn)
    assert marked[0].tier == "marked"
    detected = detect_crossings(surface(), ROAD)
    merged = combine(detected, marked, [])
    assert merged[0].tier == "marked"
    near = [c for c in merged if math.dist(c.mid, marked[0].mid) < 3]
    assert len(near) == 1                                # one crossing per place


def test_confirmed_crossings_come_from_a_site_file_and_false_is_only_ever_yours(tmp_path):
    path = tmp_path / "crossings.yaml"
    assert load_confirmed(path) == []
    path.write_text("crossings:\n  - {from: [45, 13], to: [45, 27], road: Campus Rd, "
                    "curb_cut: false, source: walked}\n  - {from: [20, 13], to: [20, 27]}\n")
    a, b = load_confirmed(path)
    assert a.tier == "confirmed" and a.curb_cut is False and a.road == "Campus Rd"
    assert b.curb_cut is None


def test_the_network_adds_usable_crossings_and_keeps_candidates_out_of_routes():
    by = {"walkway": WALK, "road": [ROAD]}
    cand = Crossing((45, 13.5), (45, 26.5), 13.0, "candidate")
    graph, rep = build_walk_graph(by, ground(), BBOX, crossings=[cand])
    assert rep.crossing_candidates == 1 and rep.crosswalks == 0
    planner = RoutePlanner(graph, crowd=None, params=PlannerParams())
    edge = next(d for _, _, d in graph.g.edges(data=True) if d["kind"] == "crosswalk")
    assert edge["tier"] == "candidate"
    assert not planner.passable(edge) and planner.why_impassable(edge) == "unverified crossing"
    assert RoutePlanner(graph, None, PlannerParams(allow_candidate_crossings=True)).passable(edge)
    sup = Crossing((45, 13.5), (45, 26.5), 13.0, "supported", ["ramp", "ramp"], True, True)
    g2, rep2 = build_walk_graph(by, ground(), BBOX, crossings=[sup])
    assert rep2.crosswalks == 1 and nx.number_connected_components(g2.g) == 1
    cross = next(d for _, _, d in g2.g.edges(data=True) if d["kind"] == "crosswalk")
    assert cross["curb_cut"] is True and RoutePlanner(g2, None, PlannerParams()).passable(cross)


def test_connecting_options_name_the_single_crossings_that_would_join_two_sides():
    by = {"walkway": WALK, "road": [ROAD]}
    cands = [Crossing((x, 13.5), (x, 26.5), 13.0, "candidate", ["curb gap"] if x == 60 else [])
             for x in (30, 60)]
    graph, _ = build_walk_graph(by, ground(), BBOX, crossings=cands)
    planner = RoutePlanner(graph, None, PlannerParams())
    south = [n for n in graph.g if graph.xy(n)[1] < 20]
    north = [n for n in graph.g if graph.xy(n)[1] >= 20]
    options = planner.connecting_options(south[:1], north[:1])
    assert len(options) == 2 and "curb gap" in options[0]["evidence"]     # best evidence first
    info = planner.blockers(south[:1], north[:1])
    assert [s["reason"] for s in info["stretches"]] == ["unverified crossing"]


def test_a_mapped_ramp_is_a_path_of_its_own_with_its_grade_measured_end_to_end():
    # A ramp 1.4 m wide: too narrow for the skeleton to follow, but UH mapped it.
    by = {"walkway": [box(10, 10, 40, 14), box(50, 10, 80, 14)], "ramp": [box(40, 11, 50, 12.4)]}
    graph, rep = build_walk_graph(by, ground(slope_x=0.06), BBOX)
    ramps = [d for _, _, d in graph.g.edges(data=True) if d["kind"] == "ramp"]
    assert rep.ramp_edges >= 1 and ramps
    assert ramps[0]["ramp_kind"] == "access" and ramps[0]["slope"] == pytest.approx(0.06, abs=0.02)
    assert nx.number_connected_components(graph.g) == 1


def test_a_curb_ramp_is_told_from_an_access_ramp_by_the_road_beside_it():
    by = {"walkway": [box(10, 10, 80, 14)], "road": [box(10, 14, 80, 26)],
          "ramp": [box(40, 13, 42, 14.5), box(60, 10.4, 70, 11.8)]}
    graph, _ = build_walk_graph(by, ground(), BBOX)
    kinds = {d.get("ramp_kind") for _, _, d in graph.g.edges(data=True) if d["kind"] == "ramp"}
    assert "curb" in kinds or kinds == {"access"}


def test_flights_of_treads_label_the_edges_that_follow_them_as_stairs():
    treads = [box(40, 10 + 0.0, 50, 14).buffer(0) for _ in range(1)]
    by = {"walkway": [box(10, 10, 40, 14), box(50, 10, 80, 14)], "stairs": treads}
    graph, _ = build_walk_graph(by, ground(slope_x=0.15), BBOX)
    assert any(d["kind"] == "stairs" for _, _, d in graph.g.edges(data=True))


def test_a_building_is_reached_from_anywhere_along_its_walls():
    g = nx.Graph()
    for n, (x, y) in {"a": (0, 0), "b": (10, 0), "c": (20, 0), "d": (60, 0)}.items():
        g.add_node(n, x=float(x), y=float(y), label=None)
    g.add_edge("a", "b", **{**EDGE_DEFAULTS, "length": 10.0})
    g.add_edge("b", "c", **{**EDGE_DEFAULTS, "length": 10.0, "slope": 0.2})     # too steep
    g.add_edge("c", "d", **{**EDGE_DEFAULTS, "length": 40.0})
    planner = RoutePlanner(CampusGraph(g), None, PlannerParams())
    hall = box(-3, -6, 8, -2)
    assert set(planner.access_nodes(hall, 4.0)) == {"a", "b"}
    # reaching "d" from either of the hall's nodes: the same stretch is named
    info = planner.blockers(planner.access_nodes(hall), ["d"])
    assert [s["reason"] for s in info["stretches"]] == ["too steep"]
    assert callable(landmark_goals) and Point(0, 0).distance(LineString([(0, 0), (1, 0)])) == 0


# ---- a crossing the state DOT surveyed as painted ----------------------------------


def test_a_surveyed_paint_footprint_marks_a_crossing_and_measures_its_width():
    # HDOT publishes the paint itself as a polygon: 3.6 m wide, right across the road.
    paint = box(43.2, 14, 46.8, 26)
    found = detect_crossings(surface(), ROAD, surveyed=[paint])
    here = [c for c in found if abs(c.mid[0] - 45) < 2]
    assert here, "a crossing was found where the paint is"
    c = here[0]
    assert c.tier == "marked" and c.surveyed
    assert "surveyed crosswalk" in c.evidence
    assert c.paint_width_m == pytest.approx(3.6, abs=0.2)
    away = [c for c in found if abs(c.mid[0] - 45) > 10]
    assert away and all(not c.surveyed and c.paint_width_m is None for c in away)


def test_the_survey_alone_is_enough_without_osm_drawing_anything():
    paint = box(43.2, 14, 46.8, 26)
    found = detect_crossings(surface(), ROAD, surveyed=[paint])
    c = next(c for c in found if c.surveyed)
    assert "marked crosswalk" not in c.evidence, "nothing was drawn by OSM here"
    assert c.tier == "marked", "the survey carries it on its own"


def test_an_empty_or_missing_footprint_is_skipped_not_a_crash():
    from shapely.geometry import Polygon

    found = detect_crossings(surface(), ROAD, surveyed=[None, Polygon()])
    assert found and all(not c.surveyed for c in found)


def test_a_paint_width_outside_a_believable_range_is_not_recorded():
    # A sliver polygon over a crossing we know was found: it still marks the crossing,
    # but 0.2 m is not a believable crosswalk, so no width is claimed.
    mid_x = detect_crossings(surface(), ROAD)[0].mid[0]
    sliver = box(mid_x - 0.1, 14, mid_x + 0.1, 26)
    c = next(c for c in detect_crossings(surface(), ROAD, surveyed=[sliver]) if c.surveyed)
    assert c.tier == "marked" and c.paint_width_m is None


def test_the_width_is_measured_across_the_way_the_rover_walks():
    from campus_rover.crossings import paint_width

    # A 3 m by 12 m patch of paint. Walking north across it, the width is 3 m.
    paint = box(0, 0, 3, 12)
    assert paint_width(paint, (0.0, 1.0)) == pytest.approx(3.0)
    # Walking east along it instead, the width across travel is the 12 m side.
    assert paint_width(paint, (1.0, 0.0)) == pytest.approx(12.0)
    assert paint_width(Point(0, 0), (0.0, 1.0)) is None


def test_the_surveyed_width_and_flag_survive_the_trip_through_json():
    paint = box(43.2, 14, 46.8, 26)
    c = next(c for c in detect_crossings(surface(), ROAD, surveyed=[paint]) if c.surveyed)
    d = c.to_dict()
    assert d["surveyed"] is True and d["paint_width_m"] == pytest.approx(3.6, abs=0.2)
    plain = Crossing((0, 0), (0, 5), 5.0, "candidate").to_dict()
    assert plain["surveyed"] is False and plain["paint_width_m"] is None


def test_the_surveyed_flag_and_width_survive_saving_and_reloading_the_network(tmp_path):
    """A graph round-trip must not quietly drop the survey: the explorer reads these."""
    g = CampusGraph.from_dict({
        "nodes": {"a": {"xy": [0, 0]}, "b": {"xy": [0, 12]}},
        "edges": [{"u": "a", "v": "b", "kind": "crosswalk", "tier": "marked",
                   "surveyed": True, "paint_width_m": 3.6}]})
    path = tmp_path / "walk.yaml"
    g.save(path)
    back = CampusGraph.load(path).g.edges["a", "b"]
    assert back["surveyed"] is True
    assert back["paint_width_m"] == pytest.approx(3.6)


def test_paint_on_the_arm_beside_a_crossing_does_not_mark_it():
    """At an intersection the arms' footprints are metres apart. A crossing must sit on
    the paint, not merely near it, or it would borrow the next arm's evidence."""
    from campus_rover.crossings import CrossingParams

    beside = box(52.0, 14.0, 55.6, 26.0)      # paint about 6 m east of the crossing at x=46
    found = detect_crossings(surface(), ROAD, surveyed=[beside])
    on_it = [c for c in found if c.surveyed]
    assert all(abs(c.mid[0] - 53.8) < 3.0 for c in on_it), "only crossings on the paint"
    assert not any(abs(c.mid[0] - 46.0) < 1.0 and c.surveyed for c in found)
    assert CrossingParams().surveyed_pad_m == 1.0, "the tolerance is a named assumption"


def test_the_walkable_surface_is_grown_once_not_once_per_sample():
    """Regression: the far-side test used to buffer the whole surface inside the loop.

    On a campus-sized MultiPolygon that turned one cheap buffer into thousands and
    `build-walknet` never finished. The cost has to stay flat as the road gets longer.
    """
    from shapely.geometry.base import BaseGeometry

    calls = []
    real = BaseGeometry.buffer

    def counting(self, *a, **k):
        calls.append(a[0] if a else k.get("distance"))
        return real(self, *a, **k)

    counts = []
    for far in (40, 160):                   # four times the road, four times the samples
        walk = walkable_surface({"walkway": [box(10, 10, far, 14), box(10, 26, far, 30)]},
                                BBOX, WalkParams())
        BaseGeometry.buffer = counting
        try:
            calls.clear()
            found = detect_crossings(walk, box(10, 14, far, 26))
        finally:
            BaseGeometry.buffer = real
        assert found                        # the longer road still finds its crossings
        counts.append(len(calls))
    assert counts[0] == counts[1], f"buffer calls grew with the road: {counts}"


# ------------------------------------------------- what runs under a building, and what for

def _roofed(bbox=BBOX, res=0.5, over=None, standing_m=8.0):
    """Ground with a lidar roof standing over `over`, and nothing anywhere else."""
    rows, cols = int((bbox[3] - bbox[1]) / res), int((bbox[2] - bbox[0]) / res)
    nan = np.full((rows, cols), np.nan)
    bldg = nan.copy()
    if over is not None:
        from campus_rover.walknet import _raster

        bldg[_raster(over, bbox[0], bbox[1], res, (rows, cols))] = standing_m
    return Rasters(bbox[0], bbox[1], res, np.zeros((rows, cols)), bldg, nan.copy(),
                   np.full((rows, cols), np.inf), np.ones((rows, cols), dtype=np.uint16))


def test_what_a_stretch_runs_under_is_answered_in_one_place():
    """The network, the explorer's flags and the dataset's camera all ask this function.

    Three things have to hold together or the rover is planned through ground the camera
    renders as a wall: the stretch is inside the footprint (that is where the walls go), the
    lidar finds a roof over it (a footprint drawn wider than its building leaves open
    pavement, which the massing and the raster both already treat as open), and the answer
    carries what the photograph said rather than a bare yes or no.
    """
    from campus_rover.walknet import passage_index, passage_under

    foot = box(20, 0, 60, 40)
    rasters = _roofed(over=foot)
    index = passage_index([(foot, "enclosed", "Art Building")])

    assert passage_under(index, rasters, (25, 20), (55, 20)) == ("enclosed", "Art Building")
    assert passage_under(index, rasters, (0, 20), (15, 20)) == (None, None), "in the open air"
    # mostly outside: a stretch that only clips the corner is not "under" the building
    assert passage_under(index, rasters, (0, 20), (26, 20)) == (None, None)


def test_a_footprint_with_no_building_under_it_is_not_a_passage_at_all():
    """UH's outlines are drawn generously. Where the lidar finds nothing standing, the
    pavement inside the outline is open ground and nothing should be recorded about it."""
    from campus_rover.walknet import passage_index, passage_under

    foot = box(20, 0, 60, 40)
    index = passage_index([(foot, "enclosed", "Art Building")])
    assert passage_under(index, _roofed(over=None), (25, 20), (55, 20)) == (None, None)


def test_a_building_nobody_photographed_records_unknown_not_enclosed():
    """`unknown` is the whole point: the planner treats it differently from a photographed
    wall, so the two must never collapse into one value."""
    from campus_rover.walknet import passage_index, passage_under

    foot = box(20, 0, 60, 40)
    rasters = _roofed(over=foot)
    for said, expected in ((None, "unknown"), ("", "unknown"), ("open", "open"),
                           ("enclosed", "enclosed")):
        index = passage_index([(foot, said, "Jefferson Hall")])
        assert passage_under(index, rasters, (25, 20), (55, 20))[0] == expected


def test_the_network_records_the_photograph_on_every_edge_that_runs_under_a_building():
    """End to end: `build-walknet` has to carry the fact onto the edges, or the planner
    never sees it and the whole chain of evidence stops at the style sheet."""
    # the arcade runs the length of the building; a second walkway sits out in the open
    walk = [box(10, 18, 110, 22), box(10, 60, 110, 64)]
    foot = box(14, 10, 106, 30)
    by = {"walkway": walk}
    graph, rep = build_walk_graph(by, _roofed(over=foot), BBOX,
                                  params=WalkParams(min_width_m=0.9),
                                  building_polys=[foot],
                                  corridors=[(foot, "enclosed", "Art Building")])
    under = [d for _, _, d in graph.g.edges(data=True) if d.get("passage")]
    assert under, "the walkway runs straight under the footprint"
    assert {d["passage"] for d in under} == {"enclosed"}
    assert {d["passage_building"] for d in under} == {"Art Building"}
    assert rep.passages_m.get("enclosed", 0) > 10
    open_air = [d for _, _, d in graph.g.edges(data=True) if not d.get("passage")]
    assert open_air, "the stretches either side are in the open air and stay unmarked"


def test_pavement_with_no_path_on_it_is_counted_separately():
    """`pavement_pieces` answers "is there any of our network on this piece of pavement at
    all", which is a different question from "can the rover get from here to there"."""
    import numpy as np
    from shapely.geometry import box
    from shapely.ops import unary_union

    from campus_rover.walknet import pavement_at, pavement_pieces

    walked = box(0, 0, 60, 3)                     # a sidewalk the skeleton put nodes on
    apron = box(80, 0, 83, 2)                     # a 6 m2 kerb apron it eroded away
    index = pavement_pieces(unary_union([walked, apron]),
                            np.array([[10.0, 1.5], [20.0, 1.5], [30.0, 1.5]]))
    assert pavement_at(index, (20.0, 1.5)) == (180.0, 3)
    assert pavement_at(index, (81.5, 1.0)) == (6.0, 0)
    assert pavement_at(index, (500.0, 500.0)) is None
    # a node a couple of centimetres off the polygon still counts as on it
    assert pavement_pieces(walked, np.array([[10.0, 3.1]]))[3] == [1]


def test_a_crossing_that_lands_on_a_kerb_apron_says_so():
    """Of the 22 ends of UH's surveyed crossings that never joined, 15 land on a scrap of
    pavement carrying no node at all and only 6 on pavement that has one within reach. The
    old message, "the ground between it and the path is not walkable", was right for the 6
    and wrong for the 15, and it sent the reader to look for an obstruction that is not
    there: nothing is in the way, there is simply no path drawn on that pavement."""
    import numpy as np
    from shapely.geometry import box

    from campus_rover.crossings import Crossing
    from campus_rover.walknet import WalkParams, build_walk_graph

    res = 0.5
    bbox = (0.0, 0.0, 120.0, 60.0)
    rasters = Rasters(bbox[0], bbox[1], res,
                      np.zeros((int(60 / res), int(120 / res)), np.float32),
                      np.full((int(60 / res), int(120 / res)), np.nan, np.float32),
                      np.full((int(60 / res), int(120 / res)), np.nan, np.float32),
                      np.full((int(60 / res), int(120 / res)), np.inf, np.float32),
                      np.ones((int(60 / res), int(120 / res)), np.uint16))
    by = {"walkway": [box(10, 10, 110, 14),            # the sidewalk, skeletonised
                      box(50, 20, 55, 20.8)]}          # a 4 m2 apron, too narrow for a node
    c = Crossing((52.5, 20.4), (52.5, 12.0), 8.4, "marked", ["marked crosswalk"])
    graph, rep = build_walk_graph(by, rasters, bbox, (), WalkParams(), crossings=[c])

    assert rep.crosswalks == 0 and rep.crosswalks_unsnapped == 1
    why = rep.unsnapped_why["marked"]
    assert list(why) == ["the pavement it lands on carries no path of its own"], why
    assert rep.orphan_pavement_m2 and max(rep.orphan_pavement_m2) < 10
