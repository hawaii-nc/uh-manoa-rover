"""Follow the planned route: how far along it the rover is, and the point to steer for.

The route is the chosen walkway path (`reliability.plan_reliable`) as a polyline of graph nodes
in site coordinates. Each cycle the rover's position is projected onto it, searching only a
little behind and some way ahead of the last position, so a route that doubles back is not
skipped along. The steering goal is the point `lookahead_m` further along the route: steering for
a point ahead rounds corners the way a car-like rover has to.
"""

from __future__ import annotations

import itertools
import math
from dataclasses import dataclass, field

import numpy as np


@dataclass
class RouteFollower:
    nodes: list[str | None]          # graph node per point (None: the rover's own start point)
    xy: np.ndarray                   # (N, 2) site coordinates
    lookahead_m: float = 3.0
    arrive_m: float = 1.5            # this close to the last point is "arrived"
    back_m: float = 2.0              # projection search window behind the last position
    ahead_m: float = 15.0            # ... and ahead of it
    jump_cost: float = 0.5           # metres off the route one metre of jump along it is worth
    #                                  (an out-and-back route lies on itself: keep to the leg
    #                                  the rover is on)
    s: float = 0.0                   # distance along the route
    lateral_m: float = 0.0           # distance from the route at the last update
    seg: int = 0
    _len: np.ndarray = field(default=None, repr=False)
    _cum: np.ndarray = field(default=None, repr=False)

    def __post_init__(self) -> None:
        self.xy = np.asarray(self.xy, float)
        if len(self.xy) < 2:
            raise ValueError("a route needs at least two points")
        self._len = np.linalg.norm(np.diff(self.xy, axis=0), axis=1)
        self._cum = np.concatenate([[0.0], np.cumsum(self._len)])

    @classmethod
    def from_nodes(cls, graph, nodes: list[str], start_xy=None, **kw) -> RouteFollower:
        """A route through graph `nodes`; from `start_xy` first when the rover is not on the
        first node (after a re-plan mid-walkway)."""
        pts = [graph.xy(n) for n in nodes]
        ids: list[str | None] = list(nodes)
        if start_xy is not None and math.dist(start_xy, pts[0]) > 0.5:
            pts.insert(0, tuple(start_xy))
            ids.insert(0, None)
        if len(pts) == 1:                       # already at the goal
            pts.append(pts[0])
            ids.append(ids[0])
        return cls(ids, np.array(pts, float), **kw)

    @property
    def length_m(self) -> float:
        return float(self._cum[-1])

    @property
    def remaining_m(self) -> float:
        return max(self.length_m - self.s, 0.0)

    @property
    def seg_length_m(self) -> float:
        return float(self._len[self.seg])

    def heading(self, i: int = 0) -> float:
        """Direction of segment `i` (radians, site frame)."""
        d = self.xy[i + 1] - self.xy[i]
        return math.atan2(d[1], d[0])

    def update(self, pos) -> float:
        """Project the rover's site position onto the route; returns the distance off it."""
        p = np.asarray(pos, float)
        best = (math.inf, self.s, self.seg)
        best_cost = math.inf
        for i in range(len(self._len)):
            if self._cum[i + 1] < self.s - self.back_m or self._cum[i] > self.s + self.ahead_m:
                continue
            a, d = self.xy[i], self.xy[i + 1] - self.xy[i]
            ln2 = float(d @ d)
            t = 0.0 if ln2 == 0 else float(np.clip((p - a) @ d / ln2, 0.0, 1.0))
            dist = float(np.linalg.norm(a + t * d - p))
            s_i = float(self._cum[i] + t * self._len[i])
            cost = dist + self.jump_cost * max(abs(s_i - self.s) - 2.0, 0.0)
            if cost < best_cost - 1e-9:
                best, best_cost = (dist, s_i, i), cost
        self.lateral_m, self.s, self.seg = best
        return self.lateral_m

    def on_segment(self, pts, seg: int | None = None, lateral_m: float = 3.0) -> np.ndarray:
        """Which points (N, 2, site frame) stand on segment `seg` (default: the current one):
        between its ends and at most `lateral_m` to either side."""
        i = self.seg if seg is None else seg
        p = np.atleast_2d(np.asarray(pts, float))
        a, d = self.xy[i], self.xy[i + 1] - self.xy[i]
        ln = float(np.linalg.norm(d))
        if ln == 0:
            return np.zeros(len(p), bool)
        u = d / ln
        rel = p - a
        along, across = rel @ u, rel @ np.array([-u[1], u[0]])
        return (along >= 0) & (along <= ln) & (np.abs(across) <= lateral_m)

    def point_at(self, s: float) -> np.ndarray:
        s = float(np.clip(s, 0.0, self.length_m))
        i = int(np.clip(np.searchsorted(self._cum, s, side="right") - 1, 0, len(self._len) - 1))
        t = 0.0 if self._len[i] == 0 else (s - self._cum[i]) / self._len[i]
        return self.xy[i] + t * (self.xy[i + 1] - self.xy[i])

    def goal(self) -> np.ndarray:
        return self.point_at(self.s + self.lookahead_m)

    def arrived(self, pos) -> bool:
        return (self.remaining_m <= self.arrive_m
                and math.dist(tuple(np.asarray(pos, float)), tuple(self.xy[-1])) <= self.arrive_m)

    @property
    def edge(self) -> tuple[str, str] | None:
        """The walkway (graph edge) the rover is on, in the direction of travel, or None on the
        stretch from its own start point."""
        u, v = self.nodes[self.seg], self.nodes[self.seg + 1]
        return (u, v) if u is not None and v is not None and u != v else None

    def edges(self) -> list[tuple[str, str]]:
        return [(u, v) for u, v in itertools.pairwise(self.nodes)
                if u is not None and v is not None and u != v]
