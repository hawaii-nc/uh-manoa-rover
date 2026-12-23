"""The campus from above: a public aerial photograph, lined up and colour-corrected.

UH's building photos are taken from the ground, so nothing said what a roof looks like or how
one lawn differs from the next. The USDA's National Agriculture Imagery Program (NAIP) flew
Oʻahu in January 2022 at 60 cm a pixel; NOAA serves the tiles with no limits on access or use
and asks that USDA be credited. `fetch-aerial` cuts the site out of them. From that one picture:

- every roof is drawn with its own photograph (`Aerial.roof_photo`): membranes, vents, tiles,
  skylights and solar panels where they are
- the ground keeps the colour measured for its class and takes from the photograph how each
  spot differs from the rest of that class (`Aerial.ground_tint`): dry lawn beside green lawn,
  old asphalt beside new

Two corrections make that honest. The picture is an orthophoto on the bare ground, so a roof
leans away from the camera by a share of its height; the share is fitted over all the tall
buildings against the lidar (`fit_lean`) and undone point by point. And a kilometre of humid air
adds blue and takes contrast: the darkest shadows are taken as black and the white membrane roofs
as neutral (`clear_air`).

What it cannot say: anything under a tree, or in a building's shadow. Those spots take the colour
of the nearest ground of their class that the camera did see.
"""

from __future__ import annotations

import io
import json
import math
from dataclasses import dataclass
from pathlib import Path

import numpy as np

WHITE_ROOF = 0.74        # linear albedo of a white membrane roof: the bright end of the scale
OPEN_GROUND_M = 0.4      # lidar height above ground up to which the camera saw the ground
TINT_RANGE = (0.5, 1.8)  # how far one spot may differ from the rest of its class
TINT_BLUR_M = 0.9        # the photograph is 0.6 m a pixel; finer than this is noise
LEAF_NDVI = 0.05         # (infrared - red) / (infrared + red) above this is a living plant
ROOF_ZOOM = 2            # the roof picture is resampled this much finer, to look less blocky


def to_linear(v):
    v = np.asarray(v, dtype=np.float32) / 255.0
    return np.where(v <= 0.04045, v / 12.92, ((v + 0.055) / 1.055) ** 2.4)


def to_srgb(v):
    v = np.clip(np.asarray(v, dtype=np.float32), 0.0, 1.0)
    out = np.where(v <= 0.0031308, v * 12.92, 1.055 * v ** (1 / 2.4) - 0.055)
    return (out * 255.0 + 0.5).astype(np.uint8)


def clear_air(rgb) -> np.ndarray:
    """Linear colour with the haze taken off and the white roofs made neutral."""
    lin = to_linear(rgb)
    flat = lin.reshape(-1, 3)[:: max(1, lin.shape[0] * lin.shape[1] // 2_000_000)]
    dark = np.percentile(flat, 0.2, axis=0) * 0.85
    white = np.percentile(flat, 99.8, axis=0)
    return np.clip((lin - dark) / np.maximum(white - dark, 1e-3) * WHITE_ROOF, 0.004, 1.0)


def fit_lean(rows, centre) -> dict:
    """How the photograph is displaced from the survey, from tall buildings' roof edges.

    `rows`: (height, dx, dy, x, y) per building. The displacement is a constant plus a share of
    the height, and that share changes slowly across the site because the camera moved. Fitted
    to the least absolute error, so a roof that matched the wrong edge does not count for much.
    """
    a = np.asarray(rows, dtype=float).reshape(-1, 5)
    out = {"centre": [float(c) for c in centre], "east": [0.0] * 4, "north": [0.0] * 4,
           "buildings": len(a)}
    if len(a) < 8:
        return out
    h, ex, ny = a[:, 0], (a[:, 3] - centre[0]) / 1000.0, (a[:, 4] - centre[1]) / 1000.0
    M = np.c_[np.ones(len(a)), h, h * ex, h * ny]
    for name, d in (("east", a[:, 1]), ("north", a[:, 2])):
        w = np.ones(len(a))
        for _ in range(40):
            co = np.linalg.lstsq(M * w[:, None], d * w, rcond=None)[0]
            w = 1.0 / np.sqrt(np.maximum(np.abs(M @ co - d), 0.3))
        out[name] = [round(float(c), 5) for c in co]
        out[f"{name}_error_m"] = round(float(np.median(np.abs(M @ co - d))), 2)
    return out


@dataclass
class Photo:
    """A picture laid over the site, for a mesh to take its texture coordinates from."""

    jpeg: bytes
    x0: float
    y1: float
    w: float
    h: float
    where: object                   # (x, y, z) -> (x, y) on the photograph

    def uv(self, verts) -> np.ndarray:
        """Texture coordinates with v up, as USD wants them (glTF turns v over)."""
        v = np.asarray(verts, dtype=float).reshape(-1, 3)
        x, y = self.where(v[:, 0], v[:, 1], v[:, 2])
        return np.c_[(x - self.x0) / self.w, 1.0 - (self.y1 - y) / self.h]


class Aerial:
    """A site's aerial photograph: `rgb` (rows, cols, 3) uint8, north up, `res` m a pixel."""

    def __init__(self, rgb, x0: float, y1: float, res: float, lean: dict | None = None,
                 meta: dict | None = None, nir=None):
        self.nir = None if nir is None else np.asarray(nir, dtype=np.uint8)
        self.rgb = np.asarray(rgb, dtype=np.uint8)
        self.x0, self.y1, self.res = float(x0), float(y1), float(res)
        self.lean = lean or fit_lean([], (0.0, 0.0))
        self.meta = meta or {}
        self.sun: dict | None = None            # as `read_sun` found it, once the roofs are built
        self.linear = clear_air(self.rgb)

    @classmethod
    def load(cls, folder) -> Aerial | None:
        """What `fetch-aerial` saved in `folder`, or None when it has not run."""
        from PIL import Image

        folder = Path(folder)
        note = folder / "aerial.json"
        if not note.exists():
            return None
        meta = json.loads(note.read_text())
        with Image.open(folder / meta["file"]) as im:
            bands = np.asarray(im)
        return cls(bands[..., :3], meta["x0"], meta["y1"], meta["res"], meta.get("lean"), meta,
                   bands[..., 3] if bands.shape[2] > 3 else None)

    def covers(self, x, y) -> bool:
        rows, cols = self.rgb.shape[:2]
        return (self.x0 <= x < self.x0 + cols * self.res
                and self.y1 - rows * self.res < y <= self.y1)

    def on_photo(self, x, y, height):
        """Where on the photograph a point `height` metres above the ground shows."""
        x, y, h = (np.asarray(v, dtype=float) for v in (x, y, height))
        cx, cy = self.lean["centre"]
        ex, ny = (x - cx) / 1000.0, (y - cy) / 1000.0
        e, n = self.lean["east"], self.lean["north"]
        return (x + e[0] + h * (e[1] + e[2] * ex + e[3] * ny),
                y + n[0] + h * (n[1] + n[2] * ex + n[3] * ny))

    def cells(self, x, y):
        rows, cols = self.rgb.shape[:2]
        return (np.clip(((self.y1 - np.asarray(y)) / self.res).astype(int), 0, rows - 1),
                np.clip(((np.asarray(x) - self.x0) / self.res).astype(int), 0, cols - 1))

    def color_at(self, x, y, height=0.0):
        """Linear colour under a point."""
        return self.linear[self.cells(*self.on_photo(x, y, height))]

    def leaves(self) -> np.ndarray | None:
        """Where the picture shows living plants: they throw back near infrared, roofs do not."""
        if self.nir is None:
            return None
        red, nir = self.rgb[..., 0].astype(np.float32), self.nir.astype(np.float32)
        return (nir - red) / np.maximum(nir + red, 1.0) > LEAF_NDVI

    def picture_reach(self, max_px: int = 4096) -> float:
        """How many metres one roof picture covers without losing its zoom."""
        return max_px / ROOF_ZOOM * self.res

    def roof_photo(self, bounds, ground_z, roofs=(), max_px: int = 4096, light=()) -> Photo:
        """The picture for the roofs inside `bounds` (x0, y0, x1, y1).

        `roofs`: (outline, height above ground) per building. A tree that hangs over a roof is
        a tree in the model too, so its leaves are taken off the picture and the roof beside
        them put in their place.

        `light`: (triangle as x, y, height above ground; gain) for the sides that the sun of
        the picture made brighter or darker than a flat roof. The model has a sun of its own.
        """
        import cv2
        from PIL import Image, ImageFilter

        leaf, linear = self.leaves(), self.linear
        shown = np.zeros(linear.shape[:2], np.uint8)
        if len(light):
            gain = np.ones(linear.shape[:2], np.float32)
            for tri, by in light:
                x, y = self.on_photo(*np.asarray(tri, float).T)
                px = np.c_[(x - self.x0) / self.res - 0.5, (self.y1 - y) / self.res - 0.5]
                cv2.fillPoly(gain, [(px * 16).round().astype(np.int32)], float(by), shift=4)
            linear = linear * cv2.GaussianBlur(gain, (0, 0), 0.6)[..., None]
        if roofs:
            linear = linear.copy()
            if leaf is None:
                leaf = np.zeros(linear.shape[:2], bool)
            for poly, height in roofs:
                rings = []
                for p in getattr(poly, "geoms", [poly]):
                    c = np.asarray(p.exterior.coords)[:, :2]
                    x, y = self.on_photo(c[:, 0], c[:, 1], height)
                    rings.append(np.c_[(x - self.x0) / self.res, (self.y1 - y) / self.res])
                everything = np.vstack(rings)
                lo, hi = everything.min(axis=0).astype(int) - 3, everything.max(axis=0) + 4
                a, b = max(lo[1], 0), max(lo[0], 0)
                box = (slice(a, int(hi[1])), slice(b, int(hi[0])))
                over = leaf[box]
                if min(over.shape) < 3:
                    continue
                here = np.zeros(over.shape, np.uint8)
                for r in rings:
                    cv2.fillPoly(here, [(r - (b, a)).round().astype(np.int32)], 1)
                shown[box] |= cv2.dilate(here, np.ones((9, 9), np.uint8))
                near = cv2.dilate(over.astype(np.uint8), np.ones((3, 3), np.uint8)) > 0
                linear[box] = in_the_sun(linear[box], (here > 0) & ~near)
                if not over.any():
                    continue
                bare = (here > 0) & ~near
                if bare.sum() < 0.1 * here.sum():
                    continue                    # all leaves: a planted roof, or nothing to copy
                cover = near & (cv2.dilate(here, np.ones((5, 5), np.uint8)) > 0)
                patch = _filled(linear[box].astype(np.float32), bare, 1.5)
                linear[box] = np.where(cover[..., None], patch, linear[box])

        rows, cols = self.rgb.shape[:2]
        c0 = max(0, int((bounds[0] - 20 - self.x0) / self.res))
        c1 = min(cols, int((bounds[2] + 20 - self.x0) / self.res) + 1)
        r0 = max(0, int((self.y1 - bounds[3] - 20) / self.res))
        r1 = min(rows, int((self.y1 - bounds[1] + 20) / self.res) + 1)
        part = linear[r0:r1, c0:c1]
        if roofs:                               # what no roof wears is not worth sending
            part = np.where(shown[r0:r1, c0:c1, None] > 0, part, 0.3)
        img = Image.fromarray(to_srgb(part))
        zoom = min(ROOF_ZOOM, max_px / max(img.size))
        size = (round(img.width * zoom), round(img.height * zoom))
        img = img.resize(size, Image.LANCZOS).filter(ImageFilter.UnsharpMask(2.0, 60, 2))
        out = io.BytesIO()
        img.save(out, "JPEG", quality=88, optimize=True)

        def where(x, y, z):
            return self.on_photo(x, y, np.maximum(z - np.asarray(ground_z(x, y)), 0.0))

        return Photo(out.getvalue(), self.x0 + c0 * self.res, self.y1 - r0 * self.res,
                     (c1 - c0) * self.res, (r1 - r0) * self.res, where)

    def ground_tint(self, features, height_at, buildings=()):
        """`tint(cls)` -> a `(x, y) -> (n, 3)` multiplier of the class's own colour.

        `features` are the land-cover polygons, `height_at(x, y)` the lidar height above
        ground. A class the camera saw less than 100 square metres of gets None.
        """
        import cv2

        rows, cols = self.rgb.shape[:2]
        ex, ny = self.lean["east"][0], self.lean["north"][0]

        def ring(coords):
            c = np.asarray(coords)[:, :2]
            return np.c_[(c[:, 0] + ex - self.x0) / self.res,
                         (self.y1 - c[:, 1] - ny) / self.res].round().astype(np.int32)

        def paint(mask, poly, value):
            for p in getattr(poly, "geoms", [poly]):
                if p.geom_type == "Polygon" and not p.is_empty:
                    cv2.fillPoly(mask, [ring(r.coords) for r in (p.exterior, *p.interiors)],
                                 value)

        xs = self.x0 + (np.arange(cols) + 0.5) * self.res - ex
        ys = self.y1 - (np.arange(rows) + 0.5) * self.res - ny
        tall = np.empty((rows, cols), dtype=np.float32)
        for r in range(rows):                        # a row at a time: the site is large
            tall[r] = height_at(xs, np.full(cols, ys[r]))
        seen = np.isfinite(tall) & (np.abs(tall) < OPEN_GROUND_M)
        built = np.zeros((rows, cols), np.uint8)
        for p in buildings:
            paint(built, p, 1)
        seen &= cv2.dilate(built, np.ones((3, 3), np.uint8)) == 0
        seen = cv2.erode(seen.astype(np.uint8), np.ones((3, 3), np.uint8)) > 0
        lum = self.linear.mean(axis=2)
        by_class: dict[str, list] = {}
        for poly, cls, paint_color in features:
            if not paint_color:
                by_class.setdefault(cls, []).append(poly)
        fields: dict[str, tuple] = {}
        seen_as: dict[str, list] = {}
        for cls, polys in by_class.items():
            here = np.zeros((rows, cols), np.uint8)
            for p in polys:
                paint(here, p, 1)
            use = (cv2.erode(here, np.ones((3, 3), np.uint8)) > 0) & seen
            if use.sum() * self.res ** 2 < 100:
                continue
            # in shade the camera saw the shade, not the ground
            use &= lum > 0.55 * np.percentile(lum[use], 75)
            base = np.median(self.linear[use], axis=0)
            seen_as[cls] = [float(v) for v in base]
            r, c = np.nonzero(here)
            box = (slice(max(0, r.min() - 4), r.max() + 5), slice(max(0, c.min() - 4), c.max() + 5))
            ratio = np.clip(self.linear[box] / base, *TINT_RANGE).astype(np.float32)
            fields[cls] = (box[0].start, box[1].start,
                           _filled(ratio, use[box], TINT_BLUR_M / self.res))

        def tint(cls: str):
            if cls not in fields:
                return None
            r0, c0, field = fields[cls]

            def at(x, y):
                r, c = self.cells(np.asarray(x) + ex, np.asarray(y) + ny)
                return field[np.clip(r - r0, 0, field.shape[0] - 1),
                             np.clip(c - c0, 0, field.shape[1] - 1)].astype(float)

            return at

        tint.seen_as = seen_as            # the class's own colour on the photograph, linear
        return tint


def lit(normals, sun: dict) -> np.ndarray:
    """How bright a surface is under the photograph's sky and sun, 1 in shade."""
    az, el = np.radians(sun["azimuth"]), np.radians(sun["elevation"])
    to = np.array([np.sin(az) * np.cos(el), np.cos(az) * np.cos(el), np.sin(el)])
    return 1.0 + sun["sun_over_sky"] * np.maximum(np.asarray(normals, float) @ to, 0.0)


def read_sun(photo: Aerial, tris, normals, group) -> dict | None:
    """Where the sun stood when the picture was taken, read off the sloped roofs themselves.

    `tris` (n, 3, 3) are roof triangles as x, y and height above ground. Two sides of one roof
    are one material, so what tells them apart on the picture is the light on them; the sun
    and its strength over the sky are what explains it best on all the roofs at once. None
    with too few sloped roofs, or where no sun explains them: then nothing is corrected.
    """
    group = np.asarray(group)
    u, v = tris[:, 1, :2] - tris[:, 0, :2], tris[:, 2, :2] - tris[:, 0, :2]
    area = 0.5 * np.abs(u[:, 0] * v[:, 1] - u[:, 1] * v[:, 0])
    # ten spots spread over each triangle
    w = np.array([(i, j, 4 - i - j) for i in range(1, 4) for j in range(1, 4 - i)]
                 + [(2, 5, 5), (5, 2, 5), (5, 5, 2), (8, 2, 2), (2, 8, 2), (2, 2, 8), (4, 4, 4)],
                 dtype=float)
    w /= w.sum(axis=1, keepdims=True)
    at = photo.cells(*photo.on_photo(*np.moveaxis(np.einsum("sk,nkc->nsc", w, tris), -1, 0)))
    seen = photo.linear.mean(axis=2)[at]
    leaf = photo.leaves()
    bare = np.ones(seen.shape, bool) if leaf is None else ~leaf[at]
    sides: dict[tuple, list] = {}
    for i in np.nonzero(area > 0.5)[0]:
        sides.setdefault((group[i], *np.round(normals[i], 1)), []).append(i)
    rows = []
    for (g, *_), idx in sides.items():
        v = seen[idx][bare[idx]]
        if area[idx].sum() >= 15.0 and len(v) >= 10:
            rows.append((g, np.average(normals[idx], axis=0, weights=area[idx]),
                         np.log(max(float(np.median(v)), 1e-3)), math.sqrt(area[idx].sum())))
    named = [r[0] for r in rows]
    rows = [r for r in rows if named.count(r[0]) > 1]
    of = [np.array([i for i, r in enumerate(rows) if r[0] == g])
          for g in dict.fromkeys(r[0] for r in rows)]
    if len(rows) < 12 or len(of) < 5:
        return None
    n, tone, weigh = (np.array([r[k] for r in rows]) for k in (1, 2, 3))

    def miss(sun: dict) -> float:
        left = tone - np.log(lit(n, sun))
        for i in of:
            left[i] -= np.average(left[i], weights=weigh[i])
        return float(np.average(np.abs(left), weights=weigh))

    best = min(({"azimuth": az, "elevation": el, "sun_over_sky": k}
                for az in range(0, 360, 10) for el in range(20, 85, 5)
                for k in (1, 2, 3, 4, 6, 8)), key=miss)
    before, after = miss({**best, "sun_over_sky": 0}), miss(best)
    if after > 0.8 * before:
        return None
    return {**best, "sides": len(rows), "buildings": len(of),
            "misfit": [round(before, 3), round(after, 3)]}


def in_the_sun(linear, roof) -> np.ndarray:
    """A roof with the shadows lying on it lifted back to full sun.

    The renderer casts its own shadows; the photograph's belong to one January morning. A
    shadow is lit by the sky alone, so it is dark *and* bluer than the same roof in the sun,
    which is what tells it from a dark patch of roof. Its own marks are kept, scaled up.
    """
    import cv2

    out = np.asarray(linear, np.float32)
    if roof.sum() < 20:
        return out
    lum = out.mean(axis=2)
    blue = out[..., 2] / np.maximum(out[..., 0], 1e-3)
    bright = roof & (lum >= np.percentile(lum[roof], 70))
    sun = np.median(out[bright], axis=0)
    cool = 1.18 * float(np.median(blue[bright]))
    shade = (lum < 0.62 * sun.mean()) & (blue > cool)
    if (shade & roof).sum() < 6:
        return out
    dim = np.median(out[shade & roof], axis=0)
    gain = np.clip(sun / np.maximum(dim, 1e-3), 1.0, 12.0)
    soft = cv2.GaussianBlur(cv2.morphologyEx(shade.astype(np.uint8), cv2.MORPH_CLOSE,
                                             np.ones((3, 3), np.uint8)).astype(np.float32),
                            (0, 0), 0.8)[..., None]
    lifted = np.minimum(out * gain, sun * 1.25)
    return out * (1.0 - soft) + lifted * soft


def _filled(ratio, use, sigma: float) -> np.ndarray:
    """`ratio` where `use`, and the nearest used surroundings' average everywhere else."""
    import cv2

    out = np.ones_like(ratio)
    done = np.zeros(use.shape, bool)
    weight = use.astype(np.float32)
    s = sigma
    while s < 90 and not done.all():
        k = cv2.GaussianBlur(weight, (0, 0), s)
        v = cv2.GaussianBlur(ratio * weight[..., None], (0, 0), s)
        new = (k > 0.25) & ~done
        out[new] = v[new] / k[new][:, None]
        done |= new
        s *= 2.2
    # soften the joins between what was seen and what was filled in
    return cv2.GaussianBlur(out, (0, 0), max(sigma, 0.8))


# --------------------------------------------------------------------------- lining it up

def roof_edges(rgb) -> np.ndarray:
    """How strong an edge the photograph has at each pixel, capped so glare does not win."""
    import cv2

    g = cv2.GaussianBlur(np.asarray(rgb, np.float32), (0, 0), 0.7)
    best = np.zeros(g.shape[:2], np.float32)
    for k in range(3):
        best = np.maximum(best, np.hypot(cv2.Sobel(g[..., k], cv2.CV_32F, 1, 0),
                                         cv2.Sobel(g[..., k], cv2.CV_32F, 0, 1)))
    return np.minimum(best, 160.0)


def displaced(edges, x0, y1, res, points, height: float):
    """The shift that puts a roof's outline (`points`, x and y) on the photograph's edges.

    Returns `(dx, dy, how clear the match is)`; the search reaches as far as a roof this tall
    could lean.
    """
    p = np.asarray(points, dtype=float)
    m = int(max(4, (0.35 * height + 2.5) / res))
    rows, cols = edges.shape
    score = np.zeros((2 * m + 1, 2 * m + 1))
    c, r = (p[:, 0] - x0) / res, (y1 - p[:, 1]) / res
    for i in range(2 * m + 1):
        for j in range(2 * m + 1):
            score[i, j] = edges[np.clip((r + i - m).astype(int), 0, rows - 1),
                                np.clip((c + j - m).astype(int), 0, cols - 1)].mean()
    i, j = np.unravel_index(score.argmax(), score.shape)
    clear = float(score.max() / max(np.median(score), 1e-6))
    return (j - m) * res, -(i - m) * res, clear


def measure_lean(rgb, x0, y1, res, grids, footprints) -> dict:
    """Fit `fit_lean` for a site from its footprints and the lidar height grid (`Grids`)."""
    import cv2

    from .twin.data import raster_poly

    edges = roof_edges(rgb)
    rows = []
    for poly in footprints:
        bx0, by0, bx1, by1 = poly.buffer(4).bounds
        r0, c0 = int((grids.y1 - by1) / grids.res), int((bx0 - grids.x0) / grids.res)
        r1, c1 = int((grids.y1 - by0) / grids.res), int((bx1 - grids.x0) / grids.res)
        if min(r0, c0) < 0 or r1 >= grids.ndsm.shape[0] or c1 >= grids.ndsm.shape[1]:
            continue
        tall = np.nan_to_num(grids.ndsm[r0:r1, c0:c1])
        gx0, gy1 = grids.x0 + c0 * grids.res, grids.y1 - r0 * grids.res
        inside = raster_poly(poly.buffer(2.0), gx0, gy1, grids.res, tall.shape) > 0
        if inside.sum() * grids.res ** 2 < 120:
            continue
        h = float(np.percentile(tall[inside], 80))
        if h < 5:
            continue
        roof = ((tall > h - 2.0) & (tall < h + 2.0) & inside).astype(np.uint8)
        roof = cv2.morphologyEx(roof, cv2.MORPH_OPEN, np.ones((7, 7), np.uint8))
        rr, cc = np.nonzero(roof - cv2.erode(roof, np.ones((3, 3), np.uint8)))
        if len(rr) < 60:
            continue
        pts = np.c_[gx0 + (cc + 0.5) * grids.res, gy1 - (rr + 0.5) * grids.res]
        dx, dy, clear = displaced(edges, x0, y1, res, pts, h)
        if clear > 1.5:
            rows.append((h, dx, dy, *pts.mean(axis=0)))
    centre = (x0 + rgb.shape[1] * res / 2, y1 - rgb.shape[0] * res / 2)
    return fit_lean(rows, centre)


def line_up(folder, grids, footprints) -> dict:                  # pragma: no cover - site data
    """Fit the cached photograph onto the lidar again, after the lidar has been moved."""
    from PIL import Image

    folder = Path(folder)
    meta = json.loads((folder / "aerial.json").read_text())
    rgb = np.asarray(Image.open(folder / meta["file"]))[..., :3]
    meta["lean"] = measure_lean(rgb, meta["x0"], meta["y1"], meta["res"], grids, footprints)
    (folder / "aerial.json").write_text(json.dumps(meta, indent=1, ensure_ascii=False))
    return meta


# ------------------------------------------------------------------------------- fetching

class _Range(io.RawIOBase):                                     # pragma: no cover - network
    """A file on a web server, read a block at a time: a tile is 300 MB and a campus is 3."""

    BLOCK = 1 << 20

    def __init__(self, url: str):
        import urllib.request

        self.url, self.at, self.have = url, 0, {}
        with urllib.request.urlopen(urllib.request.Request(url, method="HEAD"), timeout=60) as r:
            self.size = int(r.headers["Content-Length"])

    def readable(self):
        return True

    def seekable(self):
        return True

    def seek(self, to, whence=0):
        self.at = to + (0 if whence == 0 else self.at if whence == 1 else self.size)
        return self.at

    def tell(self):
        return self.at

    def read(self, n=-1):
        import urllib.request

        n = self.size - self.at if n is None or n < 0 else min(n, self.size - self.at)
        out = b""
        while n > 0:
            b = self.at // self.BLOCK
            if b not in self.have:
                lo, hi = b * self.BLOCK, min((b + 1) * self.BLOCK, self.size) - 1
                req = urllib.request.Request(self.url, headers={"Range": f"bytes={lo}-{hi}"})
                with urllib.request.urlopen(req, timeout=120) as r:
                    self.have[b] = r.read()
            piece = self.have[b][self.at % self.BLOCK:][:n]
            out += piece
            self.at += len(piece)
            n -= len(piece)
        return out


def read_window(page, fh, x0: float, y0: float, x1: float, y1: float, place=None):
    """`(array, x0, y1)`: the part of a deflated, tiled GeoTIFF page inside a box. `place` is
    `(metres a pixel, left, top)` for an overview, which carries no position of its own."""
    import zlib

    if place is not None:
        res, left, top = place
    else:
        res = float(page.tags["ModelPixelScaleTag"].value[0])
        _, _, _, left, top, _ = page.tags["ModelTiepointTag"].value
    h, w, bands = page.shape
    n = page.tilewidth
    across = math.ceil(w / n)
    c0, c1 = max(0, round((x0 - left) / res)), min(w, round((x1 - left) / res))
    r0, r1 = max(0, round((top - y1) / res)), min(h, round((top - y0) / res))
    if c1 <= c0 or r1 <= r0:
        return None
    out = np.zeros((r1 - r0, c1 - c0, bands), np.uint8)
    for tr in range(r0 // n, (r1 - 1) // n + 1):
        for tc in range(c0 // n, (c1 - 1) // n + 1):
            i = tr * across + tc
            if not page.databytecounts[i]:
                continue
            fh.seek(page.dataoffsets[i])
            raw = fh.read(page.databytecounts[i])
            if page.compression != 1:
                raw = zlib.decompress(raw)
            tile = np.frombuffer(raw, np.uint8).reshape(n, n, bands)
            if page.predictor == 2:
                tile = np.cumsum(tile, axis=1, dtype=np.uint8)
            a0, a1 = max(tr * n, r0), min((tr + 1) * n, r1)
            b0, b1 = max(tc * n, c0), min((tc + 1) * n, c1)
            out[a0 - r0:a1 - r0, b0 - c0:b1 - c0] = tile[a0 - tr * n:a1 - tr * n,
                                                         b0 - tc * n:b1 - tc * n]
    return out, left + c0 * res, top - r0 * res


def fetch(site, bounds, folder, grids=None, footprints=(), progress=print,
          open_url=None) -> dict:                                # pragma: no cover - network
    """Cut the site out of the tiles `aerial.yaml` names and save it with its fitted lean."""
    import datetime as dt

    import tifffile
    import yaml
    from PIL import Image

    said = yaml.safe_load((site.root / "aerial.yaml").read_text())
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    canvas = None
    for name in said["tiles"]:
        url = f"{said['base'].rstrip('/')}/{name}"
        progress(f"  {name}")
        fh = (open_url or _Range)(url)
        page = tifffile.TiffFile(fh).pages[0]
        got = read_window(page, fh, *bounds)
        if got is None:
            continue
        part, px0, py1 = got
        if canvas is None:
            res = float(page.tags["ModelPixelScaleTag"].value[0])
            cols = round((bounds[2] - bounds[0]) / res)
            rows = round((bounds[3] - bounds[1]) / res)
            canvas = np.zeros((rows, cols, min(page.shape[2], 4)), np.uint8)
            x0, y1 = px0 - round((px0 - bounds[0]) / res) * res, \
                py1 + round((bounds[3] - py1) / res) * res
        r, c = round((y1 - py1) / res), round((px0 - x0) / res)
        h, w = min(part.shape[0], rows - r), min(part.shape[1], cols - c)
        seen = part[:h, :w].any(axis=2)
        canvas[r:r + h, c:c + w][seen] = part[:h, :w, :canvas.shape[2]][seen]
    if canvas is None:
        raise RuntimeError("none of the tiles in aerial.yaml covers the site")
    Image.fromarray(canvas).save(folder / "aerial.png")      # near infrared, if any, in alpha
    lean = None if grids is None else measure_lean(canvas[..., :3], x0, y1, res, grids,
                                                   footprints)
    meta = {"file": "aerial.png", "x0": x0, "y1": y1, "res": res, "lean": lean,
            "date": str(said.get("date")), "source": said.get("source"),
            "url": said.get("url"), "licence": said.get("licence"),
            "credit": said.get("credit"), "retrieved": dt.date.today().isoformat()}
    (folder / "aerial.json").write_text(json.dumps(meta, indent=1, ensure_ascii=False))
    return meta
