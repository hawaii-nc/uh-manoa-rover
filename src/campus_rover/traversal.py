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
    "building": BLOCKED, "window": BLOCKED, "door": BLOCKED, "roof": BLOCKED, "tree": BLOCKED,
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
    # things that move
    "person": DYNAMIC, "bicycle": DYNAMIC, "skateboard": DYNAMIC, "wheelchair": DYNAMIC,
    "car": DYNAMIC,
    "cart": DYNAMIC, "chicken": DYNAMIC, "cat": DYNAMIC,
}


# The classes that are a surface the rover stands on, and so the only ones the slope rule
# touches. A gate is conditional but vertical: reading its face as a grade would call every
# gate blocked, and a wall or a trunk is already blocked whichever way it leans.
GROUND_SURFACES = frozenset({
    "walkway", "ramp", "road", "grass", "gravel", "dirt", "stepstone", "rock",
    "sports_court", "road_marking",
})

# The classes UH surveys as a ribbon narrower than a cell: a curb is 0.15 m wide, a wall
# 0.28 m, a stepstone 0.25 m. Rasterised at 0.5 m each one fills whole cells, so the grid
# blocks more ground than UH surveyed -- measured on the campus, 20,464 m2 stamped against
# 10,754 m2 surveyed, and 9,205 m2 of what the difference covers is surveyed walking
# surface. The stamp is kept (a rover cannot cross a 15 cm curb, and thinning it would
# bridge a wall, which `build-walknet` depends on not happening), but the build reports
# the gap instead of hiding it, and a finer `--res` narrows it.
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

    def px(poly):
        return [((x - x0) / res, (y - y0) / res) for x, y in poly.exterior.coords]

    # Big shapes first, so the small ones (curbs, stairs, walls) end up on top.
    for poly, cls, _paint in sorted(features, key=lambda f: -f[0].area):
        for part in getattr(poly, "geoms", [poly]):
            if part.geom_type == "Polygon" and len(part.exterior.coords) >= 4:
                draw.polygon(px(part), fill=index[cls])
                for hole in part.interiors:
                    draw.polygon([((x - x0) / res, (y - y0) / res) for x, y in hole.coords],
                                 fill=0)
    # Buildings and obstacles go on a mask of their own, so the land cover underneath them
    # survives long enough to be asked about.
    surveyed = np.isin(np.asarray(img),
                       [index[n] for n in GROUND_SURFACES if n in index])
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
    cls_idx = np.where((stamped > 0) & ~kept, stamped, np.asarray(img))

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
    walk = base == CODE[TRAVERSABLE]
    downgraded = float(((level != CODE[TRAVERSABLE]) & walk).sum() / max(walk.sum(), 1))
    return {"level": level, "slope": slope, "cost": cost, "cls": cls_idx, "names": names,
            "thin_barrier_m2": _thin_barriers(features, cls_idx, names, res),
            "x0": x0, "y0": y0, "res": res, "walkway_downgraded_for_slope": downgraded,
            "surveyed_surface_kept_m2": round(float(kept.sum()) * res * res, 1),
            "surveyed_surface_m2": {k: round(float(m.sum()) * res * res, 1)
                                    for k, m in kept_why.items()}}


def _thin_barriers(features, cls_idx, names, res: float) -> dict:
    """How much wider the grid's thin barriers are than the ribbons UH surveyed.

    A curb is 0.15 m across and a cell is 0.5 m, so the stamp cannot be narrower than
    three times the survey. That is the conservative direction -- the rover is kept off
    ground it could in fact stand on, never let onto a curb -- but it is an error, it is
    most of what `check-dataset` sees as the camera and the planner disagreeing along a
    cell edge, and it belongs in the record rather than in a footnote.
    """
    from shapely.ops import unary_union

    parts = [g for g, c, _ in features if c in THIN_BARRIERS]
    surveyed = unary_union(parts).area if parts else 0.0
    ids = [i for i, n in enumerate(names) if n in THIN_BARRIERS]
    stamped = float(np.isin(cls_idx, ids).sum()) * res * res if ids else 0.0
    return {"surveyed": round(surveyed, 1), "stamped": round(stamped, 1),
            "wider_by": round(stamped / surveyed, 2) if surveyed else None,
            "res_m": res}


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
    np.savez_compressed(path, level=grid["level"], slope=grid["slope"], cost=grid["cost"],
                        cls=grid["cls"], names=np.array(grid["names"]), x0=grid["x0"],
                        y0=grid["y0"], res=grid["res"])


def load_grid(path: Path) -> dict:
    d = np.load(path)
    return {"level": d["level"], "slope": d["slope"], "cost": d["cost"], "cls": d["cls"],
            "names": [str(n) for n in d["names"]], "x0": float(d["x0"]), "y0": float(d["y0"]),
            "res": float(d["res"])}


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
