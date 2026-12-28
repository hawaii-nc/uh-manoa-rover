"""Where everybody in the crowd is going.

The crowd model says how many people stand on a stretch of path at a given time; `agents`
puts them there. This gives each of them the rest of their walk: back to the door they came
out of and on to the one they are heading for, along the same surveyed network. At time 0
every walker is exactly where the scenario put them, and because a walk starts again when it
ends, the campus stays as busy as the crowd model says.

A track is `{"pts": [[x, y, z], ...], "speed": m/s, "at": metres along at time 0,
"gap": seconds out of sight between two walks}` in site coordinates, and everything drawn
from it (the page, Isaac Sim) follows from the clock alone.

Assumed, because nobody measured it on campus: paces (`PACE`), how far people go
(`REACH_M`), and that people keep to the right.
"""

from __future__ import annotations

import math

import networkx as nx
import numpy as np

from .traversal import BLOCKED, CODE

# Metres a second, mean and spread. Walking: 1.34 +/- 0.26 for adults on foot (Weidmann 1993,
# "Transporttechnik der Fussgaenger", ETH). The others are the easy pace of someone among
# walkers on a campus path, an assumption.
PACE = {"walking": (1.34, 0.18), "cyclist": (3.4, 0.5), "skateboarder": (2.6, 0.4),
        "wheelchair_user": (1.1, 0.15), "cart": (2.4, 0.3)}
SLOWEST = 0.7
REACH_M = 420.0          # how far along the paths from where they are a walk may begin or end
NEAR_M = 45.0            # and no nearer than this, where there is a choice
DOOR_M = 14.0            # a path within this of a mapped door leads to it
STEP_M = 0.8             # spacing of the points a walk is checked and smoothed at
ROUND_M = 1.6            # corners are cut by about this much
KEEP_M = 0.35            # shoulder room to the edge of a path
OFF_STAIRS = ("cyclist", "skateboarder", "wheelchair_user", "cart")
RIDDEN = ("cyclist", "skateboarder", "cart")
GAP_S = (3.0, 14.0)      # between two people through the same door


class Walks:
    """Whole walks over the network, for people who are already somewhere on it.

    `doors`: mapped entrances `(x, y)`. `inside(x, y)`: is this ground drawn? A path that leaves
    it is an end too, where people come from and go to the rest of the campus. `clear(x, y)`:
    may one stand here (no wall, tree or column)? Used for how far off the middle people walk.
    `indoors(x, y)`: is this a hall inside a building? Nobody rides or drives through it."""

    def __init__(self, graph, doors, inside, ground_z, clear=None, indoors=None) -> None:
        self.xy, self.ground_z = graph.xy, lambda x, y: float(ground_z(x, y))
        self.clear = clear or (lambda x, y: True)
        self.g = nx.Graph()
        for u, v, d in graph.g.edges(data=True):
            if d.get("closed") or (d.get("kind") == "crosswalk"
                                   and d.get("tier") == "candidate"):
                continue
            if inside(*graph.xy(u)) and inside(*graph.xy(v)):
                self.g.add_edge(u, v, m=max(math.dist(graph.xy(u), graph.xy(v)), 0.01),
                                kind=d.get("kind"), width=d.get("width") or 2.0)
        self.level = self.g.edge_subgraph(
            [(u, v) for u, v, d in self.g.edges(data=True) if d["kind"] != "stairs"])
        self.outdoors = self.level if indoors is None else self.level.edge_subgraph(
            [(u, v) for u, v in self.level.edges
             if not indoors(*np.mean([self.xy(u), self.xy(v)], axis=0))])
        self.ends: dict = {}                    # node -> the door behind it, or None at the edge
        names = list(self.g)
        at = np.array([graph.xy(n) for n in names]) if names else np.zeros((0, 2))
        for door in doors:
            if not len(at) or not inside(*door):
                continue
            d = np.hypot(*(at - np.array(door)).T)
            k = int(d.argmin())
            if d[k] <= DOOR_M and self._open(at[k], np.array(door)):
                self.ends.setdefault(names[k], tuple(door))
        for n in names:
            if any(not inside(*graph.xy(m)) for m in graph.g.neighbors(n)):
                self.ends.setdefault(n, None)

    def _open(self, a, b) -> bool:
        """Can one walk straight from `a` to a door at `b`? (The last step is the wall itself.)"""
        n = max(int(math.dist(a, b) / 0.5), 1)
        return all(self.clear(*(a + (b - a) * k / n)) for k in range(1, max(n - 2, 1)))

    def _onward(self, start, avoid, rng, g) -> list:
        """The nodes from `start` to a place people go, not back through `avoid`."""
        # Only the edge just walked is barred: a loop round a lawn is a walk, a U-turn is not.
        weight = lambda a, b, d: None if {a, b} == {start, avoid} else d["m"]  # noqa: E731
        dist, path = nx.single_source_dijkstra(g, start, cutoff=REACH_M, weight=weight)
        goals = [n for n in dist if n in self.ends and avoid not in path[n]]
        if goals:
            far = [n for n in goals if dist[n] >= NEAR_M] or goals
            w = np.exp(-np.array([dist[n] for n in far]) / (REACH_M / 2))
            return path[far[int(rng.choice(len(far), p=w / w.sum()))]]
        return path[max(dist, key=lambda n: (avoid not in path[n], dist[n]))]

    def walk(self, u, v, t: float, side: float, who: str, rng) -> dict | None:
        """The walk of someone `t` of the way from `u` to `v`, `side` metres left of the line."""
        g = self.outdoors if who in RIDDEN else self.level if who in OFF_STAIRS else self.g
        if not g.has_edge(u, v):
            return None
        back, on = self._onward(u, v, rng, g), self._onward(v, u, rng, g)
        nodes = back[::-1] + on
        line = [self.xy(n) for n in nodes]
        half = [g.edges[a, b]["width"] / 2 for a, b in zip(nodes, nodes[1:], strict=False)]
        first, last = self.ends.get(nodes[0]), self.ends.get(nodes[-1])
        if first is not None and math.dist(first, line[0]) > 0.3:
            line.insert(0, first)
            half.insert(0, 0.6)
        if last is not None and math.dist(last, line[-1]) > 0.3:
            line.append(last)
            half.append(0.6)
        a, b = self.xy(u), self.xy(v)
        spot = (a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t)
        flat = beside(line, half, side, self.clear)
        pts = np.array(thin([(*p, self.ground_z(*p)) for p in flat]))
        cum = lengths(pts)
        # where along the finished walk they are: the nearest point to where the scenario had them
        lead = math.atan2(b[1] - a[1], b[0] - a[0]) + math.pi / 2
        spot = (spot[0] + side * math.cos(lead), spot[1] + side * math.sin(lead))
        here = nearest_along(pts, cum, spot)
        mean, spread = PACE[who]
        return {"pts": pts, "at": round(here, 2), "gap": round(float(rng.uniform(*GAP_S)), 1),
                "speed": round(float(max(rng.normal(mean, spread), SLOWEST)), 2)}


def round_people(clear, standing, room_m: float = 0.55):
    """`clear`, and nobody of `standing` `(x, y)` within `room_m` either."""
    if not len(standing):
        return clear or (lambda x, y: True)
    from scipy.spatial import cKDTree

    tree = cKDTree(np.asarray(standing, float))
    return lambda x, y: ((clear is None or clear(x, y))
                         and not tree.query_ball_point((x, y), room_m))


def free_ground(grid):
    """`clear(x, y)` off the traversability grid (`campus-rover build-traversal`): nothing blocks
    there. People take steps the rover cannot, so stairs count as free. None without a grid."""
    if grid is None:
        return None
    level, cls = grid["level"], grid["cls"]
    stairs = grid["names"].index("stairs") if "stairs" in grid["names"] else -1
    x0, y0, res = grid["x0"], grid["y0"], grid["res"]

    def clear(x, y) -> bool:
        r, c = int((y - y0) / res), int((x - x0) / res)
        if not (0 <= r < level.shape[0] and 0 <= c < level.shape[1]):
            return True
        return bool(level[r, c] != CODE[BLOCKED] or cls[r, c] == stairs)
    return clear


def lengths(pts) -> np.ndarray:
    """Metres walked at each point."""
    p = np.asarray(pts, float)[:, :2]
    return np.concatenate([[0.0], np.cumsum(np.hypot(*np.diff(p, axis=0).T))])


def nearest_along(pts, cum, spot) -> float:
    """How far along the line its nearest point to `spot` is."""
    p = np.asarray(pts, float)[:, :2]
    a, d = p[:-1], np.diff(p, axis=0)
    t = np.clip(((np.asarray(spot) - a) * d).sum(1) / np.maximum((d ** 2).sum(1), 1e-9), 0, 1)
    k = int(np.hypot(*(a + d * t[:, None] - spot).T).argmin())
    return float(cum[k] + t[k] * (cum[k + 1] - cum[k]))


def beside(line, half, side: float, clear, step: float = STEP_M) -> np.ndarray:
    """The path somebody takes along `line`, `side` metres left of its middle.

    No further off the middle than half the path's width leaves room for, nor where something
    stands; corners rounded the way feet round them."""
    line = np.asarray(line, float)
    keep = np.concatenate([[True], np.hypot(*np.diff(line, axis=0).T) > 0.05])
    half = [h for h, k in zip(half, keep[1:], strict=True) if k]
    line = line[keep]
    if len(line) < 2:
        return np.repeat(line[:1], 2, axis=0)
    cum = lengths(line)
    s = np.linspace(0, cum[-1], max(int(cum[-1] / step) + 1, 2))
    mid = np.column_stack([np.interp(s, cum, line[:, k]) for k in (0, 1)])
    ends = mid[[0, -1]].copy()
    room = np.array(half)[np.clip(np.searchsorted(cum, s, side="right") - 1, 0, len(half) - 1)]
    width = max(int(ROUND_M / step), 1)
    round_ = _smooth(mid, width)
    ok = np.array([clear(*p) for p in round_])
    mid[ok] = round_[ok]
    d = np.gradient(mid, axis=0)
    d /= np.maximum(np.hypot(*d.T), 1e-9)[:, None]
    left = np.column_stack([-d[:, 1], d[:, 0]])
    room = np.maximum(room - KEEP_M, 0)
    want = np.clip(side, -room, room)
    # Where something stands in the way (a column, people talking) they pass it on the side that
    # takes the smallest step, and start round it a few strides before.
    step_aside = np.zeros(len(mid))
    for k in range(1, len(mid) - 1):
        if clear(*(mid[k] + left[k] * want[k])):
            continue
        tries = sorted(np.linspace(-room[k], room[k], 9), key=lambda o: abs(o - want[k]))
        for o in tries:
            if clear(*(mid[k] + left[k] * o)):
                step_aside[k] = o - want[k]
                break
    wide = int(3.0 / step)
    held = np.lib.stride_tricks.sliding_window_view(np.pad(step_aside, wide), 2 * wide + 1)
    most = held[np.arange(len(held)), np.abs(held).argmax(axis=1)]
    off = _smooth((want + most)[:, None], wide)[:, 0]
    out = mid + left * off[:, None]
    out[[0, -1]] = ends
    return out


def _smooth(p: np.ndarray, n: int) -> np.ndarray:
    """Running mean over `n` points either side, ends held."""
    if n < 1 or len(p) < 3:
        return p.copy()
    q = np.concatenate([np.repeat(p[:1], n, 0), p, np.repeat(p[-1:], n, 0)])
    c = np.cumsum(np.concatenate([np.zeros((1, p.shape[1])), q]), axis=0)
    out = (c[2 * n + 1:] - c[:-2 * n - 1]) / (2 * n + 1)
    out[[0, -1]] = p[[0, -1]]
    return out


def thin(pts, tol: float = 0.05) -> list:
    """The same line with the points left out that lie within `tol` of it (height counts)."""
    from shapely.geometry import LineString

    p = np.asarray(pts, float)
    if len(p) < 3:
        return p.tolist()
    # Height goes in as a sideways step so that the end of a ramp is kept as a corner is.
    flat = np.asarray(LineString(p[:, :2]).simplify(tol).coords)
    keep = {tuple(q) for q in flat}
    cum = lengths(p)
    tall = np.asarray(LineString(np.column_stack([cum, p[:, 2]])).simplify(2 * tol).coords)[:, 0]
    marks = set(np.round(tall, 6))
    return [q.tolist() for q, c in zip(p, cum, strict=True)
            if tuple(q[:2]) in keep or round(c, 6) in marks]


def where(track: dict, t: float) -> tuple | None:
    """`(x, y, z, yaw)` at campus time `t`, or None between two walks. What the page does too."""
    pts = np.asarray(track["pts"], float)
    cum = track.get("_cum")
    if cum is None:
        cum = track["_cum"] = lengths(pts)
    trip = cum[-1] / track["speed"] + track["gap"]
    s = ((track["at"] / track["speed"] + t) % trip) * track["speed"]
    if s > cum[-1]:
        return None
    k = int(np.clip(np.searchsorted(cum, s, side="right") - 1, 0, len(pts) - 2))
    f = (s - cum[k]) / max(cum[k + 1] - cum[k], 1e-9)
    p = pts[k] + (pts[k + 1] - pts[k]) * f
    d = pts[k + 1] - pts[k]
    return (*p.tolist(), math.atan2(d[1], d[0]))
