"""Light that has bounced, worked out once for the browser.

Isaac Sim follows light from wall to ground to wall as it draws. A browser cannot: it lights every
shaded spot by the same open sky, so an arcade, the foot of a sunlit wall and the ground under a
monkeypod all come out alike. Here rays are cast from points on a grid along the routes, and each
point keeps two things: how much of the sky it sees and from which side, and how much sunlight the
surfaces round it throw back, in their own colours. The page looks both up for every pixel.

The colours are the model's own. What is approximate: a crown is a dome that lets a set share of
light through, light is followed for four bounces, and the points stand 2.5 m apart.
"""

from __future__ import annotations

import math
from pathlib import Path

import numpy as np

STEP_M = 2.5
REACH_M = 38.0                      # points stand this far to either side of the routes
LOW_M, HIGH_M, LAYERS = 0.3, 15.0, 9        # heights over the ground, closer together near it
RAYS = 128
HOURS = (9.33, 12.0, 15.5)          # Honolulu time; the page takes the nearest to the one it shows
BOUNCE_MAX = 0.5                    # of the sun's light: what a full byte stands for
CROWN_LETS_THROUGH = 0.22
LEAF = np.array([0.055, 0.075, 0.042])
GLASS = 0.05


def sun_direction(hour: float, day: int = 80) -> np.ndarray:
    """Towards the sun over Honolulu, x east, y north, z up: the page's own formula
    (`sunDirection` in explorer.html), at the equinox."""
    lat = math.radians(21.3)
    decl = math.radians(23.44) * math.sin(2 * math.pi * (284 + day) / 365)
    b = 2 * math.pi * (day - 81) / 364
    eot = 9.87 * math.sin(2 * b) - 7.53 * math.cos(b) - 1.5 * math.sin(b)
    turn = math.radians((hour + (-157.8 + 150) / 15 + eot / 60 - 12) * 15)
    up = math.asin(math.sin(lat) * math.sin(decl)
                   + math.cos(lat) * math.cos(decl) * math.cos(turn))
    az = math.atan2(math.sin(turn), math.cos(turn) * math.sin(lat)
                    - math.tan(decl) * math.cos(lat)) + math.pi
    return np.array([math.sin(az) * math.cos(up), math.cos(az) * math.cos(up), math.sin(up)])


def heights() -> np.ndarray:
    return LOW_M + (HIGH_M - LOW_M) * (np.arange(LAYERS) / (LAYERS - 1)) ** 2


def surfaces(scene, line, reach: float) -> tuple[np.ndarray, np.ndarray]:
    """`(triangles, colours)` of everything solid within `reach` of the routes, about the
    scene's origin."""
    import shapely

    near = line.buffer(reach).simplify(2.0)
    shapely.prepare(near)
    tris, tones = [], []
    for (_, cls, name), mesh in scene.parts.items():
        look = scene.materials[name]
        if cls == "background" or look.get("opacity", 1.0) < 0.5 or not mesh.verts:
            continue
        v, f = mesh.arrays()
        t = v[f]
        mid = t.mean(axis=1)
        t = t[shapely.contains_xy(near, mid[:, 0], mid[:, 1])]
        if not len(t):
            continue
        own = np.full(3, 0.3) if look.get("photo") else np.asarray(look["color"][:3], float)
        if cls == "window":
            own = np.full(3, GLASS)
        tris.append(t - np.asarray(scene.origin))
        tones.append(np.tile(np.clip(own, 0.03, 0.8), (len(t), 1)))
    return np.concatenate(tris).astype(np.float32), np.concatenate(tones).astype(np.float32)


def domes(scene, line, reach: float) -> np.ndarray:
    """Every crown near the routes as a flattened dome, `(n, 3, 3)` about the origin."""
    from shapely.geometry import Point

    from .meshkit import _icosphere

    ball, faces = _icosphere(1)
    out = [np.zeros((0, 3, 3))]
    for p in scene.placements:
        r, h = p.get("crown_radius_m"), p.get("height_m")
        if p["kind"] != "tree" or not r or not h or line.distance(Point(p["xyz"][:2])) > reach + r:
            continue
        half = min(0.3 * h, r)
        at = np.array(p["xyz"]) - np.asarray(scene.origin) + (0, 0, h - half)
        out.append((ball * (r, r, half) + at)[faces])
    return np.concatenate(out).astype(np.float32)


class Rays:
    """Solid surfaces and crowns, asked together."""

    def __init__(self, tris, tones, crowns):
        from embreex.mesh_construction import TriangleMesh
        from embreex.rtcore_scene import EmbreeScene

        self.solid, self.leafy = EmbreeScene(), EmbreeScene()
        TriangleMesh(self.solid, tris)
        self.crowns = len(crowns) > 0
        if self.crowns:
            TriangleMesh(self.leafy, crowns)
        n = np.cross(tris[:, 1] - tris[:, 0], tris[:, 2] - tris[:, 0])
        self.normal = n / (np.linalg.norm(n, axis=1, keepdims=True) + 1e-12)
        self.tone = tones

    def cast(self, o, d):
        """`(triangle or -1, distance, share of light the crowns in between let through)`."""
        hit = self.solid.run(o, d, query="INTERSECT", output=1)
        prim, far = hit["primID"].astype(np.int64), hit["tfar"]
        through = np.ones(len(o), np.float32)
        if self.crowns:
            leaf = self.leafy.run(o, d, query="INTERSECT", output=1)
            through[(leaf["primID"] != -1) & (leaf["tfar"] < far)] = CROWN_LETS_THROUGH
        return prim, far, through


def _directions(n: int) -> np.ndarray:
    k = np.arange(n) + 0.5
    z = 1 - 2 * k / n
    a = math.pi * (1 + 5 ** 0.5) * k
    r = np.sqrt(1 - z * z)
    return np.c_[r * np.cos(a), r * np.sin(a), z]


def gather(rays: Rays, points, suns, before=None, n_rays: int = RAYS, seed: int = 1):
    """What reaches each of `points`: `(sky (n, 4), bounce (suns, n, 6), inside (n,))`.

    `sky` is the mean of what is seen of an even sky of 1 over all directions, then the same
    weighted by each direction: light falling on a face with normal `m` is then
    `sky[0] + 2 * sky[1:] @ m`, 1 on open ground. `bounce` is red, green, blue and the
    direction of their mean, of sunlight of 1. `before(p, normal)` gives the sky and the
    bounce already found, for the next bounce. `inside`: the share of rays that met a surface
    from behind, which is what being shut in a wall or a floor looks like, and 1 where not one
    ray gets out: a closed room, whose dark would show through its wall as a smudge outside."""
    rng = np.random.default_rng(seed)
    base = _directions(n_rays)
    sky = np.zeros((len(points), 4))
    bounce = np.zeros((len(suns), len(points), 6))
    inside = np.zeros(len(points))
    block = max(1, 1_500_000 // n_rays)
    for i in range(0, len(points), block):
        own = points[i:i + block]
        n = len(own)
        a = rng.uniform(0, 2 * math.pi, n)
        c, s = np.cos(a)[:, None], np.sin(a)[:, None]
        d = np.stack([base[:, 0] * c - base[:, 1] * s, base[:, 0] * s + base[:, 1] * c,
                      np.broadcast_to(base[:, 2], (n, n_rays))], axis=-1).reshape(-1, 3)
        d = d.astype(np.float32)
        o = np.repeat(own, n_rays, axis=0).astype(np.float32)
        prim, far, through = rays.cast(o, d)
        met = prim >= 0
        seen = np.where(met | (d[:, 2] <= 0), 0.0, through)
        normal, tone = rays.normal[prim[met]], rays.tone[prim[met]]
        behind = (normal * d[met]).sum(axis=1) > 0
        face = np.where(behind[:, None], -normal, normal)
        p = o[met] + d[met] * far[met, None] + face * 0.03
        back = np.zeros(len(d))
        back[met] = behind
        inside[i:i + n] = np.where(met.reshape(n, -1).all(axis=1), 1.0,
                                   back.reshape(n, -1).mean(axis=1))
        old_sky = old_bounce = None
        if before is not None:
            old_sky, old_bounce = before(p, face)
            seen[met] = tone.mean(axis=1) * old_sky * through[met]

        def keep(light, d=d, n=n):
            w = light.reshape(n, n_rays)
            return np.c_[w.mean(axis=1),
                         (w[..., None] * d.reshape(n, n_rays, 3)).mean(axis=1)]

        sky[i:i + n] = keep(seen)
        for k, sun in enumerate(suns):
            lit = np.zeros((len(d), 3))
            lit[~met & (d[:, 2] <= 0)] = 0.2 * sun[2]           # past the model's edge
            cos = face @ sun
            on = np.flatnonzero(cos > 0)
            block_, _, thin = rays.cast(p[on].astype(np.float32),
                                        np.tile(sun.astype(np.float32), (len(on), 1)))
            light = np.zeros((len(p), 3))
            light[on] = (cos[on] * thin * (block_ < 0))[:, None]
            if old_bounce is not None:
                light += old_bounce[k]
            lit[met] = tone * light
            lit = lit * through[:, None] + (1 - through[:, None]) * LEAF * 0.5
            parts = [keep(lit[:, c]) for c in range(3)]
            bounce[k, i:i + n, :3] = np.stack([q[:, 0] for q in parts], axis=1)
            bounce[k, i:i + n, 3:] = np.mean([q[:, 1:] for q in parts], axis=0)
    return sky, bounce, inside


def walled_off(rays: Rays, points, at, shape, light, good) -> np.ndarray:
    """Points in a room beside the open: much darker than one next to them, and none that is
    brighter in sight. A room with a gap somewhere is not shut in by `inside`, and its dark lay
    on the wall outside as a smudge, because the page mixes the points either side of a wall.
    The back of a covered walk is dark as well, but it sees the light it gets."""
    index = np.full(shape, -1)
    index[at] = np.arange(len(points))
    layer, j, i = at
    beside, seen = np.zeros(len(points), bool), np.zeros(len(points), bool)
    for dj in (-1, 0, 1):
        for di in (-1, 0, 1):
            b, a = j + dj, i + di
            ok = (b >= 0) & (b < shape[1]) & (a >= 0) & (a < shape[2]) & ((dj, di) != (0, 0))
            other = np.where(ok, index[layer, np.where(ok, b, 0), np.where(ok, a, 0)], -1)
            ok &= (other >= 0) & good[other]
            beside |= ok & (light[other] > 2 * light + 0.04)
            at_all = np.flatnonzero(ok & ~seen & (light[other] > 1.15 * light + 0.04))
            if not len(at_all):
                continue
            way = points[other[at_all]] - points[at_all]
            far = np.linalg.norm(way, axis=1)
            prim, hit, _ = rays.cast(points[at_all].astype(np.float32),
                                     (way / far[:, None]).astype(np.float32))
            seen[at_all] = (prim < 0) | (hit > far - 0.05)
    return beside & ~seen


def _fill(values, good):
    """Points shut in a wall take the mean of the nearest good ones round them."""
    from scipy import ndimage

    kernel = np.ones((3, 3, 3))
    good = good.copy()
    for _ in range(6):
        if good.all():
            break
        weight = ndimage.convolve(good.astype(float), kernel, mode="constant")
        new = ~good & (weight > 0)
        for c in range(values.shape[-1]):
            total = ndimage.convolve(values[..., c] * good, kernel, mode="constant")
            values[..., c][new] = total[new] / weight[new]
        good |= new
    return values


def bake(scene, line, ground_z, hours=HOURS, step: float = STEP_M, reach: float = REACH_M,
         n_rays: int = RAYS) -> tuple[dict, bytes]:
    """The light along `line`: what the page needs to know, and the numbers themselves."""
    import shapely

    ox, oy, oz = scene.origin
    x0, y0, x1, y1 = line.buffer(reach).bounds
    xs, ys = np.arange(x0, x1 + step, step), np.arange(y1, y0 - step, -step)    # north first
    gx, gy = np.meshgrid(xs, ys)
    away = shapely.distance(shapely.points(gx.ravel(), gy.ravel()), line).reshape(gx.shape)
    ground = np.asarray(ground_z(gx.ravel(), gy.ravel())).reshape(gx.shape) - oz
    ground = np.where(np.isfinite(ground), ground, 0.0)
    high = heights()
    use = away <= reach
    j, i = np.nonzero(use)
    points = np.concatenate([np.c_[gx[j, i] - ox, gy[j, i] - oy, ground[j, i] + h] for h in high])
    layer = np.repeat(np.arange(LAYERS), len(j))
    at = (layer, np.tile(j, LAYERS), np.tile(i, LAYERS))
    suns = [sun_direction(h) for h in hours]
    rays = Rays(*surfaces(scene, line, reach + 60), domes(scene, line, reach + 30))
    shape = (LAYERS, len(ys), len(xs))

    def grids(sky, bounce, inside):
        good = np.zeros(shape, bool)
        fine = inside < 0.2
        good[at] = fine & ~walled_off(rays, points, at, shape, sky[:, 0], fine)
        out = []
        for values in (sky, *bounce):
            g = np.zeros((*shape, values.shape[1]))
            g[at] = values
            out.append(_fill(g, good))
        return out, good

    (sky, *bounce), good = grids(*gather(rays, points, suns, n_rays=n_rays // 2))

    def before(p, normal):
        q = p + normal * 0.6
        a = np.clip(np.rint((q[:, 0] + ox - xs[0]) / step), 0, len(xs) - 1).astype(int)
        b = np.clip(np.rint((ys[0] - q[:, 1] - oy) / step), 0, len(ys) - 1).astype(int)
        over = np.clip((q[:, 2] - ground[b, a] - LOW_M) / (HIGH_M - LOW_M), 0, 1)
        k = np.rint(np.sqrt(over) * (LAYERS - 1)).astype(int)

        def on(g):
            v = g[k, b, a]
            side = 2 * (v[:, -3:] * normal).sum(axis=1)
            return np.maximum(v[:, :-3] + side[:, None], 0)

        return on(sky)[:, 0], [on(g) for g in bounce]

    for k in range(3):          # each round sees by the light of the one before; the last counts
        (sky, *bounce), good = grids(*gather(rays, points, suns, before,
                                             n_rays if k == 2 else n_rays // 2, seed=k + 2))

    def byte(v):
        return np.clip(np.rint(v * 255), 0, 255).astype(np.uint8)

    low, span = float(ground.min()), max(float(np.ptp(ground)), 1e-3)
    weight = np.clip((reach - away) / 6.0, 0, 1)
    blobs = [np.rint((ground - low) / span * 65535).astype("<u2").tobytes(), byte(weight).tobytes(),
             byte(np.concatenate([sky[..., :1], sky[..., 1:2] + 0.5, sky[..., 3:4] + 0.5,
                                  0.5 - sky[..., 2:3]], axis=-1)).tobytes()]
    for g in bounce:
        mean = np.maximum(g[..., :3].mean(axis=-1), 1e-4)
        blobs.append(byte(np.concatenate(
            [np.sqrt(np.clip(g[..., :3], 0, None) / BOUNCE_MAX),
             np.clip(g[..., 5] / mean, -0.5, 0.5)[..., None] + 0.5], axis=-1)).tobytes())
    meta = {"nx": len(xs), "nz": len(ys), "ny": LAYERS, "step": step,
            "x0": round(float(xs[0] - ox), 3), "z0": round(float(oy - ys[0]), 3),
            "low": LOW_M, "high": HIGH_M, "ground": [low, span], "hours": list(hours),
            "bounce_max": BOUNCE_MAX, "points": len(points),
            "shut_in": int((~good[at]).sum()), "rays": n_rays}
    return meta, b"".join(blobs)


def write(world, line, out: Path, **kw) -> dict | None:
    """Bake into `out`; None where the ray caster (`pip install embreex`) is not installed."""
    try:
        import embreex  # noqa: F401
    except ImportError:
        return None
    meta, data = bake(world.scene, line, world.rasters.ground_z, **kw)
    out.write_bytes(data)
    return {"file": out.name, **meta}
