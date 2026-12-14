import pytest

from campus_rover.crowd import CrowdModel
from campus_rover.graph import CampusGraph
from campus_rover.planner import SHORTEST, NoRouteError, RoutePlanner, compare
from campus_rover.schedule import ClassSchedule, WeekTime
from campus_rover.site import PlannerParams

QUIET = WeekTime.parse("Mon 09:00")
RUSH = WeekTime.parse("Mon 09:20")  # rover reaches the mall right at the 09:23 peak


def route_a(planner, t, **kw):
    return planner.plan(["eng", "center"], t, **kw)


def test_quiet_time_takes_the_mall(demo_planner):
    plan = route_a(demo_planner, QUIET)
    assert "mall_w" in plan.nodes and "s1" not in plan.nodes


def test_class_change_detours_south(demo_planner):
    plan = route_a(demo_planner, RUSH)
    assert "s1" in plan.nodes and "mall_w" not in plan.nodes


def test_never_uses_stairs_closed_or_steep_edges(demo_planner):
    for t in [QUIET, RUSH, WeekTime.parse("Tue 12:05"), WeekTime.parse("Sat 07:00")]:
        for mode in ("crowd_aware", SHORTEST):
            plan = demo_planner.plan(["eng", "center", "design"], t, mode=mode)
            for leg in plan.legs:
                data = demo_planner.graph.g.edges[leg.u, leg.v]
                assert demo_planner.why_impassable(data) is None, (str(t), leg)


def test_stairs_allowed_gives_shortest_path(demo_site):
    demo_site.planner.allow_stairs = True
    planner = RoutePlanner.from_site(demo_site)
    plan = planner.plan(["eng", "center"], WeekTime.parse("Sat 07:00"), mode=SHORTEST)
    assert "st" in plan.nodes
    assert plan.distance_m == pytest.approx(500.0)


def test_lunch_detours_route_b(demo_planner):
    lunch = demo_planner.plan(["center", "design"], WeekTime.parse("Tue 12:05"))
    morning = demo_planner.plan(["center", "design"], WeekTime.parse("Tue 10:00"))
    assert "c2" in lunch.nodes
    assert "plaza" in morning.nodes


def test_multi_waypoint_chains_time(demo_planner):
    plan = demo_planner.plan(["eng", "center", "design"], QUIET)
    assert plan.nodes[0] == "eng" and plan.nodes[-1] == "design" and "center" in plan.nodes
    # Each leg starts when the previous one ended.
    for prev, nxt in zip(plan.legs, plan.legs[1:], strict=False):
        assert nxt.enter == prev.enter.plus_seconds(prev.duration_s)
    assert plan.arrive == QUIET.plus_seconds(plan.duration_s)


def test_crowds_slow_the_rover(demo_planner):
    calm = demo_planner.evaluate("mall_w", "mall_e", QUIET)
    busy = demo_planner.evaluate("mall_w", "mall_e", WeekTime.parse("Mon 09:23"))
    assert busy.duration_s > calm.duration_s
    assert busy.cost > calm.cost


def test_comparison_explains_detour(demo_planner):
    result = compare(demo_planner, ["eng", "center"], RUSH)
    assert not result.same_route
    assert result.chosen.crowd_exposure < result.baseline.crowd_exposure
    assert result.chosen.cost < result.baseline.cost
    assert any("Central Mall" in r for r in result.reasons)

    quiet = compare(demo_planner, ["eng", "center"], QUIET)
    assert quiet.same_route


def test_no_route_raises():
    graph = CampusGraph.from_dict(
        {
            "nodes": {"a": {"xy": [0, 0]}, "b": {"xy": [10, 0]}},
            "edges": [{"u": "a", "v": "b", "kind": "stairs"}],
        }
    )
    crowd = CrowdModel(graph, ClassSchedule([]), [], {})
    planner = RoutePlanner(graph, crowd, PlannerParams())
    with pytest.raises(NoRouteError):
        planner.plan(["a", "b"], QUIET)
    with pytest.raises(NoRouteError):
        planner.plan(["a", "zzz"], QUIET)
    with pytest.raises(ValueError):
        planner.plan(["a"], QUIET)


def _two_sides():
    r"""Two walkways facing each other across a road, joined only by a long way round.

    north  n0 --- n1 --- n2          (y = 10)
            |              \
            |               \ 200 m each way round
    south  s0 --- s1 --- s2          (y = 0)

    Nothing is disconnected: s0 and n0 are 400 m apart the long way. Three candidate lines
    cross the road: two of them 3 m apart at the same piece of kerb, one further along.
    """
    from campus_rover.graph import CampusGraph

    nodes = {"s0": {"xy": [0.0, 0.0]}, "s1": {"xy": [3.0, 0.0]}, "s2": {"xy": [40.0, 0.0]},
             "n0": {"xy": [0.0, 10.0]}, "n1": {"xy": [3.0, 10.0]}, "n2": {"xy": [40.0, 10.0]},
             "w0": {"xy": [240.0, 0.0]}, "w1": {"xy": [240.0, 10.0]}}
    edges = [
        {"u": "s0", "v": "s1", "kind": "walkway", "width": 3.0},
        {"u": "s1", "v": "s2", "kind": "walkway", "width": 3.0},
        {"u": "n0", "v": "n1", "kind": "walkway", "width": 3.0},
        {"u": "n1", "v": "n2", "kind": "walkway", "width": 3.0},
        {"u": "s2", "v": "w0", "kind": "walkway", "width": 3.0},
        {"u": "w0", "v": "w1", "kind": "walkway", "width": 3.0},
        {"u": "w1", "v": "n2", "kind": "walkway", "width": 3.0},
        # the two that are the same walk, and one 40 m along the same road
        {"u": "s0", "v": "n0", "kind": "crosswalk", "tier": "candidate", "road": "Dole St",
         "width": 3.0},
        {"u": "s1", "v": "n1", "kind": "crosswalk", "tier": "candidate", "road": "Dole St",
         "width": 3.0, "evidence": "curb gap"},
        {"u": "s2", "v": "n2", "kind": "crosswalk", "tier": "candidate", "road": "Dole St",
         "width": 3.0},
    ]
    return CampusGraph.from_dict({"nodes": nodes, "edges": edges})


def _planner_on(graph):
    from campus_rover.crowd import CrowdModel
    from campus_rover.planner import RoutePlanner
    from campus_rover.schedule import ClassSchedule
    from campus_rover.site import PlannerParams

    return RoutePlanner(graph, CrowdModel(graph, ClassSchedule([]), [], {}), PlannerParams())


def test_a_crossing_that_only_shortens_a_trip_is_still_worth_walking():
    """The question `connecting_options` answers is "what would join these two pieces of the
    map", and it goes quiet the moment they are joined at all. Campus Center and the School
    of Architecture are joined -- 1279 m round, against 198 m across Campus Rd -- so it said
    nothing while the trip stayed six times longer than it needs to be."""
    from campus_rover.planner import crossings_to_walk

    pl = _planner_on(_two_sides())
    assert pl.connecting_options(["s0"], ["n0"]) == []        # already connected, the long way
    rows = crossings_to_walk(pl, ["s0"], ["n0"])
    assert rows, "a crossing that cuts 400 m to 10 m is worth walking"
    best = rows[0]
    # 10 m across, against 3 + 37 + 200 + 10 + 200 + 37 + 3 the long way round
    assert best["route_m"] == pytest.approx(10.0, abs=0.1)
    assert best["detour_m"] == pytest.approx(490.0, abs=0.1)
    assert best["saves_m"] == pytest.approx(480.0, abs=0.1)
    assert best["road"] == "Dole St"


def test_near_identical_lines_across_one_road_are_one_walk():
    """The surveyed walkway each side of a road makes a ladder of crossings 3 m apart: on the
    real campus 868 of them. They are the same piece of kerb and the same walk, so the
    checklist reports one row and counts the rest."""
    from campus_rover.planner import crossings_to_walk

    rows = crossings_to_walk(_planner_on(_two_sides()), ["s0"], ["n0"])
    assert len(rows) == 2, [r["road"] for r in rows]          # the pair, and the one 40 m along
    assert rows[0]["also_here"] == 1                          # s1-n1 folded into s0-n0
    assert rows[1]["also_here"] == 0
    assert sum(1 + r["also_here"] for r in rows) == 3         # none silently dropped


def test_a_crossing_that_saves_nothing_is_not_on_the_list():
    """Walking a crossing costs the owner a trip across campus. One that cuts a 10.2 m detour
    to 10.0 m does not earn one, however unverified it is -- and without a threshold it lands
    on the checklist beside the one that cuts 1279 m to 198 m."""
    from campus_rover.graph import CampusGraph
    from campus_rover.planner import crossings_to_walk

    g = CampusGraph.from_dict({
        "nodes": {"a": {"xy": [0.0, 0.0]}, "b": {"xy": [0.0, 10.0]}, "c": {"xy": [1.0, 5.0]}},
        "edges": [{"u": "a", "v": "c", "kind": "walkway", "width": 3.0},
                  {"u": "c", "v": "b", "kind": "walkway", "width": 3.0},
                  {"u": "a", "v": "b", "kind": "crosswalk", "tier": "candidate", "width": 3.0}]})
    assert crossings_to_walk(_planner_on(g), ["a"], ["b"]) == []


def test_the_only_way_across_is_named_even_with_no_route_to_compare_against():
    """With no passable route at all there is no detour to measure, and that is exactly when
    the owner most needs to know where to walk. The row still appears, with its saving left
    as None rather than a made-up number."""
    from campus_rover.graph import CampusGraph
    from campus_rover.planner import crossings_to_walk

    g = CampusGraph.from_dict({
        "nodes": {"a": {"xy": [0.0, 0.0]}, "b": {"xy": [0.0, 9.0]}},
        "edges": [{"u": "a", "v": "b", "kind": "crosswalk", "tier": "candidate",
                   "road": "Campus Rd", "width": 3.0}]})
    rows = crossings_to_walk(_planner_on(g), ["a"], ["b"])
    assert len(rows) == 1
    assert rows[0]["saves_m"] is None and rows[0]["detour_m"] is None
    assert rows[0]["route_m"] == pytest.approx(9.0, abs=0.01)


def test_what_is_already_mapped_at_a_crossing_comes_through():
    """A row with a curb gap already mapped is the safer walk: there is something there to
    find. If the evidence does not survive into the row the ranking is just distance."""
    from campus_rover.planner import crossings_to_walk

    rows = crossings_to_walk(_planner_on(_two_sides()), ["s0"], ["n0"], cluster_m=0.0)
    have = {tuple(sorted(r["evidence"])): r for r in rows}
    assert ("curb gap",) in have, [r["evidence"] for r in rows]


# -------------------------------------- walking under a building, and what a photo says


def _under_a_building(passage, name="Holmes Hall"):
    """One walkway whose middle stretch runs under a building."""
    nodes = {"a": {"xy": [0.0, 0.0]}, "b": {"xy": [20.0, 0.0]}, "c": {"xy": [40.0, 0.0]}}
    mid = {"u": "b", "v": "c", "kind": "walkway", "width": 3.0}
    if passage is not None:
        mid["passage"], mid["passage_building"] = passage, name
    return CampusGraph.from_dict({"nodes": nodes, "edges": [
        {"u": "a", "v": "b", "kind": "walkway", "width": 3.0}, mid]})


def test_a_photograph_of_a_walled_ground_floor_closes_the_walkway_under_it():
    """UH surveyed the pavement; the photograph says there is no way through it.

    `corridors: enclosed` is a photograph answering the question, so it is evidence, and the
    planner has to act on it: routing the rover through a wall is worse than saying it cannot
    get there. The reason names the building so a person can go and check the one photo.
    """
    planner = _planner_on(_under_a_building("enclosed"))
    data = planner.graph.g.edges["b", "c"]
    assert not planner.passable(data)
    assert planner.why_impassable(data) == "no way through (Holmes Hall)"


def test_no_photograph_of_a_ground_floor_is_not_a_photograph_saying_no():
    """The project's rule, the same one `curb_cut` follows: refuse `False`, never `None`.

    145 of UH's buildings have no photograph at all. Treating that silence as a wall would
    cut 2,154 m of surveyed walkway out of the network on no evidence whatsoever.
    """
    for passage in (None, "unknown", "open"):
        planner = _planner_on(_under_a_building(passage))
        data = planner.graph.g.edges["b", "c"]
        assert planner.passable(data), f"{passage!r} must stay usable"
        assert planner.why_impassable(data) is None


def test_the_rover_may_be_told_to_use_a_walled_passage_anyway():
    """Every refusal in this planner is a named parameter, not a hard-coded fact."""
    from campus_rover.crowd import CrowdModel
    from campus_rover.schedule import ClassSchedule

    graph = _under_a_building("enclosed")
    planner = RoutePlanner(graph, CrowdModel(graph, ClassSchedule([]), [], {}),
                           PlannerParams(allow_enclosed_passages=True))
    assert planner.passable(graph.g.edges["b", "c"])


def test_a_walled_passage_shows_up_in_the_blockers_report():
    """`blockers` is how the project answers "why can the rover not get there"."""
    planner = _planner_on(_under_a_building("enclosed"))
    info = planner.blockers("a", "c")
    assert info["stretches"], "the walled stretch has to be named, not silently dropped"
    assert any("no way through" in s["reason"] for s in info["stretches"])
