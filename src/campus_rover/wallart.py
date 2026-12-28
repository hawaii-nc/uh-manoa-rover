"""The things on walls and floors that give a place its colour: more kinds of part for a sheet's
`fronts` (see `fronts.py`), each read off a photograph.

    - {kind: mural, s: [0.2, 2.6], z: [0.4, 3.6], colors: ['#c8763a', '#e8dcc0'], cells: 80}
    - {kind: stained, z: [2.95, 12.9], bay_m: 0.55, rows: 14, colors: [...], frame: '#dfe0dc'}
    - {kind: relief, s: [1, 3], z: [3, 8], count: 10, wide_m: 0.45, out_m: 0.2, color: '#1c1c1e'}
    - {kind: boards, s: [0, 7], z: [0.9, 2.5], count: 3, colors: [...], frame: '#e8e8e4'}
    - {kind: strips, s: [0, 3.3], z: [0, 0], out_m: 12, count: 3, wide_m: 0.18, every_m: 0.45,
       color: '#2c2c2e'}

A `mural` is soft patches in the main colours a photograph shows and never the artwork's design:
a jittered grid, each cell taking the colour of the nearest of a few scattered seeds. `stained`
is long shards of glass between thin dark leading, under the bars of its panes. `relief` is
angular pieces, each two bars meeting at an angle, standing off the wall. `boards` are framed
picture panels, each a few plain patches. `strips` is paint on the ground: dark bars in `count`
columns across `s`, out to `out_m` from the wall, one every `every_m`, each `wide_m` deep.

Flat work lies `LIFT_M` off the wall (a `mural`, `stained` or `boards` takes `out_m` to move it).
The places of the pieces are seeded from the wall and the part, so that a build repeats.
"""

from __future__ import annotations

import math
import zlib

import numpy as np

KINDS = {"mural", "stained", "relief", "boards", "strips"}
OPTIONS = {"colors", "cells"}
LIFT_M = 0.025
MAX_COLORS = 12
MAX_CELLS = 400          # two triangles each


def check(p: dict) -> str | None:
    kind, colors = p["kind"], p.get("colors")
    if kind in ("mural", "stained", "boards") and not (colors and len(colors) <= MAX_COLORS):
        return f"a {kind} needs colors, at most {MAX_COLORS}"
    if p.get("cells", 1) > MAX_CELLS:
        return f"a mural has at most {MAX_CELLS} cells"
    if kind in ("relief", "strips") and "out_m" not in p:
        return f"a {kind} needs out_m"
    if p.get("count", 1) > {"relief": 16, "boards": 8, "strips": 4}.get(kind, 16):
        return f"too many of a {kind}"
    if kind == "strips" and not 0 < p.get("wide_m", 0.18) < p.get("every_m", 0.45):
        return "strips: wide_m is less than every_m"
    return None


def _random(w, p: dict) -> np.random.Generator:
    key = f"{w.a}{w.b}{p['kind']}{p.get('s')}{p['z']}"
    return np.random.default_rng(zlib.crc32(key.encode()))


def _flat(w, mesh, corners, out: float) -> None:
    """A piece of wall given as (station, height) corners, anticlockwise seen from outside."""
    pts = [w.at(s, z, out) for s, z in corners]
    if len(pts) == 4:
        mesh.quad(*pts)
    else:
        mesh.add(pts, [[0, 1, 2]])


def _lattice(rng, s0, s1, z0, z1, nx: int, nz: int, jitter: float = 0.35) -> np.ndarray:
    """A grid of corners over the rectangle, the inner ones moved about."""
    g = np.stack(np.meshgrid(np.linspace(s0, s1, nx + 1), np.linspace(z0, z1, nz + 1)), axis=-1)
    move = rng.uniform(-jitter, jitter, g.shape) * [(s1 - s0) / nx, (z1 - z0) / nz]
    move[:, [0, -1], 0] = 0.0
    move[[0, -1], :, 1] = 0.0
    return g + move


def _cell(g, i, k):
    return [g[k, i], g[k, i + 1], g[k + 1, i + 1], g[k + 1, i]]


def _mural(w, p: dict, s0, s1, z0, z1) -> None:
    rng, colors = _random(w, p), p["colors"]
    cells = p.get("cells", 100)
    nx = max(2, round(math.sqrt(cells * (s1 - s0) / (z1 - z0))))
    nz = max(2, cells // nx)
    g = _lattice(rng, s0, s1, z0, z1, nx, nz)
    n = max(len(colors), nx * nz // 7)      # patches of about seven cells
    seeds = rng.uniform((s0, z0), (s1, z1), (n, 2))
    turn = np.r_[np.arange(len(colors)), rng.integers(len(colors), size=n - len(colors))]
    meshes = [w.mesh("mural", c, roughness=0.85) for c in colors]
    out = p.get("out_m", LIFT_M)
    for k in range(nz):
        for i in range(nx):
            c = _cell(g, i, k)
            near = int(np.argmin(((seeds - np.mean(c, axis=0)) ** 2).sum(axis=1)))
            _flat(w, meshes[turn[near]], c, out)


def _stained(w, p: dict, colors: dict, s0, s1, z0, z1) -> int:
    rng, out = _random(w, p), p.get("out_m", LIFT_M)
    panes = [w.mesh("stained", c, "window", roughness=0.2, metallic=0.1) for c in p["colors"]]
    lead = w.mesh("lead", "#1b1d22", "window", roughness=0.6)
    n = max(1, round((s1 - s0) / p.get("bay_m", 0.55)))
    rows = int(p.get("rows", 8))
    nx, nz = min(n + 2, 12), min(max(2, rows // 2), 6)
    g = _lattice(rng, s0, s1, z0, z1, nx, nz, 0.45)
    for k in range(nz):
        for i in range(nx):
            a, b, c, d = _cell(g, i, k)
            first, other = rng.integers(len(panes), size=2)
            turn = rng.random() < 0.5              # which way the cell is cut in two
            for tri, m in zip(([a, b, c], [a, c, d]) if turn else ([a, b, d], [b, c, d]),
                              (first, other), strict=True):
                _flat(w, panes[m], tri, out)
            for lo, hi in ((a, d), (a, c) if turn else (b, d)):     # leading along the slants
                t = 0.012
                _flat(w, lead, [(lo[0] - t, lo[1]), (lo[0] + t, lo[1]),
                                (hi[0] + t, hi[1]), (hi[0] - t, hi[1])], out + 0.004)
    frame = w.mesh("frame", p.get("frame", colors["frame"]), "window", roughness=0.5,
                   metallic=0.2)
    for s in np.linspace(s0, s1, n + 1):
        _flat(w, frame, [(s - 0.03, z0), (s + 0.03, z0), (s + 0.03, z1), (s - 0.03, z1)],
              out + 0.02)
    for z in np.linspace(z0, z1, rows + 1):
        _flat(w, frame, [(s0, z - 0.02), (s1, z - 0.02), (s1, z + 0.02), (s0, z + 0.02)],
              out + 0.022)
    return n


def _relief(w, p: dict, s0, s1, z0, z1) -> None:
    rng, count = _random(w, p), int(p.get("count", 10))
    skin = w.mesh("relief", p.get("color", "#1c1c1e"), roughness=0.45, metallic=0.6)
    size, out = p.get("wide_m", 0.4), p["out_m"]
    rows = math.ceil(count / 2)
    for i in range(count):                       # two loose columns, staggered
        s = s0 + (s1 - s0) * (0.25 + 0.5 * (i % 2)) + rng.uniform(-0.12, 0.12) * (s1 - s0)
        z = z0 + (z1 - z0) * (i // 2 + 0.3 + 0.4 * (i % 2) + rng.uniform(-0.15, 0.15)) / rows
        lean = rng.uniform(-0.5, 0.5)
        tip = w.at(s - size / 2, z, out)         # the point of a "<" stands furthest out
        for up in (1, -1):
            angle = lean + up * rng.uniform(0.35, 0.65)
            end = (s - size / 2 + size * math.cos(angle), z + size * math.sin(angle))
            t = 0.07
            back = [w.at(end[0], end[1], LIFT_M), w.at(end[0], end[1] + t, LIFT_M)]
            front = [tip, (tip[0], tip[1], tip[2] + t)]
            face = [front[0], back[0], back[1], front[1]]
            skin.quad(*face)
            skin.quad(*face[::-1])


def _boards(w, p: dict, s0, s1, z0, z1) -> None:
    rng, colors, count = _random(w, p), p["colors"], int(p.get("count", 3))
    frame = w.mesh("board_frame", p.get("frame", "#e8e8e4"), roughness=0.6)
    meshes = [w.mesh("board", c, roughness=0.7) for c in colors]
    out = p.get("out_m", LIFT_M)
    step = (s1 - s0) / count
    wide = p.get("wide_m", 0.82 * step)
    for n in range(count):
        a = s0 + step * (n + 0.5) - wide / 2
        b = a + wide
        _flat(w, frame, [(a, z0), (b, z0), (b, z1), (a, z1)], out)
        m = min(0.06, wide / 12)
        g = _lattice(rng, a + m, b - m, z0 + m, z1 - m, 2, 3, 0.3)
        for k in range(3):                       # bands, top to bottom as the colours are listed
            for i in range(2):
                pick = (2 - k + int(rng.random() < 0.25)) % len(meshes)
                _flat(w, meshes[pick], _cell(g, i, k), out + 0.005)


def _strips(w, p: dict, s0, s1, ground_z) -> None:
    paint = w.mesh("floor_strip", p.get("color", "#2c2c2e"), "walkway", roughness=0.8)
    count, deep, every = int(p.get("count", 3)), p.get("wide_m", 0.18), p.get("every_m", 0.45)
    col = (s1 - s0) / count
    gap = min(0.14, col / 6)

    def at(s, o):
        x, y, _ = w.at(s, 0, o)
        g = float(ground_z(x, y))
        g = g if math.isfinite(g) else w.base
        if 0.0 < w.base - g < 0.2:           # under the building, its floor lies at its grade
            g = w.base
        return (x, y, g + 0.03)

    for k in range(int((p["out_m"] - deep) / every) + 1):
        o = 0.1 + k * every
        for i in range(count):
            a, b = s0 + i * col + gap / 2, s0 + (i + 1) * col - gap / 2
            paint.quad(at(a, o), at(a, o + deep), at(b, o + deep), at(b, o))


def draw(w, p: dict, colors: dict, ground_z) -> int:
    """One part onto wall `w`. Returns the panes it made, for the window count."""
    kind = p["kind"]
    s0, s1 = p.get("s", (0.0, w.length))
    z0, z1 = p["z"]
    if kind == "mural":
        _mural(w, p, s0, s1, z0, z1)
    elif kind == "stained":
        return _stained(w, p, colors, s0, s1, z0, z1)
    elif kind == "relief":
        _relief(w, p, s0, s1, z0, z1)
    elif kind == "boards":
        _boards(w, p, s0, s1, z0, z1)
    else:
        _strips(w, p, s0, s1, ground_z)
    return 0
