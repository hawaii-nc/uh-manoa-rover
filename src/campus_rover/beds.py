"""What grows in the planting beds, off the raw lidar.

UH's survey draws every bed and marks one point for each species in it, not every plant, so a
bed of shrubs came out as one shrub on bare soil, and a bed with no point was given an even
scatter. The laser knows better: over a planted square metre many of its returns stop between
knee and head height, over a bare one they reach the ground, and enough of them get through a
tree's crown to say so underneath it as well.

`read-beds` counts them once and keeps the answer; the build plants what was found at the height
it was found. Which species it is stays with UH's survey where the bed has a point, and is
otherwise the mix UH's photographs show (`world.py`).
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import numpy as np

CELL_M = 1.0
LOW_M = (0.25, 2.0)         # above the ground: over mulch and curbs, under the lowest boughs
MIN_RETURNS = 4             # fewer say nothing about a square metre
PLANTED_SHARE = 0.3         # of the returns that got below 2 m, how many must stop on the way
TRUNK_M = 0.6               # a trunk stops them too,
LOW_TREE_M = 5.0            # and so do the boughs of a tree no taller than this
SEEN_SHARE = 0.4            # a bed of which less was seen is not judged


@dataclass
class Beds:
    x0: float
    y0: float
    tall: np.ndarray        # rows from the south: height of what grows there, 0 bare, NaN unseen

    def save(self, path) -> None:
        np.savez_compressed(path, at=[self.x0, self.y0], tall=self.tall.astype(np.float16))

    @classmethod
    def load(cls, path) -> Beds | None:
        if not Path(path).exists():
            return None
        d = np.load(path)
        return cls(*(float(v) for v in d["at"]), d["tall"].astype(float))

    def plants(self, bed, trunks=()) -> list[tuple[float, float, float]] | None:
        """`(x, y, height)` of what stands in one bed, one plant a square metre, or None where
        the laser saw too little of it to say. `trunks` are `(x, y, reach)` of the trees: what
        stands within a tree's reach is the tree (`tree_reach`)."""
        import shapely

        x0, y0, x1, y1 = bed.bounds
        c, r = np.meshgrid(np.arange(int(x0 - self.x0), int(x1 - self.x0) + 1),
                           np.arange(int(y0 - self.y0), int(y1 - self.y0) + 1))
        c, r = c.ravel(), r.ravel()
        k = (c >= 0) & (r >= 0) & (c < self.tall.shape[1]) & (r < self.tall.shape[0])
        c, r = c[k], r[k]
        x, y = self.x0 + c + 0.5, self.y0 + r + 0.5
        k = shapely.contains_xy(bed, x, y)
        c, r, x, y = c[k], r[k], x[k], y[k]
        tall = self.tall[r, c]
        if not len(tall) or np.isfinite(tall).mean() < SEEN_SHARE:
            return None
        k = np.nan_to_num(tall) > 0
        rng = np.random.default_rng(int(abs(x0) * 10) % 100003 + int(abs(y0) * 10) % 100003)
        x, y, tall = (v[k] for v in (x, y, tall))
        x, y = (v + rng.uniform(-0.3, 0.3, len(v)) for v in (x, y))
        k = shapely.contains_xy(bed.buffer(-0.15), x, y)
        if len(trunks):
            tx, ty, reach = np.asarray(trunks, float).T
            k &= (np.hypot(x[:, None] - tx, y[:, None] - ty) > reach).all(axis=1)
        return [(float(a), float(b), float(h)) for a, b, h in
                zip(x[k], y[k], tall[k], strict=True)]


def tree_reach(height: float | None, crown_radius: float | None) -> float:
    """How far from its trunk a tree itself stops the laser below head height."""
    if height and crown_radius and height < LOW_TREE_M:
        return max(TRUNK_M, float(crown_radius))
    return TRUNK_M


def measure(x, y, height, bounds) -> Beds:
    """`height` of each return over the ground, inside the beds only."""
    x0, y0, x1, y1 = bounds
    x0, y0 = np.floor(x0), np.floor(y0)
    shape = int(np.ceil(y1 - y0)), int(np.ceil(x1 - x0))
    k = (height > -0.3) & (height < LOW_M[1])
    x, y, height = (np.asarray(v)[k] for v in (x, y, height))
    cell = (y - y0).astype(int) * shape[1] + (x - x0).astype(int)
    low = height > LOW_M[0]
    every, stopped = (np.bincount(cell, w, shape[0] * shape[1])[:shape[0] * shape[1]]
                      for w in (None, low))
    tall = np.where(every >= MIN_RETURNS, 0.0, np.nan)
    order = np.argsort(cell[low], kind="stable")
    cells, h = cell[low][order], height[low][order]
    at, first = np.unique(cells, return_index=True)
    for c, here in zip(at, np.split(h, first[1:]), strict=True):
        if every[c] >= MIN_RETURNS and stopped[c] >= PLANTED_SHARE * every[c]:
            tall[c] = np.percentile(here, 80)
    return Beds(float(x0), float(y0), tall.reshape(shape))


def read(tiles, beds, rasters, shift_xy, shift_z) -> Beds:         # pragma: no cover - site data
    """Measure `beds` (polygons) off the raw tiles, over the ground in `rasters`."""
    import laspy
    import shapely

    from .lidar import GROUND

    area = shapely.union_all(beds)
    shapely.prepare(area)
    x0, y0, x1, y1 = area.bounds
    got = []
    for path in tiles:
        with laspy.open(str(path)) as f:
            h = f.header
            if h.maxs[0] + shift_xy[0] < x0 or h.mins[0] + shift_xy[0] > x1 \
                    or h.maxs[1] + shift_xy[1] < y0 or h.mins[1] + shift_xy[1] > y1:
                continue
            for part in f.chunk_iterator(4_000_000):
                x, y = np.asarray(part.x) + shift_xy[0], np.asarray(part.y) + shift_xy[1]
                # 1: not told apart, which is what plants are in this survey; 3-5: plants
                k = np.isin(np.asarray(part.classification), (1, GROUND, 3, 4, 5))
                k &= (x > x0) & (x < x1) & (y > y0) & (y < y1)
                k = np.flatnonzero(k)
                k = k[shapely.contains_xy(area, x[k], y[k])]
                z = np.asarray(part.z)[k] + shift_z
                got.append(np.c_[x[k], y[k], z - rasters.ground_z(x[k], y[k])])
    x, y, height = np.vstack(got).T
    return measure(x, y, height, area.bounds)
