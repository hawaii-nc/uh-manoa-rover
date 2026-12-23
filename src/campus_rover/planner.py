"""Time-dependent, crowd-aware route planner.

cost(edge, t) = length * ( w_distance
                         + w_crowd      * density(edge, t)
                         + w_complexity * complexity
                         + w_slope      * (slope / max_slope)^2 )

Stairs, closed edges and edges steeper than max_slope are impassable.
Crowd density is read at the time the rover *reaches* each edge, so a route
that passes the mall right at a class change pays for it. The rover also
slows in crowds, which shifts later arrival times.

Search: Dijkstra over cost, carrying arrival time with each label. With
time-dependent costs this is a heuristic (it doesn't consider waiting), but
it's exact when costs don't change during the trip, and it works well for
walk-length trips where conditions change over minutes.
"""

from __future__ import annotations

import heapq
import itertools
import math
from dataclasses import dataclass, field

import numpy as np

from .crowd import CrowdModel
from .graph import CampusGraph
from .schedule import WeekTime
from .site import PlannerParams

CROWD_AWARE = "crowd_aware"
SHORTEST = "shortest"


# Following a drawn line: a hand-drawn stroke is a few metres off the path it means, so being
# within ON_LINE_M of it costs little and being far off costs a lot, up to MAX_STRAY times.
ON_LINE_M = 4.0
MAX_STRAY = 40.0
JOIN_M = 30.0           # how far from its drawn end an alternate may meet the route it leaves
REACH = 4.0             # what a metre between the drawn end and the path's end counts for
STRAY_M = 10.0          # further than this from any path, the drawing and the survey disagree


class NoRouteError(RuntimeError):
    pass


@dataclass
class Leg:
    u: str
    v: str
    name: str | None
    zone: str | None
    kind: str
    length: float
    density: float
    enter: WeekTime
    duration_s: float
    cost: float


@dataclass
class Plan:
    mode: str
    depart: WeekTime
    waypoints: list[str]
    nodes: list[str] = field(default_factory=list)
    legs: list[Leg] = field(default_factory=list)

    @property
    def distance_m(self) -> float:
        return sum(leg.length for leg in self.legs)

    @property
    def duration_s(self) -> float:
        return sum(leg.duration_s for leg in self.legs)

    @property
    def arrive(self) -> WeekTime:
        return self.depart.plus_seconds(self.duration_s)

    @property
    def cost(self) -> float:
        return sum(leg.cost for leg in self.legs)

    @property
    def crowd_exposure(self) -> float:
        """Approximate number of people passed: sum of density * length / 100."""
        return sum(leg.density * leg.length / 100.0 for leg in self.legs)

    @property
    def peak_density(self) -> float:
        return max((leg.density for leg in self.legs), default=0.0)

    def edge_set(self) -> set[frozenset[str]]:
        return {frozenset((leg.u, leg.v)) for leg in self.legs}

    def segments(self) -> list[tuple[str, float, float]]:
        """Consecutive legs grouped by name: (name, total length, max density)."""
        out: list[tuple[str, float, float]] = []
        for leg in self.legs:
            name = leg.name or leg.zone or f"{leg.u}-{leg.v}"
            if out and out[-1][0] == name:
                prev = out[-1]
                out[-1] = (name, prev[1] + leg.length, max(prev[2], leg.density))
            else:
                out.append((name, leg.length, leg.density))
        return out


class RoutePlanner:
    def __init__(self, graph: CampusGraph, crowd: CrowdModel, params: PlannerParams) -> None:
        self.graph = graph
        self.crowd = crowd
        self.params = params
        self.guide = None               # a drawn line the search is kept close to
        self._stray: dict = {}

    @classmethod
    def from_site(cls, site) -> RoutePlanner:
        graph = site.load_graph()
        return cls(graph, CrowdModel.from_site(site, graph), site.planner)

    # ---- drawn routes ---------------------------------------------------------

    def along(self, lines) -> RoutePlanner:
        """This planner, kept close to `lines` (one or more drawn polylines): a metre of path
        costs more the further it is from them. With a route and its alternates given
        together, either way round is as good and the crowd decides."""
        from shapely.geometry import MultiLineString

        out = RoutePlanner(self.graph, self.crowd, self.params)
        out.guide = MultiLineString([list(line) for line in lines])
        return out

    def stray(self, u: str, v: str) -> float:
        """What a metre of this path costs for being off the drawn line (1 = on it)."""
        if self.guide is None:
            return 1.0
        key = (u, v) if u < v else (v, u)
        if key not in self._stray:
            from shapely.geometry import Point

            (ax, ay), (bx, by) = self.graph.xy(u), self.graph.xy(v)
            d = sum(self.guide.distance(Point(ax + t * (bx - ax), ay + t * (by - ay)))
                    for t in (0.0, 0.5, 1.0)) / 3
            self._stray[key] = min(1.0 + (d / ON_LINE_M) ** 2, MAX_STRAY)
        return self._stray[key]

    def ends(self, point, within_m: float = 20.0) -> list[str]:
        """The path nodes a drawn line's end can mean: those close by, or the closest one."""
        g = self.graph.g
        d = {n: math.dist(point, self.graph.xy(n)) for n in g}
        nearest = min(d, key=d.get)
        return [n for n in g if d[n] <= max(within_m, d[nearest] + 0.01)]

    def follow(self, line, start=None, stop=None, penalty_m: float = 1000.0) -> dict:
        """The surveyed walkway nearest to a drawn line, end to end.

        The line says where somebody wants the rover; a hand-drawn stroke wanders over a lawn
        or a car lane, so what comes back is path, crossings and ramps only. Like `blockers`
        (same keys), plus `strays`: the stretches of the *drawn line* with no path within
        `STRAY_M` of them, each `{from, to, length_m, off_m}`, so a place where the walkway and
        the drawing disagree is said and not hidden. `start` and `stop` are the nodes it may
        set off from and end at (the end of the leg before, the route this is an alternate
        of); without them, those near the ends of the line. `penalty_m` is what one impassable
        edge is worth going round for: 25 m of path far from the line, or 100 m close to it."""
        from shapely.geometry import LineString, Point

        guided = self.along([line])
        starts = list(start or guided.ends(line[0]))
        stops = list(stop or guided.ends(line[-1]))
        info = guided.blockers(starts, stops, penalty_m,
                               reach=({n: REACH * math.dist(line[0], self.graph.xy(n))
                                       for n in starts},
                                      {n: REACH * math.dist(line[-1], self.graph.xy(n))
                                       for n in stops}))
        path = [self.graph.xy(n) for n in info["path"]]
        way = LineString(path) if len(path) > 1 else Point(path[0])
        drawn, strays, run = LineString(line), [], None
        steps = max(1, int(drawn.length / 2.0))
        for i in range(steps + 1):
            p = drawn.interpolate(drawn.length * i / steps)
            off = way.distance(p)
            if off > STRAY_M:
                run = run or {"from": (p.x, p.y), "off_m": 0.0, "length_m": 0.0}
                run.update(to=(p.x, p.y), off_m=max(run["off_m"], off),
                           length_m=run["length_m"] + drawn.length / steps)
            elif run:
                strays.append(run)
                run = None
        info["strays"] = [*strays, *([run] if run else [])]
        return info

    # ---- edge model ----------------------------------------------------------

    def passable(self, data: dict) -> bool:
        if data["closed"]:
            return False
        if data["kind"] == "stairs" and not self.params.allow_stairs:
            return False
        if self._too_narrow(data) or self._no_curb_cut(data) or self._unverified(data):
            return False
        if self._walled_in(data):
            return False
        return abs(data["slope"]) <= self.params.max_slope

    def _too_narrow(self, data: dict) -> bool:
        width = data.get("width")
        return bool(self.params.min_width_m and width is not None
                    and width < self.params.min_width_m)

    def _unverified(self, data: dict) -> bool:
        """A crossing only the geometry suggests: not used unless the planner is told to."""
        return bool(data["kind"] == "crosswalk" and data.get("tier") == "candidate"
                    and not self.params.allow_candidate_crossings)

    def _no_curb_cut(self, data: dict) -> bool:
        return bool(self.params.require_curb_cut and data["kind"] == "crosswalk"
                    and data.get("curb_cut") is False)

    def _walled_in(self, data: dict) -> bool:
        """Under a building whose own photograph shows a walled ground floor.

        UH's land-cover survey draws walking surface under a good deal of the campus --
        breezeways, arcades, ground floors standing on piers -- and it is right that the
        pavement is there. Whether the rover can get through is a separate question that only
        a photograph of the ground floor answers, and `corridors: enclosed` is a photograph
        answering "no". Only that answer is refused: a stretch under a building nobody has
        photographed records `passage: unknown` and stays usable, because this project does
        not read an absence of evidence as a no.
        """
        return bool(data.get("passage") == "enclosed"
                    and not self.params.allow_enclosed_passages)

    def why_impassable(self, data: dict) -> str | None:
        if data["closed"]:
            return f"closed ({data['closed_reason']})"
        if data["kind"] == "stairs" and not self.params.allow_stairs:
            return "stairs"
        if self._unverified(data):
            return "unverified crossing"
        if self._too_narrow(data):
            return f"too narrow ({data['width']:.1f} m < {self.params.min_width_m:.1f} m)"
        if self._no_curb_cut(data):
            return "no curb cut"
        if self._walled_in(data):
            where = data.get("passage_building")
            return "no way through" + (f" ({where})" if where else "")
        if abs(data["slope"]) > self.params.max_slope:
            return f"too steep ({abs(data['slope']):.0%} > {self.params.max_slope:.1%})"
        return None

    def evaluate(self, u: str, v: str, t: WeekTime, mode: str = CROWD_AWARE) -> Leg:
        data = self.graph.g.edges[u, v]
        p = self.params
        density = self.crowd.density(u, v, t)
        speed = p.speed_mps / (1.0 + density / p.crowd_halfspeed_density)
        length = data["length"]
        if mode == SHORTEST:
            cost = length
        else:
            slope_term = (abs(data["slope"]) / p.max_slope) ** 2 if p.max_slope > 0 else 0.0
            cost = length * (
                p.w_distance
                + p.w_crowd * density
                + p.w_complexity * data["complexity"]
                + p.w_slope * slope_term
            )
        cost *= self.stray(u, v)
        return Leg(
            u=u,
            v=v,
            name=data.get("name"),
            zone=data.get("zone"),
            kind=data["kind"],
            length=length,
            density=density,
            enter=t,
            duration_s=length / speed,
            cost=cost,
        )

    # ---- diagnosis ------------------------------------------------------------

    def access_nodes(self, polygon, within_m: float = 4.0) -> list[str]:
        """Path nodes within `within_m` of a building footprint: anywhere along its walls a
        rover could pull up. A building is reached when any of them is."""
        from shapely.geometry import Point

        return [n for n in self.graph.g
                if polygon.distance(Point(*self.graph.xy(n))) <= within_m]

    def blockers(self, src, dst, penalty_m: float = 500.0, reach=None) -> dict:
        """The route that crosses the least impassable ground, and every stretch of it that
        a rover cannot use. Used to say *why* there is no route, and where to look.

        Returns {"length_m", "path", "stretches": [{reason, kind, from, to, length_m,
        max_grade}]} with consecutive blocked edges of one reason merged. `reach` is what it
        costs to start and stop at each node, `({node: m}, {node: m})`; nothing by default."""
        g = self.graph.g
        srcs = [src] if isinstance(src, str) else list(src)
        dsts = [dst] if isinstance(dst, str) else list(dst)
        if not srcs or not dsts or any(n not in g for n in srcs + dsts):
            raise NoRouteError(f"unknown node in {src!r} or {dst!r}")
        import networkx as nx

        weights = nx.Graph()
        for u, v, d in g.edges(data=True):
            weights.add_edge(u, v, w=d["length"] * self.stray(u, v)
                             + (0.0 if self.passable(d) else penalty_m))
        for n in srcs:                  # a set of start or end nodes: join each to a virtual one
            weights.add_edge("__src", n, w=reach[0][n] if reach else 0.0)
        for n in dsts:
            weights.add_edge(n, "__dst", w=reach[1][n] if reach else 0.0)
        src, dst = srcs[0], dsts[0]
        try:
            path = nx.shortest_path(weights, "__src", "__dst", weight="w")[1:-1]
        except nx.NetworkXNoPath as e:
            gap = self.closest_approach(src, dst)
            raise NoRouteError(
                f"{src!r} and {dst!r} are in different pieces of the map; the two pieces come "
                f"within {gap['distance_m']:.1f} m of each other, at ({gap['a'][0]:.0f}, "
                f"{gap['a'][1]:.0f}) and ({gap['b'][0]:.0f}, {gap['b'][1]:.0f})") from e
        stretches, length = [], 0.0
        for u, v in itertools.pairwise(path):
            d = g.edges[u, v]
            length += d["length"]
            reason = self.why_impassable(d)
            if reason is None:
                continue
            kind = reason.split(" (")[0]
            end = self.graph.xy(v)
            if stretches and stretches[-1]["reason"] == kind and stretches[-1]["_last"] == u:
                last = stretches[-1]
                last.update(to=end, _last=v, length_m=last["length_m"] + d["length"],
                            max_grade=max(last["max_grade"], abs(d["slope"])))
            else:
                stretches.append({"reason": kind, "kind": d["kind"], "from": self.graph.xy(u),
                                  "to": end, "_last": v, "length_m": d["length"],
                                  "max_grade": abs(d["slope"])})
        for st in stretches:
            st.pop("_last", None)
        return {"length_m": length, "path": path, "stretches": stretches}

    def connecting_options(self, srcs, dsts) -> list[dict]:
        """Single links that would join the passable pieces holding `srcs` and `dsts`: the
        impassable edges whose only fault is that the crossing is unverified. Each is a place
        to check on the ground. Sorted by how much evidence backs it, then by length."""
        import networkx as nx

        g = self.graph.g
        usable = nx.Graph()
        usable.add_nodes_from(g)
        usable.add_edges_from((u, v) for u, v, d in g.edges(data=True) if self.passable(d))
        side_a = set().union(*(nx.node_connected_component(usable, n) for n in srcs))
        side_b = set().union(*(nx.node_connected_component(usable, n) for n in dsts))
        if side_a & side_b:
            return []
        out = []
        for u, v, d in g.edges(data=True):
            if self.why_impassable(d) != "unverified crossing":
                continue
            if (u in side_a and v in side_b) or (v in side_a and u in side_b):
                evidence = [e for e in (d.get("evidence") or "").split(", ") if e]
                out.append({"from": self.graph.xy(u), "to": self.graph.xy(v),
                            "length_m": d["length"], "road": d.get("road"),
                            "evidence": evidence, "curb_cut": d.get("curb_cut"),
                            "steps_m": d.get("curb_steps_m")})
        return sorted(out, key=lambda o: (-len(o["evidence"]), o["length_m"]))

    def closest_approach(self, src: str, dst: str) -> dict:
        """Where the map pieces holding two nodes come closest, ignoring edge passability."""
        import networkx as nx

        g = self.graph.g
        piece = {n: i for i, c in enumerate(nx.connected_components(g)) for n in c}
        a_nodes = [n for n in g if piece[n] == piece[src]]
        b_nodes = [n for n in g if piece[n] == piece[dst]]
        a = np.array([self.graph.xy(n) for n in a_nodes])
        b = np.array([self.graph.xy(n) for n in b_nodes])
        best = (float("inf"), None, None)
        for p in a:
            d = np.hypot(b[:, 0] - p[0], b[:, 1] - p[1])
            j = int(d.argmin())
            if d[j] < best[0]:
                best = (float(d[j]), tuple(p), tuple(b[j]))
        return {"distance_m": best[0], "a": best[1], "b": best[2]}

    def _no_route_message(self, src: str, dst: str) -> str:
        message = f"no passable route from {src!r} to {dst!r}"
        try:
            info = self.blockers(src, dst)
        except NoRouteError as e:
            return f"{message}: {e}"
        parts = [f"{s['reason']} at ({s['from'][0]:.0f}, {s['from'][1]:.0f}), "
                 f"{s['length_m']:.0f} m" for s in info["stretches"][:4]]
        more = len(info["stretches"]) - 4
        return (f"{message}. The least-blocked route is {info['length_m']:.0f} m and crosses "
                f"{len(info['stretches'])} impassable stretch(es): " + "; ".join(parts)
                + (f"; and {more} more" if more > 0 else ""))

    # ---- search --------------------------------------------------------------

    def plan(self, waypoints: list[str], depart: WeekTime, mode: str = CROWD_AWARE) -> Plan:
        """Plan through landmark-node waypoints, in order."""
        if len(waypoints) < 2:
            raise ValueError("need at least two waypoints")
        plan = Plan(mode=mode, depart=depart, waypoints=list(waypoints), nodes=[waypoints[0]])
        t = depart
        for src, dst in itertools.pairwise(waypoints):
            legs = self._search(src, dst, t, mode)
            for leg in legs:
                plan.legs.append(leg)
                plan.nodes.append(leg.v)
                t = t.plus_seconds(leg.duration_s)
        return plan

    def _search(self, src: str, dst: str, t0: WeekTime, mode: str) -> list[Leg]:
        g = self.graph.g
        for n in (src, dst):
            if n not in g:
                raise NoRouteError(f"unknown node {n!r}")
        if src == dst:
            return []
        best = {src: 0.0}
        back: dict[str, Leg] = {}
        tie = itertools.count()
        heap = [(0.0, next(tie), src, t0)]
        while heap:
            cost, _, node, t = heapq.heappop(heap)
            if node == dst:
                break
            if cost > best.get(node, float("inf")):
                continue
            for nbr in g.neighbors(node):
                if not self.passable(g.edges[node, nbr]):
                    continue
                leg = self.evaluate(node, nbr, t, mode)
                new_cost = cost + leg.cost
                if new_cost < best.get(nbr, float("inf")):
                    best[nbr] = new_cost
                    back[nbr] = leg
                    heapq.heappush(heap, (new_cost, next(tie), nbr, t.plus_seconds(leg.duration_s)))
        if dst not in back:
            raise NoRouteError(self._no_route_message(src, dst))
        legs = []
        node = dst
        while node != src:
            leg = back[node]
            legs.append(leg)
            node = leg.u
        return legs[::-1]


# ---- explanation ---------------------------------------------------------------


@dataclass
class Comparison:
    chosen: Plan
    baseline: Plan
    reasons: list[str]

    @property
    def same_route(self) -> bool:
        return self.chosen.nodes == self.baseline.nodes


def compare(planner: RoutePlanner, waypoints: list[str], depart: WeekTime) -> Comparison:
    """Crowd-aware plan vs. the shortest passable path, with plain-language reasons."""
    chosen = planner.plan(waypoints, depart, CROWD_AWARE)
    baseline = planner.plan(waypoints, depart, SHORTEST)
    # Re-score the baseline with crowd-aware costs so totals are comparable.
    baseline = _rescore(planner, baseline)
    reasons = []
    if chosen.nodes != baseline.nodes:
        avoided = [
            leg for leg in baseline.legs if frozenset((leg.u, leg.v)) not in chosen.edge_set()
        ]
        worst = max(avoided, key=lambda leg: leg.density, default=None)
        if worst is not None and worst.density > 0:
            where = worst.name or worst.zone or f"{worst.u}-{worst.v}"
            reasons.append(
                f"Avoids {where}: about {worst.density:.0f} people/100 m expected at {worst.enter}."
            )
        extra_m = chosen.distance_m - baseline.distance_m
        extra_s = chosen.duration_s - baseline.duration_s
        if extra_s >= 0:
            timing = f"{extra_s / 60:.1f} min slower"
        else:
            timing = f"{-extra_s / 60:.1f} min faster, since the rover slows down in crowds"
        reasons.append(f"Detour: {extra_m:+.0f} m and {timing}, vs. the shortest passable path.")
        if baseline.crowd_exposure > 0:
            cut = 1 - chosen.crowd_exposure / baseline.crowd_exposure
            reasons.append(
                f"Crowd exposure: {chosen.crowd_exposure:.0f} vs. {baseline.crowd_exposure:.0f}"
                f" people passed ({cut:.0%} fewer)."
            )
    else:
        reasons.append("Shortest passable path is also the best: no crowd worth avoiding.")
    return Comparison(chosen, baseline, reasons)


def _rescore(planner: RoutePlanner, plan: Plan) -> Plan:
    out = Plan(mode=plan.mode, depart=plan.depart, waypoints=plan.waypoints, nodes=[plan.nodes[0]])
    t = plan.depart
    for leg in plan.legs:
        new = planner.evaluate(leg.u, leg.v, t, CROWD_AWARE)
        out.legs.append(new)
        out.nodes.append(new.v)
        t = t.plus_seconds(new.duration_s)
    return out


def landmark_goals(site, planner: RoutePlanner, within_m: float = 4.0) -> dict[str, list[str]]:
    """Landmark key -> the path nodes that count as arriving there: every node within
    `within_m` of its building's footprint, or its single landmark node when it has none."""
    from .world import building_polygon

    model = site.load_model()
    out = {}
    for key, node in site.landmark_nodes(planner.graph).items():
        spec = site.landmarks[key]
        building = model.find_building(spec["building"]) if "building" in spec else None
        near = planner.access_nodes(building_polygon(building), within_m) if building else []
        out[key] = near or [node]
    return out


def route_legs(site, planner: RoutePlanner, route, goals: dict | None = None) -> list[dict]:
    """A route's legs, each `{id, ends, label, srcs, dsts, info, error}`: `info` is what
    `blockers` or, for a leg somebody drew, `follow` says; `error` says why there is none."""
    if goals is None and not route.follow:
        goals = landmark_goals(site, planner)
    stops = list(itertools.pairwise(route.waypoints))
    # A dashed way round leaves its route and comes back to it; a branch only leaves it.
    parent = site.routes.get(route.alternate_of or route.branch_of or "")
    on = {n for leg in route_legs(site, planner, parent, goals) if leg["info"]
          for n in leg["info"]["path"]} if parent else set()

    def joins(point):
        return [n for n in on if math.dist(point, planner.graph.xy(n)) <= JOIN_M]

    out, start = [], joins(route.follow[0][0]) if parent and route.follow else None
    for i in range(max(len(stops), len(route.follow))):
        a, b = stops[i] if stops else (None, None)
        line = route.follow[i] if route.follow else None
        leg = {"id": f"{a}>{b}" if line is None else f"{route.key}:{i}",
               "ends": [a, b] if stops else [route.key, route.key],
               "label": f"{site.landmark_label(a)} → {site.landmark_label(b)}" if stops
               else route.label, "srcs": [], "dsts": [], "info": None, "error": None}
        out.append(leg)
        try:
            if line is None:
                leg["srcs"], leg["dsts"] = goals[a], goals[b]
                leg["info"] = planner.blockers(goals[a], goals[b])
                continue
            leg["srcs"], leg["dsts"] = start or planner.ends(line[0]), planner.ends(line[-1])
            leg["info"] = planner.follow(line, start)
            back = joins(line[-1]) if route.alternate_of else []
            if back:                    # back onto the route, unless that takes blocked ground
                joined = planner.follow(line, start, back)
                if len(joined["stretches"]) <= len(leg["info"]["stretches"]):
                    leg["info"] = joined
            path = leg["info"]["path"]
            leg["srcs"], leg["dsts"], start = path[:1], path[-1:], path[-1:]
        except NoRouteError as e:
            leg["error"], start = str(e), None
    return out


def drawn_planner(site, planner: RoutePlanner, route) -> tuple[RoutePlanner, list[str]]:
    """`(planner, nodes)` to plan a drawn route with `plan` or `compare`: kept to the drawn
    line and the alternates of it, stopping where each leg's own path starts and ends."""
    legs = route_legs(site, planner, route)
    for leg in legs:
        if leg["info"] is None:
            raise NoRouteError(leg["error"])
    lines = [*route.follow, *(line for r in site.routes.values()
                              if r.alternate_of == route.key for line in r.follow)]
    return planner.along(lines), [legs[0]["srcs"][0], *(leg["dsts"][0] for leg in legs)]


def smooth_path(points, step_m: float = 1.0, window_m: float = 3.0) -> list[tuple]:
    """The line a rover rides along a path: the network's corners (a skeleton of the pavement,
    so it zigzags by a few decimetres) averaged over `window_m`, a point every `step_m`. Both
    ends stay. A right-angled corner is cut by about half a metre, on pavement 2.5 m wide."""
    pts = [p for i, p in enumerate(points) if not i or math.dist(p, points[i - 1]) > 1e-6]
    if len(pts) < 2:
        return pts
    p = np.asarray(pts, float)
    s = np.concatenate([[0.0], np.cumsum(np.hypot(*np.diff(p, axis=0).T))])
    n = max(1, round(s[-1] / step_m))
    at = np.linspace(0.0, s[-1], n + 1)
    offsets = np.linspace(-0.5, 0.5, 7)
    reach = np.minimum(window_m, 2 * np.minimum(at, s[-1] - at))      # the ends stay put
    t = at[:, None] + reach[:, None] * offsets[None, :]
    return list(zip(np.interp(t, s, p[:, 0]).mean(axis=1).tolist(),
                    np.interp(t, s, p[:, 1]).mean(axis=1).tolist(), strict=True))


# A crossing is worth walking if confirming it shortens a real trip. Two candidate lines
# 3 m apart across the same road are the same walk, so they are reported once: the surveyed
# walkway each side of a road produces a ladder of near-identical crossings and a checklist
# of 868 of them is no use to anybody. 8 m is a judgement, not a measurement -- it is about
# the width of one crossing, so two lines that close together are the same piece of kerb.
SAME_CROSSING_M = 8.0

# Walking a crossing costs the owner a trip across campus, so it has to buy more than a
# couple of metres. 10 m is a judgement about their time, not a measurement; `--min-saves`
# overrides it. Without it, a crossing that cuts a 10.2 m detour to 10.0 m lands on the
# checklist beside the one that cuts 1279 m to 198 m.
WORTH_WALKING_M = 10.0


def crossings_to_walk(planner: RoutePlanner, srcs, dsts, limit: int = 10,
                      cluster_m: float = SAME_CROSSING_M,
                      min_saves_m: float = WORTH_WALKING_M) -> list[dict]:
    """Every unverified crossing that would shorten this trip, and by how much.

    This is not the question `connecting_options` answers. That one names the crossings
    that would *join* two pieces of the map, and returns nothing once the two ends are
    connected at all. They can be connected and still want a crossing: Campus Center and
    the School of Architecture face each other 198 m apart across Campus Rd and are 1279 m
    apart around it, so `connecting_options` is empty and the trip is still six times
    longer than it should be. Nothing in the project was saying that out loud.

    One Dijkstra out from each end over the passable network, then each candidate priced at
    `to_src[u] + its length + to_dst[v]`. That is exact for adding one crossing and costs
    two shortest-path runs instead of one per candidate.

    Each row says what evidence is already there, so the walk has something to check:
    `evidence` is what the data found at the two landings, `curb_cut` is None when nobody
    has established either way. Confirming one means walking it and writing it into
    `sites/<site>/crossings.yaml` -- not setting a flag here.
    """
    import networkx as nx

    g = planner.graph.g
    srcs = [srcs] if isinstance(srcs, str) else list(srcs)
    dsts = [dsts] if isinstance(dsts, str) else list(dsts)
    passable = nx.Graph()
    passable.add_nodes_from(g)
    for u, v, d in g.edges(data=True):
        if planner.passable(d):
            passable.add_edge(u, v, w=d["length"])
    here = [n for n in srcs if n in passable]
    there = [n for n in dsts if n in passable]
    if not here or not there:
        return []
    to_src = nx.multi_source_dijkstra_path_length(passable, here, weight="w")
    to_dst = nx.multi_source_dijkstra_path_length(passable, there, weight="w")
    now = min((to_src[n] for n in there if n in to_src), default=None)

    rows = []
    for u, v, d in g.edges(data=True):
        if planner.why_impassable(d) != "unverified crossing":
            continue
        through = min(to_src.get(u, math.inf) + d["length"] + to_dst.get(v, math.inf),
                      to_src.get(v, math.inf) + d["length"] + to_dst.get(u, math.inf))
        if not math.isfinite(through):
            continue
        if now is not None and now - through < min_saves_m:
            continue                      # the long way round is not meaningfully worse
        a, b = planner.graph.xy(u), planner.graph.xy(v)
        rows.append({"from": a, "to": b,
                     "mid": ((a[0] + b[0]) / 2.0, (a[1] + b[1]) / 2.0),
                     "length_m": round(d["length"], 2),
                     "road": d.get("road"),
                     "evidence": [e for e in (d.get("evidence") or "").split(", ") if e],
                     "curb_cut": d.get("curb_cut"),
                     "route_m": round(through, 1),
                     "detour_m": None if now is None else round(now, 1),
                     "saves_m": None if now is None else round(now - through, 1)})

    # One walk per piece of kerb: keep the best row of each cluster and count the rest.
    rows.sort(key=lambda r: r["route_m"])
    kept: list[dict] = []
    for r in rows:
        for k in kept:
            if k["road"] == r["road"] and math.dist(k["mid"], r["mid"]) <= cluster_m:
                k["also_here"] += 1
                break
        else:
            kept.append({**r, "also_here": 0})
    for k in kept:
        k.pop("mid", None)
    return kept[:limit]
