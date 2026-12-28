"""Ground detail from a surveyed land-cover layer: surfaces, curbs, stairs, walls.

UH's campus map publishes every paved area, lawn, planter, curb, wall, ramp and
single stair tread as a polygon. This module drapes those polygons on the lidar
terrain and raises the ones that stand up:

- flat surfaces (road, walkway, grass, ...) follow the ground
- curbs stand one standard curb height above it
- stair treads are flat, each at the ground height measured under it, so a
  flight of stairs comes out as real steps
- walls rise to the height the lidar measured, or to the assumed curb height when it
  could not measure one (counted, with the reason, in `world.json`)

Lines painted on the ground (parking stalls, sports fields) become thin strips.
"""

from __future__ import annotations

import math

import numpy as np

from .meshkit import Scene, hex_to_linear, triangulate_polygon, wall_normal

CURB_HEIGHT_M = 0.15     # standard 6-inch curb, where `curbs.py` could not measure one
STAIR_SKIRT_M = 0.7      # how far each tread's sides reach down, to close the risers
WALL_RANGE_M = (0.2, 3.5)   # measured wall heights outside this are not trusted
# A wall UH surveyed but the lidar could not measure is drawn this high rather than draped
# flat. UH files these polygons in its Curbs layer (ESRI_TYPE "Curbs", SURFACE_TYPE "Wall"),
# and a footprint whose lidar cells read below WALL_RANGE_M[0] holds nothing taller than the
# grid can resolve, so a curb is the honest floor. It is an assumption, the same one
# CURB_HEIGHT_M is, and `world.json` counts every wall that carries it: draped flat instead,
# a surveyed obstacle the planner blocks would be invisible to the camera that has to see it.
UNMEASURED_WALL_M = CURB_HEIGHT_M
GRID_M = 3.0             # large polygons are cut into pieces this size to follow slopes

# semantic class -> (texture, tint, how it is built)
CLASSES = {
    "road":         ("asphalt",   (0.27, 0.27, 0.28), "flat"),
    "road:concrete": ("concrete", (0.72, 0.70, 0.66), "flat"),
    "road:aggregate": ("concrete", (0.50, 0.50, 0.51), "flat"),
    "walkway":      ("concrete",  (0.80, 0.78, 0.73), "flat"),
    "walkway:brick": ("brick",    (0.80, 0.60, 0.46), "flat"),
    "ramp":         ("concrete",  (0.78, 0.76, 0.71), "flat"),
    "stairs":       ("concrete",  (0.74, 0.72, 0.68), "stairs"),
    "stairs:green": ("concrete",  (0.22, 0.52, 0.47), "stairs"),
    "curb":         ("concrete",  (0.70, 0.69, 0.66), "curb"),
    "wall":         ("plaster",   (0.72, 0.70, 0.66), "wall"),
    "rock_wall":    ("rock_wall", (0.45, 0.42, 0.40), "wall"),
    "grass":        ("grass",     (0.38, 0.55, 0.24), "flat"),
    "planter":      ("soil",      (0.30, 0.42, 0.22), "flat"),
    "stepstone":    ("concrete",  (0.74, 0.72, 0.68), "flat"),
    "building_slab": ("concrete", (0.72, 0.70, 0.66), "flat"),
    "gravel":       ("gravel",    (0.62, 0.59, 0.54), "flat"),
    "rock":         ("rock_wall", (0.42, 0.40, 0.38), "flat"),
    "dirt":         ("soil",      (0.50, 0.40, 0.30), "flat"),
    "water":        (None,        (0.20, 0.42, 0.55), "flat"),
    "sports_court": (None,        (0.22, 0.45, 0.36), "flat"),
}
# What a paving region (`paving.yaml`) can lay in place of plain concrete, whatever the survey
# calls the surface: material -> (texture, tint where nobody measured one).
MATERIALS = {
    "herringbone": ("herringbone", (0.38, 0.25, 0.16)),
    "slate":       ("slate",       (0.30, 0.27, 0.23)),
    "aggregate":   ("aggregate",   (0.30, 0.24, 0.18)),
    "aggregate_dark": ("aggregate", (0.11, 0.10, 0.08)),
    "aggregate_tan": ("aggregate", (0.38, 0.27, 0.16)),
    "aggregate_brown": ("aggregate", (0.28, 0.17, 0.09)),
    "brick_brown": ("brick",       (0.24, 0.15, 0.09)),
    "asphalt":     ("asphalt",     (0.17, 0.16, 0.14)),
    "floor_tile":  ("floor_tile",  (0.36, 0.28, 0.21)),
    "green_brick": ("brick",       (0.27, 0.30, 0.28)),
    "yellow":      ("concrete",    (0.80, 0.56, 0.09)),
}
for _cls in ("walkway", "road", "building_slab", "ramp", "stairs"):
    for _name, (_tile, _tint) in MATERIALS.items():
        CLASSES[f"{_cls}:{_name}"] = (_tile, _tint, CLASSES[_cls][2])
PAINT = {"red": (0.72, 0.12, 0.10), "yellow": (0.90, 0.75, 0.10), "green": (0.15, 0.50, 0.25),
         "blue": (0.12, 0.30, 0.70), "orange": (0.92, 0.50, 0.10), "white": (0.93, 0.93, 0.90)}
# What each class counts as in the coarse road / walkway / grass grid.
COARSE = {"road": 2, "walkway": 1, "ramp": 1, "stairs": 1, "curb": 1, "gravel": 1,
          "sports_court": 1, "stepstone": 1, "building_slab": 1}


def split_by_grid(poly, cell: float = GRID_M) -> list:
    """Cut a polygon into pieces no larger than `cell`, so each can tilt with the ground."""
    import shapely

    out, stack = [], [poly]
    while stack:
        g = stack.pop()
        if g.is_empty:
            continue
        if g.geom_type != "Polygon":
            stack.extend(part for part in getattr(g, "geoms", []) if part.geom_type == "Polygon")
            continue
        x0, y0, x1, y1 = g.bounds
        w, h = x1 - x0, y1 - y0
        if w <= cell and h <= cell:
            if g.area > 1e-4:
                out.append(g)
            continue
        if w >= h:
            mid = math.floor((x0 + x1) / 2 / cell + 0.5) * cell
            mid = mid if x0 + 1e-6 < mid < x1 - 1e-6 else (x0 + x1) / 2
            stack.append(shapely.clip_by_rect(g, x0 - 1, y0 - 1, mid, y1 + 1))
            stack.append(shapely.clip_by_rect(g, mid, y0 - 1, x1 + 1, y1 + 1))
        else:
            mid = math.floor((y0 + y1) / 2 / cell + 0.5) * cell
            mid = mid if y0 + 1e-6 < mid < y1 - 1e-6 else (y0 + y1) / 2
            stack.append(shapely.clip_by_rect(g, x0 - 1, y0 - 1, x1 + 1, mid))
            stack.append(shapely.clip_by_rect(g, x0 - 1, mid, x1 + 1, y1 + 1))
    return out


def drape(mesh, poly, ground_z, lift: float = 0.0, cell: float = GRID_M, shade=None) -> None:
    """Fill `poly` with triangles that follow the ground, `lift` meters above it.

    `shade(x, y)` is an optional per-vertex brightness; the pieces are `cell` across, so it
    is carried at that spacing and interpolated between, which is the scale the lidar's
    return strength actually varies at."""
    for piece in split_by_grid(poly, cell):
        verts, tris = triangulate_polygon(piece)
        if len(tris):
            z = np.asarray(ground_z(verts[:, 0], verts[:, 1])) + lift
            mesh.add(np.c_[verts, z], tris,
                     shade=None if shade is None else shade(verts[:, 0], verts[:, 1]))


def raise_polygon(mesh, poly, ground_z, height: float, skirt: float = 0.1,
                  cell: float = GRID_M) -> None:
    """A kerb- or wall-like solid: top `height` above the ground, sides down to it."""
    drape(mesh, poly, ground_z, lift=height, cell=cell)
    from .meshkit import polygon_rings

    for ring in polygon_rings(poly):
        pts = _densify(ring, cell)
        z = np.asarray(ground_z(np.array([p[0] for p in pts]), np.array([p[1] for p in pts])))
        n = len(pts)
        for i in range(n):
            j = (i + 1) % n
            mesh.sloped_wall(pts[i], pts[j], z[i] - skirt, z[i] + height,
                             z[j] - skirt, z[j] + height)


def add_curb(mesh, poly, levels, said: dict | None = None, step: float = 1.0,
             skirt: float = 0.1) -> None:
    """A curb whose top and foot are measured metre by metre (`curbs.curb_levels`)."""
    from .meshkit import polygon_rings

    for piece in split_by_grid(poly, step):
        verts, tris = triangulate_polygon(piece)
        if len(tris):
            mesh.add(np.c_[verts, levels(verts[:, 0], verts[:, 1])[1]], tris)
    for ring in polygon_rings(poly):
        pts = _densify(ring, step)
        low, top, kind = levels([p[0] for p in pts], [p[1] for p in pts])
        for i in range(len(pts)):
            j = (i + 1) % len(pts)
            mesh.sloped_wall(pts[i], pts[j], low[i] - skirt, top[i], low[j] - skirt, top[j])
            if said is not None:
                said[kind[i]] = said.get(kind[i], 0.0) + math.dist(pts[i], pts[j]) / 2


def add_lips(scene: Scene, features: list, rasters, bbox, step: float = 1.0) -> int:
    """Where a road meets paving with no curb surveyed between, the small face that joins the
    two measured levels. Without it a two-centimetre lip is a crack you can see under."""
    import shapely

    if rasters.sides is None:
        return 0
    box = shapely.box(*bbox)
    roads = [p for p, c, _ in features if c.split(":")[0] == "road" and p.intersects(box)]
    curbs = shapely.STRtree([p for p, c, _ in features if c == "curb"])
    if not roads:
        return 0
    texture, tint, _ = CLASSES["curb"]
    mesh = scene.mesh("ground", "road", scene.material("ground_lip", tint, roughness=1.0,
                                                       texture=texture))
    paved = shapely.union_all([r.buffer(0) for r in roads])
    edge = shapely.segmentize(paved.boundary, step)
    shapely.prepare(paved)
    n = 0
    for line in shapely.get_parts(edge):
        p = shapely.get_coordinates(line)
        mid = (p[1:] + p[:-1]) / 2
        bare = np.ones(len(mid), bool)
        bare[curbs.query(shapely.points(mid), predicate="dwithin", distance=0.05)[0]] = False
        bare &= shapely.contains_xy(box, mid)
        road = np.asarray(rasters.ground_z(p[:, 0], p[:, 1], "road"), float)
        beside = np.asarray(rasters.ground_z(p[:, 0], p[:, 1], "beside"), float)
        low, high = np.minimum(road, beside) - 0.02, np.maximum(road, beside)
        for i in np.flatnonzero(bare & (np.abs(road - beside)[1:] > 0.004)):
            # It faces the lower side, and only that one: drawn from both, the two faces share
            # their corners, whose directions cancel, and the light on them came out black.
            a, b = i, i + 1
            nx, ny = wall_normal(p[a], p[b])
            faces_road = shapely.contains_xy(paved, mid[i][0] + nx * 0.02, mid[i][1] + ny * 0.02)
            if faces_road != (road[a] + road[b] < beside[a] + beside[b]):
                a, b = b, a
            mesh.sloped_wall(tuple(p[a]), tuple(p[b]), low[a], high[a], low[b], high[b])
            n += 1
    return n


def _densify(ring, step: float) -> list:
    out = []
    for p, q in zip(ring, ring[1:] + ring[:1], strict=True):
        n = max(1, math.ceil(math.dist(p, q) / step))
        out.extend((p[0] + (q[0] - p[0]) * k / n, p[1] + (q[1] - p[1]) * k / n) for k in range(n))
    return out


def add_stair_tread(mesh, poly, ground_z) -> float:
    """One flat tread at the ground height measured under it. Returns that height."""
    pts = np.array(poly.exterior.coords)
    z = float(np.median(ground_z(pts[:, 0], pts[:, 1])))
    mesh.polygon_cap(poly, z)
    mesh.prism_walls(poly, z - STAIR_SKIRT_M, z)
    return z


def wall_reading(poly, rasters) -> tuple[float | None, str]:
    """Height of a low wall, and what the lidar had to say if it could not be measured.

    A wall is a strip a cell or two wide, so its footprint also collects whatever stands
    over it -- an eave, a tree, the building it runs along. Taking the median of every solid
    return inside it lets the canopy outvote the wall: of UH's 830 wall polygons the plain
    median read above 3.5 m on 307. Only the returns that could be a wall top are counted,
    which is the lowest solid surface standing in the footprint and what this was always
    meant to measure. It takes UH from 157 measured walls to 249, and where both readings
    exist they agree to a median 0.07 m.
    """
    import shapely

    if getattr(rasters, "dsm_low", None) is None:
        return None, "no low-return raster"
    x0, y0, x1, y1 = poly.bounds
    r0, c0 = rasters.cell(x0, y0)
    r1, c1 = rasters.cell(x1, y1)
    near = slice(r0, r1 + 1), slice(c0, c1 + 1)
    window = rasters.dsm_low[near] - rasters.dtm[near]
    xs = rasters.x0 + (np.arange(c0, c1 + 1) + 0.5) * rasters.res
    ys = rasters.y0 + (np.arange(r0, r1 + 1) + 0.5) * rasters.res
    gx, gy = np.meshgrid(xs, ys)
    values = window[shapely.contains_xy(poly.buffer(0.15), gx, gy) & np.isfinite(window)]
    if len(values) < 3:
        return None, "too little lidar in the footprint"
    lo, hi = WALL_RANGE_M
    top = values[(values >= lo) & (values <= hi)]
    if len(top) >= 3:
        return float(np.median(top)), "measured"
    # Nothing in the footprint reads like a wall top. Which way it failed says what is there.
    return None, ("under something taller" if (values > hi).mean() > (values < lo).mean()
                  else "nothing standing")


def measured_height(poly, rasters) -> float | None:
    """Height of a low wall: the lowest solid lidar returns inside it, above the ground."""
    return wall_reading(poly, rasters)[0]


SHADE_SPREAD = 0.18
# ASSUMPTION: how far the lidar's own return strength is allowed to move a surface's
# brightness, either way. Return strength is not calibrated reflectance -- range and
# incidence angle are in it as well as the surface -- so it is used as a bounded relative
# modulation and never as a colour: the class's photographed albedo still says what colour
# the surface is. What it does carry is variation at the scale a real lawn varies at. Over
# UH's 144,911 m2 of grass the strength runs 8,723-26,104 between the 10th and 90th
# percentile, and 85 % of that spread survives averaging over 5 m, which a 3 m texture tile
# cannot show at any distance; grass reads 19,341 against asphalt's 4,184, which is what
# near-infrared off a leaf against asphalt should look like.


def return_shade(features, rasters, spread: float = SHADE_SPREAD):
    """Per-vertex brightness for the ground, from the lidar's own return strength.

    Returns `shade_for(cls)` giving a `(x, y) -> brightness` function, or None where the
    class has too little lidar under it to normalise against. Each class is normalised
    against its own 10th-90th percentile, because the strengths are not comparable between
    surfaces -- grass returns four times what asphalt does -- and the question here is only
    how one patch of a lawn differs from the rest of that lawn.
    """
    from PIL import Image, ImageDraw

    inten = getattr(rasters, "intensity", None)
    if inten is None or not np.isfinite(inten).any():
        return lambda cls: None
    rows, cols = inten.shape
    good = np.isfinite(inten)
    bands: dict[str, tuple[float, float]] = {}
    by_class: dict[str, list] = {}
    for poly, cls, _paint in features:
        if cls in CLASSES and CLASSES[cls][2] == "flat":
            by_class.setdefault(cls, []).append(poly)
    for cls, polys in by_class.items():
        img = Image.new("L", (cols, rows), 0)
        draw = ImageDraw.Draw(img)
        for poly in polys:
            for part in getattr(poly, "geoms", [poly]):
                if part.geom_type == "Polygon" and len(part.exterior.coords) >= 4:
                    draw.polygon([((x - rasters.x0) / rasters.res,
                                   (y - rasters.y0) / rasters.res)
                                  for x, y in part.exterior.coords], fill=1)
        m = (np.asarray(img) > 0) & good
        if m.sum() < 200:
            continue
        lo, hi = (float(v) for v in np.percentile(inten[m], [10, 90]))
        if hi - lo > 1e-6:
            bands[cls] = (lo, hi)

    def shade_for(cls: str):
        band = bands.get(cls)
        if band is None:
            return None
        lo, hi = band

        def shade(x, y):
            c = np.clip(((np.asarray(x) - rasters.x0) / rasters.res).astype(int), 0, cols - 1)
            r = np.clip(((np.asarray(y) - rasters.y0) / rasters.res).astype(int), 0, rows - 1)
            v = inten[r, c]
            t = np.clip((np.where(np.isfinite(v), v, (lo + hi) / 2) - lo) / (hi - lo), 0.0, 1.0)
            return 1.0 + spread * (2.0 * t - 1.0)

        return shade

    return shade_for


ROW_M = (0.3, 1.2)           # how wide a row of seats is, front to back
ROW_LIP_M = 0.1              # the concrete edge over the stone riser: a guess, off 1212_03


def is_row(part, tiers) -> bool:
    """Is this walking strip one row of an amphitheatre's seats?"""
    if not any(t.contains(part.representative_point()) for t in tiers):
        return False
    return ROW_M[0] < part.area / (part.length / 2) < ROW_M[1] and part.length > 12.0


def add_row(scene: Scene, part, concrete: str, ground_z, stone: str | None) -> float:
    """One row of seats: level at the lidar's middle height along it, a concrete lip and a
    stone riser down to the row in front. Returns that height."""
    edge = np.array(_densify(part.exterior.coords[:-1], 1.0))[:, :2]
    z = float(np.nanmedian(ground_z(edge[:, 0], edge[:, 1])))
    top = scene.mesh("ground", "stairs", concrete)
    top.polygon_cap(part, z)
    top.prism_walls(part, z - ROW_LIP_M, z)
    rock = scene.mesh("ground", "stairs", scene.material(
        "ground_rock_wall", hex_to_linear(stone) if stone else CLASSES["rock_wall"][1],
        roughness=1.0, texture="rock_wall", tint=bool(stone)))
    back = part.buffer(-0.04, join_style="mitre")
    for g in getattr(back, "geoms", [back]):
        if not g.is_empty:
            rock.prism_walls(g, z - 0.75, z - ROW_LIP_M)
    return z


def add_landcover(scene: Scene, features: list[tuple[object, str, str | None]], rasters,
                  bbox, colors: dict[str, str] | None = None, tint_for=None,
                  crofts=(), tiers=()) -> dict:
    """Build the ground from land-cover polygons.

    features: [(shapely polygon in site meters, semantic class, paint colour or None)].
    colors: class -> `#rrggbb` measured off the site's own photographs (`load_ground_colors`).
    A class with one keeps it, and the stock photograph supplies the variation only; a class
    without one still takes the stock photograph's colour whole.
    tint_for: `Aerial.ground_tint`'s answer, which says how each spot's colour differs from
    the rest of its class; without it the lidar's return strength says how bright it is.
    crofts: terraces under buildings (`undercroft.py`), drawn flat at their own level.
    tiers: outlines whose walking strips are rows of seats (`Style.tiers`), each drawn level.
    Returns counts, including how many walls had a measurable height."""
    from functools import partial

    import shapely

    from .curbs import curb_levels
    from .undercroft import on_levels

    x0, y0, x1, y1 = bbox
    counts: dict[str, int] = {}
    height = {on: partial(rasters.ground_z, on=on) for on in ("road", "beside")}
    levels = curb_levels(rasters, [p for p, c, _ in features
                                   if c.split(":")[0] in ("walkway", "ramp", "stairs")])
    curbs: dict[str, float] = {}
    walls = {"measured": 0, "assumed_curb_height": 0, "why_assumed": {}}
    stair_z = []
    by_lidar = return_shade(features, rasters)
    photographed: set[str] = set()

    def shade_for(cls: str):
        seen = tint_for(cls) if tint_for else None
        if seen is not None:
            photographed.add(cls)
        return seen or by_lidar(cls)

    shaded: dict[str, int] = {}

    for poly, cls, paint in features:
        if cls not in CLASSES:
            continue
        poly = shapely.clip_by_rect(poly, x0, y0, x1, y1)
        if poly.is_empty:
            continue
        how = CLASSES[cls][2]
        label = "wall" if cls == "rock_wall" else cls.split(":")[0]
        texture, tint, _ = CLASSES[cls]
        for part in getattr(poly, "geoms", [poly]):
            if part.geom_type != "Polygon" or part.area < 1e-3:
                continue
            if paint in PAINT:
                # Painted concrete, not plastic: the paint colour goes over the surface the
                # class is made of, so the grain and the relief stay.
                mat = scene.material(f"paint_{paint}_{texture or 'flat'}", PAINT[paint],
                                     roughness=0.7, texture=texture, paint=True)
            else:
                measured = (colors or {}).get(cls)
                mat = scene.material(f"ground_{cls.replace(':', '_')}",
                                     hex_to_linear(measured) if measured else tint,
                                     roughness=1.0, texture=texture, tint=bool(measured))
            if label == "walkway" and is_row(part, tiers):
                add_row(scene, part, mat, rasters.ground_z, (colors or {}).get("rock_wall"))
                counts["seat_row"] = counts.get("seat_row", 0) + 1
                continue
            mesh = scene.mesh("ground", label, mat)
            if how == "flat":
                shade = shade_for(cls)
                for piece, at in on_levels(part, crofts,
                                           height["road" if label == "road" else "beside"]):
                    drape(mesh, piece, at, shade=shade)
                if shade is not None:
                    shaded[label] = shaded.get(label, 0) + 1
            elif how == "curb":
                add_curb(mesh, part, levels, curbs)
            elif how == "stairs":
                stair_z.append(add_stair_tread(mesh, part, rasters.ground_z))
            elif how == "wall":
                h, why = wall_reading(part, rasters)
                if h:
                    walls["measured"] += 1
                else:
                    walls["assumed_curb_height"] += 1
                    walls["why_assumed"][why] = walls["why_assumed"].get(why, 0) + 1
                raise_polygon(mesh, part, rasters.ground_z, h or UNMEASURED_WALL_M)
            counts[label] = counts.get(label, 0) + 1
    lips = add_lips(scene, features, rasters, bbox)
    return {"polygons": counts, "road_lips": lips, "walls": walls, "stair_treads": len(stair_z),
            "curb_edge_m": {k: round(v) for k, v in sorted(curbs.items())},
            "shaded": shaded, "tinted_from_aerial": sorted(photographed)}


def add_painted_lines(scene: Scene, lines: list[tuple[list, str]], rasters, bbox,
                      width: float = 0.1) -> int:
    """Painted ground lines as thin strips. lines: [(coords, colour name)]."""
    x0, y0, x1, y1 = bbox
    n = 0
    for coords, colour in lines:
        mat = scene.material(f"paint_{colour}_asphalt", PAINT.get(colour, PAINT["white"]),
                             roughness=0.7, texture="asphalt", paint=True)
        mesh = scene.mesh("ground", "road_marking", mat)
        for p, q in zip(coords, coords[1:], strict=False):
            if not (x0 < p[0] < x1 and y0 < p[1] < y1 and x0 < q[0] < x1 and y0 < q[1] < y1):
                continue
            length = math.dist(p, q)
            if length < 0.05:
                continue
            nx, ny = (q[1] - p[1]) / length * width / 2, -(q[0] - p[0]) / length * width / 2
            zp = float(rasters.ground_z(p[0], p[1])) + 0.03
            zq = float(rasters.ground_z(q[0], q[1])) + 0.03
            mesh.quad((p[0] + nx, p[1] + ny, zp), (q[0] + nx, q[1] + ny, zq),
                      (q[0] - nx, q[1] - ny, zq), (p[0] - nx, p[1] - ny, zp))
            n += 1
    return n


def add_crosswalk_paint(scene: Scene, crossings: list, rasters, bbox, width: float = 3.0,
                        bar: float = 0.5, gap: float = 0.6, widths=()) -> int:
    """Zebra bars across each crossing. `crossings`: [((x, y), (x, y))]. Only crossings the map
    data itself says are crosswalks (marked by OpenStreetMap or confirmed by you) are given
    paint: a crossing that is only suggested by ramps or the shape of the road gets none.
    The bar size is an assumption (a common US pattern), not a measurement.

    `widths` is an optional list beside `crossings`: where a crossing was surveyed as a
    painted footprint, its own measured width is used instead of the assumed `width`.
    """
    x0, y0, x1, y1 = bbox
    mat = scene.material("paint_white_asphalt", PAINT["white"], roughness=0.7,
                         texture="asphalt", paint=True)
    mesh = scene.mesh("ground", "road_marking", mat)
    n = 0
    for i, (a, b) in enumerate(crossings):
        length = math.dist(a, b)
        if length < 2.0:
            continue
        measured = widths[i] if i < len(widths) else None
        # a local: assigning to `width` itself would leak the measurement onto every
        # later crossing that was never surveyed
        w = float(measured) if measured else width
        ux, uy = (b[0] - a[0]) / length, (b[1] - a[1]) / length   # along the walking direction
        vx, vy = -uy, ux
        # leave the curb zone clear: bars start 0.6 m into the road
        t = 0.6
        while t + bar <= length - 0.6:
            for s0, s1 in ((t, t + bar),):
                corners = []
                for along, side in ((s0, -1), (s1, -1), (s1, 1), (s0, 1)):
                    x = a[0] + ux * along + vx * side * w / 2
                    y = a[1] + uy * along + vy * side * w / 2
                    if not (x0 < x < x1 and y0 < y < y1):
                        break
                    corners.append((x, y, float(rasters.ground_z(x, y)) + 0.03))
                else:
                    mesh.quad(*corners)
                    n += 1
            t += bar + gap
    return n


def add_accessible_stalls(scene: Scene, points: list, rasters, bbox, lines=()) -> int:
    """A blue square with a white centre (the accessible-parking symbol, simplified) at each
    surveyed accessible stall. Turned to match the nearest painted stall line."""
    x0, y0, x1, y1 = bbox
    blue = scene.mesh("ground", "road_marking", scene.material(
        "paint_blue_asphalt", PAINT["blue"], 0.7, texture="asphalt", paint=True))
    white = scene.mesh("ground", "road_marking", scene.material(
        "paint_white_asphalt", PAINT["white"], 0.7, texture="asphalt", paint=True))
    segs = [(p, q) for coords, _c in lines for p, q in zip(coords, coords[1:], strict=False)]
    n = 0
    for x, y in points:
        if not (x0 < x < x1 and y0 < y < y1):
            continue
        yaw = 0.0
        if segs:
            near = min(segs, key=lambda s: math.dist(((s[0][0] + s[1][0]) / 2,
                                                       (s[0][1] + s[1][1]) / 2), (x, y)))
            yaw = math.atan2(near[1][1] - near[0][1], near[1][0] - near[0][0])
        c, sn = math.cos(yaw), math.sin(yaw)
        z = float(rasters.ground_z(x, y))
        for mesh, half, lift in ((blue, 0.6, 0.035), (white, 0.28, 0.04)):
            pts = [(x + (dx * c - dy * sn) * half, y + (dx * sn + dy * c) * half, z + lift)
                   for dx, dy in ((-1, -1), (1, -1), (1, 1), (-1, 1))]
            mesh.quad(*pts)
        n += 1
    return n


# Fence and gate heights are assumptions (UH's layer gives type and line, not height), and so
# is the spacing of their posts and bars.
FENCE_HEIGHT_M = {"ChainLinkFence": 1.8, "MetalFence": 1.2, "Gate": 1.8}
FENCE_POST_M = {"ChainLinkFence": 3.0, "MetalFence": 2.4, "Gate": 1.6}


def _slat(mesh, a, b, lo: float, hi: float, half: float) -> None:
    """A square bar from `a` to `b`, (x, y, ground), between two heights over the ground."""
    d = math.dist(a[:2], b[:2])
    nx, ny = -(b[1] - a[1]) / d * half, (b[0] - a[0]) / d * half
    pts = [(p[0] + s * nx, p[1] + s * ny, p[2] + z)
           for p in (a, b) for s, z in ((1, lo), (1, hi), (-1, hi), (-1, lo))]
    mesh.add(pts, [(0, 5, 4), (0, 1, 5), (1, 6, 5), (1, 2, 6), (2, 7, 6), (2, 3, 7),
                   (3, 4, 7), (3, 0, 4)])


def add_fences(scene: Scene, fences: list, rasters, bbox) -> int:
    """Fences and gates standing on the ground. fences: [(coords, ESRI type)].

    Chain link hangs see-through between posts and a top pipe; a metal fence is upright bars
    between two rails; a gate is chain-link leaves, each in its own frame, and keeps its own
    class so the openings can be found."""
    x0, y0, x1, y1 = bbox
    link = scene.material("fence_chainlink", (0.55, 0.57, 0.58), 0.6, 0.4, texture="chain_link",
                          cutout=True)
    pipe = scene.material("fence_pipe", (0.42, 0.44, 0.45), 0.5, 0.5)
    metal = scene.material("fence_metal", (0.18, 0.2, 0.22), 0.6, 0.5)
    bars = scene.material("fence_bars", (0.18, 0.2, 0.22), 0.6, 0.4, texture="rail_bars",
                          cutout=True)
    n = 0
    for coords, kind in fences:
        if kind not in FENCE_HEIGHT_M:
            continue
        cls = "gate" if kind == "Gate" else "fence"
        solid = scene.mesh("props", cls, metal if kind == "MetalFence" else pipe)
        sheet = scene.mesh("props", cls, bars if kind == "MetalFence" else link)
        h = FENCE_HEIGHT_M[kind]
        for p, q in zip(coords, coords[1:], strict=False):
            if not (x0 < p[0] < x1 and y0 < p[1] < y1 and x0 < q[0] < x1 and y0 < q[1] < y1):
                continue
            length = math.dist(p, q)
            if length < 0.05:
                continue
            m = max(1, round(length / FENCE_POST_M[kind]))
            at = [(p[0] + (q[0] - p[0]) * i / m, p[1] + (q[1] - p[1]) * i / m)
                  for i in range(m + 1)]
            at = [(x, y, float(rasters.ground_z(x, y))) for x, y in at]
            for x, y, z in at:
                solid.box((x, y, z - 0.1), (0.05, 0.05, h + 0.12))
            for a, b in zip(at, at[1:], strict=False):
                _slat(solid, a, b, h - 0.045, h, 0.022)
                if kind != "ChainLinkFence":
                    _slat(solid, a, b, 0.08, 0.125, 0.022)
                foot = 0.1 if kind == "MetalFence" else 0.03
                ends = (a[2] + foot, a[2] + h - 0.03, b[2] + foot, b[2] + h - 0.03)
                sheet.sloped_wall(a[:2], b[:2], *ends)       # a cut-out shows from both sides
            n += 1
    return n


def coarse_grid(features, rasters, default: int = 0) -> tuple[np.ndarray, np.ndarray]:
    """(class grid, covered mask) at the raster's resolution: 0 grass, 1 walkway, 2 road.
    Used for the surface report, for placing animals on grass, and to know where
    the land-cover layer has no data."""
    from PIL import Image, ImageDraw

    rows, cols = rasters.shape
    img = Image.new("L", (cols, rows), 255)
    draw = ImageDraw.Draw(img)
    ordered = sorted(features, key=lambda f: -f[0].area)      # small shapes drawn last
    for poly, cls, _ in ordered:
        if cls not in CLASSES:
            continue
        for part in getattr(poly, "geoms", [poly]):
            if part.geom_type != "Polygon":
                continue
            px = [((x - rasters.x0) / rasters.res, (y - rasters.y0) / rasters.res)
                  for x, y in part.exterior.coords]
            if len(px) >= 3:
                draw.polygon(px, fill=COARSE.get(cls, default))
    grid = np.asarray(img).copy()
    covered = grid != 255
    grid[~covered] = default
    return grid, covered


def curb_reveal(z, valid, x0: float, y0: float, res: float, curbs, road, walk,
                min_cells: int = 8) -> dict:
    """How far the lidar ground steps up from road to sidewalk at each mapped curb.

    z / valid: a fine ground grid (row 0 = south) and which cells have ground points.
    For every curb polygon the median ground height is taken on the road side, on the
    sidewalk side and on the curb itself, in strips 0.35-1.3 m away, and the differences
    are summarised over all curbs. A control compares two strips of road at different
    distances from the curb: its spread is the noise floor, so a reading near it means
    the lidar cannot resolve the curb."""
    import shapely

    def cells(poly):
        if poly.is_empty:
            return np.array([])
        minx, miny, maxx, maxy = poly.bounds
        c0, c1 = max(int((minx - x0) / res), 0), min(int((maxx - x0) / res) + 1, z.shape[1])
        r0, r1 = max(int((miny - y0) / res), 0), min(int((maxy - y0) / res) + 1, z.shape[0])
        if c1 <= c0 or r1 <= r0:
            return np.array([])
        gx, gy = np.meshgrid(x0 + (np.arange(c0, c1) + 0.5) * res,
                             y0 + (np.arange(r0, r1) + 0.5) * res)
        inside = shapely.contains_xy(poly, gx, gy) & valid[r0:r1, c0:c1]
        return z[r0:r1, c0:c1][inside]

    side, top, control = [], [], []
    for c in curbs:
        ring = c.buffer(1.3).difference(c.buffer(0.35))
        r, w, t = cells(ring.intersection(road)), cells(ring.intersection(walk)), cells(c)
        far = cells(c.buffer(2.2).difference(c.buffer(1.4)).intersection(road))
        if len(r) >= min_cells and len(w) >= min_cells:
            side.append(float(np.median(w) - np.median(r)))
        if len(r) >= min_cells and len(t) >= 4:
            top.append(float(np.median(t) - np.median(r)))
        if len(r) >= min_cells and len(far) >= min_cells:
            control.append(float(np.median(far) - np.median(r)))

    def summary(values):
        a = np.asarray(values)
        if not len(a):
            return {"n": 0}
        return {"n": int(len(a)), "median_m": round(float(np.median(a)), 3),
                "p25_m": round(float(np.percentile(a, 25)), 3),
                "p75_m": round(float(np.percentile(a, 75)), 3)}

    return {"sidewalk_minus_road": summary(side), "curb_top_minus_road": summary(top),
            "control_road_minus_road": summary(control)}


def load_paving(path) -> list[dict]:
    """Paving regions (`sites/<site>/paving.yaml`): where the walkway is not plain concrete,
    each with the photos it is read from."""
    import yaml

    if path is None or not path.exists():
        return []
    return (yaml.safe_load(path.read_text()) or {}).get("regions", [])


def load_ground_colors(path) -> dict[str, str]:
    """`colors` in the same file: class -> the colour read off the site's photographs.
    `any:slate` is the colour of slate whatever the survey calls the surface it lies on.

    Each entry has to say where it was read (`sources`), like every other measured colour."""
    import yaml

    if path is None or not path.exists():
        return {}
    out = {}
    for cls, spec in ((yaml.safe_load(path.read_text()) or {}).get("colors") or {}).items():
        on, _, material = cls.partition(":")
        named = [c for c in CLASSES if c.endswith(f":{material}")] if on == "any" else [cls]
        if not named or named[0] not in CLASSES:
            raise ValueError(f"{path.name}: no ground class called {cls!r}")
        if not spec.get("sources"):
            raise ValueError(f"{path.name}: the colour of {cls!r} cites no source")
        out.update({c: str(spec["hex"]) for c in named if on != "any" or c not in out})
    return out


def _paving_zone(region: dict):
    """The region's outline: a `polygon` of site points, a circle where the photographs show
    only roughly how far the paving runs, or a ring (`inner_m`) laid as one."""
    from shapely.geometry import Point, Polygon

    if region.get("polygon"):
        return Polygon(region["polygon"])
    middle = Point(*region["center"])
    zone = middle.buffer(float(region["radius_m"]))
    return zone.difference(middle.buffer(region["inner_m"])) if "inner_m" in region else zone


def _bands(region: dict, zone):
    """The strips laid between the slabs of a region (`bands`): a square grid of them, set by
    one crossing point, a spacing and a bearing."""
    from shapely import affinity
    from shapely.geometry import box
    from shapely.ops import unary_union

    b = region["bands"]
    x, y = b["through"]
    step, half = float(b["spacing_m"]), float(b["width_m"]) / 2
    x0, y0, x1, y1 = zone.bounds
    reach = math.hypot(x1 - x0, y1 - y0)
    n = int(reach // step) + 1
    strips = [s for k in range(-n, n + 1) for s in (
        box(x + k * step - half, y - reach, x + k * step + half, y + reach),
        box(x - reach, y + k * step - half, x + reach, y + k * step + half))]
    grid = affinity.rotate(unary_union(strips), float(b.get("bearing_deg", 0.0)), origin=(x, y))
    return grid.intersection(zone)


def apply_paving(features: list, regions: list[dict]) -> list:
    """Split polygons by paving region: the part of a `class` (walkway unless the region says
    otherwise; it may name several) inside a region becomes `<class>:<material>`, the rest keeps
    its class."""
    zones: dict[str, list] = {}
    for r in regions:
        zone, on = _paving_zone(r), r.get("class", "walkway")
        strips = _bands(r, zone) if r.get("bands") else None
        for cls in [on] if isinstance(on, str) else on:
            into = zones.setdefault(cls, [])
            if strips is not None:                   # first, so the slabs take what is left
                # Drawn a finger wider than the slot left for them: the two are cut into
                # triangles separately, and a shared edge with different corners shows as a
                # dotted crack.
                into.append((strips, r["bands"]["material"], strips.buffer(0.03)))
            into.append((zone, r["material"], zone))
    out = []
    for geom, cls, paint in features:
        if cls not in zones:
            out.append((geom, cls, paint))
            continue
        rest = geom
        for zone, material, drawn in zones[cls]:
            inside = geom.intersection(drawn) if drawn is not zone else rest.intersection(zone)
            if not inside.is_empty:
                out.append((inside, f"{cls}:{material}", paint))
                rest = rest.difference(zone)
        if not rest.is_empty:
            out.append((rest, cls, paint))
    return out


RAIL_APART_M = 2.8      # Campus Center's plaza steps: nine rails across 24 m (photo 1055_02)


def add_stair_rails(scene: Scene, treads: list, near: list, rasters, bbox,
                    height: float = 0.95) -> int:
    """Metal handrails along both sides of each flight of stairs within 6 m of the given
    footprints (UH's photos show rails on the Campus Center and Architecture stairs; the survey
    does not map them, so the rails are drawn only where a photo shows them). A flight wider
    than two of `RAIL_APART_M` has more of them across it, as photos 1055_02 and 1055_05 show."""
    from shapely.geometry import LineString
    from shapely.ops import unary_union

    x0, y0, x1, y1 = bbox
    if not treads or not near:
        return 0
    steel = scene.material("rail_steel", (0.55, 0.57, 0.60), roughness=0.5, metallic=0.6)
    mesh = scene.mesh("props", "rail", steel)
    flights = unary_union([t.buffer(0.35) for t in treads])
    n = 0
    for fl in getattr(flights, "geoms", [flights]):
        if fl.area < 1.5 or not any(fl.distance(b) < 6.0 for b in near):
            continue
        mine = [t for t in treads if t.intersects(fl) and t.area > 0.3]
        if not mine:
            continue
        # A tread is a long thin strip: its long side runs across the stairs, so people climb
        # along the other direction.
        wide_tread = max(mine, key=lambda t: t.area)
        rect = wide_tread.minimum_rotated_rectangle
        if rect.geom_type != "Polygon":
            continue
        c = list(rect.exterior.coords)[:4]
        s0, s1 = math.dist(c[0], c[1]), math.dist(c[1], c[2])
        ax, ay = ((c[1][0] - c[0][0]), (c[1][1] - c[0][1])) if s0 >= s1 else \
            ((c[2][0] - c[1][0]), (c[2][1] - c[1][1]))
        across_len = max(s0, s1)
        al = math.hypot(ax, ay) or 1.0
        ax, ay = ax / al, ay / al                      # across the stairs
        ux, uy = -ay, ax                               # up the stairs
        cx, cy = fl.centroid.x, fl.centroid.y
        proj = [(p[0] - cx) * ux + (p[1] - cy) * uy for p in fl.exterior.coords]
        t0, t1 = min(proj), max(proj)
        if across_len < 1.0 or t1 - t0 < 1.0 or not (x0 < cx < x1 and y0 < cy < y1):
            continue
        edge = max(across_len / 2 - 0.08, 0.3)
        lanes = max(round(across_len / RAIL_APART_M), 1)
        for lane in range(lanes + 1):
            off = -edge + 2 * edge * lane / lanes
            # Only where this line is on the stairs: two flights that meet at a corner are one
            # shape here, and a line from end to end of it crosses the lawn between them.
            line = LineString([(cx + ux * t + ax * off, cy + uy * t + ay * off)
                               for t in (t0, t1)]).intersection(fl)
            line = max(getattr(line, "geoms", [line]), key=lambda g: g.length)
            if line.geom_type != "LineString" or line.length < 0.8:
                continue
            ends = [(q[0] - cx) * ux + (q[1] - cy) * uy for q in line.coords]
            pts = []
            steps = max(round((ends[-1] - ends[0]) / 1.3), 1)
            for t in np.linspace(ends[0], ends[-1], steps + 1):
                px, py = cx + ux * t + ax * off, cy + uy * t + ay * off
                pts.append((px, py, float(rasters.ground_z(px, py))))
            for px, py, pz in pts:                                   # posts
                mesh.box((px, py, pz), (0.05, 0.05, height), math.atan2(uy, ux))
            for (p, q) in zip(pts, pts[1:], strict=False):          # the top rail and a mid rail
                for h in (height, height * 0.5):
                    mesh.quad((p[0], p[1], p[2] + h - 0.03), (q[0], q[1], q[2] + h - 0.03),
                              (q[0], q[1], q[2] + h + 0.03), (p[0], p[1], p[2] + h + 0.03))
                    mesh.quad((p[0], p[1], p[2] + h - 0.03), (p[0], p[1], p[2] + h + 0.03),
                              (q[0], q[1], q[2] + h + 0.03), (q[0], q[1], q[2] + h - 0.03))
            n += 1
    return n
