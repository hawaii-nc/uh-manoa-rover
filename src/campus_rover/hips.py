"""Hipped roofs from their wings, where the lidar's planes have holes.

A plane is fitted to each side of a roof the lidar saw (`twin/planes.py`). Where a tree hid a
side there is no plane, and the building stands with a tall triangular wall and a gap. A hip
roof needs no plane per side: each wing's centre line and width, one eave height and one pitch
say all of it.

A wing is the lowest of its four planes; wings that join are the highest of the wings. Both are
cut with half planes, so ridges, hips and valleys are exact. A wing that runs into another is
drawn with its line carried to that wing's far eave. A wing whose eaves lie at a height of
their own gives it as a sixth number.

With a gablet, a free end's plane stops where it is `gablet_m` under the ridge, and the sides
carry on to the end of that stretch: the upright triangle left between them is the face
`drawnbuild.Builder.gable_ends` draws, louvred where the style sheet says so.
"""

from __future__ import annotations

import math
from dataclasses import replace

import numpy as np
from shapely.affinity import translate
from shapely.geometry import Point, Polygon
from shapely.ops import unary_union

FAR_M = 1000.0            # further than any roof reaches
TIE_M = 1e-6
SLIVER_M2 = 0.01
HAIR_M = 1e-4             # a cut can leave an edge that runs out and back, with nothing between
STRAY_M2 = 2.0            # a smaller scrap of a lidar roof left beside a wing is dropped
STRAY_WIDE_M = 0.5        # and so is a thinner one
UNDER_M = 0.5
LIFT_MOST_M = 4.0         # further apart, the sheet's roof and the lidar's are not one roof
REPLACED = ("slope", "drape", "roof", "cover", "eave")


def _parts(geom, least: float = SLIVER_M2) -> list:
    return [p for p in getattr(geom, "geoms", [geom])
            if p.geom_type == "Polygon" and p.area > least]


def _half(a: float, b: float, c: float):
    """Where `a*x + b*y + c >= 0`, within reach of the origin."""
    size = math.hypot(a, b)
    if size < 1e-12:
        return Polygon([(-FAR_M, -FAR_M), (FAR_M, -FAR_M), (FAR_M, FAR_M), (-FAR_M, FAR_M)]) \
            if c >= 0 else Polygon()
    nx, ny = a / size, b / size
    x, y = -c / size * nx, -c / size * ny
    tx, ty = -ny * 2 * FAR_M, nx * 2 * FAR_M
    ix, iy = nx * 2 * FAR_M, ny * 2 * FAR_M
    return Polygon([(x + tx, y + ty), (x - tx, y - ty),
                    (x - tx + ix, y - ty + iy), (x + tx + ix, y + ty + iy)])


def outline(wing) -> Polygon:
    """The ground a wing `[E0, N0, E1, N1, width]` roofs over, eaves included."""
    x0, y0, x1, y1, width = wing[:5]
    size = math.hypot(x1 - x0, y1 - y0)
    vx, vy = -(y1 - y0) / size * width / 2, (x1 - x0) / size * width / 2
    return Polygon([(x0 - vx, y0 - vy), (x1 - vx, y1 - vy), (x1 + vx, y1 + vy),
                    (x0 + vx, y0 + vy)])


def _wing(wing, eave: float, pitch: float, gablet: float, free) -> list:
    """One wing's facets, `(polygon, (a, b, c))` with height `a*x + b*y + c`."""
    x0, y0, x1, y1, width = wing[:5]
    eave = wing[5] if len(wing) > 5 else eave
    size = math.hypot(x1 - x0, y1 - y0)
    ux, uy = (x1 - x0) / size, (y1 - y0) / size
    at0 = ux * x0 + uy * y0                              # how far along the line the start is
    across = -uy * x0 + ux * y0
    mid = eave + pitch * width / 2
    sides = [(pitch * uy, -pitch * ux, mid + pitch * across),
             (-pitch * uy, pitch * ux, mid - pitch * across)]
    ends = [(pitch * ux, pitch * uy, eave - pitch * at0),
            (-pitch * ux, -pitch * uy, eave + pitch * (at0 + size))]
    rect = outline(wing)
    out = []
    for k, end in enumerate(ends):
        reach = min(size / 2, width / 2 - (gablet / pitch if free[k] else 0.0))
        if reach <= 0:
            continue
        sign = -1 if k == 0 else 1
        face = rect.intersection(_half(sign * ux, sign * uy,
                                       reach + at0 if k == 0 else reach - at0 - size))
        for side in sides:
            face = face.intersection(_half(*(s - e for s, e in zip(side, end, strict=True))))
        out += [(p, end) for p in _parts(face)]
    hipped = unary_union([p for p, _ in out])
    for side, other in (sides, sides[::-1]):
        face = rect.intersection(_half(*(o - s for s, o in zip(side, other, strict=True))))
        out += [(p, side) for p in _parts(face.difference(hipped))]
    return out


def hip_roofs(wings, eave: float, pitch: float, gablet: float = 0.0, over: int = 1) -> list[dict]:
    """The roof over some wings as sloped pieces like the lidar's (`twin.drawn.sloped_roofs`).

    Heights are over the ground floor. An end that lies inside another wing is a plain hip.
    """
    ox, oy = wings[0][0], wings[0][1]                    # survey coordinates are too big to cut
    local = [(x0 - ox, y0 - oy, x1 - ox, y1 - oy, *w) for x0, y0, x1, y1, *w in wings]
    rects = [outline(w) for w in local]
    facets = []
    for k, w in enumerate(local):
        free = [not any(r.distance(Point(end)) < 0.05 for j, r in enumerate(rects) if j != k)
                for end in (w[:2], w[2:4])]
        facets.append(_wing(w, eave, pitch, gablet, free))
    out = []
    for k, mine in enumerate(facets):
        for poly, plane in mine:
            higher = []
            for j, theirs in enumerate(facets):
                if j == k:
                    continue
                for q, other in theirs:
                    if not q.intersects(poly):
                        continue
                    a, b, c = (o - m for o, m in zip(other, plane, strict=True))
                    if max(abs(a), abs(b), abs(c)) < TIE_M:      # one plane: the first keeps it
                        if j < k:
                            higher.append(q)
                        continue
                    higher.append(q.intersection(_half(a, b, c)))
            left = poly.difference(unary_union(higher)) if higher else poly
            bare = left.buffer(-HAIR_M, join_style="mitre").buffer(HAIR_M, join_style="mitre")
            for p in _parts(bare.simplify(HAIR_M)):
                q = p.representative_point()
                a, b, c = plane
                z = a * q.x + b * q.y + c
                out.append(dict(kind="slope", over=over, z=z, poly=translate(p, ox, oy),
                                plane=(a, b, q.x + ox, q.y + oy, z)))
    return out


def with_hips(roofs: list, hips: dict | None) -> list:
    """A building's roofs with what the sheet's wings cover replaced by their hips."""
    if not hips:
        return roofs
    covered = unary_union([outline(w) for w in hips["wings"]])
    out = []
    for r in roofs:
        # a canopy well under the eave is a roof of its own, under this one
        low = r["kind"] == "cover" and r["z"] < hips["eave_m"] - UNDER_M
        if r["kind"] not in REPLACED or low or not r["poly"].intersects(covered):
            out.append(r)
            continue
        out += [{**r, "poly": p} for p in _parts(r["poly"].difference(covered), STRAY_M2)
                if 2 * p.area / p.length > STRAY_WIDE_M and r["kind"] != "drape"]
    return out + hip_roofs(hips["wings"], hips["eave_m"], hips["pitch"],
                           hips.get("gablet_m", 0.0))


def on_massing(massing, hips: dict | None):
    """The same for a building made from the lidar alone (`massing.Massing`).

    A sheet gives heights over the ground floor, the massing has them over the lowest ground:
    what lies between the two is read off the lidar's own roof.
    """
    if not hips or not massing.blocks:
        return massing
    covered = unary_union([outline(w) for w in hips["wings"]])
    solid = unary_union([b.polygon for b in massing.blocks]).intersection(covered)
    if solid.is_empty:
        return massing
    facets = hip_roofs(hips["wings"], hips["eave_m"], hips["pitch"], hips.get("gablet_m", 0.0))
    off = []
    inside = solid.buffer(-1.0)
    x0, y0, x1, y1 = solid.bounds                       # the middles of the lidar's cells
    first = [low + (round((at - low) / massing.res) + 0.5) * massing.res
             for at, low in ((x0, massing.x0), (y0, massing.y0))]
    for x in np.arange(first[0], x1, 2 * massing.res):
        for y in np.arange(first[1], y1, 2 * massing.res):
            at = Point(x, y)
            z = massing.height_at(x, y) if inside.contains(at) else 0.0
            if z > 0:
                off += [z - _height(f, x, y) for f in facets if f["poly"].contains(at)]
    lift = float(np.median(off)) if off else 0.0
    lift = lift if abs(lift) < LIFT_MOST_M else 0.0
    eave = min([hips["eave_m"]] + [w[5] for w in hips["wings"] if len(w) > 5]) + lift
    blocks = []
    for b in massing.blocks:
        blocks += [replace(b, polygon=p, height=eave)
                   for p in _parts(b.polygon.intersection(covered), STRAY_M2)]
        blocks += [replace(b, polygon=p) for p in _parts(b.polygon.difference(covered), STRAY_M2)
                   if 2 * p.area / p.length > STRAY_WIDE_M]
    slopes = []                         # beside the wings the sheet says the roof is flat
    for f in facets:
        a, b, x, y, z = f["plane"]
        slopes.append((f["poly"], (a, b, z + lift - a * x - b * y)))
    return replace(massing, blocks=blocks, slopes=slopes, pitched=True, eave=eave)


def _height(facet: dict, x: float, y: float) -> float:
    a, b, x0, y0, z = facet["plane"]
    return z + a * (x - x0) + b * (y - y0)


def sloped(massing) -> Polygon:
    """The ground under the sloped sides."""
    return unary_union([p.buffer(0.01) for p, _ in massing.slopes])
