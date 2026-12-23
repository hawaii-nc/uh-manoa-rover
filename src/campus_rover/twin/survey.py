"""How far a plan lies from UH's own survey of the ground, by its columns and by its walls.

A plan is laid on a building by its outline and its roof, and either can be a metre out: a map
draws the edge of the eaves, a plan the wall under them. UH's survey of the ground knows better.
It draws the slab a building stands on wall by wall, and leaves an island in the walk for each
column standing in it. `offset` lays the plan's ground floor over both and says how far it has to
move. The columns are the finer measure, a dozen of them agreeing within a few centimetres; the
walls are asked where there are too few. A row of columns can also fit one bay along, and a long
wall anywhere along itself, so an answer that has a rival counts only where the other measure
gives the same one. Where neither is clear the plan stays where it was.
"""

from __future__ import annotations

import numpy as np
from scipy.spatial import cKDTree
from shapely.geometry import LineString
from shapely.ops import unary_union

from ..standing import ISLAND_M2, ground_columns

REACH_M = 2.0                # a plan further out than this was laid wrong, not a little off
COLUMN_M = 0.2               # columns agree when they ask for the same move to within this
MIN_COLUMNS = 4
MIN_SHARE = 0.4              # of the columns, or of the islands, whichever there are fewer of
WALL_M = 0.15                # a wall is on the surveyed line within this
MIN_WALL_SHARE = 0.6        # of the plan's walls on the surveyed line once moved
MIN_WALL_GAIN = 1.6          # and this many times what lay on it before
APART_M = 0.6                # another answer this far off that does nearly as well is a rival
SAME_M = 0.5                 # the two measures give the same answer
LEAST_M = 0.3                # a smaller move than this is not worth making


def by_columns(columns, islands) -> dict | None:
    """The move most columns ask for. Both are lists of (x, y)."""
    if len(columns) < MIN_COLUMNS or len(islands) < MIN_COLUMNS:
        return None
    p, q = np.asarray(columns, float), np.asarray(islands, float)
    d = (q[:, None] - p[None]).reshape(-1, 2)
    d = d[np.hypot(*d.T) <= REACH_M]
    if len(d) < MIN_COLUMNS:
        return None
    votes = (np.hypot(*(d[:, None] - d[None]).transpose(2, 0, 1)) < COLUMN_M).sum(1)
    top = d[votes.argmax()]
    mine = np.hypot(*(d - top).T) < COLUMN_M
    move = d[mine].mean(0)
    others = votes[np.hypot(*(d - move).T) > APART_M]
    n = int(mine.sum())
    if n < max(MIN_COLUMNS, MIN_SHARE * min(len(p), len(q))):
        return None
    return {"move_m": [round(float(v), 2) for v in move], "columns": n, "by": "columns",
            "rival": bool(len(others) and others.max() > 0.6 * n)}


def _dots(lines, step: float) -> np.ndarray:
    out = []
    for line in lines:
        n = max(1, round(line.length / step))
        out += [line.interpolate((i + 0.5) / n, normalized=True).coords[0][:2] for i in range(n)]
    return np.asarray(out, float).reshape(-1, 2)


def by_walls(rings, slab) -> dict | None:
    """The move that lays most of the plan's walls on the surveyed slab's edge."""
    edges = [LineString(r.coords) for g in getattr(slab, "geoms", [slab]) if not g.is_empty
             for r in (g.exterior, *g.interiors)]
    walls = [LineString([*r, r[0]]) for r in rings if len(r) > 2]
    if not edges or not walls:
        return None
    wall, tree = _dots(walls, 0.3), cKDTree(_dots(edges, 0.05))

    def on_line(dx, dy):
        near, _ = tree.query(wall + (dx, dy), distance_upper_bound=WALL_M)
        return float(np.isfinite(near).mean())

    steps = np.arange(-REACH_M, REACH_M + 0.01, 0.1)
    tried = np.array([(on_line(x, y), x, y) for x in steps for y in steps])
    best = tried[tried[:, 0].argmax()]
    far = tried[np.hypot(tried[:, 1] - best[1], tried[:, 2] - best[2]) > APART_M]
    # the middle of the moves that do about as well, not the first of them
    good = tried[(tried[:, 0] > best[0] - 0.02)
                 & (np.hypot(tried[:, 1] - best[1], tried[:, 2] - best[2]) < 0.35)]
    move = good[:, 1:].mean(0)
    if best[0] < 0.25 or best[0] < MIN_WALL_GAIN * on_line(0, 0):
        return None
    return {"move_m": [round(float(v), 2) for v in move], "walls": round(float(best[0]), 2),
            "by": "walls",
            "rival": bool(best[0] < MIN_WALL_SHARE or far[:, 0].max() > 0.75 * best[0])}


def offset(columns, islands, rings, slab) -> dict | None:
    """`{"move_m": [east, north], "by": ..., ...}`, or None if the survey gives no clear one."""
    a = by_columns(columns, islands)
    b = by_walls(rings, slab) if slab is not None and not slab.is_empty else None
    if a and not a["rival"]:
        return a
    if a and b and np.hypot(*np.subtract(a["move_m"], b["move_m"])) <= SAME_M:
        return {**b, **a, "by": "columns and walls", "rival": False}
    return b if b and not b["rival"] and not a else None


def of_plan(floors: dict, slabs, footprint) -> dict | None:
    """The same for a plan's ground floor. `slabs`: every piece of slab UH's survey draws."""
    floor = floors.get(1) or floors[min(floors)]
    near = footprint.buffer(3.0)
    mine = [s for s in slabs if near.contains(s.centroid)]
    return offset([c.centroid.coords[0] for c in ground_columns({"floors": floors})],
                  [s.centroid.coords[0] for s in mine if s.area < ISLAND_M2],
                  [r for r, _ in floor.solid],
                  unary_union([s for s in mine if s.area >= ISLAND_M2]) if mine else None)
