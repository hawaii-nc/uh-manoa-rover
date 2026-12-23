"""Cars that drive the mapped roads: whole drives from one edge of the drawn ground to another.

`plan` turns road segments into tracks: points with time stamps, so where a car is follows from
the clock alone (`living/traffic.js` draws them). Cars keep right, round their corners, slow in
bends and at crossings, and never touch one another or a parked car over a whole loop. `models`
draws the vehicles with their wheels apart from their bodies, from `vehicles.py`'s own geometry.

What nobody measured is a constant below. Roads come with no speed limit and no one-way flag; a
segment that has one (`speed_limit_mph`, `oneway`) is obeyed.
"""

from __future__ import annotations

import json
import math
from collections import Counter
from contextlib import contextmanager
from pathlib import Path

import numpy as np

from . import vehicles
from .assets import Asset, Primitive

DRIVE_CLASSES = ("service", "residential", "tertiary", "secondary", "unclassified")
NOT_DRIVEN = ("parking_aisle", "driveway", "alley")    # through traffic does not use them
CAMPUS_MPH, PUBLIC_MPH = 15.0, 25.0     # assumption: service roads are campus, the rest public
MPH = 0.44704
LANE_M = (1.5, 1.2)           # right of the centreline, as `populate` puts them; 1.2 where tight
CORNER_M = ((5.0, 9.0), (4.0, 7.0), (7.0, 11.0))    # assumed radius of a right and a left turn
CAR_CHECK_M = (5.6, 2.06)     # the largest car drawn: the whole of it stays on the pavement
BUS_M = {"bus": (12.2, 2.6, 3.1), "shuttle": (7.6, 2.4, 2.9)}    # common published sizes
LAT_MS2, ACC_MS2, DEC_MS2 = 1.8, 1.6, 2.0             # assumption: unhurried driving
CROSS_MS = 4.0                # assumption: speed over a crossing
STOP_SHARE = 0.25             # assumption: share of crossings where every car stops
STOP_S = 2.0                  # assumption: how long it stops there
DWELL_S = 20.0                # assumption: a bus at its stop
STOP_REACH_M = 12.0           # a mapped stop this close on the right serves the lane
LOOP_S = 300.0                # the whole traffic repeats after this
SEEK_M = 12.0                 # how far across a centreline the pavement's edges are looked for
WIDEST_M = 13.0               # wider than this and it is a junction or a lot, not a road
SEAM_M = 0.15                 # surveyed pieces of road this close are one
TRIM_M = 12.0                 # how much of a drive's end may be cut where the survey stops short
NUDGE_M = 2.0                 # how far a car may move over to stay on the road or pass a parked one
TABLE_M = 8.0                 # a walkway narrower than this, across a road, is a raised crosswalk
EDGE_M = 3.5                  # a drive starts this far inside the drawn ground: half a car
MIN_DRIVE_M = 60.0
CAMPUS_COST = 2.0             # assumption: a driver avoids campus service roads this much
NEAR_M = 30.0                 # further apart than this two vehicles cannot touch
STEP_S = 0.25                 # how often cars are checked against each other
HEADWAY_S = 0.6               # assumption: the gap a car keeps, in seconds of its speed
N_MODELS = 8


def footprint(x: float, y: float, yaw: float, length: float = 4.8, width: float = 1.9):
    """The ground a car covers, as a polygon (site coordinates)."""
    from shapely.geometry import Polygon

    return Polygon(_corners(np.array([[x, y]]), np.array([yaw]), length, width)[0])


def _corners(xy, yaw, length, width):
    f = np.c_[np.cos(yaw), np.sin(yaw)] * length / 2
    s = np.c_[-np.sin(yaw), np.cos(yaw)] * width / 2
    return np.stack([xy + f + s, xy - f + s, xy - f - s, xy + f - s], axis=1)


def load_stops(site_root: Path) -> list[dict]:
    """UH's mapped bus and shuttle stops, in site coordinates."""
    out = []
    for name, kind in (("thebus_stops", "bus"), ("rainbow_shuttle_stops", "shuttle")):
        path = Path(site_root) / "cache" / "layers" / f"{name}.geojson"
        if path.exists():
            for f in json.loads(path.read_text()).get("features", []):
                x, y = f["geometry"]["coordinates"][:2]
                out.append({"xy": (x, y), "kind": kind})
    return out


def road_surface(features, road_segments):
    """What cars may drive on: the surveyed road, and the walkway where one is carried across it
    (a raised crosswalk). `features` as `world.load_landcover` gives them; None without road.

    UH's survey maps such a table as walkway, which leaves a band-shaped hole in the road. Only
    a gap under `TABLE_M` that a mapped road's centreline runs over counts: kerbs, islands and
    pavements alongside stay out."""
    import shapely
    from shapely.geometry import LineString

    road = [g.buffer(0.05) for g, cls, _ in features if cls.split(":")[0] == "road"]
    if not road:
        return None
    road = shapely.union_all(road)
    walk = shapely.union_all([g.buffer(0.05) for g, cls, _ in features
                              if cls.split(":")[0] == "walkway"])
    lines = shapely.union_all([LineString(s["coords"]) for s in road_segments or []
                               if s.get("class") in DRIVE_CLASSES and len(s["coords"]) > 1])
    shut = road.buffer(TABLE_M / 2, join_style=2).buffer(-TABLE_M / 2, join_style=2)
    gaps = shut.difference(road).intersection(walk)
    tables = [g.buffer(0.05) for g in getattr(gaps, "geoms", [gaps])
              if g.geom_type == "Polygon" and g.intersects(lines)]
    return shapely.union_all([road, *tables])


# ---- the road graph -----------------------------------------------------------------


def _split_at_junctions(lines: list[np.ndarray], snap: float = 0.7):
    """Lines cut wherever another ends on or shares a point with them -> (pieces, nodes)."""
    from shapely.geometry import LineString, Point

    shapes = [LineString(c) for c in lines]
    ends = [(i, c[k]) for i, c in enumerate(lines) for k in (0, -1)]
    lines = [c.copy() for c in lines]
    for i, p in ends:
        for j, shape in enumerate(shapes):
            if i == j or shape.distance(Point(p)) > snap:
                continue
            c = lines[j]
            if np.min(np.hypot(*(c - p).T)) <= snap:
                continue
            cum = _arc(c)
            s = LineString(c).project(Point(p))
            k = int(np.searchsorted(cum, s))
            lines[j] = np.insert(c, k, p, axis=0)
    nodes: list[np.ndarray] = []

    def node(p) -> int:
        for n, q in enumerate(nodes):
            if math.dist(p, q) <= snap:
                return n
        nodes.append(np.asarray(p, float))
        return len(nodes) - 1

    ids = [[node(p) for p in c] for c in lines]
    uses = Counter(n for row in ids for n in set(row))
    pieces = []
    for i, row in enumerate(ids):
        start = 0
        for k in range(1, len(row)):
            if k == len(row) - 1 or uses[row[k]] > 1:
                c = lines[i][start:k + 1].copy()
                c[0], c[-1] = nodes[row[start]], nodes[row[k]]
                if row[start] != row[k] or len(c) > 2:
                    pieces.append((i, c))
                start = k
    return pieces


def _arc(c: np.ndarray) -> np.ndarray:
    return np.r_[0.0, np.cumsum(np.hypot(*np.diff(c, axis=0).T))]


def _one_way(segs: list[dict]) -> list[int]:
    """+1 / -1 / 0 (two-way) per segment: the data's flag, else what the geometry says.

    Assumption: two centrelines of one name running side by side are the two halves of a divided
    road, each driven with the other on its left; a road named Circle goes round anticlockwise."""
    from shapely.geometry import LineString, Point

    shapes = [LineString(s["coords"]) for s in segs]
    out = []
    for i, seg in enumerate(segs):
        flag = seg.get("oneway")
        if flag:
            out.append(-1 if flag in ("backward", -1) else 1)
            continue
        name, way = seg.get("name"), 0
        if name:
            others = [shapes[j] for j, s in enumerate(segs) if j != i and s.get("name") == name]
            side, n = 0, max(3, int(shapes[i].length / 8))
            for k in range(1, n):
                s = shapes[i].length * k / n
                p = np.array(shapes[i].interpolate(s).coords[0])
                d = np.array(shapes[i].interpolate(s + 1).coords[0]) - p
                for other in others:
                    if not 5.0 < other.distance(Point(p)) < 30.0:
                        continue
                    q = np.array(other.interpolate(other.project(Point(p))).coords[0]) - p
                    if abs(q @ d) < 0.3 * np.linalg.norm(q) * np.linalg.norm(d):   # abreast
                        side += 1 if d[0] * q[1] - d[1] * q[0] > 0 else -1
                        break
            if abs(side) > 0.5 * (n - 1):
                way = 1 if side > 0 else -1
            if not way and name.endswith("Circle"):
                every = np.vstack([np.asarray(s["coords"], float) for s in segs
                                   if s.get("name") == name])
                centre = (every.min(axis=0) + every.max(axis=0)) / 2
                c = np.asarray(seg["coords"], float)
                r = np.hypot(*(c - centre).T)
                if r.max() < 40 and r.min() > 0.6 * r.max():
                    a = np.unwrap(np.arctan2(*(c - centre).T[::-1]))
                    way = 1 if a[-1] > a[0] else -1
        out.append(way)
    return out


def _graph(road_segments, area, passable=None):
    """Directed lanes as (edges, entries, exits). An edge: from, to, coords, segment."""
    from shapely.geometry import LineString, Point

    segs = [s for s in road_segments if s.get("class") in DRIVE_CLASSES
            and s.get("subclass") not in NOT_DRIVEN and len(s["coords"]) > 1]
    if not segs:
        return [], [], [], []
    ways = _one_way(segs)
    edges, edge_nodes, nodes = [], set(), []

    def node(p) -> int:
        for n, q in enumerate(nodes):
            if math.dist(p, q) <= 0.3:
                return n
        nodes.append(tuple(p))
        return len(nodes) - 1

    for i, coords in _split_at_junctions([np.asarray(s["coords"], float)[:, :2] for s in segs]):
        line = LineString(coords)
        kept = line.intersection(area)
        for part in getattr(kept, "geoms", [kept]):
            if part.geom_type != "LineString" or part.length < 0.3:
                continue
            c = np.array(part.coords)
            if line.project(Point(c[0])) > line.project(Point(c[-1])):
                c = c[::-1]
            u, v = node(c[0]), node(c[-1])
            for n, p, whole in ((u, c[0], coords[0]), (v, c[-1], coords[-1])):
                if math.dist(p, whole) > 0.05:             # cut off by the edge of the ground
                    edge_nodes.add(n)
            if passable and not passable(c):
                continue                       # the survey has no road there: find another way
            if ways[i] >= 0:
                edges.append((u, v, c, i))
            if ways[i] <= 0:
                edges.append((v, u, c[::-1], i))
    near = Counter(n for u, v in {tuple(sorted(e[:2])) for e in edges} for n in (u, v))
    edge_nodes |= {n for n, k in near.items()
                   if k == 1 and area.exterior.distance(Point(nodes[n])) < 8.0}
    entries = [k for k, e in enumerate(edges) if e[0] in edge_nodes]
    exits = [k for k, e in enumerate(edges) if e[1] in edge_nodes]
    return segs, edges, entries, exits


def _heading(c, at_end: bool) -> float:
    cum = _arc(c)
    s = max(cum[-1] - 6, 0) if at_end else min(6, cum[-1])
    p = np.array([np.interp(s, cum, c[:, 0]), np.interp(s, cum, c[:, 1])])
    d = c[-1] - p if at_end else p - c[0]
    return math.atan2(d[1], d[0])


def _drives(segs, edges, entries, exits, rng) -> list[list[int]]:
    """Runs of edges from an entry to an exit, without turning back."""
    import networkx as nx

    g = nx.DiGraph()
    g.add_nodes_from(range(len(edges)))
    cost = [_arc(e[2])[-1] * (CAMPUS_COST if segs[e[3]]["class"] == "service" else 1.0)
            for e in edges]
    out_of: dict[int, list[int]] = {}
    for k, e in enumerate(edges):
        out_of.setdefault(e[0], []).append(k)
    for a, e in enumerate(edges):
        for b in out_of.get(e[1], []):
            turn = _heading(edges[b][2], False) - _heading(e[2], True)
            if edges[b][1] != e[0] and abs(math.remainder(turn, math.tau)) < math.radians(135):
                g.add_edge(a, b, w=cost[b])
    paths = {a: nx.single_source_dijkstra_path(g, a, weight="w") for a in entries}
    found = [p[b] for p in paths.values() for b in exits if b in p]
    # and some that go out of their way, so that side roads see a car too
    for mid in rng.permutation(len(edges))[:80]:
        heads = [a for a in entries if mid in paths[a]]
        if not heads:
            continue
        on = nx.single_source_dijkstra_path(g, int(mid), weight="w")
        tails = [b for b in exits if b in on]
        if tails:
            a, b = heads[rng.integers(len(heads))], tails[rng.integers(len(tails))]
            found.append(paths[a][int(mid)] + on[b][1:])
    out, seen = [], set()
    for p in found:
        pairs = [tuple(sorted(edges[k][:2])) for k in p]
        long_enough = sum(_arc(edges[k][2])[-1] for k in p) >= MIN_DRIVE_M
        if tuple(p) not in seen and len(set(pairs)) == len(pairs) and long_enough:
            out.append(p)
            seen.add(tuple(p))
    return out


# ---- the line a car takes -----------------------------------------------------------


def _offset(c: np.ndarray, right: float) -> np.ndarray:
    d = np.diff(c, axis=0)
    d /= np.linalg.norm(d, axis=1)[:, None]
    n = np.c_[d[:, 1], -d[:, 0]]
    a, b = np.r_[n[:1], n], np.r_[n, n[-1:]]
    miter = (a + b) / np.maximum(1 + (a * b).sum(axis=1), 0.5)[:, None]
    return c + right * miter


def _turns(c):
    h = np.arctan2(*np.diff(c, axis=0).T[::-1])
    return np.remainder(np.diff(h) + np.pi, 2 * np.pi) - np.pi


def _rounded(c: np.ndarray, right_m: float, left_m: float) -> np.ndarray:
    """Corners as arcs. Points too close to a sharp corner are dropped to make room for one."""
    from shapely.geometry import LineString

    c = np.array(LineString(c).simplify(0.25).coords)
    while len(c) > 2:
        turn = _turns(c)
        sharp = int(np.argmax(np.abs(turn))) + 1
        order = np.argsort(-np.abs(turn))
        for k in order:
            sharp = int(k) + 1
            if abs(turn[k]) < math.radians(20):
                sharp = None
                break
            need = (right_m if turn[k] < 0 else left_m) * math.tan(min(abs(turn[k]), 2.4) / 2)
            close = [j for j in (sharp - 1, sharp + 1) if 0 < j < len(c) - 1
                     and math.dist(c[j], c[sharp]) < need and abs(turn[j - 1]) < abs(turn[k])]
            if close:
                c = np.delete(c, close, axis=0)
                break
        else:
            break
        if sharp is None or not close:
            break
    turn = _turns(c)
    length = np.hypot(*np.diff(c, axis=0).T)
    out = [c[0]]
    for i in range(1, len(c) - 1):
        th = turn[i - 1]
        if abs(th) < 0.03:
            out.append(c[i])
            continue
        r = right_m if th < 0 else left_m
        t = math.tan(min(abs(th), 2.8) / 2)
        cut = min(r * t, length[i - 1] * (1.0 if i == 1 else 0.5),
                  length[i] * (1.0 if i == len(c) - 2 else 0.5))
        r = cut / t
        u = (c[i] - c[i - 1]) / length[i - 1]
        a = c[i] - u * cut
        side = math.copysign(1.0, th)
        centre = a + side * r * np.array([-u[1], u[0]])
        start = math.atan2(*(a - centre)[::-1])
        for k in np.linspace(0, th, max(2, int(abs(th) / 0.1) + 1)):
            out.append(centre + r * np.array([math.cos(start + k), math.sin(start + k)]))
    out.append(c[-1])
    out = np.array(out)
    return out[np.r_[True, np.hypot(*np.diff(out, axis=0).T) > 0.02]]


def _resample(c: np.ndarray, step: float = 1.0):
    cum = _arc(c)
    s = np.linspace(0, cum[-1], max(2, int(math.ceil(cum[-1] / step)) + 1))
    xy = np.c_[np.interp(s, cum, c[:, 0]), np.interp(s, cum, c[:, 1])]
    ahead = np.c_[np.interp(s + 1.5, cum, c[:, 0]), np.interp(s + 1.5, cum, c[:, 1])]
    back = np.c_[np.interp(s - 1.5, cum, c[:, 0]), np.interp(s - 1.5, cum, c[:, 1])]
    d = ahead - back
    return s, xy, np.arctan2(d[:, 1], d[:, 0])


def _outline(length: float, width: float) -> np.ndarray:
    """Points round a footprint, about a metre apart, nose toward +x."""
    x = np.linspace(-length / 2, length / 2, int(math.ceil(length)) + 1)
    y = np.linspace(-width / 2, width / 2, 3)
    return np.array([(a, b) for a in x for b in (y[0], y[-1])]
                    + [(a, 0.0) for a in (x[0], x[-1])])


def _footprints(xy, yaw, round_it):
    c, sn = np.cos(yaw)[:, None], np.sin(yaw)[:, None]
    return (xy[:, :1] + round_it[:, 0] * c - round_it[:, 1] * sn,
            xy[:, 1:] + round_it[:, 0] * sn + round_it[:, 1] * c)


def _clear(xy, yaw, size, pavement, parked):
    """(on the road, clear of parked cars) for a vehicle at each place."""
    import shapely

    on = np.ones(len(xy), bool)
    if pavement is not None:
        on = shapely.contains_xy(pavement, *_footprints(xy, yaw, _outline(*size))).all(axis=1)
    free = np.ones(len(xy), bool)
    if parked is not None:
        free = ~shapely.intersects(parked, shapely.polygons(_corners(xy, yaw, *size)))
    return on, free


def _nudged(xy, yaw, size, pavement, parked):
    """A line moved sideways where the vehicle does not fit it, or None where no move does."""
    on, free = _clear(xy, yaw, size, pavement, parked)
    bad = np.flatnonzero(~(on & free))
    side = np.c_[-np.sin(yaw), np.cos(yaw)]
    moves = np.array([m for k in range(1, int(NUDGE_M / 0.25) + 1) for m in (-0.25 * k, 0.25 * k)])
    shift = np.zeros(len(xy))
    for i in bad:
        tried = xy[i] + moves[:, None] * side[i]
        ok = np.logical_and(*_clear(tried, np.full(len(moves), yaw[i]), size, pavement, parked))
        if ok.any():
            shift[i] = moves[np.argmax(ok)]
    if not shift.any():
        return None
    # eased in and out: a metre sideways takes six along the road
    spread = shift.copy()
    i = np.arange(len(shift))
    for j in np.flatnonzero(shift):
        ease = shift[j] * np.clip(1 - np.abs(i - j) / (6 * abs(shift[j]) + 1), 0, 1)
        spread = np.where(np.abs(ease) > np.abs(spread), ease, spread)
    return xy + spread[:, None] * side


def _outline(length: float, width: float) -> np.ndarray:
    """Points round a footprint, about a metre apart, nose toward +x."""
    x = np.linspace(-length / 2, length / 2, int(math.ceil(length)) + 1)
    y = np.linspace(-width / 2, width / 2, 3)
    return np.array([(a, b) for a in x for b in (y[0], y[-1])]
                    + [(a, 0.0) for a in (x[0], x[-1])])


def _line(edges, path, size, pavement, parked, middles=None):
    """The lane line of a drive with the whole vehicle on the pavement and clear of parked
    cars, or (None, why)."""
    why = "pavement"
    for lane in LANE_M:
        base = _lane(edges, path, lane, middles)
        for right_m, left_m in CORNER_M:
            line = _rounded(base, right_m, left_m)
            for attempt in range(3):
                s, xy, yaw = _resample(line)
                on, free = _clear(xy, yaw, size, pavement, parked)
                fits = np.flatnonzero(on & free)
                bent = np.abs(np.remainder(np.diff(yaw) + np.pi, 2 * np.pi) - np.pi)
                # Surveyed road that stops short of an end shortens the drive by that much.
                whole = (len(fits) and s[fits[0]] <= TRIM_M and s[-1] - s[fits[-1]] <= TRIM_M
                         and len(fits) == fits[-1] - fits[0] + 1)
                if whole and bent[fits[0]:fits[-1]].max() <= 0.45:
                    cut = slice(fits[0], fits[-1] + 1)
                    return (s[cut] - s[fits[0]], xy[cut], yaw[cut]), None
                why = "kink" if whole else "pavement" if not on.all() else "parked car"
                line = _nudged(xy, yaw, size, pavement, parked) if attempt < 2 else None
                if line is None:
                    break
    return None, why


def _middles(c, pavement):
    """A centreline against the survey: points every 2 m, how far the middle of the pavement
    lies to their right, how wide it is there, whether that says anything, and whether there is
    any road at all."""
    import shapely

    s, xy, yaw = _resample(c, 2.0)
    right = np.c_[np.sin(yaw), -np.cos(yaw)]
    across = np.arange(-SEEK_M, SEEK_M + 1e-9, 0.25)
    probe = xy[:, None, :] + across[None, :, None] * right[:, None, :]
    on = shapely.contains_xy(pavement, probe[..., 0], probe[..., 1])
    off, wide, ok = np.zeros(len(xy)), np.zeros(len(xy)), np.zeros(len(xy), bool)
    road = on[:, np.abs(across) <= 4].any(axis=1)
    for i, row in enumerate(on):
        edges = np.flatnonzero(np.diff(np.r_[False, row, False]))
        runs = [(across[a], across[b - 1]) for a, b in zip(edges[::2], edges[1::2], strict=True)]
        runs = [r for r in runs if r[1] - r[0] >= CAR_CHECK_M[1] and r[0] < 4 and r[1] > -4]
        if not runs:
            continue
        lo, hi = min(runs, key=lambda r: max(r[0], -r[1], 0))
        # a junction or a car park is no guide to where the road's middle is
        if hi - lo <= WIDEST_M and lo > -SEEK_M and hi < SEEK_M:
            off[i], wide[i], ok[i] = (lo + hi) / 2, hi - lo, True
    return xy, off, wide, ok, road


def _lane(edges, path, lane: float, middles) -> np.ndarray:
    """The line `lane` metres right of the road's middle along a drive; less where the
    pavement is too narrow for that."""
    if middles is None:
        c = np.vstack([edges[path[0]][2]] + [edges[k][2][1:] for k in path[1:]])
        return _offset(c[np.r_[True, np.hypot(*np.diff(c, axis=0).T) > 0.05]], lane)
    rows = [middles(k) for k in path]
    xy, off, wide, ok = (np.concatenate([r[i][n > 0:] for n, r in enumerate(rows)])
                         for i in range(4))
    i = np.arange(len(xy))
    off = np.interp(i, i[ok], off[ok]) if ok.any() else off * 0
    wide = np.interp(i, i[ok], wide[ok]) if ok.any() else wide + WIDEST_M
    room = np.clip(wide / 2 - CAR_CHECK_M[1] / 2 - 0.1, 0.0, lane)
    shift = off + room
    pad = np.r_[[shift[0]] * 3, shift, [shift[-1]] * 3]
    shift = np.convolve(pad, np.ones(7) / 7, mode="valid")
    keep = np.r_[True, np.hypot(*np.diff(xy, axis=0).T) > 0.3]
    xy, shift = xy[keep], shift[keep]
    d = np.gradient(xy, axis=0)
    d /= np.linalg.norm(d, axis=1)[:, None]
    return xy + shift[:, None] * np.c_[d[:, 1], -d[:, 0]]


# ---- speed and time -----------------------------------------------------------------


def _timed(line, segs, edges, path, crossings, stop_at, stops, ground_z, kind):
    """One drive as a track: points, seconds, roll. `stops` are bus stops as (x, y)."""
    import shapely
    from shapely.geometry import LineString

    s, xy, yaw = line
    pts = shapely.points(xy)
    shapes = [LineString(edges[k][2]) for k in path]
    which = np.argmin([shapely.distance(sh, pts) for sh in shapes], axis=0)
    limit = []
    for k in path:
        seg = segs[edges[k][3]]
        mph = seg.get("speed_limit_mph") or (
            CAMPUS_MPH if seg["class"] == "service" else PUBLIC_MPH)
        limit.append(mph * MPH)
    v = np.array(limit)[which]
    turn = np.r_[0, np.remainder(np.diff(yaw) + np.pi, 2 * np.pi) - np.pi]
    ds = s[1] - s[0]
    bend = np.abs(np.convolve(turn, np.ones(5) / 5, mode="same")) / ds
    v = np.minimum(v, np.sqrt(LAT_MS2 / np.maximum(bend, 1e-6)))
    path_line = LineString(xy)
    dwell: dict[int, float] = {}

    def halt(at: float, seconds: float) -> None:
        i = int(round(at / ds))
        if 4 < i < len(s) - 4:
            v[i] = 0.0
            dwell[i] = max(seconds, dwell.get(i, 0.0))

    for n, (a, b) in enumerate(crossings):
        hit = path_line.intersection(LineString([a, b]))
        if hit.is_empty:
            continue
        at = path_line.project(hit.representative_point())
        v[(s > at - 6) & (s < at + 4)] = np.minimum(v[(s > at - 6) & (s < at + 4)], CROSS_MS)
        if n in stop_at:
            halt(at - 4.5, STOP_S)
    for p in stops:
        i = int(np.argmin(np.hypot(*(xy - p).T)))
        rel = np.asarray(p) - xy[i]
        right = rel[0] * math.sin(yaw[i]) - rel[1] * math.cos(yaw[i])
        if math.hypot(*rel) <= STOP_REACH_M and right > 0:
            halt(s[i], DWELL_S)
    for i in range(1, len(v)):
        v[i] = min(v[i], math.sqrt(v[i - 1] ** 2 + 2 * ACC_MS2 * ds))
    for i in range(len(v) - 2, -1, -1):
        v[i] = min(v[i], math.sqrt(v[i + 1] ** 2 + 2 * DEC_MS2 * ds))
    t = np.r_[0, np.cumsum(2 * ds / np.maximum(v[1:] + v[:-1], 0.5))]
    z = np.array([ground_z(x, y) for x, y in xy], float)
    side = np.c_[-np.sin(yaw), np.cos(yaw)] * 0.8            # half a car's track, to the left
    roll = np.array([math.atan2(ground_z(*(p + q)) - ground_z(*(p - q)), 1.6)
                     for p, q in zip(xy, side, strict=True)])
    keep = [0]
    for i in range(1, len(s)):
        j = keep[-1]
        if (i == len(s) - 1 or i in dwell or i - 1 in dwell
                or abs(math.remainder(yaw[i] - yaw[j], math.tau)) > 0.05 or s[i] - s[j] > 10
                or abs(v[i] - v[j]) > 0.8 or abs(z[i] - z[j]) > 0.2):
            keep.append(i)
    out_t, out_p, out_r, waited = [], [], [], 0.0
    for i in keep:
        row = [float(xy[i, 0]), float(xy[i, 1]), float(z[i])]
        for extra in ([0.0, dwell[i]] if i in dwell else [0.0]):
            waited += extra
            out_t.append(float(t[i] + waited))
            out_p.append(row)
            out_r.append(float(np.clip(roll[i], -0.1, 0.1)))
    return {"kind": kind, "t": out_t, "pts": out_p, "roll": out_r}


def sample(track: dict, phase: np.ndarray):
    """Where a track's car is at times into its drive: (xy, heading, speed). The page does
    the same: straight between points, heading from a chord 3 m long."""
    t, p = np.asarray(track["t"]), np.asarray(track["pts"])[:, :2]
    cum = _arc(p)
    s = np.interp(phase, t, cum)
    moving = np.r_[True, np.diff(cum) > 1e-6]
    cu, pu = cum[moving], p[moving]

    def at(d):
        return np.c_[np.interp(d, cu, pu[:, 0]), np.interp(d, cu, pu[:, 1])]

    d = at(np.minimum(s + 1.5, cu[-1])) - at(np.maximum(s - 1.5, 0))
    speed = np.abs(np.interp(phase + 0.25, t, cum) - np.interp(phase - 0.25, t, cum)) / 0.5
    return at(s), np.arctan2(d[:, 1], d[:, 0]), speed


def _discs(xy, yaw, speed, length, width):
    """Circles that cover a vehicle, and one a little ahead of it for the gap it keeps."""
    f = np.c_[np.cos(yaw), np.sin(yaw)]
    n = int(math.ceil(length / 1.7))
    r = math.hypot(length / n / 2, width / 2)
    body = [xy + f * (-length / 2 + (k + 0.5) * length / n) for k in range(n)]
    ahead = xy + f * (length / 2 + 0.3 + HEADWAY_S * speed)[:, None]
    half = xy + f * (length / 2 + 0.2 + HEADWAY_S * speed / 2)[:, None]
    return np.stack(body, axis=1), r, np.stack([half, ahead], axis=1)


class _Road:
    """Where every vehicle already placed is, at every check time of the loop."""

    def __init__(self, loop: float, n: int) -> None:
        self.steps = int(round(loop / STEP_S))
        self.centre = np.full((self.steps, n, 2), 1e12)
        self.body = np.full((self.steps, n, 8, 2), 1e12)
        self.ahead = np.full((self.steps, n, 2, 2), 1e12)
        self.r = np.zeros(n)

    def times(self, start: float, dur: float):
        k = np.arange(math.ceil(start / STEP_S), int(math.floor((start + dur) / STEP_S)) + 1)
        return k % self.steps, k * STEP_S - start

    def fits(self, k, centre, body, r, ahead, slot: int) -> bool:
        near = np.linalg.norm(self.centre[k] - centre[:, None], axis=-1) < NEAR_M
        near[:, slot] = False
        t, o = np.nonzero(near)                              # the few pairs worth a closer look
        if not len(t):
            return True
        theirs, gap = self.body[k[t], o], self.r[o][:, None, None]
        mine = body[t][:, None, :, :]
        if (np.linalg.norm(theirs[:, :, None, :] - mine, axis=-1) < gap + r).any():
            return False
        lead = np.linalg.norm(theirs[:, :, None, :] - ahead[t][:, None, :, :], axis=-1)
        if (lead < gap + 0.9).any():
            return False
        back = np.linalg.norm(self.ahead[k[t], o][:, :, None, :] - mine, axis=-1)
        return not (back < r + 0.9).any()

    def put(self, k, centre, body, r, ahead, slot: int) -> None:
        self.centre[k, slot] = centre
        self.body[k, slot, :body.shape[1]] = body
        self.ahead[k, slot] = ahead
        self.r[slot] = r


def plan(road_segments, crossings, ground_z, pavement, bbox, rng, count: int | None = None,
         within=None, parked=(), stops=(), every_m: float = 90.0, n_models: int = N_MODELS,
         loop_s: float = LOOP_S, stats: dict | None = None) -> list[dict]:
    """Tracks in site coordinates for `count` vehicles on the road at any time.

    `crossings` are dicts with ends `a`, `b` (crossings.json); `parked` polygons of standing
    cars (`footprint`); `stops` from `load_stops`. `count` left out is one car every `every_m`
    of through road. Each car's drives follow one another round a loop of `loop_s`: as one
    leaves at the edge, its next comes in at another. A track is out of sight outside its `t`
    range of (clock + `at`) mod `loop`."""
    import shapely

    stats = {} if stats is None else stats
    area = shapely.box(*bbox)
    if within is not None:
        area = area.intersection(within)
    area = area.buffer(-EDGE_M, join_style=2)
    if area.is_empty:
        return []
    area = max(getattr(area, "geoms", [area]), key=lambda g: g.area)
    middles = passable = None
    if pavement is not None:
        pavement = pavement.buffer(SEAM_M)              # hairlines between surveyed pieces
        if len(parked):              # a car standing by the kerb takes that much off the road
            pavement = pavement.difference(shapely.union_all(list(parked)).buffer(0.15))
        shapely.prepare(pavement)
        seen: dict[int, tuple] = {}

        def passable(c):                                   # road all along, but for its ends
            road = _middles(c, pavement)[4]
            gone = ~road[4:-4]
            return len(gone) < 4 or not (np.convolve(gone, np.ones(4), mode="valid") >= 4).any()

        def middles(k):
            if k not in seen:
                seen[k] = _middles(edges[k][2], pavement)
            return seen[k]
    segs, edges, entries, exits = _graph(road_segments, area, passable)
    drives = _drives(segs, edges, entries, exits, rng) if entries and exits else []
    if count is None:
        lanes = {tuple(sorted(e[:2])): _arc(e[2])[-1] for e in edges}
        count = int(round(sum(lanes.values()) / every_m))
    stats.update(wanted=count, drives=len(drives), dropped=Counter())
    standing = shapely.union_all(list(parked)) if len(parked) else None
    if standing is not None:
        shapely.prepare(standing)
    ends = [(c["a"], c["b"]) for c in crossings or [] if c.get("tier") != "candidate"]
    stop_at = {int(i) for i in rng.permutation(len(ends))[:int(round(STOP_SHARE * len(ends)))]}

    cars, buses = [], {"bus": [], "shuttle": []}
    for path in drives:
        line, why = _line(edges, path, CAR_CHECK_M, pavement, standing, middles)
        if line is None:
            stats["dropped"][why] += 1
            continue
        campus = np.mean([segs[edges[k][3]]["class"] == "service" for k in path])
        track = _timed(line, segs, edges, path, ends, stop_at, (), ground_z, "car")
        cars.append((track, 1.0 / (1.0 + 3.0 * campus)))     # public streets carry more
    stats["kept"] = len(cars)
    for kind, found in buses.items():
        here = [s["xy"] for s in stops if s["kind"] == kind]
        for path in drives if here else []:
            line, _ = _line(edges, path, BUS_M[kind][:2], pavement, standing, middles)
            if line is None:
                continue
            track = _timed(line, segs, edges, path, ends, stop_at, here, ground_z, kind)
            if np.any(np.diff(track["t"]) >= DWELL_S):
                found.append((track, 1.0))
    if not cars or count < 1:
        return []

    kinds = [k for k in ("bus", "shuttle") if buses[k]][:count]
    kinds += ["car"] * (count - len(kinds))
    road = _Road(loop_s, len(kinds))
    out, on_road = [], 0.0
    for slot, kind in enumerate(kinds):
        pool = cars if kind == "car" else buses[kind]
        weight = np.array([w for _, w in pool])
        weight = weight / weight.sum()
        shortest = min(t["t"][-1] for t, _ in pool)
        model = None
        start = float(rng.uniform(0, loop_s))
        now, stop = start, start + loop_s
        while stop - now >= shortest:
            placed = False
            for i in rng.choice(len(pool), size=min(24, len(pool)), replace=False, p=weight):
                base = pool[i][0]
                dur, left = base["t"][-1], stop - now
                if left - dur >= shortest:
                    slow = float(rng.uniform(1.0, 1.15))     # not every driver in a hurry
                    slow = min(slow, (left - shortest) / dur)
                elif 1.0 <= left / dur <= 1.7:
                    slow = left / dur                        # the last one fills the loop
                else:
                    continue
                track = {**base, "t": [x * slow for x in base["t"]]}
                k, phase = road.times(now, dur * slow)
                if kind == "car":
                    model = f"m{int(rng.integers(n_models))}"
                    size = (vehicles.CAR_SIZE_M[_KINDS[int(model[1:]) % len(_KINDS)]][:2])
                else:
                    model, size = kind, BUS_M[kind][:2]
                xy, yaw, speed = sample(track, phase)
                body, r, ahead = _discs(xy, yaw, speed, *size)
                if not road.fits(k, xy, body, r, ahead, slot):
                    continue
                road.put(k, xy, body, r, ahead, slot)
                out.append({"id": len(out), "model": model, **track, "loop": loop_s,
                            "at": (-now) % loop_s, "slot": slot})
                on_road += dur * slow
                now += dur * slow
                placed = True
                break
            if not placed:
                now += 1.0                                   # wait for a gap
    stats.update(on_road=on_road / loop_s, buses=kinds.count("bus"),
                 shuttles=kinds.count("shuttle"))
    return out


# ---- the vehicles themselves ----------------------------------------------------------

# one of each model, in `vehicles.KIND_SHARE`'s rough proportions
_KINDS = ("sedan", "suv", "pickup", "hatchback", "sedan", "suv", "van", "suv")
WHEEL_R = 0.35                # the one wheel mesh; each car scales it to its own tyre


@contextmanager
def _no_wheels(record: list):
    """`vehicles.build` without its wheels, noting where they would have been."""
    real = vehicles._wheel
    vehicles._wheel = lambda parts, x, y, r, **kw: record.append((x, y, r))
    try:
        yield
    finally:
        vehicles._wheel = real


def _wheel_assets() -> list[Asset]:
    """The left and right wheel, hub at the origin, from `vehicles._wheel`."""
    parts = vehicles._Parts()
    vehicles._wheel(parts, 0.0, 0.0, WHEEL_R)
    # `_wheel` leaves the inner side open, which a whole body hides; apart, it needs closing
    a = np.linspace(0, math.tau, 25)
    rim = np.c_[0.9 * WHEEL_R * np.cos(a), np.full(25, -0.215), WHEEL_R * (1 + 0.9 * np.sin(a))]
    parts.both_sides("tyre", [((0.0, -0.215, WHEEL_R), p, q)
                              for p, q in zip(rim, rim[1:], strict=False)])
    out = []
    for n, name in enumerate(("wl", "wr")):
        side = vehicles._Parts()
        for look, tris in parts.tris.items():       # `both_sides` adds left then right
            for t in tris[n::2]:
                side.add(look, t - (0, 0, WHEEL_R))
        out.append(Asset(name, "car", side.primitives(None)))
    return out


def _prism(parts, look: str, profile, y0: float, y1: float) -> None:
    """A convex side view, anticlockwise in (x, z), drawn from y0 to y1."""
    low, high = [(x, y0, z) for x, z in profile], [(x, y1, z) for x, z in profile]
    for i in range(len(profile)):
        j = (i + 1) % len(profile)
        parts.quad(look, high[i], high[j], low[j], low[i])
    for i in range(1, len(profile) - 1):
        parts.add(look, [(low[0], low[i], low[i + 1]), (high[0], high[i + 1], high[i])])


def _box(parts, look: str, x0, x1, y0, y1, z0, z1) -> None:
    _prism(parts, look, [(x0, z0), (x1, z0), (x1, z1), (x0, z1)], y0, y1)


def _bar(parts, look: str, a, b, half: float) -> None:
    """A square bar from a to b."""
    a, b = np.asarray(a, float), np.asarray(b, float)
    d = (b - a) / np.linalg.norm(b - a)
    u = np.cross(d, (0, 1, 0) if abs(d[1]) < 0.9 else (1, 0, 0))
    u /= np.linalg.norm(u)
    v = np.cross(d, u)
    ring = [half * (u + v), half * (v - u), -half * (u + v), half * (u - v)]
    for i in range(4):
        j = (i + 1) % 4
        parts.quad(look, a + ring[i], a + ring[j], b + ring[j], b + ring[i])
    parts.quad(look, *[a + r for r in ring[::-1]])
    parts.quad(look, *[b + r for r in ring])


CART_SEAT_M = 0.75            # the top of the seat
CART_WHEEL_M = (0.22, 0.8)    # tyre radius, and how far fore and aft of the middle the axles are


def cart_model(paint) -> Asset:
    """A campus utility cart, 2.4 x 1.2 x 1.8 m, nose toward +x, standing on z = 0, wheels and
    all: bench seat, a flat deck behind, a roof on four thin posts, the steering wheel on the
    left. A common shape drawn by eye, of no make."""
    parts = vehicles._Parts()
    r, axle = CART_WHEEL_M
    _box(parts, "dark", -1.15, 1.15, -0.40, 0.40, 0.18, 0.30)            # chassis and floor
    _prism(parts, "paint", [(0.58, 0.30), (1.20, 0.30), (1.17, 0.62), (0.98, 0.78),
                            (0.70, 0.86), (0.58, 0.82)], -0.43, 0.43)    # front cowl
    _box(parts, "dark", 0.56, 0.60, -0.42, 0.42, 0.66, 0.84)             # dash
    _box(parts, "paint", -0.55, 0.02, -0.52, 0.52, 0.30, CART_SEAT_M - 0.10)
    _box(parts, "dark", -0.52, 0.05, -0.52, 0.52, CART_SEAT_M - 0.10, CART_SEAT_M)
    _prism(parts, "dark", [(-0.56, 0.86), (-0.48, 0.86), (-0.56, 1.22), (-0.64, 1.22)],
           -0.52, 0.52)                                                   # backrest
    for y in (-0.42, 0.42):
        _bar(parts, "dark", (-0.50, y, CART_SEAT_M), (-0.60, y, 1.05), 0.015)
    _box(parts, "paint", -1.18, -0.62, -0.43, 0.43, 0.30, 0.66)          # engine box
    _box(parts, "paint", -1.20, -0.60, -0.56, 0.56, 0.66, 0.72)          # deck
    for y0, y1 in ((-0.56, -0.53), (0.53, 0.56)):
        _box(parts, "paint", -1.20, -0.60, y0, y1, 0.72, 0.84)
    _box(parts, "paint", -1.20, -1.17, -0.53, 0.53, 0.72, 0.84)
    for x in (-axle, axle):                                              # mudguards
        for y0, y1 in ((-0.60, -0.40), (0.40, 0.60)):
            _prism(parts, "paint", [(x - 0.30, 0.42), (x - 0.24, 0.42), (x - 0.16, 0.50),
                                    (x - 0.20, 0.50)], y0, y1)
            _box(parts, "paint", x - 0.20, x + 0.20, y0, y1, 0.47, 0.50)
            _prism(parts, "paint", [(x + 0.16, 0.50), (x + 0.24, 0.42), (x + 0.30, 0.42),
                                    (x + 0.20, 0.50)], y0, y1)
        vehicles._wheel(parts, x, 0.588, r, wide=0.16, seg=16)
    for y in (-0.50, 0.50):                                              # posts
        _bar(parts, "dark", (0.66, y * 0.84, 0.82), (0.72, y, 1.75), 0.018)
        _bar(parts, "dark", (-0.66, y, 0.70), (-0.82, y, 1.75), 0.018)
    _box(parts, "paint", -0.98, 0.84, -0.60, 0.60, 1.74, 1.80)           # roof
    hub, tilt = np.array([0.30, 0.25, 1.02]), math.radians(35)           # steering wheel
    up = np.array([math.sin(tilt), 0.0, math.cos(tilt)])
    _bar(parts, "dark", (0.60, 0.25, 0.78), hub, 0.015)
    rim = [hub + 0.165 * (math.cos(a) * up + math.sin(a) * np.array([0.0, 1.0, 0.0]))
           for a in np.linspace(0, math.tau, 13)]
    for a, b in zip(rim, rim[1:], strict=False):
        _bar(parts, "dark", a, b, 0.014)
    for k in (0, 4, 8):
        _bar(parts, "dark", hub, rim[k], 0.01)
    for y in (-0.30, 0.30):
        _box(parts, "lamp", 1.19, 1.205, y - 0.07, y + 0.07, 0.45, 0.54)
        _box(parts, "tail", -1.205, -1.18, y * 1.2 - 0.05, y * 1.2 + 0.05, 0.48, 0.58)
    return Asset("cart", "cart", parts.primitives(tuple(paint)),
                 {"source": "drawn for this project", "licence": "own work"})


def add_cart_model(scene, group: str, x, y, z, yaw, paint) -> None:
    """`cart_model` as meshes of `scene`, class `cart`."""
    c, s = math.cos(yaw), math.sin(yaw)
    turn = np.array([[c, s, 0.0], [-s, c, 0.0], [0.0, 0.0, 1.0]])
    for p in cart_model(paint).prims:
        name = scene.material("cart_" + "".join(f"{int(v * 255):02x}" for v in p.color),
                              p.color, roughness=p.roughness, metallic=p.metallic)
        scene.mesh(group, "cart", name).add(p.verts @ turn + (x, y, z), p.faces)


def _bus(kind: str) -> tuple[Asset, list]:
    """A plain transit bus: white body, a band of windows, no operator's colours or marks."""
    length, width, height = BUS_M[kind]
    parts = vehicles._Parts()

    a, b = length / 2, width / 2
    _box(parts, "paint", -a, a, -b, b, 0.35, 1.25)
    _box(parts, "glass", -a + 0.02, a + 0.01, -b + 0.02, b - 0.02, 1.25, height - 0.45)
    _box(parts, "paint", -a, a, -b, b, height - 0.45, height)
    for x in np.arange(-a, a, 1.5):
        _box(parts, "paint", x, x + 0.1, -b, b, 1.25, height - 0.45)
    for y in (-b * 0.7, b * 0.7):
        _box(parts, "lamp", a, a + 0.02, y - 0.12, y + 0.12, 0.6, 0.75)
        _box(parts, "tail", -a - 0.02, -a, y - 0.1, y + 0.1, 0.8, 1.15)
    r = 0.48 if kind == "bus" else 0.40
    wheels = [(x, y, r) for x in (a - 2.3 * length / 12.2, -a + 3.0 * length / 12.2)
              for y in (b - 0.02,)]
    for x, _, _ in wheels:                                   # a dark patch behind each tyre
        for sy in (-1, 1):
            _box(parts, "dark", x - r - 0.06, x + r + 0.06, sy * b - 0.005, sy * b + 0.005,
                0.35, r * 2 + 0.06)
    return Asset(kind, "car", parts.primitives(vehicles.PAINTS["white"][0])), wheels


def _liner(r: float, half: float, sill: float) -> Primitive:
    """What stands behind a wheel inside its arch: a matte black half drum, seen from either
    side. The body is hollow, and without it the day shows through round a wheel drawn apart."""
    low = math.asin(max(-0.5, min(0.0, (sill - r) / (r + 0.075))))    # nothing below the body
    a = np.linspace(low, math.pi - low, 14)
    rim = np.c_[(r + 0.075) * np.cos(a), r + (r + 0.075) * np.sin(a)]
    tris = []
    for side in (-1, 1):
        outer, inner = side * (half - 0.01), side * (half - 0.30)
        for (x0, z0), (x1, z1) in zip(rim, rim[1:], strict=False):
            tris += [((x0, outer, z0), (x1, outer, z1), (x1, inner, z1)),
                     ((x0, outer, z0), (x1, inner, z1), (x0, inner, z0)),
                     ((0, inner, r), (x0, inner, z0), (x1, inner, z1))]
    t = np.array(tris, float)
    t = np.concatenate([t, t[:, ::-1]])
    return Primitive(t.reshape(-1, 3), np.arange(len(t) * 3).reshape(-1, 3), None,
                     (0.004, 0.004, 0.004), roughness=1.0)


def models(rng, n: int = N_MODELS):
    """(Scene, table): `n` cars, a bus and a shuttle, bodies and wheels as separate meshes.

    The table gives each model's size and its axles as [forward, half track, tyre radius]."""
    from .meshkit import Scene

    scene, table = Scene(), {}

    def put(group: str, asset: Asset) -> None:
        for p in asset.prims:
            colour = tuple(float(c) for c in p.color)
            look = next((k for k, v in vehicles.LOOKS.items() if tuple(v[0]) == colour),
                        "liner" if max(colour) < 0.005 else "paint")
            name = scene.material(f"vehicle_{look}_" + "".join(f"{int(c * 255):02x}"
                                                               for c in colour),
                                  colour, roughness=p.roughness, metallic=p.metallic)
            # Two-sided pieces share their corners between front and back, whose normals then
            # cancel to nothing and light up as white specks: each triangle gets its own.
            verts, faces = p.verts, p.faces
            if look == "dark":
                verts = verts[faces].reshape(-1, 3)
                faces = np.arange(len(verts)).reshape(-1, 3)
            scene.mesh(group, "car", name).add(verts, faces)

    paints = list(vehicles.PAINTS)
    share = [vehicles.PAINTS[p][1] for p in paints]
    for i in range(n):
        kind = _KINDS[i % len(_KINDS)]
        seen: list = []
        with _no_wheels(seen):
            asset = vehicles.build(kind, paints[rng.choice(len(paints), p=share)])
        sill = min(float(p.verts[:, 2].min()) for p in asset.prims)
        for x, y, r in seen:
            liner = _liner(r, y + 0.012, sill)
            liner.verts = liner.verts + (x, 0, 0)
            asset.prims.append(liner)
        put(f"agents/cars/m{i}", asset)
        table[f"m{i}"] = {"kind": kind, "size": list(vehicles.CAR_SIZE_M[kind][:3]),
                          "axles": [[round(float(v), 3) for v in w] for w in seen]}
    for kind in BUS_M:
        asset, wheels = _bus(kind)
        put(f"agents/cars/{kind}", asset)
        table[kind] = {"kind": kind, "size": list(BUS_M[kind]),
                       "axles": [[round(x, 3), round(y - 0.01, 3), r] for x, y, r in wheels]}
    for asset in _wheel_assets():
        put(f"agents/cars/{asset.name}", asset)
    return scene, table


def for_page(tracks: list[dict], frame) -> list[dict]:
    """`D.living.vehicles`: tracks in the page's coordinates (x east, y up, z south; `frame`
    has `ox`, `oy`, `oz`), each with its model's size and axles."""
    _, table = models(np.random.default_rng(0))        # paint is all that the dice decide
    return [{"id": tr["id"], "model": tr["model"], "kind": tr["kind"],
             "size": table[tr["model"]]["size"], "axles": table[tr["model"]]["axles"],
             "t": [round(t, 2) for t in tr["t"]],
             "pts": [[round(x - frame.ox, 2), round(z - frame.oz, 2), round(frame.oy - y, 2)]
                     for x, y, z in tr["pts"]],
             "roll": [round(r, 3) for r in tr["roll"]],
             "loop": tr["loop"], "at": round(tr["at"], 2)} for tr in tracks]


def write_models(tracks: list[dict], path: Path, seed: int = 7) -> None:
    """The file behind `D.living.vehicle_models`: the meshes of the models the tracks use."""
    from .world import export_glb

    scene, _ = models(np.random.default_rng(seed))
    used = {t["model"] for t in tracks} | {"wl", "wr"}
    scene.parts = {key: m for key, m in scene.parts.items() if key[0].rsplit("/", 1)[1] in used}
    export_glb(scene, Path(path), lite=True)


def site_traffic(site, road_segments, ground_z, pavement, bbox, within, parked, count: int,
                 seed: int) -> list[dict]:
    """What `agents.populate` adds to `scene.motion` for the cars that drive: `plan` with the
    site's crossings and stops, each track marked `act: "car"`."""
    from .world import WorldConfig

    cfg = WorldConfig.from_site(site)
    path = site.root / cfg.crossings if cfg.crossings else None
    crossings = json.loads(path.read_text()) if path and path.exists() else []
    tracks = plan(road_segments, crossings, ground_z, pavement, bbox, np.random.default_rng(seed),
                  count=count, within=within, parked=parked, stops=load_stops(site.root))
    return [{"act": "car", **t} for t in tracks]
