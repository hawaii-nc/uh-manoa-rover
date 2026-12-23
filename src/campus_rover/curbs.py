"""The step at a road's edge, off the lidar's own points.

A ground grid averages the two sides of a curb into a ramp. The points themselves do not: with
the lidar laid on the survey (`align.py`), those on the road side of a surveyed edge and those
beside it are two level surfaces 12 cm apart at a standard curb and none at a driveway.

- `Sides`: near every road edge, how far the road and the ground beside it each lie from the
  grid. `Rasters.ground_z` adds it, so a road is drawn at its gutter and a sidewalk at its own
  height, and the curb between them rises by what was measured.
- `step_at`: the step at one spot, from two straight lines fitted either side of the edge.
  Tested on edges of known kind at UH: 0.5 cm (median) where UH maps a ramp or a gap in the
  curb, 12.6 cm where it maps a curb beside a sidewalk; the points scatter 0.7 cm.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import numpy as np

BAND_M = 2.5              # how far from a road's edge the two levels are told apart
EDGE_M = 0.30             # points this close to the surveyed edge could be on either side
SPREAD_M = 0.60           # the reach of the plane that makes a level out of points
ENOUGH = 1.5              # points' worth of weight before a level counts as seen
SMOOTH_M = 1.5            # smooths the grid until a curb is gone and the hill is left
LEVEL_M2 = 0.001          # keeps a plane through a few points from tipping over
CURB_MIN_M = 0.05         # a step lower than this is not a curb
LIP_M = 0.012             # a curb is drawn this much proud of the walk, whose large triangles
                          # otherwise poke through it
CURB_MAX_M = 0.30         # and one higher is a wall, not a curb


@dataclass
class Sides:
    """Two grids, row 0 at the south edge: metres to add to the ground grid's height."""

    x0: float
    y0: float
    res: float
    road: np.ndarray          # for the road's surface
    beside: np.ndarray        # for whatever lies beside it
    seen: np.ndarray          # both were measured here
    on_road: np.ndarray       # this cell is road

    def _cell(self, x, y):
        rows, cols = self.on_road.shape
        c = np.floor((np.asarray(x) - self.x0) / self.res).astype(int)
        r = np.floor((np.asarray(y) - self.y0) / self.res).astype(int)
        ok = (c >= 0) & (c < cols) & (r >= 0) & (r < rows)
        return np.clip(r, 0, rows - 1), np.clip(c, 0, cols - 1), ok

    def lift(self, x, y, on: str | None = None):
        """What to add at a point: `on` is "road", "beside", or None to go by the survey."""
        from .lidar import bilinear

        at = ((np.asarray(x) - self.x0) / self.res - 0.5,
              (np.asarray(y) - self.y0) / self.res - 0.5)
        r, c, ok = self._cell(x, y)
        road = 0.0 if on == "beside" else bilinear(self.road, *at)
        beside = 0.0 if on == "road" else bilinear(self.beside, *at)
        if on is None:
            out = np.where(self.on_road[r, c], road, beside)
        else:
            out = road if on == "road" else beside
        return np.where(ok, out, 0.0)

    def measured(self, x, y):
        r, c, ok = self._cell(x, y)
        return self.seen[r, c] & ok

    def save(self, path) -> None:
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        np.savez_compressed(path, x0=self.x0, y0=self.y0, res=self.res, seen=self.seen,
                            road=self.road.astype(np.float32), on_road=self.on_road,
                            beside=self.beside.astype(np.float32))

    @classmethod
    def load(cls, path) -> Sides | None:
        if not Path(path).exists():
            return None
        d = np.load(path)
        return cls(float(d["x0"]), float(d["y0"]), float(d["res"]), d["road"].astype(float),
                   d["beside"].astype(float), d["seen"], d["on_road"])


def _planes(x, y, z, r, c, cx, cy, s):
    """At every cell the height of a plane fitted to the points round it, nearer ones counting
    more, and how many points' worth that was. A plane and not an average: an average of the
    points on one side of an edge is the height half a metre back from it."""
    from scipy.ndimage import gaussian_filter

    full = 2 * np.pi * s * s                     # a weight of 1 is then one point's worth

    def near_sum(v):
        g = np.zeros(cx.shape)
        np.add.at(g, (r, c), v)
        return gaussian_filter(g, s, truncate=2.5) * full

    n, sx, sy, sz = near_sum(np.ones(len(x))), near_sum(x), near_sum(y), near_sum(z)
    w = np.maximum(n, 1e-6)
    mx, my, mz = sx / w, sy / w, sz / w
    # second moments about each cell's own mean; a little is added so few points stay level
    vxx = near_sum(x * x) / w - mx * mx + LEVEL_M2 * (1 + 3 / w)
    vyy = near_sum(y * y) / w - my * my + LEVEL_M2 * (1 + 3 / w)
    vxy = near_sum(x * y) / w - mx * my
    vxz, vyz = near_sum(x * z) / w - mx * mz, near_sum(y * z) / w - my * mz
    det = np.maximum(vxx * vyy - vxy * vxy, 1e-9)
    gx, gy = (vyy * vxz - vxy * vyz) / det, (vxx * vyz - vxy * vxz) / det
    return n, mz + gx * (cx - mx) + gy * (cy - my)


def split_sides(points, rasters, roads, res: float = 0.25) -> Sides:
    """The two levels at every road edge. `points`: ground returns (x, y, z) in the frame of
    `rasters`, whose heights they are compared with; `roads`: the surveyed road polygons."""
    import shapely
    from scipy.ndimage import gaussian_filter

    from .align import paint

    x0, y0, x1, y1 = rasters.bounds
    cols, rows = int(round((x1 - x0) / res)), int(round((y1 - y0) / res))
    road = shapely.union_all([g.buffer(0) for g in roads])
    edge = road.boundary
    on_road = paint([road], x0, y0, cols, rows, res)
    near = paint([edge.buffer(BAND_M)], x0, y0, cols, rows, res)
    p = np.asarray(points, dtype=float).reshape(-1, 3)
    p = p[(p[:, 0] > x0) & (p[:, 0] < x1) & (p[:, 1] > y0) & (p[:, 1] < y1)]
    c = np.clip(((p[:, 0] - x0) / res).astype(int), 0, cols - 1)
    r = np.clip(((p[:, 1] - y0) / res).astype(int), 0, rows - 1)
    p, r, c = p[near[r, c]], r[near[r, c]], c[near[r, c]]
    # Heights over a surface smooth enough not to know about the curb, so that a hill is not
    # mistaken for one; what is kept is each level over the grid itself.
    even = gaussian_filter(rasters.dtm, SMOOTH_M / rasters.res)
    from .lidar import bilinear

    def smooth(x, y):
        return bilinear(even, (x - x0) / rasters.res - 0.5, (y - y0) / rasters.res - 0.5)

    off = p[:, 2] - smooth(p[:, 0], p[:, 1])
    spots = shapely.points(p[:, :2])
    shapely.prepare(road)
    edges = shapely.STRtree(shapely.get_parts(shapely.segmentize(edge, 4.0)))
    shut = np.zeros(len(p), bool)
    shut[edges.query(spots, predicate="dwithin", distance=EDGE_M)[0]] = True
    inside = shapely.contains_properly(road, spots)
    cx, cy = np.meshgrid((np.arange(cols) + 0.5) * res, (np.arange(rows) + 0.5) * res)
    lift = smooth(x0 + cx, y0 + cy) - bilinear(rasters.dtm, (cx / rasters.res) - 0.5,
                                               (cy / rasters.res) - 0.5)
    levels, weights = [], []
    for mine in (inside & ~shut, ~inside & ~shut):
        w, level = _planes(p[mine, 0] - x0, p[mine, 1] - y0, off[mine], r[mine], c[mine], cx, cy,
                           SPREAD_M / res)
        some = np.clip(w / ENOUGH, 0.0, 1.0)     # fades back into the grid where points run out
        levels.append(np.where(near, (level + lift) * some, 0.0))
        weights.append(w)
    seen = near & (weights[0] > ENOUGH) & (weights[1] > ENOUGH)
    return Sides(x0, y0, res, levels[0], levels[1], seen, on_road)


def step_at(points, tree, end, ahead, half: float = 0.6, reach: float = 1.3) -> float | None:
    """How far the ground drops from behind `end` to ahead of it, metres; None = too few points.

    `points` (x, y, z) with a `scipy.spatial.cKDTree` over x and y. `ahead` points from the walk
    to the road, one unit long. The edge itself is looked for within 0.45 m of `end`."""
    end, ahead = np.asarray(end, float), np.asarray(ahead, float)
    q = points[tree.query_ball_point(end, reach + 0.3)]
    if len(q) < 16:
        return None
    d = q[:, :2] - end
    along, across = d @ ahead, d @ np.array([-ahead[1], ahead[0]])
    keep = (np.abs(along) < reach) & (np.abs(across) < half)
    along, across, z = along[keep], across[keep], q[keep, 2]
    best = None
    for s in np.arange(-0.45, 0.46, 0.075):
        behind, front = along < s - 0.07, along > s + 0.07
        if behind.sum() < 6 or front.sum() < 6:
            continue
        use = behind | front
        m = np.c_[behind, front, np.where(behind, along - s, 0), np.where(front, along - s, 0),
                  across][use].astype(float)
        w = np.ones(int(use.sum()))
        for _ in range(4):                       # least absolute error, so a leaf counts little
            fit = np.linalg.lstsq(m * w[:, None], z[use] * w, rcond=None)[0]
            miss = np.abs(z[use] - m @ fit)
            w = 1.0 / np.sqrt(np.maximum(miss, 0.02))
        if best is None or miss.mean() < best[0]:
            best = (miss.mean(), fit[0] - fit[1])
    return None if best is None else round(float(best[1]), 3)


def measure_steps(crossings, points) -> int:
    """Write the step at each end onto every crossing the lidar has points for; how many."""
    from scipy.spatial import cKDTree

    points = np.asarray(points, float).reshape(-1, 3)
    if not len(points):
        return 0
    tree, n = cKDTree(points[:, :2]), 0
    for c in crossings:
        a, b = np.asarray(c.a, float), np.asarray(c.b, float)
        ahead = (b - a) / max(float(np.hypot(*(b - a))), 1e-6)
        steps = [step_at(points, tree, a, ahead), step_at(points, tree, b, -ahead)]
        c.steps_m = None if steps == [None, None] else steps
        n += c.steps_m is not None
    return n


def load_points(path) -> np.ndarray:
    """The ground points `read-curbs` kept beside the levels in `path`."""
    path = Path(path).with_name(Path(path).stem + "_points.npz")
    if not path.exists():
        return np.zeros((0, 3))
    d = np.load(path)
    return d["p"].astype(float) + d["at"]


def curb_levels(rasters, paved):
    """`(base, top, kind)` functions for a surveyed curb: the road's height, the curb's, and what
    the height rests on ("measured", "dropped" or "assumed").

    Level with the walkway behind it and no step to the road: the curb is dropped there. Level
    with a lawn behind it: the lawn may simply lie low, so the curb keeps its assumed height."""
    import shapely

    from .ground import CURB_HEIGHT_M

    sides = rasters.sides
    tree = shapely.STRtree(list(paved))

    def levels(x, y):
        x, y = np.asarray(x, float), np.asarray(y, float)
        flat = np.asarray(rasters.ground_z(x, y), float)
        if sides is None:
            return flat, flat + CURB_HEIGHT_M, np.full(len(x), "assumed", dtype=object)
        road = np.asarray(rasters.ground_z(x, y, "road"), float)
        beside = np.asarray(rasters.ground_z(x, y, "beside"), float)
        rise, seen = beside - road, sides.measured(x, y)
        by_walk = np.zeros(len(x), bool)
        by_walk[tree.query(shapely.points(x, y), predicate="dwithin", distance=0.35)[0]] = True
        kind = np.where(seen & (rise >= CURB_MIN_M) & (rise <= CURB_MAX_M), "measured",
                        np.where(seen & (np.abs(rise) < CURB_MIN_M) & by_walk, "dropped",
                                 "assumed")).astype(object)
        low = np.where(seen, np.minimum(road, beside), flat)
        top = np.select([kind == "measured", kind == "dropped"],
                        [beside + LIP_M, np.maximum(road, beside) + LIP_M],
                        np.where(seen, road, flat) + CURB_HEIGHT_M)
        return low, np.maximum(top, low + 0.003), kind

    return levels


def read_points(tiles, bbox, shift_xy, shift_z, near) -> np.ndarray:  # pragma: no cover - data
    """Ground returns within the band round the roads. `near`: `(mask, x0, y0, cell)`."""
    import laspy

    from .lidar import GROUND

    mask, mx, my, cell = near
    x0, y0, x1, y1 = bbox
    out = []
    for path in tiles:
        with laspy.open(str(path)) as f:
            h = f.header
            if h.maxs[0] + shift_xy[0] < x0 or h.mins[0] + shift_xy[0] > x1 \
                    or h.maxs[1] + shift_xy[1] < y0 or h.mins[1] + shift_xy[1] > y1:
                continue
            for part in f.chunk_iterator(4_000_000):
                k = np.asarray(part.classification) == GROUND
                x = np.asarray(part.x)[k] + shift_xy[0]
                y = np.asarray(part.y)[k] + shift_xy[1]
                z = np.asarray(part.z)[k] + shift_z
                k = (x > x0) & (x < x1) & (y > y0) & (y < y1)
                x, y, z = x[k], y[k], z[k]
                k = mask[np.clip(((y - my) / cell).astype(int), 0, mask.shape[0] - 1),
                         np.clip(((x - mx) / cell).astype(int), 0, mask.shape[1] - 1)]
                out.append(np.c_[x[k], y[k], z[k]])
    return np.vstack(out) if out else np.zeros((0, 3))
