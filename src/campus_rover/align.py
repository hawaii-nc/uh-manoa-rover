"""How far the lidar lies from the site's own survey, sideways.

A lidar tile and a campus survey are each right in their own frame, and the two frames can be a
metre apart (a datum the map service did not say). Heights then come from beside the thing they
are read for: a wall's roof stands over the path next to it. Two measurements that share nothing
say how far to move the lidar (`world.horizontal_shift_m`):

- `ground_shift`: bare-ground returns are strong off grass and weak off paving, so the return
  strength is slid over the surveyed lawns and paving until the two agree best;
- `roof_shift`: each mapped footprint is slid over the lidar's roof until they overlap best.
"""

from __future__ import annotations

import numpy as np
import shapely

REACH_M = 3.0                # how far either way to look
MIN_ROOF_M2 = 250.0          # a shed's outline is too few cells to place


def paint(shapes, x0: float, y0: float, cols: int, rows: int, res: float) -> np.ndarray:
    """A mask of polygons, row 0 at the south edge like the lidar's."""
    from PIL import Image, ImageDraw

    img = Image.new("L", (cols, rows))
    draw = ImageDraw.Draw(img)
    for g in shapes:
        for p in getattr(g, "geoms", [g]):
            if p.geom_type != "Polygon" or p.is_empty:
                continue
            for k, ring in enumerate([p.exterior, *p.interiors]):
                pts = [((c[0] - x0) / res, (c[1] - y0) / res) for c in ring.coords]
                draw.polygon(pts, fill=0 if k else 1)
    return np.asarray(img, dtype=bool)


def _moves(step: float, reach: float, about=(0.0, 0.0)):
    k = np.arange(-reach, reach + step / 2, step)
    return [(round(float(about[0] + a), 3), round(float(about[1] + b), 3)) for a in k for b in k]


def ground_shift(rasters, grass, paved, sample: int = 300_000, seed: int = 0) -> dict:
    """The move `(east, north)` that lays the lidar's ground returns on the surveyed ground."""
    rows, cols = rasters.shape
    fine = rasters.res / 2
    size = (rasters.x0, rasters.y0, cols * 2, rows * 2, fine)
    lawn = paint(grass, *size)
    kind = lawn.astype(np.int8) - (paint(paved, *size) & ~lawn).astype(np.int8)
    seen = (rasters.ground_n > 0) & np.isfinite(rasters.intensity) & (rasters.intensity > 0)
    r, c = np.nonzero(seen)
    if len(r) > sample:
        pick = np.random.default_rng(seed).choice(len(r), sample, replace=False)
        r, c = r[pick], c[pick]
    value = rasters.intensity[r, c]
    if len(value) < 100:
        return {"cells": int(len(value))}
    value = np.clip(value, *np.percentile(value, [2, 98]))

    def agree(move):
        j = np.floor(((c + 0.5) * rasters.res + move[0]) / fine).astype(int)
        i = np.floor(((r + 0.5) * rasters.res + move[1]) / fine).astype(int)
        ok = (i >= 0) & (j >= 0) & (i < rows * 2) & (j < cols * 2)
        k = np.where(ok, kind[np.clip(i, 0, rows * 2 - 1), np.clip(j, 0, cols * 2 - 1)], 0)
        on = k != 0
        if on.sum() < 100 or np.ptp(k[on]) == 0 or np.ptp(value[on]) == 0:
            return -1.0
        return float(np.corrcoef(value[on], k[on])[0, 1])

    best = max(_moves(0.5, REACH_M), key=agree)
    best = max(_moves(0.25, 0.5, best), key=agree)
    return {"move_m": list(best), "agreement": round(agree(best), 3),
            "agreement_as_loaded": round(agree((0.0, 0.0)), 3), "cells": int(len(r))}


def roof_shift(rasters, footprints) -> dict:
    """The median move `(east, north)` that lays the lidar's roofs on the mapped footprints."""
    moves, tried = [], _moves(rasters.res, REACH_M - 0.5)
    rows, cols = rasters.shape
    n = int(np.ceil((REACH_M + 1) / rasters.res))
    for poly in footprints:
        if poly.geom_type != "Polygon" or poly.area < MIN_ROOF_M2:
            continue
        a, b, c, d = poly.bounds
        c0, c1 = (int((v - rasters.x0) / rasters.res) for v in (a, c))
        r0, r1 = (int((v - rasters.y0) / rasters.res) for v in (b, d))
        if min(r0, c0) < n or r1 + n >= rows or c1 + n >= cols:
            continue
        box = np.s_[r0 - n:r1 + n + 1, c0 - n:c1 + n + 1]
        up = np.nan_to_num(rasters.dsm_bldg[box] - rasters.dtm[box])
        x, y = np.meshgrid(rasters.x0 + (np.arange(c0 - n, c1 + n + 1) + 0.5) * rasters.res,
                           rasters.y0 + (np.arange(r0 - n, r1 + n + 1) + 0.5) * rasters.res)
        inside = shapely.contains_xy(poly, x, y)
        tall = float(np.median(up[inside])) if inside.any() else 0.0
        if tall < 2.5:
            continue
        roof = up > max(2.2, 0.6 * tall)
        if roof[inside].mean() < 0.8:
            continue

        def overlap(move, inside=inside, roof=roof):
            k = [int(round(v / rasters.res)) for v in move]
            at = np.roll(roof, (k[1], k[0]), (0, 1))
            return (at & inside).sum() / max((at | inside).sum(), 1)

        moves.append(max(tried, key=overlap))
    if not moves:
        return {"buildings": 0}
    m = np.array(moves)
    return {"move_m": [float(v) for v in np.median(m, axis=0)], "buildings": len(m),
            "half_of_them_within_m": [round(float(v), 2) for v in
                                      np.percentile(np.abs(m - np.median(m, axis=0)), 50, axis=0)]}
