"""Grass that stands up, along the edges a rover drives past.

UH's survey says where every lawn is, and the model drew it as a green sheet: from a camera half
a metre off the ground that is a painted floor with a ruled edge. This stands blades on it, on
the surveyed lawn only and only near the routes, as shared patches: strips laid along the lawn's
own border, whose blades lean a little over the path, and patches behind them.

The lawn's place, border and colour are measured. How long the grass is, how wide a blade is and
how thick it grows are not: they are `BLADE_M`, `BLADE_WIDE_M` and the counts below, a marked
guess for a mown lawn, written to `world.json`.
"""

from __future__ import annotations

import functools
import math

import numpy as np

from .assets import Asset, Primitive

BLADE_M = 0.045             # a mown lawn; no photograph here is close enough to measure one
BLADE_WIDE_M = 0.004
TUFT_WIDE_M = 0.12          # one card of blades
STRIP_M = (0.5, 0.30)       # along the border, into the lawn
PATCH_M = 0.5
OVERHANG_M = 0.025          # how far the border's blades lean over the path
SUNK_M = 0.012              # a patch may lie across a fold in the ground
REACH_M = 4.5               # from the route's middle: what a low camera sees as more than colour
FULL_M = 2.8                # patches past this are the thin ones, and fewer the farther out
VARIANTS = 3
# How a lawn differs from itself a few metres on: brighter and duller, drier and yellow, clover
# darker and cooler. Where each patch lies is a marked guess; how far they differ is held to the
# spread of sunlit lawn in UH's photographs (1016_01, 1016_02, 1163_01, 1163_02: patch
# brightness 0.88-1.14 of the median, red over green about 0.05 either side).
PATCH_LIGHT = 0.30                       # either way at the very most, in sRGB
DRY = np.array([1.22, 1.05, 0.85])       # linear light
CLOVER = np.array([0.72, 0.90, 1.05])


def lawn_patches(x, y) -> np.ndarray:
    """(n, 3) multiplier of a lawn's colour, the same for the ground and the blades on it."""
    from .wear import noise2

    x, y = np.asarray(x, float), np.asarray(y, float)
    light = 0.65 * noise2(x / 4.1, y / 4.1, 11) + 0.35 * noise2(x / 1.3, y / 1.3, 12) - 0.5
    dry = np.clip((noise2(x / 2.7, y / 2.7, 13) - 0.6) / 0.25, 0, 1)
    clover = np.clip((noise2(x / 1.6, y / 1.6, 14) - 0.72) / 0.15, 0, 1) * (1 - dry)
    out = (1.0 + 4 * PATCH_LIGHT * light)[..., None] * (1 + dry[..., None] * (DRY - 1))
    return out * (1 + clover[..., None] * (CLOVER - 1))


@functools.cache
def blades_png(seed: int = 5, size: tuple[int, int] = (320, 128)) -> bytes:
    """Blades side by side, darker at the foot where the others shade them. In greys around
    white: the lawn's measured colour is the material's."""
    import io

    from PIL import Image, ImageDraw

    from .leafcards import bleed

    rng = np.random.default_rng(seed)
    w, h = size[0] * 2, size[1] * 2
    img = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    wide = BLADE_WIDE_M / TUFT_WIDE_M * w
    count = int(2.1 * TUFT_WIDE_M / BLADE_WIDE_M)
    for k in rng.permutation(count):
        x = (k + rng.uniform(0.1, 0.9)) / count * (w - 4 * wide) + 2 * wide
        tall, lean = h * rng.uniform(0.5, 0.98), rng.normal(scale=0.16) * h
        light, warm = rng.uniform(0.86, 1.12), rng.uniform(-0.06, 0.06)
        n = 7
        for i in range(n):
            t0, t1 = i / n, (i + 1) / n
            a, b = (np.array([x + lean * t * t, h - tall * t]) for t in (t0, t1))
            wa, wb = (wide / 2 * (1 - t ** 2.2) + 0.6 for t in (t0, t1))
            tone = light * (0.62 + 0.38 * min(1.0, 1.4 * (t0 + t1) / 2)) * 205
            d.polygon([(a[0] - wa, a[1]), (a[0] + wa, a[1]), (b[0] + wb, b[1]), (b[0] - wb, b[1])],
                      fill=(int(min(tone * (1 + warm), 255)), int(min(tone, 255)),
                            int(min(tone * (1 - warm), 255)), 255))
    out = np.asarray(img.resize(size, Image.LANCZOS)).copy()
    out[..., 3] = np.where(out[..., 3] > 100, 255, 0)
    buf = io.BytesIO()
    Image.fromarray(bleed(out), "RGBA").save(buf, "PNG", optimize=True)
    return buf.getvalue()


def _mean_tone() -> float:
    """How bright the blades are where they are seen, their upper part, in linear light, so that
    the material can undo it: a lawn with blades on it is as bright as the lawn beside it."""
    import io

    from PIL import Image

    a = np.asarray(Image.open(io.BytesIO(blades_png())).convert("RGBA"), float) / 255
    a = a[:int(0.65 * len(a))]
    v = a[..., :3][a[..., 3] > 0.5]
    return float((((v + 0.055) / 1.055) ** 2.4).mean())


def patch(kind: str, seed: int, color, tufts: int) -> Asset:
    """One patch of grass on z = 0: a `strip` runs along x from the border at y = 0 into the lawn
    (y > 0); a `full` or `thin` one is a square about the origin."""
    rng = np.random.default_rng(seed * 7919 + len(kind))
    v, f, uv, up = [], [], [], []
    for k in range(tufts):
        if kind == "strip":
            deep = STRIP_M[1] * (k + rng.uniform(0, 1)) / tufts
            at = np.array([rng.uniform(-0.5, 0.5) * STRIP_M[0], deep])
            turn = rng.normal(scale=0.35) if deep < 0.08 else rng.uniform(0, math.pi)
        else:
            at = rng.uniform(-0.5, 0.5, 2) * PATCH_M
            turn = rng.uniform(0, math.pi)
        along = np.array([math.cos(turn), math.sin(turn)]) * TUFT_WIDE_M / 2
        if kind == "strip":                          # nothing past the border but a lean
            low = at[1] - abs(along[1])
            at[1] += max(0.0, 0.006 - low)
            at[0] = np.clip(at[0], -STRIP_M[0] / 2 + abs(along[0]) * 0.8,
                            STRIP_M[0] / 2 - abs(along[0]) * 0.8)
        tall = BLADE_M * rng.uniform(0.75, 1.2)
        out = -OVERHANG_M * rng.uniform(0.3, 1.0) if kind == "strip" and at[1] < 0.05 else \
            rng.normal(scale=0.012)
        i = len(v)
        for sx, top in ((-1, 0), (1, 0), (1, 1), (-1, 1)):
            x, y = at + sx * along
            v.append((x, y + top * out, tall if top else -SUNK_M))
            uv.append(((sx + 1) / 2, float(top)))
            n = np.array([rng.normal(scale=0.12), rng.normal(scale=0.12), 1.0])
            up.append(n / np.linalg.norm(n))
        f += [(i, i + 1, i + 2), (i, i + 2, i + 3)]
    tone = _mean_tone()
    leaf = Primitive(np.array(v), np.array(f, np.int64), np.array(uv),
                     tuple(float(min(c / tone, 1.0)) for c in color), blades_png(), alpha=True,
                     roughness=0.95, normals=np.array(up))
    return Asset(f"turf_{kind}_{seed}", "grass", [leaf], {"archetype": "turf"})


def _runs(line, step: float):
    """`(x, y, heading, length)` of pieces about `step` long along a border, none round a corner."""
    pts = np.asarray(line.coords)[:, :2]
    for a, b in zip(pts[:-1], pts[1:], strict=True):
        far = math.dist(a, b)
        n = max(1, round(far / step))
        if far < 0.12:
            continue
        for k in range(n):
            mid = a + (b - a) * (k + 0.5) / n
            yield mid[0], mid[1], math.atan2(b[1] - a[1], b[0] - a[0]), far / n


def lay(lawns, line, taken=(), reach: float = REACH_M) -> list[tuple]:
    """Where the patches go: `(kind, x, y, heading, stretch)`.

    `lawns` are the surveyed lawn polygons, `line` the routes and `taken` what stands on them.
    Two lawns that share an edge are one lawn: a seam in the survey grows no border."""
    import shapely
    from shapely.geometry import LineString
    from shapely.ops import unary_union

    near = line.buffer(reach)
    whole = unary_union([g.buffer(0.01) for g in lawns if g.intersects(near)])
    if taken:
        whole = whole.difference(unary_union([t for t in taken if t.intersects(near)]))
    # back from the seam's centimetre, and no grass on a sliver between a wall and a path
    whole = whole.buffer(-0.09, join_style="mitre").buffer(0.08, join_style="mitre")
    whole = whole.simplify(0.04)
    out = []
    for poly in getattr(whole, "geoms", [whole]):
        if poly.geom_type != "Polygon" or poly.area < 0.5:
            continue
        shapely.prepare(poly)
        for ring in (poly.exterior, *poly.interiors):
            part = ring.intersection(near)
            for piece in getattr(part, "geoms", [part]):
                if not isinstance(piece, LineString) or piece.length < 0.12:
                    continue
                for x, y, a, long in _runs(piece, STRIP_M[0]):
                    # the lawn is to the left of the piece, or the piece is turned about
                    if not poly.covers(shapely.Point(x - 0.05 * math.sin(a),
                                                     y + 0.05 * math.cos(a))):
                        a += math.pi
                    out.append(("strip", x, y, a, long / STRIP_M[0]))
        inner = poly.buffer(-(STRIP_M[1] + 0.12)).intersection(near)
        if inner.is_empty:
            continue
        x0, y0, x1, y1 = inner.bounds
        gx, gy = np.meshgrid(np.arange(math.floor(x0 / PATCH_M), x1 / PATCH_M) * PATCH_M,
                             np.arange(math.floor(y0 / PATCH_M), y1 / PATCH_M) * PATCH_M)
        gx, gy = gx.ravel(), gy.ravel()
        keep = shapely.contains_xy(inner, gx, gy)
        far = shapely.distance(line, shapely.points(gx[keep], gy[keep]))
        for x, y, d in zip(gx[keep], gy[keep], far, strict=True):
            out_there = (d - FULL_M) / (reach - FULL_M)
            if (int(x * 2) * 73 + int(y * 2) * 151) % 97 / 97 < 0.85 * out_there:
                continue                             # it thins out: no line where it ends
            turn = (int(x * 2) * 7 + int(y * 2) * 13) % 4 * math.pi / 2
            out.append(("full" if d < FULL_M else "thin", float(x), float(y), turn, 1.0))
    return out


def sheet(meshes):
    """`f(x, y) -> (z, dz/dx, dz/dy)` of the ground as it is drawn, NaN where nothing is.

    A lawn is drawn on points metres apart, and between them the lidar's ground is up to 8 cm
    off it: grass stood on the lidar was buried on one side of a rise and floated on the other."""
    import shapely

    tri = np.concatenate([np.concatenate(m.verts)[np.concatenate(m.faces)] for m in meshes])
    a, u, v = tri[:, 0], tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0]
    n = np.cross(u, v)
    flat = np.abs(n[:, 2]) > 1e-6
    a, n = a[flat], n[flat]
    slope = -n[:, :2] / n[:, 2:]
    tree = shapely.STRtree(shapely.polygons(tri[flat][:, :, :2]))

    def at(x, y):
        out = np.full((len(x), 3), np.nan)
        k, t = tree.query(shapely.points(x, y), predicate="intersects")
        p = np.column_stack([x, y])[k]
        z = a[t, 2] + ((p - a[t, :2]) * slope[t]).sum(axis=1)
        order = np.argsort(z)                        # where two overlap, the upper one is seen
        out[k[order]] = np.column_stack([z, slope[t]])[order]
        return out

    return at


def add_turf(scene, lawns, line, color, tint=None, taken=()) -> dict:
    """Stand grass on `lawns` near `line`, on the ground the scene already has. `color` is the
    lawn's own, in linear light, and `tint(x, y)` how each spot differs from it
    (`Aerial.ground_tint`)."""
    ground = [m for (_, cls, _), m in scene.parts.items() if cls == "grass" and m.verts]
    spots = lay(lawns, line, taken) if ground else []
    if spots:
        # a strip's own point is on the border: ask for the ground a little way in
        off = np.array([(-math.sin(a), math.cos(a)) if k == "strip" else (0.0, 0.0)
                        for k, _, _, a, _ in spots]) * 0.05
        at = np.array([s[1:3] for s in spots]) + off
        lies = sheet(ground)(at[:, 0], at[:, 1])
        lies[:, 0] -= (lies[:, 1:] * off).sum(axis=1)
        found = ~np.isnan(lies[:, 0])
        spots, lies = [s for s, ok in zip(spots, found, strict=True) if ok], lies[found]
    if not spots:
        return {"patches": 0}
    made = {(k, s): patch(k, s, color, n) for k, n in (("strip", 72), ("full", 66), ("thin", 28))
            for s in range(VARIANTS)}
    tones = np.ones((len(spots), 3)) if tint is None else \
        np.asarray(tint(np.array([p[1] for p in spots]), np.array([p[2] for p in spots])))
    tones = tones * lawn_patches([p[1] for p in spots], [p[2] for p in spots])
    count = {"strip": 0, "full": 0, "thin": 0}
    for n, ((kind, x, y, a, stretch), tone, (z, *slope)) in enumerate(
            zip(spots, tones, lies, strict=True)):
        asset = made[kind, (n * 5 + int(x)) % VARIANTS]
        scene.place(asset, "turf", round(x, 3), round(y, 3), round(float(z), 3),
                    round(a, 3), (round(stretch, 2), 1.0, 1.0) if kind == "strip" else 1.0)
        scene.instances[-1].tint = [round(float(t), 2) for t in tone]
        scene.instances[-1].slope = tuple(round(float(s), 3) for s in slope)
        count[kind] += 1
    return {"patches": len(spots), **count, "blade_m": BLADE_M, "blade_wide_m": BLADE_WIDE_M,
            "within_m": REACH_M, "guess": "blade length, width and density of a mown lawn"}
