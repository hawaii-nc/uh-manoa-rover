"""Walkway network, traversability labels, planner diagnosis, collision and friction."""

import math

import networkx as nx
import numpy as np
import pytest
from shapely.geometry import LineString, box

from campus_rover.graph import CampusGraph
from campus_rover.lidar import Rasters
from campus_rover.physics import (
    collision_for,
    collision_stats,
    friction_for,
    sample_friction,
)
from campus_rover.planner import NoRouteError, RoutePlanner
from campus_rover.schedule import WeekTime
from campus_rover.site import PlannerParams
from campus_rover.traversal import (
    BLOCKED,
    CODE,
    CONDITIONAL,
    TRAVERSABLE,
    UNKNOWN_CODE,
    Limits,
    build_traversability,
    cost_at,
    level_of,
    load_grid,
    save_grid,
    summarize,
)
from campus_rover.walknet import (
    WalkParams,
    build_walk_graph,
    clean_ground,
    landmark_connectivity,
    skeleton_chains,
)

BBOX = (0.0, 0.0, 120.0, 100.0)


def ground(slope_x: float = 0.0, res: float = 0.5, bbox=BBOX) -> Rasters:
    """A ground grid rising `slope_x` per meter along x."""
    rows, cols = int((bbox[3] - bbox[1]) / res), int((bbox[2] - bbox[0]) / res)
    xs = bbox[0] + (np.arange(cols) + 0.5) * res
    dtm = np.tile(slope_x * xs, (rows, 1))
    nan = np.full((rows, cols), np.nan)
    return Rasters(bbox[0], bbox[1], res, dtm, nan, nan.copy(), np.full((rows, cols), np.inf),
                   np.ones((rows, cols), dtype=np.uint16))


def length_of(graph: CampusGraph, kind: str) -> float:
    return sum(d["length"] for _, _, d in graph.g.edges(data=True) if d["kind"] == kind)


# ---- walkway network ---------------------------------------------------------------------


def test_l_shaped_path_becomes_one_connected_centerline():
    by = {"walkway": [box(10, 10, 70, 13), box(67, 10, 70, 70)]}          # 3 m wide, ~110 m long
    graph, rep = build_walk_graph(by, ground(), BBOX)
    assert nx.number_connected_components(graph.g) == 1
    assert 95 < length_of(graph, "walkway") < 125
    widths = [d["width"] for _, _, d in graph.g.edges(data=True) if d.get("width")]
    assert np.median(widths) == pytest.approx(3.0, abs=0.7)
    assert rep.steep_share == 0.0


def test_strips_narrower_than_the_rover_are_not_paths():
    by = {"walkway": [box(10, 10, 60, 13), box(10, 40, 60, 40.5)]}        # 3 m and 0.5 m wide
    graph, _ = build_walk_graph(by, ground(), BBOX, params=WalkParams(min_width_m=1.0))
    ys = [graph.xy(n)[1] for n in graph.g.nodes]
    assert max(ys) < 20 and len(ys) > 0                                    # only the wide one


def test_a_wall_is_never_bridged_by_gap_healing():
    by = {"walkway": [box(10, 10, 100, 13)], "wall": [box(50, 9, 50.3, 14)]}
    graph, rep = build_walk_graph(by, ground(), BBOX)
    left = [n for n in graph.g if graph.xy(n)[0] < 49]
    right = [n for n in graph.g if graph.xy(n)[0] > 51]
    assert left and right
    assert not any(min(graph.xy(u)[0], graph.xy(v)[0]) < 50.15 < max(graph.xy(u)[0],
                                                                      graph.xy(v)[0])
                   for u, v in graph.g.edges)           # no edge runs across the wall
    assert rep.gap_links == 0                                              # a wall is not grass


def test_a_gap_link_says_how_long_the_hole_under_it_really_is():
    """The planner uses a gap link like any other walkway, a stronger claim than it makes for
    a `candidate` crossing it refuses outright, so each one records the hole it crosses and
    what is behind it. The hole is measured on surveyed surface, not on the distance between
    the two nodes: a skeleton ends a metre or so inside the polygon it came from, so on UH 22
    of the 28 links -- nodes 1.4 to 8.3 m apart -- cross no unmapped ground at all and are
    repairing the skeleton, not the survey."""
    # a 0.8 m neck between two wide pieces: the width rule keeps the neck off the skeleton,
    # so the pieces come apart and the repair joins them again over ground that is surveyed
    # walkable the whole way. Nothing crosses unmapped ground, so there is nothing to go and
    # look at, and the hole reads zero however far apart the two nodes ended up.
    pinched = {"walkway": [box(10, 10, 40, 13), box(40, 11.1, 42.0, 11.9),
                           box(42, 10, 80, 13)]}
    graph, rep = build_walk_graph(pinched, ground(), BBOX)
    gaps = [d for _, _, d in graph.g.edges(data=True) if d.get("gap")]
    assert rep.gap_evidence == {"on_surface": 1}, rep.gap_evidence
    assert gaps[0]["gap_bare_m"] == 0.0 and gaps[0]["length"] > 2.0

    # 8 m apart with an OpenStreetMap footway drawn along the line
    by = {"walkway": [box(10, 10, 40, 13), box(48, 10, 80, 13)]}
    seg = [{"coords": [(38, 11.5), (50, 11.5)], "class": "footway", "subclass": None}]
    _, rep = build_walk_graph(by, ground(), BBOX, segments=seg)
    assert rep.gap_evidence == {"footway": 1}, rep.gap_evidence

    # the same break with nothing drawn along it
    graph, rep = build_walk_graph(by, ground(), BBOX)
    assert rep.gap_evidence == {"none": 1}
    gaps = [d for _, _, d in graph.g.edges(data=True) if d.get("gap")]
    assert [d["gap_evidence"] for d in gaps] == ["none"]
    assert gaps[0]["gap_bare_m"] > 5.0, gaps[0]           # the 8 m hole, less the skeleton inset

    # a road segment is not a way for people on foot
    road = [{"coords": [(38, 11.5), (50, 11.5)], "class": "service", "subclass": None}]
    _, rep = build_walk_graph(by, ground(), BBOX, segments=road)
    assert rep.gap_evidence == {"none": 1}

    # a hole shorter than `gap_seam_m` over nothing mapped is read as a seam in the survey
    near = {"walkway": [box(10, 10, 40, 13), box(42, 10, 80, 13)]}
    _, rep = build_walk_graph(near, ground(), BBOX)
    assert rep.gap_evidence == {"seam": 1}, rep.gap_evidence

    # and a line over mapped lawn says so
    over = {"walkway": [box(10, 10, 40, 13), box(46, 10, 80, 13)], "grass": [box(40, 5, 46, 18)]}
    _, rep = build_walk_graph(over, ground(), BBOX)
    assert rep.gap_evidence == {"over_grass": 1}, rep.gap_evidence


def test_breaks_over_grass_are_bridged_but_flagged_and_roads_are_not():
    by = {"walkway": [box(10, 10, 40, 13), box(46, 10, 80, 13), box(10, 60, 40, 63),
                      box(46, 60, 80, 63)],
          "grass": [box(40, 5, 46, 18)], "road": [box(40, 55, 46, 68)]}
    graph, rep = build_walk_graph(by, ground(), BBOX)
    gaps = [d for _, _, d in graph.g.edges(data=True) if d.get("gap")]
    assert len(gaps) == 1 and gaps[0]["surface"] == "grass" and gaps[0]["source"] == "gap_repair"
    assert rep.components_after == 3            # the grass pair joined; the road pair did not


def test_stairs_become_stairs_edges_the_planner_will_not_use():
    treads = [box(41, 40 + 0.4 * i, 44, 40.4 + 0.4 * i) for i in range(6)]   # a flight 3 m wide
    # Two paths 2.4 m apart (the flight's length), joined only by the stairs.
    by = {"walkway": [box(41, 10, 44, 40), box(41, 42.4, 44, 80)], "stairs": treads}
    graph, rep = build_walk_graph(by, ground(), BBOX)
    kinds = {d["kind"] for _, _, d in graph.g.edges(data=True)}
    assert "stairs" in kinds and rep.stairs_edges >= 1
    planner = RoutePlanner(graph, crowd=None, params=PlannerParams())
    stair = next(d for _, _, d in graph.g.edges(data=True) if d["kind"] == "stairs")
    assert not planner.passable(stair)


def test_crosswalks_join_the_two_sides_and_curb_cuts_stay_unknown_without_evidence():
    by = {"walkway": [box(10, 10, 80, 14), box(10, 26, 80, 30)], "road": [box(10, 14, 80, 26)],
          "curb": [box(10, 14, 80, 14.3), box(10, 25.7, 80, 26)]}
    graph, rep = build_walk_graph(by, ground(), BBOX, crosswalks=[[(45, 13.5), (45, 26.5)]])
    cross = [d for _, _, d in graph.g.edges(data=True) if d["kind"] == "crosswalk"]
    assert len(cross) == 1 and rep.crosswalks == 1
    assert cross[0]["curb_cut"] is None                 # a curb beside it proves nothing either way
    assert nx.number_connected_components(graph.g) == 1
    open_ends = dict(by, curb=[])
    g2, _ = build_walk_graph(open_ends, ground(), BBOX, crosswalks=[[(45, 13.5), (45, 26.5)]])
    cuts = [d["curb_cut"] for _, _, d in g2.g.edges(data=True) if d["kind"] == "crosswalk"]
    assert cuts == [True]


def test_grade_is_measured_from_the_ground_and_ramps_are_marked():
    by = {"walkway": [box(10, 10, 90, 13)], "ramp": [box(50, 10, 70, 13)]}
    graph, rep = build_walk_graph(by, ground(slope_x=0.10), BBOX)
    slopes = [d["slope"] for _, _, d in graph.g.edges(data=True)]
    assert np.median(slopes) == pytest.approx(0.10, abs=0.02)
    assert any(d["kind"] == "ramp" for _, _, d in graph.g.edges(data=True))
    assert rep.steep_share > 0.9                         # 10 % is over the 8.3 % limit


def test_ground_next_to_a_building_is_not_trusted_for_grades():
    r = ground()
    b = box(40, 40, 60, 60)
    ys, xs = (np.arange(r.dtm.shape[0]) * 0.5)[:, None], (np.arange(r.dtm.shape[1]) * 0.5)[None, :]
    r.dtm[(ys >= 38) & (ys <= 62) & (xs >= 38) & (xs <= 62)] += 3.0
    cleaned = clean_ground(r, [b], margin_m=3.0, smooth_m=0.5)
    row, col = int(39 / 0.5), int(39 / 0.5)               # 1 m outside the footprint
    assert cleaned[row, col] < r.dtm[row, col] - 2.0      # the +3 m lump beside the wall is gone


def test_skeleton_of_a_plus_shape_has_one_junction():
    mask = np.zeros((90, 90), dtype=bool)
    mask[40:50, 10:80] = True
    mask[10:80, 40:50] = True
    nodes, chains = skeleton_chains(mask, 0.25, spur_m=2.0)
    degree = np.zeros(len(nodes), dtype=int)
    for a, b, _ in chains:
        degree[a] += 1
        degree[b] += 1
    assert (degree >= 3).sum() == 1 and (degree == 1).sum() == 4


def test_landmark_connectivity_reports_pieces():
    g = nx.Graph()
    for i, (x, y) in enumerate([(0, 0), (10, 0), (50, 0), (60, 0)]):
        g.add_node(f"n{i}", x=x, y=y, label=None)
    g.add_edge("n0", "n1", kind="walkway", length=10.0)
    g.add_edge("n2", "n3", kind="walkway", length=10.0)
    graph = CampusGraph(g)
    near = landmark_connectivity(graph, {"A": box(-1, -1, 1, 1), "B": box(9, -1, 11, 1)})
    far = landmark_connectivity(graph, {"A": box(-1, -1, 1, 1), "C": box(59, -1, 61, 1)})
    assert near["all_connected"] and not far["all_connected"]


# ---- planner diagnosis -------------------------------------------------------------------


class NoCrowd:
    def density(self, u, v, t):
        return 0.0


def blocked_graph():
    g = nx.Graph()
    for i in range(5):
        g.add_node(f"n{i}", x=10.0 * i, y=0.0, label=None)
    edges = [("n0", "n1", 0.02, False), ("n1", "n2", 0.20, False), ("n2", "n3", 0.30, False),
             ("n3", "n4", 0.01, True)]
    from campus_rover.graph import EDGE_DEFAULTS

    for u, v, slope, closed in edges:
        g.add_edge(u, v, **{**EDGE_DEFAULTS, "kind": "walkway", "length": 10.0, "slope": slope,
                            "closed": closed, "closed_reason": "construction"})
    return CampusGraph(g)


def test_blockers_merge_consecutive_stretches_and_name_the_reason():
    planner = RoutePlanner(blocked_graph(), crowd=NoCrowd(), params=PlannerParams())
    info = planner.blockers("n0", "n4")
    reasons = [s["reason"] for s in info["stretches"]]
    assert reasons == ["too steep", "closed"] and info["length_m"] == pytest.approx(40.0)
    assert info["stretches"][0]["length_m"] == pytest.approx(20.0)         # 20 % and 30 % merged
    assert info["stretches"][0]["max_grade"] == pytest.approx(0.30)
    with pytest.raises(NoRouteError, match="least-blocked route is 40 m.*2 impassable"):
        planner._search("n0", "n4", WeekTime.parse("Mon 09:00"), "shortest")


def test_a_map_with_two_pieces_says_how_close_they_come():
    g = nx.Graph()
    for n, (x, y) in {"a": (0, 0), "b": (10, 0), "c": (14, 0), "d": (30, 0)}.items():
        g.add_node(n, x=float(x), y=float(y), label=None)
    from campus_rover.graph import EDGE_DEFAULTS

    g.add_edge("a", "b", **{**EDGE_DEFAULTS, "length": 10.0})
    g.add_edge("c", "d", **{**EDGE_DEFAULTS, "length": 16.0})
    planner = RoutePlanner(CampusGraph(g), crowd=None, params=PlannerParams())
    with pytest.raises(NoRouteError, match=r"within 4\.0 m"):
        planner.blockers("a", "d")


def test_narrow_edges_and_unverified_curb_cuts_follow_the_rovers_rules():
    graph = blocked_graph()
    narrow = {"kind": "walkway", "closed": False, "slope": 0.0, "width": 0.8}
    strict = RoutePlanner(graph, crowd=None, params=PlannerParams(min_width_m=1.0))
    assert not strict.passable(narrow) and "too narrow" in strict.why_impassable(narrow)
    assert RoutePlanner(graph, crowd=None, params=PlannerParams()).passable(narrow)
    cross = {"kind": "crosswalk", "closed": False, "slope": 0.0, "curb_cut": False}
    unknown = dict(cross, curb_cut=None)
    needs = RoutePlanner(graph, crowd=None, params=PlannerParams(require_curb_cut=True))
    assert not needs.passable(cross) and needs.passable(unknown)           # unknown is not "no"


# ---- traversability labels ---------------------------------------------------------------


def test_every_class_has_a_level_and_unknown_classes_are_blocked():
    assert level_of("walkway") == TRAVERSABLE and level_of("grass") == CONDITIONAL
    assert level_of("curb") == BLOCKED and level_of("stairs") == BLOCKED
    assert level_of("person") == "dynamic" and level_of("not_a_class") == BLOCKED


def test_ground_raster_labels_slope_and_inflated_cost():
    feats = [(box(0, 0, 60, 100), "grass", None), (box(0, 40, 60, 46), "walkway", None),
             (box(0, 46, 60, 46.3), "curb", None)]
    grid = build_traversability(feats, ground(), BBOX, [box(80, 20, 100, 40)], [(70, 70, 0.3)],
                                Limits(), res=0.5)
    at = lambda x, y: (int((y - grid["y0"]) / 0.5), int((x - grid["x0"]) / 0.5))   # noqa: E731
    lv = grid["level"]
    assert lv[at(30, 43)] == 2 and lv[at(30, 20)] == 1 and lv[at(30, 46.1)] == 0
    assert lv[at(90, 30)] == 0 and lv[at(70, 70)] == 0 and lv[at(110, 90)] == UNKNOWN_CODE
    assert cost_at(grid, 30, 43) < cost_at(grid, 30, 20) < cost_at(grid, 30, 46.1) == 1.0
    assert cost_at(grid, 30, 45.8) > cost_at(grid, 30, 42)       # keeps clear of the curb
    steep = build_traversability(feats, ground(slope_x=0.12), BBOX, [], [], Limits())
    assert steep["level"][at(30, 43)] == 1 and steep["walkway_downgraded_for_slope"] > 0.9
    wall = build_traversability(feats, ground(slope_x=0.2), BBOX, [], [], Limits())
    assert wall["level"][at(30, 43)] == 0 and wall["level"][at(30, 20)] == 0
    s = summarize(grid)
    assert s["traversable"] < s["conditional"] and 0 < s["unknown_share_of_grid"] < 1


def test_traversability_grid_round_trips(tmp_path):
    grid = build_traversability([(box(0, 0, 50, 50), "walkway", None)], ground(), BBOX, [], [])
    save_grid(grid, tmp_path / "t.npz")
    back = load_grid(tmp_path / "t.npz")
    assert back["names"] == grid["names"] and np.array_equal(back["level"], grid["level"])
    assert back["res"] == 0.5


# ---- collision and friction -------------------------------------------------------------


def test_only_things_at_wheel_height_collide():
    for cls in ("walkway", "road", "curb", "stairs", "wall", "building", "bench"):
        assert collision_for(cls), cls
    for cls in ("roof", "window", "door", "road_marking", "person", "car", "street_light"):
        assert collision_for(cls) is None, cls
    assert collision_for("tree", "bark_b0a0a0") == "none"
    assert collision_for("tree", "leaves_1") is None


def test_friction_tables_are_ordered_sensibly_and_wet_is_lower():
    dry, wet = friction_for("walkway")[0], friction_for("walkway", wet=True)[0]
    assert wet < dry and friction_for("grass")[0] < dry and friction_for("road")[0] >= dry
    s, d = friction_for("gravel")
    assert d < s
    rng = np.random.default_rng(1)
    draws = [sample_friction("grass", rng)[0] for _ in range(200)]
    assert min(draws) >= 0.30 and max(draws) <= 0.55 and np.std(draws) > 0.03


def test_usd_has_selective_colliders_friction_and_traversability(tmp_path):
    from pxr import Usd, UsdPhysics, UsdShade

    from campus_rover.meshkit import Scene
    from campus_rover.world import export_usd

    scene = Scene(origin=(0.0, 0.0, 0.0))
    parts = (("ground", "walkway", "ground_walkway"), ("ground", "curb", "ground_curb"),
             ("buildings/b", "roof", "roof_8c8c88"), ("buildings/b", "window", "glass_x"),
             ("trees", "tree", "bark"), ("trees", "tree", "leaves_0"))
    for group, cls, mat in parts:
        scene.material(mat, (0.5, 0.5, 0.5))
        scene.mesh(group, cls, mat).box((0, 0, 0), (2, 2, 1))
    export_usd(scene, tmp_path / "w.usda")
    stage = Usd.Stage.Open(str(tmp_path / "w.usda"))

    def prim(path):
        p = stage.GetPrimAtPath(path)
        assert p.IsValid(), path
        return p

    walk = prim("/World/ground/walkway__ground_walkway")
    assert walk.HasAPI(UsdPhysics.CollisionAPI)
    assert UsdPhysics.MeshCollisionAPI(walk).GetApproximationAttr().Get() == "none"
    assert not prim("/World/buildings/b/roof__roof_8c8c88").HasAPI(UsdPhysics.CollisionAPI)
    assert not prim("/World/buildings/b/window__glass_x").HasAPI(UsdPhysics.CollisionAPI)
    assert prim("/World/trees/tree__bark").HasAPI(UsdPhysics.CollisionAPI)
    assert not prim("/World/trees/tree__leaves_0").HasAPI(UsdPhysics.CollisionAPI)
    bound = UsdShade.MaterialBindingAPI(walk).ComputeBoundMaterial("physics")[0]
    api = UsdPhysics.MaterialAPI(bound.GetPrim())
    assert api.GetStaticFrictionAttr().Get() == pytest.approx(friction_for("walkway")[0])
    assert walk.GetAttribute("campus:traversability").Get() == TRAVERSABLE
    assert prim("/World/ground/curb__ground_curb").GetAttribute(
        "campus:traversability").Get() == BLOCKED


def test_collision_stats_count_triangles():
    from campus_rover.meshkit import Scene

    scene = Scene()
    scene.material("m", (1, 1, 1))
    scene.mesh("g", "walkway", "m").box((0, 0, 0), (1, 1, 1))
    scene.mesh("g", "roof", "m").box((0, 0, 0), (1, 1, 1))
    stats = collision_stats(scene.parts)
    assert stats["triangles"] == 24 and stats["collide"] == 12 and stats["share"] == 0.5
    assert math.isclose(stats["share"], 0.5)


# ---- curb measurement --------------------------------------------------------------------


def test_curb_reveal_reads_a_real_step_and_a_flat_control():
    from shapely.ops import unary_union

    from campus_rover.ground import curb_reveal

    res, n = 0.25, 240                                   # 60 m x 60 m
    z = np.zeros((n, n))
    xs = (np.arange(n) + 0.5) * res
    z[:, xs >= 30.0] = 0.15                              # sidewalk 15 cm above the road
    valid = np.ones((n, n), dtype=bool)
    curbs = [box(29.8, 10 + 12 * i, 30.1, 18 + 12 * i) for i in range(4)]
    road, walk = box(0, 0, 29.8, 60), box(30.1, 0, 60, 60)
    out = curb_reveal(z, valid, 0.0, 0.0, res, curbs, unary_union([road]), walk)
    assert out["sidewalk_minus_road"]["median_m"] == pytest.approx(0.15, abs=0.01)
    assert abs(out["control_road_minus_road"]["median_m"]) < 0.01
    flat = curb_reveal(np.zeros((n, n)), valid, 0.0, 0.0, res, curbs, road, walk)
    assert abs(flat["sidewalk_minus_road"]["median_m"]) < 0.01


# ---- the slope rule, shared by the planner and the camera labels --------------------------


def test_a_steep_walkway_is_not_as_drivable_as_a_flat_one():
    from campus_rover.traversal import Limits, level_of, level_on_slope

    assert level_of("walkway") == TRAVERSABLE          # the class table alone says nothing
    lim = Limits()
    assert level_on_slope("walkway", 0.02, lim) == TRAVERSABLE
    assert level_on_slope("walkway", lim.free_slope + 0.001, lim) == CONDITIONAL
    assert level_on_slope("walkway", lim.blocked_slope + 0.001, lim) == BLOCKED
    # a conditional surface only has the one threshold left to cross
    assert level_on_slope("grass", lim.free_slope + 0.001, lim) == CONDITIONAL
    assert level_on_slope("grass", lim.blocked_slope + 0.001, lim) == BLOCKED


def test_the_grade_never_moves_something_that_is_not_a_surface():
    from campus_rover.traversal import GROUND_SURFACES, LEVELS, level_of, level_on_slope

    # a gate is conditional and vertical: read as a grade it would be blocked everywhere
    assert "gate" not in GROUND_SURFACES
    assert level_on_slope("gate", 9.0) == level_of("gate") == CONDITIONAL
    for cls in LEVELS:
        if cls not in GROUND_SURFACES:
            assert level_on_slope(cls, 9.0) == level_of(cls), cls


def test_the_grade_never_makes_blocked_ground_drivable():
    from campus_rover.traversal import LEVELS, level_of, level_on_slope

    # "dynamic" and "overhead" are not on the ladder at all: neither is a surface, so the
    # grade cannot move them. They are checked as fixed points instead.
    order = {BLOCKED: 0, CONDITIONAL: 1, TRAVERSABLE: 2, "dynamic": 3, "overhead": 4}
    for cls in LEVELS:
        for slope in (0.0, 0.05, 0.1, 0.3, 3.0):
            assert order[level_on_slope(cls, slope)] <= order[level_of(cls)], (cls, slope)
    assert level_on_slope("stairs", 0.0) == BLOCKED


def test_the_raster_and_the_label_rule_agree_cell_for_cell():
    """The planner grades a raster, the camera grades a mesh. One rule, so one answer."""
    from campus_rover.traversal import CODE, Limits, build_traversability, level_on_slope

    res, n = 0.5, 160
    bbox = (0.0, 0.0, n * res, n * res)
    rows = cols = n
    xs = (np.arange(cols) + 0.5) * res
    dtm = np.tile(0.0016 * xs ** 2, (rows, 1))        # a hillside that steepens eastward
    nan = np.full((rows, cols), np.nan)
    rasters = Rasters(0.0, 0.0, res, dtm, nan, nan.copy(), np.full((rows, cols), np.inf),
                      np.ones((rows, cols), dtype=np.uint16))
    walk = box(4.0, 4.0, 76.0, 76.0)
    grid = build_traversability([(walk, "walkway", None)], rasters, bbox, res=res)
    lim, level, slope = Limits(), grid["level"], grid["slope"]
    inside = grid["cls"] == grid["names"].index("walkway")
    assert inside.sum() > 1000
    want = np.array([CODE[level_on_slope("walkway", float(s), lim)] for s in slope[inside]])
    assert (want == level[inside]).all()
    assert set(np.unique(level[inside])) == {CODE[BLOCKED], CODE[CONDITIONAL],
                                             CODE[TRAVERSABLE]}


def test_a_tree_is_a_trunk_the_rover_goes_round_and_a_crown_it_drives_under():
    """Both were `tree` and both were blocked, which nothing else in the project agreed with:
    physics collides with the bark and not the leaves, and the raster blocks the trunk disc
    and leaves the ground under the crown traversable."""
    from campus_rover.physics import collision_for
    from campus_rover.traversal import OVERHEAD, level_of

    assert level_of("tree") == BLOCKED and level_of("canopy") == OVERHEAD
    assert collision_for("tree", "bark") and not collision_for("tree", "leaves_0")
    assert not collision_for("canopy", "leaves_0")


def test_a_crown_high_enough_is_its_own_class_and_a_low_one_is_not():
    from campus_rover.meshkit import Scene
    from campus_rover.vegetation import CANOPY_CLEARANCE_M, place_tree

    def crown_classes(height):
        scene, cache, report = Scene(), {}, {}
        place_tree(scene, cache, 0.0, 0.0, 0.0, height, 2.0, 0.3, "Monkeypod", "Fabaceae",
                   "Tree", seed=1, lod=0, report=report)
        placed = {scene.assets[i.asset].cls for i in scene.instances}
        drawn = {cls for (_, cls, _), m in scene.parts.items() if m.count}
        return placed, drawn, report

    placed, drawn, report = crown_classes(14.0)             # a full-grown tree
    assert placed == {"canopy"} and drawn == {"tree"}       # crown overhead, trunk drawn
    assert report == {"crown_overhead": 1}
    placed, drawn, report = crown_classes(2.0)              # a sapling the rover would hit
    assert placed == {"tree"} and report == {"crown_within_reach": 1}
    assert CANOPY_CLEARANCE_M > 0.7, "the rover's camera mast is 0.7 m up"


def test_the_two_crown_classes_do_not_share_a_cached_prototype():
    """One cache, two classes: a key that ignored the class would hand the second tree the
    first one's label."""
    from campus_rover.meshkit import Scene
    from campus_rover.vegetation import place_tree

    scene, cache, report = Scene(), {}, {}
    for n, h in enumerate((14.0, 2.0, 16.0, 2.2)):
        place_tree(scene, cache, 10.0 * n, 0.0, 0.0, h, 2.0, 0.3, "Monkeypod", "Fabaceae",
                   "Tree", seed=1, lod=0, report=report)
    assert report == {"crown_overhead": 2, "crown_within_reach": 2}
    by_cls = {}
    for i in scene.instances:
        by_cls.setdefault(scene.assets[i.asset].cls, set()).add(i.asset)
    assert set(by_cls) == {"canopy", "tree"}
    assert not (by_cls["canopy"] & by_cls["tree"]), "one prototype cannot be both"


# ---- a building footprint is an outline, not a wall ---------------------------------------


def _with_buildings(walk_box, bld_box, standing_m, open_corridors=(), ground=True):
    """A walkway under a building footprint, with the lidar told what stands there."""
    res, n = 0.5, 160
    bbox = (0.0, 0.0, n * res, n * res)
    nan = np.full((n, n), np.nan)
    dtm = np.zeros((n, n))
    bldg = nan.copy()
    if standing_m is not None:
        bldg[:] = standing_m
    rasters = Rasters(0.0, 0.0, res, dtm, bldg, nan.copy(), np.full((n, n), np.inf),
                      np.full((n, n), 1 if ground else 0, dtype=np.uint16))
    return build_traversability([(walk_box, "walkway", None)], rasters, bbox, [bld_box],
                                res=res, open_corridor_polys=list(open_corridors))


def test_a_coarse_footprint_does_not_take_away_surveyed_walkway():
    """Where the lidar finds nothing standing and its pulses reached the ground, the outline
    is simply wider than the building -- the massing refuses to draw one there for the same
    reason, so the raster must not block the walkway UH surveyed."""
    walk, bld = box(4, 4, 76, 20), box(40, 4, 76, 20)
    grid = _with_buildings(walk, bld, standing_m=None)
    walkway = grid["cls"] == grid["names"].index("walkway")
    building = grid["cls"] == grid["names"].index("building")
    assert not building.any(), "nothing stands there, so nothing is a building"
    assert (grid["level"][walkway] == CODE[TRAVERSABLE]).all()
    assert grid["surveyed_surface_kept_m2"] > 400


def test_a_building_the_lidar_can_see_still_blocks_the_walkway_under_it():
    grid = _with_buildings(box(4, 4, 76, 20), box(40, 4, 76, 20), standing_m=9.0)
    building = grid["cls"] == grid["names"].index("building")
    assert building.any() and (grid["level"][building] == CODE[BLOCKED]).all()
    assert grid["surveyed_surface_kept_m2"] == 0.0


def test_a_photograph_of_an_open_ground_floor_keeps_the_walkway_under_it():
    """`corridors: open` is a reading off UH's own photograph. Blocking the walkway anyway
    would be turning evidence into "no", which the project rules forbid."""
    walk, bld = box(4, 4, 76, 20), box(40, 4, 76, 30)   # the footprint runs past the walkway
    shut = _with_buildings(walk, bld, standing_m=9.0)
    open_ = _with_buildings(walk, bld, standing_m=9.0, open_corridors=[bld])
    assert open_["surveyed_surface_kept_m2"] > shut["surveyed_surface_kept_m2"] == 0.0
    walkway = open_["cls"] == open_["names"].index("walkway")
    assert (open_["level"][walkway] == CODE[TRAVERSABLE]).all()
    # and only where UH surveyed a surface: the rest of the footprint stays a building
    assert (open_["cls"] == open_["names"].index("building")).any()


def test_no_lidar_under_a_footprint_is_not_a_reason_to_open_it():
    """No ground returns means the pulses never got there, not that the outline is wrong."""
    grid = _with_buildings(box(4, 4, 76, 20), box(40, 4, 76, 20), standing_m=None,
                           ground=False)
    assert grid["surveyed_surface_kept_m2"] == 0.0


def test_the_build_reports_which_evidence_handed_each_square_metre_back():
    """One total hides which evidence did the work, and the two reasons overlap -- a
    photographed-open building with no lidar roof is in both -- so the build has to report
    the candidate area and each reason rather than let a docstring carry stale figures."""
    walk, bld = box(4, 4, 76, 20), box(40, 4, 76, 30)
    shut = _with_buildings(walk, bld, standing_m=9.0)["surveyed_surface_m2"]
    open_ = _with_buildings(walk, bld, standing_m=9.0, open_corridors=[bld])["surveyed_surface_m2"]
    # the same survey is under the same footprint either way; only the reasons differ
    assert shut["surveyed_under_a_footprint"] == open_["surveyed_under_a_footprint"] > 0
    assert shut["no_building_standing"] == open_["no_building_standing"] == 0.0
    assert open_["photographed_open"] > 0 == shut["photographed_open"]
    # neither reason can hand back more than UH actually surveyed under the footprint
    for split in (shut, open_):
        for reason in ("no_building_standing", "photographed_open"):
            assert split[reason] <= split["surveyed_under_a_footprint"]


def test_the_grid_says_cell_by_cell_which_evidence_handed_one_back():
    """A total is not enough to read a disagreement with. The 3D world opens a ground floor
    photographed open only one structural bay in from the walls a photograph read -- a named
    assumption -- while the raster hands back every cell UH surveyed under the footprint, so
    a wall drawn where the raster has walkway is usually that assumption and not a fault.
    `handed_back` is what lets the audit say so instead of leaving it to be argued about."""
    walk, bld = box(4, 4, 76, 20), box(40, 4, 76, 30)
    shut = _with_buildings(walk, bld, standing_m=9.0)
    open_ = _with_buildings(walk, bld, standing_m=9.0, open_corridors=[bld])
    assert not shut["handed_back"].any(), "nothing handed back, nothing to mark"
    assert set(np.unique(open_["handed_back"])) == {0, 2}          # 2 = photographed open
    handed = open_["handed_back"] == 2
    assert (open_["cls"][handed] == open_["names"].index("walkway")).all()
    assert (open_["level"][handed] == CODE[TRAVERSABLE]).all()
    assert handed.sum() * 0.25 == pytest.approx(open_["surveyed_surface_kept_m2"], abs=0.5)

    # nothing standing on it reads 1, and a cell both reasons reach reads 3
    both = _with_buildings(box(4, 4, 76, 20), box(40, 4, 76, 20), standing_m=None,
                           open_corridors=[box(40, 4, 76, 20)])
    assert set(np.unique(both["handed_back"])) == {0, 3}


def test_a_cell_can_be_handed_back_by_both_reasons_at_once():
    """A building whose photograph says `corridors: open` and which the lidar finds nothing
    standing on is counted under both reasons, so their sum overshoots the area kept."""
    walk, bld = box(4, 4, 76, 20), box(40, 4, 76, 20)
    grid = _with_buildings(walk, bld, standing_m=None, open_corridors=[bld])
    split = grid["surveyed_surface_m2"]
    both = split["no_building_standing"] + split["photographed_open"]
    assert both > grid["surveyed_surface_kept_m2"] == split["no_building_standing"] > 0


def test_the_build_measures_the_grade_it_reads_on_ground_that_is_built_flat():
    """15 % of UH's walkway reads steeper than the rover's limit. Whether that is the campus
    or the lidar cannot be argued from the number itself, so the build reads the same grade
    on ground that is built flat -- a tennis or basketball court, flat to about 1 % -- and
    prints it as the floor under every other grade figure. On the campus it is 0.6 % median
    and 1.2 % of cells over the limit, against 3.0 % and 14.5 % on the walkway."""
    flat = ground(slope_x=0.0, bbox=(0, 0, 40, 40))
    features = [(box(0, 0, 40, 40), "walkway", None), (box(4, 4, 20, 20), "sports_court", None)]
    grid = build_traversability(features, flat, (0, 0, 40, 40), res=0.5)
    control = grid["grade_on_flat_ground"]
    assert control["on"] == "sports_court"
    assert control["m2"] == pytest.approx(256.0, rel=0.1)   # 16 m square, to a cell
    assert control["median_grade"] == pytest.approx(0.0, abs=0.001)
    assert control["over_free_slope"] == 0.0

    # on ground that really does fall, the control says so rather than reading zero
    tilted = build_traversability(features, ground(slope_x=0.2, bbox=(0, 0, 40, 40)),
                                 (0, 0, 40, 40), res=0.5)
    assert tilted["grade_on_flat_ground"]["over_free_slope"] == 1.0

    # and nothing surveyed as built-flat ground: no control to print rather than a made-up one
    bare = build_traversability([(box(0, 0, 40, 40), "walkway", None)], flat, (0, 0, 40, 40),
                                res=0.5)
    assert bare["grade_on_flat_ground"] is None


def test_a_segment_is_walked_cell_by_cell_without_skipping_one():
    """The grid walk under a thin barrier: every cell a segment passes through, in order,
    each sharing an edge with the next. A diagonal that jumped a corner would leave a hole
    in a curb."""
    from campus_rover.traversal import _cells_on

    assert _cells_on(0.5, 0.5, 0.5, 0.5) == [(0, 0)]                 # a point
    assert _cells_on(0.5, 0.5, 3.5, 0.5) == [(0, 0), (1, 0), (2, 0), (3, 0)]
    for a, b in [((0.1, 0.1), (7.9, 4.3)), ((7.9, 4.3), (0.1, 0.1)), ((2.5, 9.5), (9.5, 2.5)),
                 ((0.0, 0.0), (5.0, 5.0)), ((1.2, 8.7), (8.7, 1.2))]:
        cells = _cells_on(*a, *b)
        assert cells[0] == (math.floor(a[0]), math.floor(a[1]))
        assert cells[-1] == (math.floor(b[0]), math.floor(b[1]))
        for (i, j), (k, m) in zip(cells[:-1], cells[1:], strict=True):
            assert abs(i - k) + abs(j - m) == 1, f"{a}->{b} jumped from {(i, j)} to {(k, m)}"


def test_a_curb_narrower_than_a_cell_is_still_drawn_as_one_unbroken_line():
    """The reason the thin classes are drawn by the cells they touch. Asked which cells a
    0.15 m curb covers the centre of, a grid answers with a dashed line, and a route can be
    planned straight through a dash. On this campus that was 1,552 breaks at 0.5 m cells."""
    from scipy import ndimage

    rasters = ground(bbox=(0, 0, 40, 40))
    for x1, y1 in [(40.0, 20.15), (40.0, 32.0), (28.0, 40.0)]:      # along, and two diagonals
        curb = LineString([(0, 20), (x1, y1)]).buffer(0.075, cap_style=2)
        features = [(box(0, 0, 40, 40), "walkway", None), (curb, "curb", None)]
        grid = build_traversability(features, rasters, (0, 0, 40, 40), res=0.5)
        thin = grid["thin_barrier_m2"]
        assert thin["broken"] == 0 and thin["vanished"] == 0, thin
        assert thin["whole"] == thin["pieces"] >= 1, thin
        # and the line really does separate the walkway: no 4-connected way round it
        _, parts = ndimage.label(grid["level"] != CODE[BLOCKED])
        assert parts == 2, f"a curb from (0, 20) to {(x1, y1)} left {parts} piece(s), not 2"


def test_a_cell_a_barrier_only_clips_is_named_with_the_surface_under_it():
    """A 0.15 m curb across a 0.5 m cell blocks the cell, because the rover cannot cross the
    curb, but four fifths of that cell is the walkway it crosses. The grid says which cells
    those are and what is under them, so the audit can tell this apart from the camera and
    the planner really disagreeing."""
    rasters = ground(bbox=(0, 0, 40, 40))
    features = [(box(0, 0, 40, 40), "walkway", None), (box(0, 20.1, 40, 20.25), "curb", None)]
    grid = build_traversability(features, rasters, (0, 0, 40, 40), res=0.5)
    clipped, under = grid["clipped"], grid["clipped_under"]
    names = grid["names"]
    assert clipped.any(), "a curb inside one row of cells clips them"
    assert {names[c] for c in np.unique(under[clipped])} == {"walkway"}
    # every clipped cell is a barrier cell, and the row it is in is the row the curb is in
    assert {names[c] for c in np.unique(grid["cls"][clipped])} == {"curb"}
    assert set(np.unique(np.nonzero(clipped)[0])) == {40}            # y 20.0-20.5 at 0.5 m
    assert grid["thin_barrier_m2"]["only_clipped"] == pytest.approx(float(clipped.sum()) * 0.25)


def test_the_build_says_how_much_wider_its_thin_barriers_are_than_the_survey():
    """A curb UH surveys at 0.15 m cannot be stamped narrower than a cell. That is the
    safe direction, but it is an error and the build reports it rather than hiding it."""
    from campus_rover.traversal import build_traversability

    rasters = ground(bbox=(0, 0, 40, 40))
    # 40 m of curb, 0.2 m wide, across a lawn: 8 m2 surveyed
    features = [(box(0, 0, 40, 40), "grass", None), (box(0, 20, 40, 20.2), "curb", None)]
    grid = build_traversability(features, rasters, (0, 0, 40, 40), res=0.5)
    thin = grid["thin_barrier_m2"]
    assert thin["surveyed"] == pytest.approx(8.0, abs=0.5)
    assert thin["stamped"] >= 15.0, thin           # at least one whole row of cells
    assert thin["wider_by"] >= 2.0
    assert thin["res_m"] == 0.5

    finer = build_traversability(features, rasters, (0, 0, 40, 40), res=0.25)
    assert finer["thin_barrier_m2"]["wider_by"] < thin["wider_by"], "a finer grid is closer"

    # nothing thin surveyed: nothing to report
    plain = build_traversability([(box(0, 0, 40, 40), "grass", None)], rasters,
                                 (0, 0, 40, 40), res=0.5)
    assert plain["thin_barrier_m2"]["wider_by"] is None
