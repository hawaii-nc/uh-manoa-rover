"""A top storey that stands back behind a terrace, where its sheet draws the building's outline.

UH's sheet of Saunders Hall's seventh floor draws the edge of the slab, and a slab's edge reads as
a wall. A photograph shows the storey standing back on two sides, and the lidar how far: from the
edge inwards it finds the terrace, then the roof. `plans: {set_back: [7]}` in the building's twin
config names the storeys; each long side is measured on its own and moved only if it stands back.
"""

from __future__ import annotations

import math

import numpy as np
from shapely.geometry import LineString, Point, Polygon
from shapely.ops import unary_union

REACH_M = 6.0
LEAST_M = 1.25               # less is the lidar's own half-metre and a parapet
LONG_M = 5.0
PARAPET_M = 1.8              # what still counts as the terrace: its floor and its parapet


def depth(a, b, grids, terrace: float) -> float:
    """How far in from the edge `a`-`b` (outward to the right) nothing stands on the terrace."""
    size = math.dist(a, b)
    u = ((b[0] - a[0]) / size, (b[1] - a[1]) / size)
    n = (u[1], -u[0])
    s = np.arange(1.0, size - 1.0, 0.5)
    found = 0.0
    for d in np.arange(0.75, REACH_M + 0.01, 0.25):
        x, y = a[0] + u[0] * s - n[0] * d, a[1] + u[1] * s - n[1] * d
        col = ((x - grids.x0) / grids.res).astype(int)
        row = ((grids.y1 - y) / grids.res).astype(int)
        ok = (row >= 0) & (col >= 0) & (row < grids.shape[0]) & (col < grids.shape[1])
        if ok.sum() < 0.8 * len(s):
            break
        if np.nanmean(grids.dsm[row[ok], col[ok]] < terrace + PARAPET_M) < 0.7:
            break
        found = float(d)
    return found + 0.125 if found >= LEAST_M else 0.0


def _clip(runs, lo: float, hi: float) -> list:
    out = [(k, max(w, lo) - lo, min(h, hi) - lo, [m - lo for m in posts if lo < m < hi])
           for k, w, h, posts in runs if min(h, hi) - max(w, lo) > 0.02]
    if not out:
        return [("wall", 0.0, hi - lo, [])]
    if out[0][1] > 0.02:
        out.insert(0, ("wall", 0.0, out[0][1], []))
    if out[-1][2] < hi - lo - 0.02:
        out.append(("wall", out[-1][2], hi - lo, []))
    return out


def _runs(a, b, old: list) -> list:
    """What an edge of the new outline is made of: what the old wall in line with it was."""
    size = math.dist(a, b)
    u = ((b[0] - a[0]) / size, (b[1] - a[1]) / size)
    mid = Point((a[0] + b[0]) / 2, (a[1] + b[1]) / 2)
    for p, q, runs, moved in old:
        long = math.dist(p, q)
        v = ((q[0] - p[0]) / long, (q[1] - p[1]) / long)
        if u[0] * v[0] + u[1] * v[1] < 0.99:
            continue
        off = (mid.x - p[0]) * v[1] - (mid.y - p[1]) * v[0]
        lo = (a[0] - p[0]) * v[0] + (a[1] - p[1]) * v[1]
        if abs(off + moved) < 0.15 and lo < long - 0.05 and lo + size > 0.05:
            before = [("wall", 0.0, -lo, [])] if lo < -0.02 else []
            shift = max(-lo, 0.0)
            here = _clip(runs, max(lo, 0.0), min(lo + size, long))
            here = before + [(k, w + shift, h + shift, [m + shift for m in posts])
                             for k, w, h, posts in here]
            if here[-1][2] < size - 0.02:
                here.append(("wall", here[-1][2], size, []))
            return here
    return [("wall", 0.0, size, [])]


def set_back(floor, grids, terrace: float) -> dict[str, float]:
    """Move the walls of one storey back to where the lidar finds them. Returns the depth of
    each side moved, by its middle, for the record."""
    moved, solid, strips = {}, [], []
    for ring, runs in floor.solid:
        whole = Polygon(ring)
        if not whole.exterior.is_ccw:
            solid.append((ring, runs))
            continue
        old, cut = [], []
        for a, b, edge in zip(ring, ring[1:] + ring[:1], runs, strict=True):
            size = math.dist(a, b)
            back = depth(a, b, grids, terrace) if size > LONG_M else 0.0
            if size > 0.01:
                old.append((a, b, edge, back))
            if back:
                u = ((b[0] - a[0]) / size, (b[1] - a[1]) / size)
                n = (u[1], -u[0])
                cut.append(Polygon([(p[0] + n[0] * o, p[1] + n[1] * o) for p, o in
                                    ((a, 0.05), (b, 0.05), (b, -back), (a, -back))]))
                moved[f"{(a[0] + b[0]) / 2:.0f},{(a[1] + b[1]) / 2:.0f}"] = round(back, 2)
        if not cut:
            solid.append((ring, runs))
            continue
        strips += cut
        left = whole.buffer(0).difference(unary_union(cut))
        left = left.buffer(-0.4, join_style=2).buffer(0.4, join_style=2)
        for p in getattr(left, "geoms", [left]):
            if p.is_empty or p.area < 4.0:
                continue
            c = list(p.simplify(0.05).exterior.coords)[:-1]
            c = c if Polygon(c).exterior.is_ccw else c[::-1]
            solid.append((c, [_runs(a, b, old) for a, b in zip(c, c[1:] + c[:1], strict=True)]))
    if not strips:
        return {}
    off = unary_union(strips)
    floor.solid = solid
    keep = unary_union([Polygon(r).buffer(0) for r, _ in solid if Polygon(r).exterior.is_ccw])
    slab = unary_union(floor.slab).buffer(0).difference(off)
    slab = slab.buffer(-0.4, join_style=2).buffer(0.4, join_style=2).union(keep).buffer(0)
    floor.slab = [p for p in getattr(slab, "geoms", [slab]) if p.area > 1.0]
    air = [p.difference(off) for p in floor.air]
    floor.air = [q for p in air for q in getattr(p, "geoms", [p])
                 if q.geom_type == "Polygon" and q.area > 1.0]
    floor.piers = [p for p in floor.piers if p.intersection(off).area < 0.5 * p.area
                   and p.distance(keep) < 1.0]
    floor.rails = [v for v in floor.rails if not off.buffer(0.3).contains(LineString(v))]
    return moved
