"""Weather on the walls: streaks under roof edges and sills, soil thrown up from the ground.

A wall in one even colour is what gives a drawn building away. How weathered a building is comes
from its photographs (`wear` in its style sheet, 0 to 1); where each streak runs is a guess and is
recorded as one. Rain leaves its dirt where it runs off an edge, so a streak starts at the free top
of a wall (a parapet, a sill) and fades on the way down, and the splash line follows the ground.

It is written as brightness per corner on the wall itself, not as a picture laid over it, so the
browser, Isaac Sim and Unity all carry it, and labels and collisions never see it.
"""

from __future__ import annotations

import numpy as np
from shapely.geometry import Point

from .meshkit import Mesh, Scene

NOT_LOOKED_AT = 0.35        # `wear` of a building nobody has judged from a photograph: a guess
REACH_M = 45.0              # walls farther from the route than this stay plain
HIGH_M = 14.0               # and so does what stands higher over the ground
STEP_M = 0.24               # the width of the narrowest streak; a sixtieth of the distance beyond
RUN_M = np.array([0.1, 0.4, 1.1, 2.6])      # where a wall is cut below its free top
SPLASH_M = np.array([0.12, 0.4])            # and above the ground
STONY = {"plaster", "concrete", "concrete_wall", "boarded", "ribbed", "ribs_wide", "brick",
         "split_block"}
# What a stain takes out of red, green and blue: rain leaves grey-brown on a pale wall.
STREAK = np.array([0.50, 0.53, 0.58])
SOIL = np.array([0.34, 0.42, 0.55])


def noise(x, seed: float = 0.0) -> np.ndarray:
    """Smooth random numbers from 0 to 1, one hill or hollow per unit of `x`."""
    x = np.asarray(x, dtype=float)
    i = np.floor(x)
    t = x - i
    t = t * t * (3 - 2 * t)

    def at(k):
        return np.modf(np.abs(np.sin(k * 127.1 + seed * 311.7) * 43758.5453))[0]

    return at(i) * (1 - t) + at(i + 1) * t


def noise2(x, y, seed: float = 0.0) -> np.ndarray:
    """The same over a surface."""
    y = np.asarray(y, dtype=float)
    j = np.floor(y)
    t = y - j
    t = t * t * (3 - 2 * t)
    return noise(x + j * 57.31, seed) * (1 - t) + noise(x + (j + 1) * 57.31, seed) * t


def stain(s, below, above, z, amount: float, seed: float) -> np.ndarray:
    """(n, 3) brightness at `s` along a wall, `below` its free top and `above` the ground."""
    thick = 0.65 * noise(s / 0.55, seed) + 0.35 * noise(s / 0.27, seed + 1)
    runs = np.clip((thick - 0.45) / 0.35, 0.0, 1.0)
    runs *= np.clip(noise(s / 6.0, seed + 2) * 1.6, 0.2, 1.0)
    long = 0.4 + 2.8 * noise(s / 0.7, seed + 3) ** 2
    streak = runs * np.exp(-below / long) + 0.35 * np.exp(-below / 0.10)
    splash = np.exp(-np.maximum(above, 0) / (0.12 + 0.25 * noise(s / 0.9, seed + 4))) \
        + 0.35 * np.exp(-np.maximum(above, 0) / 0.8) * noise(s / 1.7, seed + 5)
    patch = noise2(s / 2.3, z / 1.3, seed + 6) - 0.5
    out = 1.0 - amount * (np.clip(streak, 0, 1)[:, None] * STREAK
                          + np.clip(splash, 0, 1)[:, None] * SOIL)
    return np.clip(out * (1.0 + 0.16 * amount * patch)[:, None], 0.25, 1.1)


def _upright(v) -> tuple | None:
    """`(p, q, z0, z1)` when four corners are a wall as `Mesh.wall` draws it."""
    if len(v) != 4 or np.abs(v[0, :2] - v[3, :2]).max() > 1e-6 \
            or np.abs(v[1, :2] - v[2, :2]).max() > 1e-6 or abs(v[0, 2] - v[1, 2]) > 1e-6 \
            or abs(v[2, 2] - v[3, 2]) > 1e-6 or v[3, 2] - v[0, 2] < 0.12:
        return None
    return (v[0, :2], v[1, :2], v[0, 2], v[3, 2]) if np.hypot(*(v[1, :2] - v[0, :2])) > 0.15 \
        else None


def _free_tops(rects: list, s: np.ndarray, i: int) -> np.ndarray:
    """How high the wall goes on over piece `i` at each `s`, up to an edge or an opening."""
    top = np.full(len(s), rects[i][3])
    for _ in range(12):
        moved = False
        for s0, s1, z0, z1 in rects:
            on = (np.abs(top - z0) < 0.04) & (s >= s0 - 0.01) & (s <= s1 + 0.01) & (z1 > z0)
            if on.any():
                top[on] = z1
                moved = True
        if not moved:
            break
    return top


def weather(scene: Scene, ground_z, wear: dict, line=None, reach: float = REACH_M) -> dict:
    """Stain the walls of every building within `reach` of `line` (all of them without one).

    `wear`: building id -> what its photographs show, None where nobody looked."""
    walls: dict[tuple, list] = {}           # a wall's plane -> its pieces, from every material
    found: dict[tuple, dict] = {}           # part -> chunk number -> (plane, piece number)
    for key, mesh in scene.parts.items():
        group, cls, name = key
        if cls != "building" or scene.materials[name].get("texture") not in STONY \
                or not group.startswith("buildings/"):
            continue
        for k, v in enumerate(mesh.verts):
            flat = _upright(np.asarray(v))
            if flat is None:
                continue
            p, q, z0, z1 = flat
            mid = (p + q) / 2
            if line is not None and line.distance(Point(mid)) > reach:
                continue
            u = (q - p) / np.hypot(*(q - p))
            plane = (group, round(float(np.arctan2(u[1], u[0])), 2),
                     round(float(u[0] * mid[1] - u[1] * mid[0]) / 0.06))
            pieces = walls.setdefault(plane, [])
            found.setdefault(key, {})[k] = (plane, len(pieces), u)
            pieces.append((float(p @ u), float(q @ u), float(z0), float(z1)))
    area, judged = 0.0, set()
    for key, mine in found.items():
        group = key[0]
        said = wear.get(group.split("/", 1)[1])
        amount = NOT_LOOKED_AT if said is None else float(said)
        if amount <= 0:
            continue
        seed = float(sum(map(ord, group)) % 97)
        old, new = scene.parts[key], Mesh()
        start = 0
        for k, (v, f) in enumerate(zip(old.verts, old.faces, strict=True)):
            own, had = np.asarray(f) - start, None if old.shades is None else old.shades[k]
            start += len(v)
            if k not in mine:
                new.add(v, own, had)
                continue
            plane, i, _ = mine[k]
            v = np.asarray(v)
            s0, s1, z0, z1 = walls[plane][i]
            low = float(np.min(ground_z(v[:2, 0], v[:2, 1])))
            if z0 - low > HIGH_M:
                new.add(v, own, had)
                continue
            far = 0.0 if line is None else line.distance(Point((v[0, :2] + v[1, :2]) / 2))
            s = np.linspace(s0, s1, max(2, int(np.ceil((s1 - s0) / max(STEP_M, far / 60))) + 1))
            top = _free_tops(walls[plane], s, i)
            rows = np.r_[(np.unique(top.round(1))[:, None] - RUN_M).ravel(), low + SPLASH_M]
            z = np.unique(np.r_[z0, z1, rows[(rows > z0 + 0.04) & (rows < z1 - 0.04)]].round(2))
            t = (s - s0) / (s1 - s0)
            xy = v[0, :2] + t[:, None] * (v[1, :2] - v[0, :2])
            base = np.asarray(ground_z(xy[:, 0], xy[:, 1]))
            n, m = len(s), len(z)
            S, Z = np.tile(s, m), np.repeat(z, n)
            shade = stain(S, np.tile(top, m) - Z, Z - np.tile(base, m), Z, amount, seed)
            a = (np.arange(m - 1)[:, None] * n + np.arange(n - 1)).ravel()
            new.add(np.c_[np.tile(xy, (m, 1)), Z],
                    np.r_[np.c_[a, a + 1, a + n + 1], np.c_[a, a + n + 1, a + n]], shade)
            area += (s1 - s0) * (z1 - z0)
            judged.add((group, said is not None))
        scene.parts[key] = new
    return {"wall_m2": round(area), "buildings": len({g for g, _ in judged}),
            "wear_read_off_photographs": len({g for g, y in judged if y}),
            "guess": "where each streak and stain is; how much, on buildings with no `wear`"}
