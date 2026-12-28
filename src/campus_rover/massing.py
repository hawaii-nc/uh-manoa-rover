"""Real building shapes from lidar: footprint + roof heights -> stacked blocks.

A footprint alone gives a box. Lidar shows what is on top: a tower above a
podium, a courtyard, a stair core, a pitched roof. `building_massing` reads
the roof heights inside one footprint and returns:

- `blocks`  flat-roofed pieces (polygon + roof height), one per roof level
- `pitched` True when the roof slopes; then `roof_grid` holds the roof surface
- `height_at(x, y)` roof height above the building's base at any point,
  used to hide walls that are buried inside a taller neighbouring block

Everything is in meters. Heights are measured above `base_z`, the ground
level at the building.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

MIN_BUILDING_HEIGHT = 2.2   # lower than this inside a footprint = open courtyard
LEVEL_WINDOW = 1.25         # roof heights within this of a level belong to it

# How much of a footprint has to have something standing on it before the footprint is
# believed to be a building. A footprint layer carries polygons that no longer have a
# building under them, and a few that never did. Measured over the 118 buildings of the UH
# model: a real building covers 94-100 % of its own footprint, and the footprints with
# nothing under them covered 0-10 % (one of them, 1227 m2 and drawn 10.6 m tall, had 174 m
# of UH's own surveyed walkway and eight stair runs inside it). 0.25 sits between the two
# with a wide margin on each side. A footprint the lidar barely covers is a different case
# and is still drawn: no data is not the same as data saying nothing is there.
MIN_SOLID_SHARE = 0.25

# How much of a roof's core has to slope before it is drawn as a pitched roof.
# The lidar measures the surface, so it decides; the city's surveyed ROOFTYPE only
# moves the bar, because a classification is weaker evidence than a measurement.
# With no statement the bar is PITCH_SHARE["unstated"], which is what it always was.
PITCH_SHARE = {"unstated": 0.5, "Pitched": 0.35, "Complex": 0.5, "Flat": 0.65}
ROOF_FORMS = ("levels", "planes", "raked")
RAKE_M = 0.9                # two rows of a stand's seats, drawn as one step
OUTLINE_M = 0.9             # a wall this near the mapped outline is that outline's wall
PITCH_SLOPE = (0.2, 1.6)    # a roof slope in this band is a pitch, not a wall or a terrace


@dataclass
class Block:
    polygon: object          # shapely Polygon
    height: float            # roof height above base_z


@dataclass
class Massing:
    base_z: float
    height: float                      # tallest roof level above base_z
    blocks: list[Block] = field(default_factory=list)
    pitched: bool = False
    eave: float = 0.0
    # Roof surface samples for pitched roofs and for height_at().
    x0: float = 0.0
    y0: float = 0.0
    res: float = 0.5
    roof: np.ndarray | None = None     # height above base_z, 0 outside the building
    # The sides of a sloped roof, `(polygon, (a, b, c))` with z = a x + b y + c over base_z, in
    # place of the raw samples where planes explain them.
    slopes: list = field(default_factory=list)
    # What the city's 3D layer said the roof is, and whether the lidar agreed.
    # roof_type is "" when nothing was published for this building.
    roof_type: str = ""
    roof_type_agrees: bool | None = None
    pitch_share: float | None = None   # share of the roof core that slopes
    # Share of the footprint with something standing on it, as the lidar measures it. Below
    # MIN_SOLID_SHARE the footprint is not treated as a building and `blocks` is empty: a
    # caller that draws the blocks therefore draws nothing, which is the right default.
    solid_share: float = 1.0

    def height_at(self, x: float, y: float) -> float:
        if self.roof is None:
            return 0.0
        c = int((x - self.x0) / self.res)
        r = int((y - self.y0) / self.res)
        if 0 <= r < self.roof.shape[0] and 0 <= c < self.roof.shape[1]:
            return float(self.roof[r, c])
        return 0.0


def box_massing(polygon, base_z: float, height: float) -> Massing:
    """Fallback when there is no lidar: one block at a given height."""
    return Massing(base_z, height, [Block(polygon, height)])


def building_massing(polygon, rasters, max_levels: int = 5, min_area_m2: float = 14.0,
                     default_height: float = 10.0, roof_type: str = "",
                     min_solid_share: float = MIN_SOLID_SHARE, form: str | None = None
                     ) -> Massing:
    """Split one footprint into roof levels using the lidar roof and ground grids.

    `roof_type` is what the city's 3D layer published for this building, if
    anything: `Flat`, `Pitched` or `Complex`. It moves the bar for calling a roof
    pitched (`PITCH_SHARE`); it never overrides the lidar, which is the measurement.
    `form` is a photograph's word on the roof (`ROOF_FORMS`). `levels`: flat pieces at several
    heights, because a gym's stepped roof lights slope as much as a gable does, as far as a
    share can tell. `planes`: sheds that slope too little for the share, drawn as the planes
    the lidar shows, if planes explain it. `raked`: a stand's rows of seats, a level every
    `RAKE_M`.
    The result records what was said and whether the lidar agreed, so the two can be
    compared instead of one quietly winning.
    """
    import shapely
    from scipy import ndimage

    res = rasters.res
    minx, miny, maxx, maxy = polygon.bounds
    rows, cols = rasters.shape
    c0 = max(int((minx - rasters.x0) / res) - 1, 0)
    c1 = min(int((maxx - rasters.x0) / res) + 2, cols)
    r0 = max(int((miny - rasters.y0) / res) - 1, 0)
    r1 = min(int((maxy - rasters.y0) / res) + 2, rows)
    if c1 - c0 < 2 or r1 - r0 < 2:
        return box_massing(polygon, 0.0, default_height)

    xs = rasters.x0 + (np.arange(c0, c1) + 0.5) * res
    ys = rasters.y0 + (np.arange(r0, r1) + 0.5) * res
    gx, gy = np.meshgrid(xs, ys)
    inside = shapely.contains_xy(polygon, gx, gy)
    if inside.sum() < 4:
        return box_massing(polygon, float(np.nanmean(rasters.dtm[r0:r1, c0:c1])), default_height)

    # Ground level: a low percentile of the ground just around the footprint.
    ring = ndimage.binary_dilation(inside, iterations=4) & ~inside
    ground = rasters.dtm[r0:r1, c0:c1]
    base_z = float(np.percentile(ground[ring if ring.any() else inside], 20))

    roof = rasters.dsm_bldg[r0:r1, c0:c1] - base_z
    valid = np.isfinite(roof) & inside
    if valid.sum() < 0.3 * inside.sum():
        return box_massing(polygon, base_z, default_height)
    # A cell with no building return but with ground returns is open to the sky: the laser
    # went all the way down, so there is nothing above it and nothing to fill in. Without
    # this the fill paints the nearest roof over a courtyard, a lightwell or the gap
    # between two wings, and the gap between the wings of osm_593 -- with 71 m of UH's own
    # surveyed walkway through it -- came out roofed.
    open_sky = inside & ~np.isfinite(roof) & (rasters.ground_n[r0:r1, c0:c1] > 0)
    # Fill the rest from the nearest roof cell, then drop single-cell noise (antennas, birds).
    idx = ndimage.distance_transform_edt(~valid, return_distances=False, return_indices=True)
    roof = ndimage.median_filter(roof[tuple(idx)], size=5)
    roof = np.where(inside & ~open_sky, np.clip(roof, 0.0, None), 0.0)

    # Whether a cell has a building on it is a local question: how far the surface stands
    # above the ground *at that cell*, not above the one base elevation of the footprint.
    # Measured on cch_136, a 1227 m2 footprint on the Manoa hillside: 57.3 % of it cleared
    # the 2.2 m bar above the base, and 2.0 % cleared it above the ground underneath. The
    # ground itself climbed 2.4 m across the footprint, so bare hillside counted as
    # building. On the flat-ground buildings the two measures agree to within 0.2 points,
    # so this changes the sloped footprints and nothing else.
    standing = rasters.dsm_bldg[r0:r1, c0:c1] - ground
    local = np.where(np.isfinite(standing), standing, roof)      # no DTM: fall back to base
    solid = inside & (roof >= MIN_BUILDING_HEIGHT) & (local >= MIN_BUILDING_HEIGHT)
    share = float(solid.sum() / max(int(inside.sum()), 1))
    if share < min_solid_share:
        # The lidar covers this footprint and finds open ground. Drawing a box here would
        # assert a wall that three sources deny, and the walls this used to invent stood on
        # surveyed lawn, surveyed street and surveyed walkway. Report it; draw nothing.
        return Massing(base_z, 0.0, [], solid_share=round(share, 3))
    out = Massing(base_z, float(np.percentile(roof[solid], 98)), x0=xs[0] - res / 2,
                  y0=ys[0] - res / 2, res=res, roof=np.where(solid, roof, 0.0),
                  solid_share=round(share, 3))

    # Pitched roof? Then most of the roof is sloping, not flat. The city's surveyed
    # roof type, where it published one, moves the bar; the lidar still decides.
    gy_, gx_ = np.gradient(ndimage.uniform_filter(roof, size=3), res)
    slope = np.hypot(gx_, gy_)
    core = ndimage.binary_erosion(solid, iterations=3)
    out.roof_type = roof_type or ""
    bar = PITCH_SHARE.get(roof_type or "unstated", PITCH_SHARE["unstated"])
    if core.sum() > 40:
        lo, hi = PITCH_SLOPE
        share = float(np.mean((slope[core] > lo) & (slope[core] < hi)))
        out.pitch_share = round(share, 3)
        out.pitched = share > bar and form not in ("levels", "raked")
        # Agreement only means something for the two plain answers. `Complex` says
        # the roof is neither, so it can honestly come out either way.
        if roof_type in ("Pitched", "Flat"):
            out.roof_type_agrees = out.pitched == (roof_type == "Pitched")
    if form == "planes" and not out.pitched:
        out.pitched = _all_planes(out, solid, polygon, min_area_m2)
    if out.pitched:
        out.eave = float(np.percentile(roof[solid], 12))
        # The part with a roof on it, not the whole footprint: osm_593 is two wings of
        # 75 and 72 m2 inside a 557 m2 polygon, with 71 m of UH's surveyed walkway running
        # between them, and the pitched path used to wall all of it in.
        out.blocks = [Block(q, out.eave) for q in
                      _covered(solid, out.x0, out.y0, res, polygon, min_area_m2)] \
            or [Block(polygon, out.eave)]
        out.slopes = _sloped_sides(out)
        if out.slopes:
            # the walls stop where the lowest side starts, and `buildgen` runs them on up to it
            low = [a * x + b * y + c for q, (a, b, c) in out.slopes
                   for x, y in q.exterior.coords]
            out.eave = float(np.clip(np.percentile(low, 10), 0.75 * out.eave, 1.1 * out.eave))
            out.blocks = [Block(b.polygon, out.eave) for b in out.blocks]
        out.height = max(b.height for b in out.blocks)
        return out

    if form == "raked":
        low, high = np.percentile(roof[solid], (1, 99))
        levels = list(np.arange(low + RAKE_M / 2, high + RAKE_M / 2, RAKE_M))
    else:
        levels = _roof_levels(roof[solid], max_levels)
    label = np.full(roof.shape, -1)
    label[solid] = np.abs(roof[solid][:, None] - np.array(levels)[None, :]).argmin(axis=1)
    label = _absorb_small(label, solid, int(min_area_m2 / res ** 2))

    for k in np.unique(label[label >= 0]):
        height = float(np.median(roof[label == k]))
        comps, n = ndimage.label(label == k)
        for i in range(1, n + 1):
            cells = comps == i
            rr, cc = np.nonzero(cells)
            shape = cells_shape(rr, cc, out.x0, out.y0, res).buffer(res * 0.6,
                                                                    join_style="mitre")
            shape = shape.simplify(res * 1.2).intersection(polygon)
            for piece in getattr(shape, "geoms", [shape]):
                if piece.geom_type == "Polygon" and piece.area >= min_area_m2 * 0.5:
                    out.blocks.append(Block(piece, height))
    if not out.blocks:
        # Only the part with something standing on it. This used to be the whole footprint
        # at full height, which took a footprint that is mostly open ground and walled all
        # of it in at the height of its one solid corner.
        out.blocks = [Block(q, out.height) for q in
                      _covered(solid, out.x0, out.y0, res, polygon, min_area_m2)]
    out.blocks = on_outline(out.blocks, polygon)
    out.height = max((b.height for b in out.blocks), default=0.0)
    return out


def on_outline(blocks: list[Block], polygon, reach: float = OUTLINE_M) -> list[Block]:
    """The same blocks, with the walls that follow the mapped outline put exactly on it.

    Half-metre cells draw a 34 m wall as nineteen short ones that wander half a metre, and a
    facade built on those has no bays. The outline is surveyed and straight, so the strip just
    inside it goes to the block that reaches it, the largest first; a wall between two roof
    levels, or round a gap wider than twice the reach, stays where the lidar measured it."""
    import shapely

    def lay(op, a, b):
        """One overlay on a millimetre grid, and only the areas it leaves: near-coincident
        lines otherwise come back as threads that the next overlay refuses."""
        got = op(a, b, grid_size=1e-3)
        return shapely.MultiPolygon([g for g in shapely.get_parts(got)
                                     if g.geom_type == "Polygon" and g.area > 1e-4])

    cut, join, meet = shapely.difference, shapely.union, shapely.intersection
    rim = lay(cut, polygon, polygon.buffer(-reach, join_style="mitre"))
    if rim.is_empty or not blocks:
        return blocks
    shapes = [b.polygon for b in blocks]
    grown = dict(enumerate(shapes))
    claimed = shapely.MultiPolygon()
    for i in sorted(range(len(shapes)), key=lambda i: -shapes[i].area):
        more = lay(meet, rim, shapes[i].buffer(reach, join_style="mitre"))
        for other in (claimed, *(s for j, s in enumerate(shapes) if j != i)):
            if more.intersects(other):
                more = lay(cut, more, other)
        claimed = lay(join, claimed, more)
        whole = lay(meet, lay(join, shapes[i], more.buffer(0.005, join_style="mitre")), polygon)
        whole = max(whole.geoms, key=lambda g: g.area, default=shapes[i]).simplify(0.04)
        if whole.geom_type == "Polygon" and whole.is_valid and whole.area >= shapes[i].area:
            grown[i] = whole
    return [Block(grown[i], b.height) for i, b in enumerate(blocks)]


def cells_shape(rr, cc, x0: float, y0: float, res: float):
    """The outline of a set of grid cells. Cells side by side in a row are one box, which
    is the same shape and a hundred times fewer boxes to join."""
    import shapely

    order = np.lexsort((cc, rr))
    rr, cc = np.asarray(rr)[order], np.asarray(cc)[order]
    first = np.r_[True, (np.diff(rr) != 0) | (np.diff(cc) != 1)]
    last = np.r_[first[1:], True]
    r, a, b = rr[first], cc[first], cc[last] + 1
    return shapely.union_all(shapely.box(x0 + a * res, y0 + r * res,
                                         x0 + b * res, y0 + (r + 1) * res))


def _all_planes(m: Massing, solid, polygon, min_area_m2: float) -> bool:
    """Whether the lidar's roof is whole planes, however little they slope."""
    parts = _covered(solid, m.x0, m.y0, m.res, polygon, min_area_m2) or [polygon]
    trial = Massing(m.base_z, m.height, [Block(q, m.height) for q in parts], roof=m.roof,
                    x0=m.x0, y0=m.y0, res=m.res)
    return bool(_sloped_sides(trial))


def _sloped_sides(m: Massing, off_m: float = 0.4) -> list:
    """The roof as the planes the lidar shows, or nothing where planes do not explain it."""
    from .twin import planes
    from .twin.data import Grids

    seen = np.where(m.roof > 0, m.roof, np.nan)[::-1].astype(float)
    grids = Grids(m.x0, m.y0 + m.roof.shape[0] * m.res, m.res, np.zeros(seen.shape), seen,
                  np.nan_to_num(seen))
    out = []
    for block in m.blocks:
        found = planes.fit(block.polygon, grids)
        if not found:
            return []
        for part, plane in planes.facets(block.polygon, found, grids):
            got = planes._cells(part, grids, 0.0)
            if got is not None and got[1].sum() > 8:
                h, inside, x, y = got
                a, b, c = plane
                if np.median(np.abs(a * x[inside] + b * y[inside] + c - h[inside])) > off_m:
                    return []
            out.append((part, tuple(float(v) for v in plane)))
    return out


def _covered(mask: np.ndarray, x0: float, y0: float, res: float, polygon,
             min_area_m2: float) -> list:
    """The polygons the cells of `mask` actually cover, clipped to the footprint.

    A footprint is not always full of building. Two of UH's are a pair of wings with a
    walkway between them, and one is a hillside with a shed on it. Drawing the whole
    footprint puts a wall across the gap, and the dataset's labels then call that walkway
    blocked, so the shape drawn is the shape measured."""

    rr, cc = np.nonzero(mask)
    if not len(rr):
        return []
    got = cells_shape(rr, cc, x0, y0, res).buffer(res * 0.6, join_style="mitre")
    got = got.simplify(res * 1.2).intersection(polygon)
    return [q for q in getattr(got, "geoms", [got])
            if q.geom_type == "Polygon" and q.area >= min_area_m2 * 0.5]


def _roof_levels(heights: np.ndarray, max_levels: int) -> list[float]:
    """Pick the main roof heights: repeatedly take the most common height and
    claim everything within LEVEL_WINDOW of it."""
    left = heights.copy()
    levels: list[float] = []
    while len(levels) < max_levels and len(left) > 0.03 * len(heights):
        bins = np.arange(left.min(), left.max() + 1.0, 0.5)
        if len(bins) < 2:
            levels.append(float(np.median(left)))
            break
        hist, edges = np.histogram(left, bins=bins)
        peak = edges[hist.argmax()] + 0.25
        near = np.abs(left - peak) <= LEVEL_WINDOW
        levels.append(float(np.median(left[near])) if near.any() else float(peak))
        left = left[~near]
    return levels or [float(np.median(heights))]


def _absorb_small(label: np.ndarray, solid: np.ndarray, min_cells: int) -> np.ndarray:
    """Merge patches smaller than min_cells into the nearest larger patch."""
    from scipy import ndimage

    keep = np.zeros(label.shape, dtype=bool)
    for k in np.unique(label[label >= 0]):
        comps, n = ndimage.label(label == k)
        if n == 0:
            continue
        sizes = ndimage.sum(np.ones_like(comps), comps, index=np.arange(1, n + 1))
        keep |= np.isin(comps, np.nonzero(sizes >= min_cells)[0] + 1)
    if not keep.any():
        return label
    idx = ndimage.distance_transform_edt(~keep, return_distances=False, return_indices=True)
    return np.where(solid, label[tuple(idx)], -1)
