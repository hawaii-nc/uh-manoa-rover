"""Can a wheeled rover go here? Labels, a slope map and a cost map for training.

Every semantic class gets one of three levels:

- `traversable`  walkway, ramp: what the rover is for
- `conditional`  grass, gravel, road, stepping stones: possible but not wanted, or only
                 at a crossing
- `blocked`      stairs, curbs, walls, planters, water, buildings, trunks, furniture

Slope can lower a level: a walkway steeper than the rover's limit is conditional, one
much steeper is blocked. The same table labels every pixel of a rendered image
(`LEVELS`, saved as JSON) and every cell of the ground raster built here, so what the
camera sees and what the planner assumes are one definition.

The levels are a policy, not a measurement: whether a rover may cross a road, or climb
a given grade, is the rover's rule. The table is the single place to change it.
"""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np

TRAVERSABLE, CONDITIONAL, BLOCKED = "traversable", "conditional", "blocked"
DYNAMIC = "dynamic"        # people, vehicles, animals: avoided, never a surface
OVERHEAD = "overhead"      # above the rover: it drives under this, it does not go round it
CODE = {BLOCKED: 0, CONDITIONAL: 1, TRAVERSABLE: 2}
DYNAMIC_CODE, OVERHEAD_CODE = 3, 4      # label-image codes; the ground raster holds neither
UNKNOWN_CODE = 255

LEVELS = {
    # ground
    "walkway": TRAVERSABLE, "ramp": TRAVERSABLE,
    "road": CONDITIONAL, "grass": CONDITIONAL, "gravel": CONDITIONAL, "dirt": CONDITIONAL,
    "stepstone": CONDITIONAL, "rock": CONDITIONAL, "sports_court": CONDITIONAL,
    "road_marking": CONDITIONAL, "building_slab": BLOCKED,
    "stairs": BLOCKED, "curb": BLOCKED, "wall": BLOCKED, "planter": BLOCKED, "water": BLOCKED,
    # structures and things standing on the ground
    "building": BLOCKED, "column": BLOCKED, "window": BLOCKED, "door": BLOCKED,
    "roof": BLOCKED, "tree": BLOCKED,
    # A tree is its trunk, which the rover goes round, and its crown, which it drives under.
    # Both were `tree` and both were blocked, which nothing else in the project agrees with:
    # `physics.PART_RULES` collides with the bark and not the leaves, and the planner's
    # raster blocks the trunk disc and leaves the ground under the crown traversable. Of
    # UH's 3,626 trees 96.6 % have their crown base at or above 1.1 m (median 4.59 m), and
    # 91 % of the `tree` pixels in a built dataset are more than 1.2 m off the ground. A
    # crown low enough for the rover to hit stays `tree`; the rest is `canopy`.
    "canopy": OVERHEAD,
    "bench": BLOCKED, "trash_can": BLOCKED, "recycling_bin": BLOCKED, "bike_rack": BLOCKED,
    "skateboard_rack": BLOCKED, "bike_share_dock": BLOCKED, "emergency_call_box": BLOCKED,
    "ev_charger": BLOCKED, "mailbox": BLOCKED, "bulletin_board": BLOCKED, "art_piece": BLOCKED,
    "street_light": BLOCKED, "fence": BLOCKED, "gate": CONDITIONAL, "rail": BLOCKED,
    "background": BLOCKED,      # scenery round the model: measured, but nothing to drive on
    # things that move
    "person": DYNAMIC, "bicycle": DYNAMIC, "skateboard": DYNAMIC, "wheelchair": DYNAMIC,
    "car": DYNAMIC,
    "cart": DYNAMIC, "chicken": DYNAMIC, "cat": DYNAMIC, "bird": DYNAMIC,
}


# The classes that are a surface the rover stands on, and so the only ones the slope rule
# touches. A gate is conditional but vertical: reading its face as a grade would call every
# gate blocked, and a wall or a trunk is already blocked whichever way it leans.
GROUND_SURFACES = frozenset({
    "walkway", "ramp", "road", "grass", "gravel", "dirt", "stepstone", "rock",
    "sports_court", "road_marking",
})

# The classes UH surveys as a ribbon narrower than a cell: a curb is 0.15 m wide, a wall
# 0.28 m, a stepstone 0.25 m. A cell is filled when the shape covers its centre, which is
# the right rule for a lawn and the wrong one for a curb: a 0.15 m ribbon covers some
# centres and misses others, so what comes out is a dashed line. Measured over UH's 2,867
# surveyed barrier pieces, 354 of them came out in more than one piece -- 1,552 breaks at
# 0.5 m cells and 2,222 at 0.25 m, each one a gap a route could be planned through, in a
# ribbon the survey draws unbroken. Drawing the outline as well as the fill only halved it.
# So these classes are drawn on every cell their outline crosses (`_stamp_thin`), not every
# cell they fill: the ribbon is continuous by construction, and the price is that it is
# wider than UH surveyed. That is the direction the project already chose -- the rover is
# kept off ground it could in fact stand on, never let onto a curb -- and the build reports
# the width and the continuity rather than hiding either.
THIN_BARRIERS = frozenset({"curb", "wall", "rock_wall", "stepstone", "stairs"})


def level_of(semantic_class: str) -> str:
    """Traversability level of a semantic class. Unknown classes are blocked, never free."""
    return LEVELS.get(semantic_class, BLOCKED)


def level_on_slope(semantic_class: str, slope: float, limits: Limits | None = None) -> str:
    """The level a surface of this class really has at this grade.

    The class table alone calls every walkway traversable, however steep. The planner does
    not: `build_traversability` drops a walkway past `free_slope` to conditional and past
    `blocked_slope` to blocked, and that is the rule applied here, so a camera label and the
    planner cannot disagree about the same piece of ground. `slope` is rise over run.
    """
    level = level_of(semantic_class)
    if semantic_class not in GROUND_SURFACES or level not in (TRAVERSABLE, CONDITIONAL):
        return level
    limits = limits or Limits()
    if slope > limits.blocked_slope:
        return BLOCKED
    if level == TRAVERSABLE and slope > limits.free_slope:
        return CONDITIONAL
    return level


def slope_rule(limits: Limits | None = None) -> dict:
    """The slope rule as plain data, for the renderer that writes per-pixel labels."""
    limits = limits or Limits()
    return {"free_slope": limits.free_slope, "blocked_slope": limits.blocked_slope,
            "surfaces": sorted(GROUND_SURFACES)}


def save_lut(path: Path, limits: Limits | None = None) -> None:
    """The class -> level table as JSON, for the renderer that writes per-pixel labels."""
    path.write_text(json.dumps({"levels": LEVELS, "codes": CODE, "unknown": UNKNOWN_CODE,
                                "slope": slope_rule(limits)}, indent=1))


# ---- the ground raster ---------------------------------------------------------------


class Limits:
    """The rover's slope rule. `free_slope` is the steepest grade it climbs without a second
    thought (the ADA ramp limit by default); beyond `blocked_slope` it cannot go at all."""

    def __init__(self, free_slope: float = 0.083, blocked_slope: float = 0.15,
                 rover_radius_m: float = 0.4):
        self.free_slope, self.blocked_slope, self.rover_radius_m = (
            free_slope, blocked_slope, rover_radius_m)


def ground_grade(rasters, bbox, building_polys=(), res: float = 0.5) -> np.ndarray:
    """The grade the planner reads, as rise over run on a grid of `res` metres, row 0 south.

    This is the one place the project measures grade for a *patch of ground* (an edge's own
    grade along its length is `walknet._grade`, a different question). It matters that there
    is only one: the planner's raster, the cost map and the per-pixel camera labels all have
    to agree about the same piece of pavement, and the renderer used to work it out again
    from the surface mesh's own normals. That disagreed, measurably -- on a 1,081-frame set
    over UH, 4.0 % of ground pixels were walkway the raster called traversable and the
    camera called conditional, and another 2.2 % walkway the raster called traversable and
    the camera called blocked, 98 % of each on walkway land cover. A mesh normal carries
    every bump in the triangle it came from; this carries neither the 1.5 m of unreliable
    lidar beside a building wall nor anything under the 1.0 m smoothing.
    """
    from .walknet import clean_ground

    x0, y0, x1, y1 = bbox
    rows, cols = int(np.ceil((y1 - y0) / res)), int(np.ceil((x1 - x0) / res))
    ground = clean_ground(_resample(rasters, res, (rows, cols), x0, y0), list(building_polys),
                          margin_m=1.5, smooth_m=1.0)
    gy, gx = np.gradient(ground, res)
    return np.hypot(gx, gy).astype(np.float32)


def build_traversability(features, rasters, bbox, building_polys=(), discs=(), limits=None,
                         res: float = 0.5, open_corridor_polys=()) -> dict:
    """Rasterize the ground into traversability.

    features: [(polygon, land-cover class, paint)]; building_polys: footprints (blocked);
    discs: [(x, y, radius)] for trunks and furniture (blocked);
    open_corridor_polys: the footprints of buildings whose own photograph says the ground
    floor is open (`corridors: open` in the style sheet). Returns arrays on a grid of `res`
    meters (row 0 = south): level, slope, cost, class index, and the class names.

    A building footprint is a label outline, not a wall. Blocking the whole of one throws
    away UH's own survey of what is on the ground inside it -- 31,208 m2 of surveyed
    walkway, ramp and stepstone at UH, which the 3D world draws and a camera therefore sees
    as open pavement while the planner calls it a building. Two kinds of cell are given
    back, each on evidence the project already holds:

    - the lidar finds nothing standing on the cell and its pulses reached the ground, so the
      outline is simply coarser than the building (7,374 m2 at UH, and the massing refuses
      to draw a building there for the same reason);
    - the building's photograph says its corridors are open, so the walkway really does run
      under it (11,438 m2).

    The two overlap, so the area handed back is less than their sum (18,081 m2 over 70
    photographed buildings); `build-traversal` prints all three, and they move as sheets
    gain a `corridors` reading, so read the build, not this docstring, for today's figures.

    Everything else stays blocked. No photograph is not a photograph saying "open", and the
    explorer asks for the missing ones.
    """
    from PIL import Image, ImageDraw
    from scipy import ndimage

    limits = limits or Limits()
    x0, y0, x1, y1 = bbox
    rows, cols = int(np.ceil((y1 - y0) / res)), int(np.ceil((x1 - x0) / res))
    names = ["unknown"] + sorted({c for _, c, _ in features} | {"building", "obstacle"})
    index = {n: i for i, n in enumerate(names)}
    img = Image.new("L", (cols, rows), 0)
    draw = ImageDraw.Draw(img)
    # The thin barriers go on a layer of their own, so what is underneath them survives:
    # on a cell a 0.15 m curb only clips, that surface is most of what a camera there sees.
    bar = Image.new("L", (cols, rows), 0)
    draw_bar = ImageDraw.Draw(bar)

    def px(poly):
        return [((x - x0) / res, (y - y0) / res) for x, y in poly.exterior.coords]

    # Big shapes first, so the small ones (curbs, stairs, walls) end up on top.
    thin_parts = []
    for poly, cls, _paint in sorted(features, key=lambda f: -f[0].area):
        thin = cls in THIN_BARRIERS
        on = draw_bar if thin else draw
        for part in getattr(poly, "geoms", [poly]):
            if part.geom_type == "Polygon" and len(part.exterior.coords) >= 4:
                on.polygon(px(part), fill=index[cls])
                for hole in part.interiors:
                    on.polygon([((x - x0) / res, (y - y0) / res) for x, y in hole.coords],
                               fill=0)
                if thin:
                    thin_parts.append((part, index[cls]))
    # Each barrier is then drawn again on every cell its own outline crosses, so a ribbon
    # narrower than a cell comes out as a line and not as a row of dashes.
    under = np.array(img)
    barrier = np.array(bar)
    clipped = _stamp_thin(barrier, thin_parts, x0, y0, res)
    clipped &= under > 0               # nothing surveyed underneath, nothing to name
    cover = np.where(barrier > 0, barrier, under)
    # Buildings and obstacles go on a mask of their own, so the land cover underneath them
    # survives long enough to be asked about.
    surveyed = np.isin(cover, [index[n] for n in GROUND_SURFACES if n in index])
    over = Image.new("L", (cols, rows), 0)
    draw_over = ImageDraw.Draw(over)
    for poly in building_polys:
        draw_over.polygon(px(poly), fill=index["building"])
    kept, kept_why = _surface_kept(surveyed, np.asarray(over) > 0, open_corridor_polys,
                                   rasters, bbox, res, px, (rows, cols))
    for x, y, r in discs:
        cx, cy = (x - x0) / res, (y - y0) / res
        draw_over.ellipse([cx - r / res, cy - r / res, cx + r / res, cy + r / res],
                          fill=index["obstacle"])
    stamped = np.asarray(over)
    cls_idx = np.where((stamped > 0) & ~kept, stamped, cover)

    lut = np.full(len(names), UNKNOWN_CODE, dtype=np.uint8)
    for n, i in index.items():
        if n in ("building", "obstacle"):
            lut[i] = CODE[BLOCKED]
        elif n != "unknown":
            lut[i] = CODE[LEVELS.get(n, BLOCKED) if LEVELS.get(n) in CODE else BLOCKED]
    level = lut[cls_idx]
    base = level.copy()

    slope = ground_grade(rasters, bbox, building_polys, res)
    # Only a surface the rover stands on is graded; the raster holds nothing else that is
    # not already blocked, but naming the set keeps this rule and `level_on_slope` the same.
    surface = np.isin(cls_idx, [i for i, n in enumerate(names) if n in GROUND_SURFACES])
    free, cond = surface & (level == CODE[TRAVERSABLE]), surface & (level == CODE[CONDITIONAL])
    level = np.where(free & (slope > limits.free_slope), CODE[CONDITIONAL], level)
    level = np.where(free & (slope > limits.blocked_slope), CODE[BLOCKED], level)
    level = np.where(cond & (slope > limits.blocked_slope), CODE[BLOCKED], level)
    level = level.astype(np.uint8)

    cost = np.select([level == CODE[TRAVERSABLE], level == CODE[CONDITIONAL],
                      level == CODE[BLOCKED]], [0.0, 0.4, 1.0], default=0.7).astype(np.float32)
    cost = np.clip(cost + 0.5 * (slope / limits.free_slope) ** 2 * (level != CODE[BLOCKED]),
                   0.0, 1.0)
    # Keep clear of blocked cells by the rover's radius (plus a little).
    away = ndimage.distance_transform_edt(level != CODE[BLOCKED]) * res
    margin = limits.rover_radius_m + 0.2
    cost = np.maximum(cost, np.clip(1.0 - away / margin, 0.0, 1.0) * 0.9).astype(np.float32)
    # A control for the grade itself. A tennis or basketball court is built flat to about
    # 1 %, so whatever grade the raster reads on one is mostly the lidar and the smoothing:
    # if this rises, the slope rule is reading noise and the walkway shares below mean less
    # than they look. Measured over UH's 3,992 m2 of court it is 0.6 % median and 1.2 % of
    # cells over the 8.3 % limit, against 3.0 % and 14.5 % on the walkway -- so the 14.5 %
    # is the campus, not the instrument. (Smoothing over 1.0 m is what brings the court
    # reading down from 5.4 % to 1.2 %; 2.0 m reaches 0.3 % and starts smearing real
    # pitches, which is why 1.0 m is the figure in `clean_ground`.)
    flat = cls_idx == index.get("sports_court", -1)
    control = None
    if flat.any():
        control = {"on": "sports_court", "m2": round(float(flat.sum()) * res * res, 1),
                   "median_grade": round(float(np.median(slope[flat])), 4),
                   "over_free_slope": round(float((slope[flat] > limits.free_slope).mean()), 4)}
    walk = base == CODE[TRAVERSABLE]
    downgraded = float(((level != CODE[TRAVERSABLE]) & walk).sum() / max(walk.sum(), 1))
    clipped &= cls_idx == cover            # a cell a building took back is not a clipped one
    # Which cells a footprint would have blocked and the evidence handed back, so a reader
    # of the raster can tell them from ground no building was ever drawn over. The 3D world
    # opens a photographed-open ground floor only one structural bay in from the walls a
    # photograph read, a named assumption; the raster hands back every cell UH surveyed as
    # walking surface under the footprint, which is the survey. The two legitimately differ
    # and `check-dataset` can now say by how much instead of leaving it to be argued about.
    handed = (kept_why["no_building_standing"].astype(np.uint8)
              + 2 * kept_why["photographed_open"].astype(np.uint8)) * kept
    return {"level": level, "slope": slope, "cost": cost, "cls": cls_idx, "names": names,
            "handed_back": handed,
            "clipped": clipped, "clipped_under": np.where(clipped, under, 0).astype(cover.dtype),
            "thin_barrier_m2": _thin_barriers(features, cls_idx, names, res, x0, y0, clipped),
            "x0": x0, "y0": y0, "res": res, "walkway_downgraded_for_slope": downgraded,
            "grade_on_flat_ground": control,
            "surveyed_surface_kept_m2": round(float(kept.sum()) * res * res, 1),
            "surveyed_surface_m2": {k: round(float(m.sum()) * res * res, 1)
                                    for k, m in kept_why.items()}}


def _cells_on(ax: float, ay: float, bx: float, by: float) -> list[tuple[int, int]]:
    """Every cell a segment passes through, as (col, row) in cell coordinates.

    Amanatides and Woo's grid walk: step to whichever of the next vertical or horizontal
    cell boundary the segment reaches first, until the end cell. A line drawn this way is
    unbroken -- consecutive cells share an edge -- which a line drawn by asking each cell
    whether the segment covers its centre is not.
    """
    import math

    i, j = math.floor(ax), math.floor(ay)
    ei, ej = math.floor(bx), math.floor(by)
    out = [(i, j)]
    dx, dy = bx - ax, by - ay
    si = 1 if dx > 0 else (-1 if dx < 0 else 0)
    sj = 1 if dy > 0 else (-1 if dy < 0 else 0)
    tdx = abs(1.0 / dx) if dx else math.inf
    tdy = abs(1.0 / dy) if dy else math.inf
    tx = ((i + (1 if si > 0 else 0)) - ax) / dx if dx else math.inf
    ty = ((j + (1 if sj > 0 else 0)) - ay) / dy if dy else math.inf
    left = abs(ei - i) + abs(ej - j)
    while (i, j) != (ei, ej) and left > 0:
        left -= 1
        if tx < ty:
            tx, i = tx + tdx, i + si
        else:
            ty, j = ty + tdy, j + sj
        out.append((i, j))
    return out


def _stamp_thin(arr: np.ndarray, parts, x0: float, y0: float, res: float):
    """Draw thin barriers on every cell they touch, over the cells they already fill.

    `parts` is [(polygon, class index)] in the order they were drawn. Walking each ring's
    own segments with `_cells_on` reaches every cell the outline crosses, and a cell the
    outline does not cross is either wholly inside the barrier -- already filled -- or
    wholly outside it, so between the fill and the walk every cell the barrier touches is
    drawn and the ribbon cannot come out dashed.

    Returns the mask of cells a barrier *narrower than a cell* took: a part whose mean
    width (its area over half its perimeter) is under `res` cannot fill a cell, so a camera
    standing on one of its cells is looking mostly at the surface underneath with a curb
    across it. Measured exactly against UH's survey at 0.25 m cells, those cells are 45.9 %
    barrier on average and 8,850 m2 of the 16,196 m2 stamped is under half covered. The
    width test picks them out for nothing; intersecting a quarter of a million cell squares
    with the survey to measure each one takes nine minutes.
    """
    rows, cols = arr.shape
    clipped = np.zeros(arr.shape, dtype=bool)
    for part, idx in parts:
        ii, jj = [], []
        for ring in [part.exterior, *part.interiors]:
            pts = [((x - x0) / res, (y - y0) / res) for x, y in ring.coords]
            for (ax, ay), (bx, by) in zip(pts[:-1], pts[1:], strict=True):
                for i, j in _cells_on(ax, ay, bx, by):
                    ii.append(i)
                    jj.append(j)
        if not ii:
            continue
        c, r = np.asarray(ii), np.asarray(jj)
        ok = (r >= 0) & (r < rows) & (c >= 0) & (c < cols)
        r, c = r[ok], c[ok]
        arr[r, c] = idx
        if part.length and part.area / (part.length / 2) < res:
            clipped[r, c] = True
    return clipped


def _thin_barriers(features, cls_idx, names, res: float, x0: float, y0: float,
                   clipped: np.ndarray | None = None) -> dict:
    """How wide the grid's thin barriers came out, and whether any of them came out broken.

    A curb is 0.15 m across and a cell is 0.25 m, so the stamp cannot be as narrow as the
    survey. That is the conservative direction -- the rover is kept off ground it could in
    fact stand on, never let onto a curb -- and `clipped` says how much of it is a cell the
    barrier only clips, which is the part a camera disagrees with and the part a finer
    `--res` removes.

    `whole` / `broken` is the check that matters: every connected piece UH surveyed should
    come out as one connected piece of cells. Drawing a barrier by the cells it fills does
    not manage that (1,552 breaks at 0.5 m on this campus); drawing it by the cells its
    outline crosses does, and this counts them so the claim is measured, not asserted.
    """
    from PIL import Image, ImageDraw
    from scipy import ndimage
    from shapely.ops import unary_union

    parts = [g for g, c, _ in features if c in THIN_BARRIERS]
    surveyed = unary_union(parts) if parts else None
    ids = [i for i, n in enumerate(names) if n in THIN_BARRIERS]
    stamped = float(np.isin(cls_idx, ids).sum()) * res * res if ids else 0.0
    whole, broken, breaks, gone = 0, 0, 0, 0
    for piece in (getattr(surveyed, "geoms", [surveyed]) if surveyed is not None else []):
        if piece.geom_type != "Polygon" or piece.area < 0.05:
            continue
        px0, py0, px1, py1 = piece.bounds
        i0, j0 = int(np.floor((px0 - x0) / res)), int(np.floor((py0 - y0) / res))
        i1, j1 = int(np.ceil((px1 - x0) / res)), int(np.ceil((py1 - y0) / res))
        img = Image.new("L", (i1 - i0 + 2, j1 - j0 + 2), 0)
        d = ImageDraw.Draw(img)
        xl, yl = x0 + i0 * res, y0 + j0 * res
        d.polygon([((x - xl) / res, (y - yl) / res) for x, y in piece.exterior.coords], fill=1)
        for hole in piece.interiors:
            d.polygon([((x - xl) / res, (y - yl) / res) for x, y in hole.coords], fill=0)
        local = np.array(img)
        _stamp_thin(local, [(piece, 1)], xl, yl, res)
        _, n = ndimage.label(local > 0, structure=np.ones((3, 3), dtype=int))
        if n == 0:
            gone += 1
        elif n == 1:
            whole += 1
        else:
            broken += 1
            breaks += n - 1
    area = surveyed.area if surveyed is not None else 0.0
    out = {"surveyed": round(area, 1), "stamped": round(stamped, 1),
           "wider_by": round(stamped / area, 2) if area else None, "res_m": res,
           "pieces": whole + broken + gone, "whole": whole, "broken": broken,
           "breaks": breaks, "vanished": gone}
    if clipped is not None:
        out["only_clipped"] = round(float(clipped.sum()) * res * res, 1)
    return out


def _surface_kept(surveyed, under_building, open_corridor_polys, rasters, bbox, res, px,
                  shape) -> np.ndarray:
    """Cells of surveyed walking surface a building footprint must not take away.

    Either the lidar finds nothing standing there and reached the ground -- the outline is
    coarser than the building -- or the building's own photograph says its corridors are open.

    Returns `(kept, why)`, where `why` holds the mask behind each of those two reasons and
    the candidate set they are drawn from, so the build can report the split instead of one
    total. The two overlap: a photographed-open building with no lidar roof is in both.
    """
    from PIL import Image, ImageDraw

    kept = np.zeros(shape, bool)
    candidates = surveyed & under_building
    why = {"surveyed_under_a_footprint": candidates, "no_building_standing": kept.copy(),
           "photographed_open": kept.copy()}
    if not candidates.any():
        return kept, why
    if getattr(rasters, "dsm_bldg", None) is not None:
        from .massing import MIN_BUILDING_HEIGHT

        standing = _sample(rasters, rasters.dsm_bldg - rasters.dtm, res, shape, bbox)
        reached = _sample(rasters, rasters.ground_n.astype(float), res, shape, bbox)
        nothing_standing = ~(np.isfinite(standing) & (standing >= MIN_BUILDING_HEIGHT))
        why["no_building_standing"] = candidates & nothing_standing & (reached > 0)
        kept |= why["no_building_standing"]
    if open_corridor_polys:
        img = Image.new("L", (shape[1], shape[0]), 0)
        draw = ImageDraw.Draw(img)
        for poly in open_corridor_polys:
            for part in getattr(poly, "geoms", [poly]):
                if part.geom_type == "Polygon" and len(part.exterior.coords) >= 4:
                    draw.polygon(px(part), fill=1)
        why["photographed_open"] = candidates & (np.asarray(img) > 0)
        kept |= why["photographed_open"]
    return kept, why


def _sample(rasters, arr, res, shape, bbox):
    """`arr` on the traversability grid, nearest cell (the two grids are usually the same)."""
    rows, cols = shape
    x0, y0 = bbox[0], bbox[1]
    c = np.clip(((x0 + (np.arange(cols) + 0.5) * res - rasters.x0) / rasters.res).astype(int),
                0, arr.shape[1] - 1)
    r = np.clip(((y0 + (np.arange(rows) + 0.5) * res - rasters.y0) / rasters.res).astype(int),
                0, arr.shape[0] - 1)
    return arr[np.ix_(r, c)]


def _resample(rasters, res, shape, x0, y0):
    """The ground grid on the traversability grid (bilinear)."""
    from .lidar import Rasters

    rows, cols = shape
    gx, gy = np.meshgrid(x0 + (np.arange(cols) + 0.5) * res, y0 + (np.arange(rows) + 0.5) * res)
    z = rasters.ground_z(gx, gy)
    nan = np.full(shape, np.nan)
    return Rasters(x0, y0, res, np.asarray(z, dtype=float), nan, nan, nan,
                   np.zeros(shape, dtype=np.uint16))


def summarize(grid: dict) -> dict:
    """Shares of the mapped ground by level, and of the traversable ground by slope."""
    level = grid["level"]
    known = level != UNKNOWN_CODE
    out = {name: round(float((level[known] == code).mean()), 3) for name, code in CODE.items()}
    out["unknown_share_of_grid"] = round(float((~known).mean()), 3)
    out["walkway_downgraded_for_slope"] = round(float(grid.get("walkway_downgraded_for_slope", 0)),
                                                3)
    return out


def save_grid(grid: dict, path: Path) -> None:
    extra = {k: grid[k] for k in ("clipped", "clipped_under", "handed_back")
             if grid.get(k) is not None}
    np.savez_compressed(path, level=grid["level"], slope=grid["slope"], cost=grid["cost"],
                        cls=grid["cls"], names=np.array(grid["names"]), x0=grid["x0"],
                        y0=grid["y0"], res=grid["res"], **extra)


def load_grid(path: Path) -> dict:
    d = np.load(path)
    out = {"level": d["level"], "slope": d["slope"], "cost": d["cost"], "cls": d["cls"],
           "names": [str(n) for n in d["names"]], "x0": float(d["x0"]), "y0": float(d["y0"]),
           "res": float(d["res"])}
    # Written since the barriers were drawn by the cells they touch; a grid saved before
    # that has no such cells to name, and every reader treats the absence as "none".
    for k in ("clipped", "clipped_under", "handed_back"):
        if k in d.files:
            out[k] = d[k]
    return out


def cost_at(grid: dict, x: float, y: float) -> float:
    """Cost-map value at a world point (1.0 outside the map)."""
    r = int((y - grid["y0"]) / grid["res"])
    c = int((x - grid["x0"]) / grid["res"])
    if 0 <= r < grid["cost"].shape[0] and 0 <= c < grid["cost"].shape[1]:
        return float(grid["cost"][r, c])
    return 1.0


def preview(grid: dict, path: Path) -> None:
    """Colour picture of the levels (green free, amber conditional, red blocked, grey unknown)."""
    from PIL import Image

    colors = {CODE[TRAVERSABLE]: (76, 175, 80), CODE[CONDITIONAL]: (255, 193, 7),
              CODE[BLOCKED]: (198, 40, 40), UNKNOWN_CODE: (120, 120, 120)}
    img = np.zeros(grid["level"].shape + (3,), dtype=np.uint8)
    for code, rgb in colors.items():
        img[grid["level"] == code] = rgb
    Image.fromarray(img[::-1]).save(path)
