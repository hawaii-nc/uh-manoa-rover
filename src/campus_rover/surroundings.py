"""What stands round the modelled ground: the rest of the campus, the valley, the ridges, the sea.

The detailed model stops somewhere, and a rover's camera does not: from Campus Road it sees the
Ko\u02bbolau ridge, from the lawn it sees Diamond Head. `fetch-surroundings` reads two public-domain
sources once and keeps small cut-outs in `cache/surroundings/`:

- the USGS 3D Elevation Program's 1/3 arc-second ground model (10 m), and
- USDA's NAIP aerial photographs (the site's `aerial.yaml`), from their built-in overviews.

`add_surroundings` lays them round the model in rings that get coarser with distance:

- `lidar`  where the lidar reaches past the modelled ground: its bare ground, with every
           building upright on its footprint (`add_town`) and a tree of the measured height and
           width wherever it saw one (`add_far_trees`);
- `near`   bare ground at 10 m out to 1.6 km;
- `far`    bare ground at 40 m out to 9 km.

Everything here is scenery (`background`): measured shape and colour, no windows, no walkways,
and nothing a rover can be sent to.
"""

from __future__ import annotations

import io
import json
import math
import re
import warnings
from dataclasses import replace
from pathlib import Path

import numpy as np

from .aerial import Photo, clear_air, to_srgb
from .style import background_style

CLASS = "background"
GROUP = "surroundings"
NEAR_M, FAR_M = 1600.0, 9000.0          # half the side of each ring's square
NEAR_STEP_M, FAR_STEP_M = 10.0, 40.0
NEAR_PX_M, FAR_PX_M = 1.2, 9.6          # metres a pixel: overviews 1 and 4 of the photograph
LIDAR_STEP_M = 2.0
CLOSE_PX = 3072                          # the longest side of the picture past the edge
CROWN_SHARES = np.array([0.22, 0.42, 0.7])       # how much of a tree's height is crown
NEAR_TREE_M = 120.0                      # trees this close past the edge get the finer shape
UNDER_M = 1.5                            # a ring runs this far below the one inside it, unseen
SEA_M = 0.3                              # ground lower than this, with no photograph, is sea
DEM_URL = ("https://prd-tnm.s3.amazonaws.com/StagedProducts/Elevation/13/TIFF/current/"
           "{tile}/USGS_13_{tile}.tif")
DEM_SOURCE = {"title": "USGS 3D Elevation Program, 1/3 arc-second DEM (10 m)",
              "url": "https://www.usgs.gov/3d-elevation-program",
              "publisher": "U.S. Geological Survey", "licence": "public domain (US Government)"}


class Surroundings:
    """The cut-outs `fetch` saved: two height grids and two pictures, all north up."""

    def __init__(self, rings: dict, meta: dict):
        self.rings = rings               # name -> {"z", "x0", "y1", "step", "photo": Photo}
        self.meta = meta

    @classmethod
    def load(cls, folder) -> Surroundings | None:
        folder = Path(folder)
        if not (folder / "surroundings.json").exists():
            return None
        meta = json.loads((folder / "surroundings.json").read_text())
        rings = {}
        for name, r in meta["rings"].items():
            rings[name] = {"z": np.load(folder / r["heights"])["z"].astype(float),
                           "x0": r["x0"], "y1": r["y1"], "step": r["step"],
                           "photo": flat_photo((folder / r["picture"]).read_bytes(),
                                               r["x0"], r["y1"], r["side"], r["side"])}
        return cls(rings, meta)


def flat_photo(jpeg: bytes, x0: float, y1: float, w: float, h: float) -> Photo:
    """A picture laid straight down over a square of ground."""
    return Photo(jpeg, x0, y1, w, h, lambda x, y, z: (x, y))


def grid_mesh(z, x0: float, y1: float, step: float, keep):
    """`(vertices, faces)` of a height grid (row 0 north, a height per corner), the squares
    where `keep` (rows - 1, cols - 1) is set."""
    rows, cols = z.shape
    r, c = np.nonzero(keep & np.isfinite(z[:-1, :-1] + z[1:, :-1] + z[:-1, 1:] + z[1:, 1:]))
    if not len(r):
        return np.zeros((0, 3)), np.zeros((0, 3), int)
    a, b = r * cols + c, r * cols + c + 1               # north-west, north-east
    d, e = a + cols, b + cols                           # south-west, south-east
    # split each square along the diagonal whose ends are closer in height: a ridge stays one
    flat = z.ravel()
    main = np.abs(flat[a] - flat[e]) <= np.abs(flat[b] - flat[d])
    first = np.where(main[:, None], np.c_[a, d, e], np.c_[a, d, b])
    second = np.where(main[:, None], np.c_[a, e, b], np.c_[b, d, e])
    faces = np.vstack([first, second])
    used, faces = np.unique(faces, return_inverse=True)
    rr, cc = np.divmod(used, cols)
    return (np.c_[x0 + cc * step, y1 - rr * step, flat[used]], faces.reshape(-1, 3))


def slim(verts, faces, target: int, hold_edge: bool = False):
    """The same surface in about `target` triangles, its sharp edges kept longest.

    `hold_edge` is for many small pieces, such as roofs. The simplifier counts how far it moves
    a surface, and a flat roof can shrink to nothing without its surface moving at all: halved,
    the campus' own roofs kept 39 % of their area. A skirt hung from every open edge while it
    works makes the outline cost something too."""
    if len(faces) <= target:
        return verts, faces
    try:
        import fast_simplification
    except ImportError:                                 # a build without it is only heavier
        return verts, faces
    middle = verts.mean(axis=0)
    v, f, floor = verts - middle, faces, None
    if hold_edge:
        v, f, floor = _skirted(v, f)
        target = target + len(f) - len(faces)
    v, f = fast_simplification.simplify(v.astype(np.float32), f.astype(np.int32),
                                        target_count=int(target))
    if floor is not None:
        f = f[(v[f][:, :, 2] > floor).all(axis=1)]
        used, f = np.unique(f, return_inverse=True)
        v, f = v[used], f.reshape(-1, 3)
    v = v.astype(float) + middle
    # Ground and roofs face the sky. Collapsing an edge can turn a sliver over, and one seen
    # from behind is a black hole in the hillside.
    n = np.cross(v[f[:, 1]] - v[f[:, 0]], v[f[:, 2]] - v[f[:, 0]])
    f = np.where((n[:, 2] < 0)[:, None], f[:, ::-1], f)
    return v, f[np.abs(n[:, 2]) > 1e-6]


def _skirted(verts, faces, drop: float = 500.0):
    """The surface with a wall hung from each edge that only one triangle has, and the height
    below which a corner belongs to those walls."""
    edges = np.vstack([faces[:, [0, 1]], faces[:, [1, 2]], faces[:, [2, 0]]])
    _, first, times = np.unique(np.sort(edges, axis=1), axis=0, return_index=True,
                                return_counts=True)
    a, b = edges[first[times == 1]].T
    rim, at = np.unique(np.r_[a, b], return_inverse=True)
    low = verts[rim] - [0.0, 0.0, drop]
    c, d = (at + len(verts)).reshape(2, -1)
    return (np.vstack([verts, low]), np.vstack([faces, np.c_[b, a, c], np.c_[b, c, d]]),
            float(verts[:, 2].min()) - 0.5 * (drop - np.ptp(verts[:, 2])))


def weld(verts, faces, step: float = 0.01):
    """Corners within `step` of each other made one, so that a surface can be simplified."""
    _, first, which = np.unique(np.round(verts / step).astype(np.int64), axis=0,
                                return_index=True, return_inverse=True)
    faces = which.reshape(-1)[faces]
    solid = (faces[:, 0] != faces[:, 1]) & (faces[:, 1] != faces[:, 2]) \
        & (faces[:, 2] != faces[:, 0])
    return verts[first], faces[solid]


def lidar_ground(rasters, step: float = LIDAR_STEP_M):
    """`(z, x0, y1)`: the lidar's bare ground on a `step` grid, north up."""
    n = max(1, round(step / rasters.res))
    z = rasters.dtm[n // 2::n, n // 2::n]
    ys = rasters.y0 + (np.arange(z.shape[0]) * n + n // 2 + 0.5) * rasters.res
    xs = rasters.x0 + (np.arange(z.shape[1]) * n + n // 2 + 0.5) * rasters.res
    return z[::-1], float(xs[0]), float(ys[-1])


def unlisted_buildings(rasters, known, min_area_m2: float = 60.0, min_height_m: float = 3.0):
    """Outlines of what the lidar calls a building and no footprint map lists."""
    import shapely
    from scipy import ndimage

    from .massing import cells_shape

    n = max(1, round(1.0 / rasters.res))
    res = rasters.res * n
    up = (rasters.dsm_bldg - rasters.dtm)[::n, ::n]
    mask = np.nan_to_num(up) > min_height_m
    rows, cols = mask.shape
    gx, gy = np.meshgrid(rasters.x0 + (np.arange(cols) + 0.5) * res,
                         rasters.y0 + (np.arange(rows) + 0.5) * res)
    if known is not None and not known.is_empty:
        shapely.prepare(known)
        mask &= ~shapely.contains_xy(known, gx, gy)
    mask = ndimage.binary_opening(mask, np.ones((5, 5)))    # the slivers round a known roof
    label, count = ndimage.label(mask)
    out = []
    for k, box in enumerate(ndimage.find_objects(label), start=1):
        rr, cc = np.nonzero(label[box] == k)
        if len(rr) * res * res < min_area_m2:
            continue
        shape = cells_shape(rr + box[0].start, cc + box[1].start, rasters.x0, rasters.y0, res)
        shape = shape.simplify(1.5 * res)
        out += [p for p in getattr(shape, "geoms", [shape])
                if p.geom_type == "Polygon" and p.is_valid and p.area >= min_area_m2]
    return out


def lidar_trees(rasters, outside, min_height_m: float = 3.5, min_radius_m: float = 1.4):
    """`(n, 5)` x, y, ground z, height, crown radius: one row per tree the lidar measured
    outside `outside`. Each crown is the ground its canopy covers, parted at the valleys."""
    import shapely
    from scipy import ndimage
    from skimage.segmentation import watershed

    n = max(1, round(1.0 / rasters.res))
    res = rasters.res * n
    up = np.nan_to_num(rasters.dsm_veg - rasters.dtm)
    roof = np.nan_to_num(rasters.dsm_bldg - rasters.dtm)
    up = np.where((roof > 2.5) & (up < roof + 1.0), 0.0, up)
    up = ndimage.median_filter(up, size=3)[::n, ::n]         # a wire is one return wide
    smooth = ndimage.gaussian_filter(up, 1.2 / res)
    peaks = (smooth == ndimage.maximum_filter(smooth, size=5)) & (smooth > min_height_m)
    seeds, count = ndimage.label(peaks)
    if not count:
        return np.zeros((0, 5))
    parts = watershed(-smooth, seeds, mask=up > 0.7 * min_height_m)
    ids = np.arange(1, count + 1)
    radius = np.sqrt(np.bincount(parts.ravel(), minlength=count + 1)[1:] * res * res / np.pi)
    height = ndimage.maximum(up, parts, ids)
    middle = np.array(ndimage.center_of_mass(peaks, seeds, ids))
    x = rasters.x0 + (middle[:, 1] + 0.5) * res
    y = rasters.y0 + (middle[:, 0] + 0.5) * res
    # a mast or a crane: no tree is nine times as tall as its crown is wide across
    keep = (radius >= min_radius_m) & (height >= min_height_m) & (height < 9.0 * radius)
    shapely.prepare(outside)
    keep &= ~shapely.contains_xy(outside, x, y)
    x, y, height, radius = x[keep], y[keep], height[keep], radius[keep]
    return np.c_[x, y, np.asarray(rasters.ground_z(x, y), float), height, radius]


def leaf_tile(px: int = 128, seed: int = 5) -> bytes:
    """A grey tile of leaf clumps, light over dark, to be multiplied by a crown's colour."""
    from PIL import Image, ImageDraw, ImageFilter

    rng = np.random.default_rng(seed)
    img = Image.new("L", (px, px), 70)
    draw = ImageDraw.Draw(img)
    for i in range(900):
        x, y, r = rng.uniform(0, px), rng.uniform(0, px), rng.uniform(2.0, 5.0)
        tone = int(np.clip(90 + i / 900 * 130 + rng.normal(0, 22), 60, 250))
        for ox in (-px, 0, px):                          # so that it repeats without a seam
            for oy in (-px, 0, px):
                draw.ellipse([x + ox - r, y + oy - r * 0.6, x + ox + r, y + oy + r * 0.6],
                             fill=tone)
    out = io.BytesIO()
    img.filter(ImageFilter.GaussianBlur(0.6)).convert("RGB").save(out, "JPEG", quality=80)
    return out.getvalue()


def _wrapped(p, f, around: int = 4, up: int = 2):
    """`(vertices, faces, uv)` with a tile wrapped round the crown, its seam cut open."""
    u = np.arctan2(p[:, 1], p[:, 0]) / (2 * np.pi) * around
    uv = np.c_[u, p[:, 2] * up]
    corners, faces = p[f].reshape(-1, 3), np.arange(f.size).reshape(-1, 3)
    uv = uv[f]                                              # (faces, 3, 2)
    span = uv[..., 0].max(axis=1, keepdims=True) - uv[..., 0]
    uv[..., 0] += np.where(span > around / 2, around, 0.0)
    both = np.round(np.c_[corners, uv.reshape(-1, 2)], 6)
    _, first, which = np.unique(both, axis=0, return_index=True, return_inverse=True)
    return corners[first], which.reshape(-1)[faces], uv.reshape(-1, 2)[first]


def far_tree(shape: int, share: float, tone, tile: bytes, tile_mean: float, name: str, fine: bool):
    """A tree one unit high and one in radius: a lumpy crown, `share` of the height, on a
    trunk."""
    from .assets import Asset, Primitive
    from .meshkit import Mesh, _icosphere

    rng = np.random.default_rng(100 + shape)
    v, f = _icosphere(2 if fine else 1)
    lumps = rng.normal(size=(7, 3))
    lumps /= np.linalg.norm(lumps, axis=1, keepdims=True)
    swell = 0.80 + 0.30 * np.max(np.clip(v @ lumps.T, 0, 1) ** 4, axis=1)
    p = v * swell[:, None]
    z = np.where(p[:, 2] < 0, p[:, 2] * 0.45, p[:, 2])       # flat below, domed above
    z = (z - z.min()) / np.ptp(z)
    p, f, uv = _wrapped(np.c_[p[:, :2] / np.abs(p[:, :2]).max(), z], f)
    crown = np.c_[p[:, :2], 1.0 - share + share * p[:, 2]]
    trunk = Mesh()
    trunk.cylinder((0.0, 0.0, 0.0), 0.05, 1.0 - 0.7 * share, segments=5)
    tv, tf = trunk.arrays()
    return Asset(name, CLASS, [
        Primitive(crown, f, uv, tuple(float(min(c / tile_mean, 1.0)) for c in tone), tile,
                  roughness=1.0),
        Primitive(tv, tf, None, (0.10, 0.08, 0.06), roughness=1.0)])


def add_far_trees(scene, trees, colour_at, near, tones: int = 8) -> int:
    """Stand a tree at each row of `trees`, in the colour the photograph shows its crown.

    `near(x, y)` says which get the finer shape. Colours are sorted into `tones` greens so the
    whole valley is a few dozen shapes placed many times, in Isaac Sim as on the page."""
    from PIL import Image
    from scipy.cluster.vq import kmeans2

    if not len(trees):
        return 0
    x, y, z, height, radius = trees.T
    ring = np.linspace(0, 2 * np.pi, 7)[:-1]
    seen = np.array([colour_at(x + 0.4 * radius * np.cos(a), y + 0.4 * radius * np.sin(a),
                               0.8 * height) for a in ring], dtype=float)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)          # a crown with no leaf seen
        colour = np.nanmedian(seen, axis=0)
        usual = np.nanmedian(colour, axis=0)
    colour = np.where(np.isfinite(colour).all(axis=1)[:, None], colour, usual)
    tones = min(tones, len(trees))
    centres, which = kmeans2(colour, tones, seed=3, minit="++")
    tile = leaf_tile()
    with Image.open(io.BytesIO(tile)) as im:
        grey = np.asarray(im.convert("L")) / 255.0
    mean = float(np.mean(np.where(grey <= 0.04045, grey / 12.92, ((grey + 0.055) / 1.055) ** 2.4)))
    rng = np.random.default_rng(11)
    shape, yaw = rng.integers(0, 2, len(trees)), rng.uniform(0, 2 * np.pi, len(trees))
    # No crown is much deeper than it is wide: what is left of a tall narrow tree is trunk.
    deep = np.argmin(np.abs((1.5 * radius / height)[:, None] - CROWN_SHARES), axis=1)
    fine, made = near(x, y), {}
    for i in range(len(trees)):
        key = (int(shape[i]), int(deep[i]), int(which[i]), bool(fine[i]))
        if key not in made:
            name = f"far_tree_{key[0]}_{key[1]}_{key[2]}{'_fine' if key[3] else ''}"
            made[key] = far_tree(key[0], CROWN_SHARES[key[1]], centres[key[2]], tile, mean,
                                 name, key[3])
        scene.place(made[key], GROUP, float(x[i]), float(y[i]), float(z[i]), float(yaw[i]),
                    scale=(float(radius[i]), float(radius[i]), float(height[i])))
    return len(trees)


def add_town(scene, footprints, lidar, photo: Photo,
             roof_tris: int = 100_000) -> dict:
    """The buildings past the model's edge, each on its surveyed footprint at its lidar height.

    `footprints` is `[(polygon, style, plan)]`: a building UH has a plan of is drawn from it, as
    it would be beside a route, and for the others `plan` is None. A height grid cannot stand a
    wall upright: at two metres a square every house comes out as a lump. The walls here are the
    outline's, the roof wears the aerial photograph, and the look between them is the building's
    own style sheet or, where nobody has read one, the plain background look."""
    from .buildgen import generate_building
    from .drawnbuild import build_drawn
    from .massing import building_massing
    from .meshkit import Scene

    town, drawn = Scene(origin=scene.origin), []
    for poly, style, plan in footprints:
        if plan is not None:
            build_drawn(town, GROUP, plan, style, lidar.ground_z)
            drawn.append(poly)
            continue
        poly = poly.simplify(0.25)
        if poly.geom_type != "Polygon" or poly.area < 12:
            continue
        massing = building_massing(poly, lidar, default_height=6.0)
        if not massing.blocks:                  # open ground under this footprint
            continue
        if style.generic == "background":        # houses a long way off: eaves, window strips
            style = replace(style, generic="far")
        generate_building(town, GROUP, massing, style, ground_z=lidar.ground_z,
                          open_faces=style.open_ground_faces, open_depth=style.open_ground_depth_m)
        drawn.append(poly)
    count = 0
    for (_, cls, material), mesh in town.parts.items():
        if not mesh.verts or material.startswith("blind"):      # too far to see one
            continue
        verts, faces = mesh.arrays()
        if cls == "roof":                       # a pitched roof comes at the lidar's 0.5 m
            verts, faces = slim(*weld(verts, faces), roof_tris, hold_edge=True)
            _add(scene, "town", photo, verts, faces)
            count += len(faces)
            continue
        count += len(faces)
        scene.materials.setdefault(material, town.materials[material])
        scene.mesh(GROUP, CLASS, material).add(verts, faces, shade=mesh.shade_array())
    return {"buildings": len(drawn), "triangles": count}


def _crown_colour(aerial, x, y, height):
    """The photograph's colour under a point of a crown, NaN where it shows no living leaf."""
    colour = np.array(aerial.color_at(x, y, height), dtype=float)
    leaves = aerial.leaves()
    if leaves is not None:
        colour[~leaves[aerial.cells(*aerial.on_photo(x, y, height))]] = np.nan
    return colour


def add_surroundings(scene, around: Surroundings, inner, rasters, lidar=None, aerial=None,
                     modelled=None, footprints=(), planted=(), lidar_tris: int = 60_000,
                     far_tris: int = 60_000, near_tris: int = 16_000) -> dict:
    """Lay the rings round `inner`, the polygon the detailed model covers.

    `rasters` is the lidar the model stands on, `lidar` a wider set of grids where there is
    one; `modelled` the footprints of buildings already drawn and `footprints` those that
    `add_town` is to draw. `planted` are the trees a survey already put there, `(x, y, crown
    radius)`. Returns counts for the report."""
    import shapely
    from shapely.geometry import Point, box

    lidar = lidar if lidar is not None else rasters
    report, hole = {}, inner
    near = around.rings["near"]
    middle = inner.centroid
    # the two height references differ by a constant: measured where they overlap
    lift = _datum_shift(near, rasters)
    report["height_reference_shift_m"] = round(lift, 2)

    reach = box(*lidar.bounds).buffer(-4.0)
    if not hole.covers(reach):
        # Close to the edge the ring's own 1.2 m picture is a smear: the site's 0.6 m one goes
        # under the lidar ring and on the town's roofs, asked for each point where the camera
        # saw it (a roof 30 m up leans a few metres).
        close = near["photo"] if aerial is None else aerial.roof_photo(
            lidar.bounds, lidar.ground_z, (), CLOSE_PX)
        known = [p.buffer(2.0) for p, *_ in footprints] + ([modelled] if modelled else [])
        unlisted = [p for p in unlisted_buildings(lidar, shapely.union_all(known)
                                                  if known else None)
                    if not hole.intersects(p.centroid) and reach.covers(p)]
        plain = [(p, background_style(f"unlisted_{i}", "", p.area), None)
                 for i, p in enumerate(unlisted)]
        town = add_town(scene, [*footprints, *plain], lidar, close)
        report["town"] = {**town, "from_lidar_only": len(unlisted)}
        if aerial is not None:
            taken = [hole, box(*lidar.bounds).exterior.buffer(4.0),
                     *(Point(x, y).buffer(max(r, 2.5)) for x, y, r in planted)]
            trees = lidar_trees(lidar, shapely.union_all(taken))
            fringe = hole.buffer(NEAR_TREE_M)
            shapely.prepare(fringe)
            report["trees"] = add_far_trees(scene, trees, lambda x, y, h: _crown_colour(
                aerial, x, y, h), lambda x, y: shapely.contains_xy(fringe, x, y))
        z, x0, y1 = lidar_ground(lidar, LIDAR_STEP_M)
        ring = _ring(z, x0, y1, LIDAR_STEP_M, hole, reach, lidar.ground_z)
        v, f = slim(*ring, lidar_tris)
        if len(f):
            _add(scene, "lidar", close, v, f)
            report["lidar_triangles"] = len(f)
        hole = shapely.union(hole, reach)

    for name, target in (("near", near_tris), ("far", far_tris)):
        r = around.rings[name]
        side = r["step"] * (r["z"].shape[0] - 1)
        square = box(r["x0"], r["y1"] - side, r["x0"] + side, r["y1"])
        if hole.covers(square):
            continue
        z = r["z"] + lift

        def ground(x, y, z=z, r=r):
            return _at(z, r, x, y)

        v, f = slim(*_ring(z, r["x0"], r["y1"], r["step"], hole, square, ground), target)
        if len(f):
            _add(scene, name, r["photo"], v, f)
            report[f"{name}_triangles"] = len(f)
        hole = shapely.union(hole, square)
    report["reach_m"] = round(math.dist(hole.bounds[:2], (middle.x, middle.y)) / math.sqrt(2))
    return report


def _ring(z, x0, y1, step, hole, outside, ground):
    """The part of a grid outside `hole`, with a lip that runs under its edge."""
    import shapely

    rows, cols = z.shape
    gx, gy = np.meshgrid(x0 + np.arange(cols) * step, y1 - np.arange(rows) * step)
    shapely.prepare(hole)
    within = shapely.contains_xy(hole, gx, gy)
    z = np.where(within, np.asarray(ground(gx, gy), float) - UNDER_M, z)
    all_in = within[:-1, :-1] & within[1:, :-1] & within[:-1, 1:] & within[1:, 1:]
    # one square further in than the edge, so that no crack of sky shows between the rings
    from scipy.ndimage import binary_erosion

    keep = ~binary_erosion(all_in, iterations=2, border_value=1)
    keep &= shapely.contains_xy(outside, gx[:-1, :-1] + step / 2, gy[:-1, :-1] - step / 2)
    return grid_mesh(z, x0, y1, step, keep)


def _at(z, ring, x, y):
    c = np.clip(np.round((np.asarray(x) - ring["x0"]) / ring["step"]).astype(int), 0,
                z.shape[1] - 1)
    r = np.clip(np.round((ring["y1"] - np.asarray(y)) / ring["step"]).astype(int), 0,
                z.shape[0] - 1)
    return z[r, c]


def _datum_shift(near, rasters) -> float:
    """How much higher the lidar's ground stands than the elevation model's, in the middle."""
    x0, y0, x1, y1 = rasters.bounds
    gx, gy = np.meshgrid(np.linspace(x0 + 5, x1 - 5, 60), np.linspace(y0 + 5, y1 - 5, 60))
    d = np.asarray(rasters.ground_z(gx, gy), float) - _at(near["z"], near, gx, gy)
    d = d[np.isfinite(d)]
    return float(np.median(d)) if len(d) else 0.0


def _add(scene, name: str, photo: Photo, verts, faces) -> None:
    label = f"{GROUP}_{name}"
    scene.photos[label] = photo
    scene.material(label, (0.35, 0.4, 0.3), roughness=1.0, photo=label)
    scene.mesh(GROUP, CLASS, label).add(verts, faces)


# ------------------------------------------------------------------------------- fetching

def quads(lat0: float, lon0: float, lat1: float, lon1: float) -> set[str]:
    """The USGS 7.5-minute quadrangles over a box, numbered as NAIP names its tiles: degree
    block `2115717` is latitude 21, longitude 157, and cell 17 of its eight by eight."""
    out = set()
    lat = math.floor(lat0 * 8) / 8
    while lat < lat1:
        lon = math.floor(lon0 * 8) / 8
        while lon < lon1:
            la, west = math.floor(lat), math.floor(lon)
            row = 7 - round((lat - la) * 8)
            col = round((lon - west) * 8)
            out.add(f"{la:02d}{-west - 1:03d}{row * 8 + col + 1:02d}")
            lon += 0.125
        lat += 0.125
    return out


def fetch(site, middle, folder, progress=print) -> dict:         # pragma: no cover - network
    """Read the ground and the picture round `middle` (site CRS) and save the cut-outs."""
    import datetime as dt
    import urllib.request

    import tifffile
    import yaml
    from PIL import Image
    from pyproj import Transformer

    from .aerial import _Range, read_window

    said = yaml.safe_load((site.root / "aerial.yaml").read_text())
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    to_ll = Transformer.from_crs(site.crs, "EPSG:4269", always_xy=True).transform
    cx, cy = middle
    corners = [to_ll(cx + a * FAR_M, cy + b * FAR_M) for a in (-1, 1) for b in (-1, 1)]
    lon = [c[0] for c in corners]
    lat = [c[1] for c in corners]

    # ---- ground: one-degree tiles, named by their north-west corner
    tiles = {}
    for la in range(math.floor(min(lat)) + 1, math.floor(max(lat)) + 2):
        for lo in range(math.floor(min(lon)), math.floor(max(lon)) + 1):
            name = f"n{la:02d}w{-lo:03d}"
            progress(f"  elevation {name}")
            fh = _Range(DEM_URL.format(tile=name))
            tiles[name] = (fh, tifffile.TiffFile(fh).pages[0])

    def heights(x, y):
        lo, la = to_ll(x.ravel(), y.ravel())
        out = np.full(lo.shape, np.nan)
        for fh, page in tiles.values():
            z = _sample_dem(page, fh, lo, la)
            out = np.where(np.isfinite(out), out, z)
        return np.where(np.isfinite(out), out, 0.0).reshape(x.shape)

    # ---- picture: every tile that touches, read from the overview of the right size
    base = said["base"].rstrip("/")
    listing = urllib.request.urlopen(base + "/", timeout=60).read().decode()
    wanted = quads(min(lat), min(lon), max(lat), max(lon))
    names = sorted({t for t in re.findall(r"m_\d{7}_[ns][ew]_\d\d_\d+_\d+\.tif", listing)
                    if t[2:9] in wanted})
    rings = {}
    for ring, half, step, px_m in (("near", NEAR_M, NEAR_STEP_M, NEAR_PX_M),
                                   ("far", FAR_M, FAR_STEP_M, FAR_PX_M)):
        n = round(2 * half / step) + 1
        x0, y1 = cx - half, cy + half
        gx, gy = np.meshgrid(x0 + np.arange(n) * step, y1 - np.arange(n) * step)
        z = heights(gx, gy)
        np.savez_compressed(folder / f"{ring}.npz", z=z.astype(np.float32))
        side = round(2 * half / px_m)
        canvas = np.zeros((side, side, 3), np.uint8)
        for t in names:
            fh = _Range(f"{base}/{t}")
            tif = tifffile.TiffFile(fh)
            full = tif.pages[0]
            res0 = float(full.tags["ModelPixelScaleTag"].value[0])
            _, _, _, left, top, _ = full.tags["ModelTiepointTag"].value
            if (left > x0 + 2 * half or top < y1 - 2 * half
                    or left + full.shape[1] * res0 < x0 or top - full.shape[0] * res0 > y1):
                continue
            page = min(tif.pages, key=lambda p: abs(res0 * full.shape[1] / p.shape[1] - px_m))
            res = res0 * full.shape[1] / page.shape[1]
            got = read_window(page, fh, x0, y1 - 2 * half, x0 + 2 * half, y1, (res, left, top))
            if got is None:
                continue
            progress(f"  picture {ring}: {t} at {res:.1f} m")
            part, px0, py1 = got
            w = round(part.shape[1] * res / px_m)
            h = round(part.shape[0] * res / px_m)
            part = np.asarray(Image.fromarray(part[..., :3]).resize((w, h), Image.BOX))
            r, c = round((y1 - py1) / px_m), round((px0 - x0) / px_m)
            r0, c0 = max(r, 0), max(c, 0)
            part = part[r0 - r:, c0 - c:][:side - r0, :side - c0]
            seen = part.any(axis=2)
            canvas[r0:r0 + part.shape[0], c0:c0 + part.shape[1]][seen] = part[seen]
        picture = finish_picture(canvas, z)
        Image.fromarray(picture).save(folder / f"{ring}.jpg", quality=84, optimize=True)
        rings[ring] = {"heights": f"{ring}.npz", "picture": f"{ring}.jpg", "x0": x0, "y1": y1,
                       "step": step, "side": 2 * half}
    meta = {"rings": rings, "retrieved": dt.date.today().isoformat(), "ground": DEM_SOURCE,
            "picture": {k: str(said.get(k)) for k in ("source", "url", "licence", "credit")}}
    (folder / "surroundings.json").write_text(json.dumps(meta, indent=1, ensure_ascii=False))
    return meta


def finish_picture(canvas, z) -> np.ndarray:
    """The mosaic with the haze taken off, and an even sea far from shore."""
    out = canvas.copy()
    seen = canvas.any(axis=2)
    if seen.any():
        out[seen] = to_srgb(clear_air(canvas[seen][None]))[0]
    return calm_sea(out, z, seen)


def calm_sea(rgb, z, seen=None, near: float = 0.05, far: float = 0.11) -> np.ndarray:
    """Open water in the one colour the photographs show off this shore.

    The mosaic's outer tiles are half filler (stretched pixels, bare corners) and each was
    flown under another sun. Between `near` and `far` (shares of the picture's side) from the
    coast the photograph gives way to the median of the water in that band."""
    from PIL import Image
    from scipy.ndimage import distance_transform_edt

    side = rgb.shape[1]
    low = np.asarray(Image.fromarray(np.asarray(z, np.float32)).resize(
        rgb.shape[1::-1], Image.BILINEAR)) <= SEA_M
    seen = np.ones(low.shape, bool) if seen is None else seen
    if not low.any() or low.all():
        return rgb
    off = distance_transform_edt(low) / side
    band = low & seen & (off > near * 0.6) & (off < far)
    if band.sum() < 100:
        return rgb
    sea = np.median(rgb[band], axis=0)
    share = np.clip((off - near) / (far - near), 0.0, 1.0)
    share = np.where(low & ~seen, 1.0, share)[..., None]
    return (rgb * (1 - share) + sea * share).round().astype(np.uint8)


def _sample_dem(page, fh, lon, lat):                             # pragma: no cover - network
    """Heights at points, bilinear, from a tiled GeoTIFF in degrees; NaN outside it."""
    sx, sy = page.tags["ModelPixelScaleTag"].value[:2]
    _, _, _, left, top, _ = page.tags["ModelTiepointTag"].value
    c, r = (lon - left) / sx - 0.5, (top - lat) / sy - 0.5
    h, w = page.shape
    ok = (c >= 0) & (r >= 0) & (c < w - 1) & (r < h - 1)
    out = np.full(lon.shape, np.nan)
    if not ok.any():
        return out
    n, across = page.tilewidth, math.ceil(w / page.tilewidth)
    r0, r1 = int(r[ok].min()) // n, (int(r[ok].max()) + 1) // n
    c0, c1 = int(c[ok].min()) // n, (int(c[ok].max()) + 1) // n
    part = np.zeros(((r1 - r0 + 1) * n, (c1 - c0 + 1) * n), np.float32)
    for i in range(r0, r1 + 1):
        for j in range(c0, c1 + 1):
            k = i * across + j
            fh.seek(page.dataoffsets[k])
            tile = np.squeeze(page.decode(fh.read(page.databytecounts[k]), k)[0])
            part[(i - r0) * n:(i - r0) * n + tile.shape[0],
                 (j - c0) * n:(j - c0) * n + tile.shape[1]] = tile
    part[part < -1000] = 0.0
    from .lidar import bilinear

    out[ok] = bilinear(part, c[ok] - c0 * n, r[ok] - r0 * n)
    return out

