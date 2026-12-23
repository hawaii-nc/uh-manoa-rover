"""The trim a masonry building wears: cornice, belt courses, painted base, pilasters, columns.

UH's plans draw where a pilaster or a round column stands and the lidar shows how far a cornice
reaches past the wall. How deep it is, how its brackets are spaced and where a belt course runs
come from a photograph, scaled by the lidar's height for the same wall, and stand on the
building's style sheet. Nothing here is drawn unless a sheet asks for it.
"""

from __future__ import annotations

import math

import numpy as np
from shapely import affinity
from shapely.geometry import Point, Polygon
from shapely.ops import unary_union

from .meshkit import polygon_rings, wall_normal

LIP_SHARE = 0.4             # of a cornice's depth: the plain edge over the brackets
BED_SHARE = 0.3             # of its reach: the moulding the brackets stand against
BRACKET_M = 0.2             # width of a bracket
FACETS = 20                 # sides of a round column
CAP_M, FOOT_M = 0.38, 0.30  # heights of a column's capital and base
GUESS = ("the section of cornices, pilasters and column capitals is simplified to a lip, a "
         "moulding and a flare: photographs show where they are and how far they reach")


def parts(shape) -> list[Polygon]:
    return [p for p in getattr(shape, "geoms", [shape])
            if p.geom_type == "Polygon" and p.area > 0.02]


def closed(shapes, gap: float = 0.35) -> list[Polygon]:
    """Outlines without the hairline cracks between the pieces that make them up."""
    whole = unary_union(shapes)
    return parts(whole.buffer(gap, join_style=2).buffer(-gap, join_style=2))


def crown(roofs, piers, gap: float = 4.8, sliver: float = 1.0) -> list[Polygon]:
    """The outline a cornice follows: round the roof and the big piers, straight over the
    columns between them. It bridges openings up to `gap` wide (a porch, a pair of columns)
    and drops what is narrower than `sliver` (a pier's stub, a stray line); a court stays open.

    Worked out on a grid laid along the building, so what it adds is square to the walls."""
    import cv2

    top = unary_union(roofs)
    whole = unary_union([top, *(p for p in piers if p.area > 0.5 and p.distance(top) < 0.6)])
    turn = math.degrees(bearing(whole))
    about = whole.centroid
    flat = affinity.rotate(whole, -turn, origin=about)
    x0, y0, x1, y1 = flat.bounds
    k, edge = 20.0, gap + 1.0                               # cells of 5 cm
    grid = np.zeros((int((y1 - y0 + 2 * edge) * k), int((x1 - x0 + 2 * edge) * k)), np.uint8)

    def cells(ring):
        c = np.array(ring.coords)[:, :2]
        return [np.round((c - (x0 - edge, y0 - edge)) * k).astype(np.int32)]

    for p in parts(flat):
        cv2.fillPoly(grid, cells(p.exterior), 1)
        for h in p.interiors:
            cv2.fillPoly(grid, cells(h), 0)
    for how, size in ((cv2.MORPH_CLOSE, gap), (cv2.MORPH_OPEN, sliver)):
        grid = cv2.morphologyEx(grid, how, np.ones((int(size * k) | 1,) * 2, np.uint8))
    found, tree = cv2.findContours(grid, cv2.RETR_CCOMP, cv2.CHAIN_APPROX_NONE)

    def ring(c):
        c = cv2.approxPolyDP(c, 0.12 * k, True)[:, 0, :] / k + (x0 - edge, y0 - edge)
        return [tuple(v) for v in c]

    out = []
    for i, c in enumerate(found):
        if tree[0][i][3] >= 0 or len(ring(c)) < 3:
            continue
        holes = [ring(found[j]) for j in range(len(found)) if tree[0][j][3] == i]
        p = Polygon(ring(c), [h for h in holes if len(h) > 2 and Polygon(h).area > 12.0])
        out += parts(affinity.rotate(p if p.is_valid else p.buffer(0), turn, origin=about))
    return out


def skirt(mesh, outline, out: float, za: float, zb: float, off=None) -> None:
    """A band standing `out` from every wall of an outline: top, face and underside.

    `off`: where something taller stands, and there is no band."""
    band = outline.buffer(out, join_style=2, mitre_limit=2.5).difference(
        outline.buffer(-0.03, join_style=2))
    if off is not None and not off.is_empty:
        band = band.difference(off)
    core = outline.buffer(0.01, join_style=2)
    for p in parts(band):
        mesh.polygon_cap(p, zb)
        mesh.polygon_cap(p, za, up=False)
        for ring in polygon_rings(p):
            for a, b in zip(ring, ring[1:] + ring[:1], strict=True):
                nx, ny = wall_normal(a, b)
                if not core.contains(Point((a[0] + b[0]) / 2 + nx * 0.05,
                                           (a[1] + b[1]) / 2 + ny * 0.05)):
                    mesh.wall(a, b, za, zb)


def cornice(mesh, outline, top: float, spec: dict, off=None) -> int:
    """A cornice whose upper edge is at `top`; returns how many brackets hold it."""
    out, deep = spec["out_m"], spec["deep_m"]
    under = top - LIP_SHARE * deep
    skirt(mesh, outline, out, under, top, off)
    bed = max(BED_SHARE * out, 0.06)
    skirt(mesh, outline, bed, top - deep, under, off)
    every = spec.get("bracket_m")
    if not every:
        return 0
    count, reach = 0, 0.88 * out - bed
    tall = 0.62 * (1 - LIP_SHARE) * deep
    if reach < 0.05:
        return 0
    for ring in polygon_rings(outline):
        for a, b in zip(ring, ring[1:] + ring[:1], strict=True):
            length = math.dist(a, b)
            if length < 0.6 * every:
                continue
            u = ((b[0] - a[0]) / length, (b[1] - a[1]) / length)
            nx, ny = wall_normal(a, b)
            k = max(1, round(length / every))
            for i in range(k):
                s = length * (i + 0.5) / k
                x = a[0] + u[0] * s + nx * (bed + reach / 2)
                y = a[1] + u[1] * s + ny * (bed + reach / 2)
                if off is not None and not off.is_empty and off.distance(Point(x, y)) < 0.1:
                    continue
                mesh.box((x, y, under - tall), (min(BRACKET_M, 0.4 * every), reach, tall),
                         math.atan2(u[1], u[0]))
                count += 1
    return count


def square_side(poly) -> float | None:
    """The side of a pier as wide as it is deep, or None."""
    c = list(poly.minimum_rotated_rectangle.exterior.coords)
    w, d = sorted((math.dist(c[0], c[1]), math.dist(c[1], c[2])))
    return (w + d) / 2 if 0.35 <= w and d <= 1.2 and w > 0.85 * d else None


def bearing(shape) -> float:
    """The direction of a building's long side, in radians."""
    c = list(shape.minimum_rotated_rectangle.exterior.coords)
    a, b = max(zip(c[:2], c[1:3], strict=True), key=lambda e: math.dist(*e))
    return math.atan2(b[1] - a[1], b[0] - a[0])


def column(shaft, trim, x: float, y: float, radius: float, low: float, top: float) -> None:
    """A round column with a base and a flared capital, a little narrower at the top.

    One thinner than half a metre is a post or a pipe, and is drawn plain."""
    foot, cap = low + FOOT_M, top - CAP_M
    if cap - foot < 1.0 or radius < 0.25:
        shaft.cylinder((x, y, low), radius, top - low, FACETS, cap=False)
        return
    trim.cylinder((x, y, low), radius * 1.28, FOOT_M * 0.55, FACETS)
    trim.cylinder((x, y, low + FOOT_M * 0.55), radius * 1.15, FOOT_M * 0.45, FACETS)
    shaft.cylinder((x, y, foot), radius, cap - foot, FACETS, top_radius=radius * 0.86, cap=False)
    trim.cylinder((x, y, cap), radius * 0.95, CAP_M * 0.6, FACETS, top_radius=radius * 1.2,
                  cap=False)
    r = radius * 1.22
    trim.box((x, y, cap + CAP_M * 0.6), (2 * r, 2 * r, CAP_M * 0.4))


def stack(columns: list[tuple]) -> list[tuple]:
    """Columns drawn on several floors, one above the other, as one.

    Each is `(x, y, radius, low, top)`; the result spans from the lowest to the highest."""
    out: list[list] = []
    for x, y, r, low, top in sorted(columns, key=lambda c: c[3]):
        for c in out:
            if math.dist((x, y), c[:2]) < 0.6 and low - c[4] < 0.6:
                c[4] = max(c[4], top)
                break
        else:
            out.append([x, y, r, low, top])
    return [tuple(c) for c in out]


def pilasters(runs, length: float, spec: dict) -> list[tuple[float, float]]:
    """Where flat pilasters stand on a wall: the plain stretches between groups of windows.

    A stretch at the end of a wall is a corner, and its pilaster runs to the corner."""
    if not any(r[0] == "glass" for r in runs):
        return []
    least, most = spec["least_m"], spec.get("most_m", 1.2)
    out = []
    for kind, lo, hi, _ in runs:
        lo, hi = max(lo, 0.0), min(hi, length)
        if kind != "wall" or hi - lo < least:
            continue
        if lo < 0.05:
            out.append((0.0, min(hi - 0.12, most)))
        elif hi > length - 0.05:
            out.append((max(lo + 0.12, length - most), length))
        else:
            wide, mid = min(hi - lo - 0.2, most), (lo + hi) / 2
            out.append((mid - wide / 2, mid + wide / 2))
    return out
