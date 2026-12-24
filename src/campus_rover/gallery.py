"""Open galleries as photographs show them, and walls faced in something else.

A plan draws a gallery's edge, its columns and the doors onto it. It does not draw what hangs
over it or what the wall behind is made of. A style sheet says that, read off a photograph:

    cantilevers: {deep_m: 0.9, tip_m: 0.3}    # a tapered beam from each column at the wall out
                                              # to the gallery's edge, under the floor above
    clerestory: {z: [2.25, 2.8]}              # a strip of windows over the doors, from column
      cooler: {share: 0.4, color: '#c9cbca'}  # to column; maybe an air conditioner in it
    rail_faces: {n: bars, s: bars}            # another rail than `railing` on these sides
    clad:                                     # part of a wall faced in another material
    - levels: [3]
      box: [E, N, E, N]                       # the walls whose middle is in this box
      faces: [n, e]                           # only those that look this way (left out: all)
      color: '#54565b'
      texture: plaster                        # or rock_wall, boarded, brick, concrete_wall
      blank: [n]                              # sides without the windows the plan draws
      ribs: {every_m: 1.25, wide_m: 0.1, color: '#c9c9c4'}

Where each beam and each strip goes is the plan's: a beam stands at a drawn column, a strip runs
between two of them. A wall with no row of columns gets neither.
"""

from __future__ import annotations

import math

import numpy as np
from shapely.geometry import LineString, Point

from . import castframe, glazing
from .meshkit import stable_seed, wall_normal

TEXTURES = {"plaster", "boarded", "ribs_wide", "rock_wall", "brick", "concrete_wall", "ribbed",
            "split_block"}
BAY_M = 9.0                  # two columns further apart than this are not one bay
SLAB_M, FASCIA_M = 0.40, 0.55  # the edges `drawnbuild` gives a floor and a roof
REACH_M = 4.5                # a gallery wider than this is not carried by a beam off the wall
GUESS = "which bays of the window strip have an air conditioner"


def check(style) -> str | None:
    """What is wrong with a sheet's gallery entries, or None."""
    c = style.cantilevers
    if c is not None and (set(c) != {"deep_m", "tip_m"} or not 0 < c["tip_m"] <= c["deep_m"] < 2):
        return "cantilevers needs deep_m and tip_m, the smaller one"
    s = style.clerestory
    if s is not None:
        if not {"z"} <= set(s) <= {"z", "cooler"} or len(s["z"]) != 2 or s["z"][0] >= s["z"][1]:
            return "clerestory needs z: [sill, head] over the floor, and maybe a cooler"
        if "cooler" in s and set(s["cooler"]) != {"share", "color"}:
            return "a clerestory cooler needs share and color"
    for f in style.clad:
        if not {"levels", "box", "color"} <= set(f) <= {
                "levels", "box", "color", "faces", "texture", "blank", "ribs"} \
                or len(f["box"]) != 4 or f.get("texture", "plaster") not in TEXTURES:
            return f"clad needs levels, box [E, N, E, N] and color; texture is one of " \
                   f"{sorted(TEXTURES)}"
        if "ribs" in f and set(f["ribs"]) != {"every_m", "wide_m", "color"}:
            return "clad ribs need every_m, wide_m and color"
    return None


def clad_at(style, n: int, x: float, y: float, out=None) -> dict | None:
    """The facing of a wall whose middle is here, looking `out`."""
    for f in style.clad:
        e0, n0, e1, n1 = f["box"]
        if n in f["levels"] and min(e0, e1) <= x <= max(e0, e1) \
                and min(n0, n1) <= y <= max(n0, n1) \
                and (out is None or "faces" not in f or castframe.faces(out, f["faces"])):
            return f
    return None


def skin(b, spec: dict):
    return b.scene.mesh(b.group, "building", b.scene.color_material(
        f"clad_{spec.get('texture', 'plaster')}", spec["color"], roughness=0.95,
        texture=spec.get("texture", "plaster"), tint=True))


def ribs(b, spec: dict, rect, lo: float, hi: float, za: float, zb: float) -> None:
    """Battens over the joints of the panels, on one stretch of plain wall."""
    r = spec["ribs"]
    mesh = b.scene.mesh(b.group, "building", b.scene.color_material(
        "batten", r["color"], roughness=0.8))
    half, k = r["wide_m"] / 2, max(1, round((hi - lo) / r["every_m"]))
    for i in range(k + 1):
        s = lo + (hi - lo) * i / k
        rect(mesh, max(s - half, lo), min(s + half, hi), za, zb, 0.04)


def columns(b, n: int) -> list:
    """`(x, y, width)` of the floor's columns."""
    f = b.floors[n]
    return [(p.centroid.x, p.centroid.y, math.sqrt(p.area))
            for p in [*f.piers, *f.posts] if p.area < 1.2]


def bays(cols, a, u, out, length: float) -> list:
    """The stretches of a wall between two columns that stand along it, as `(from, to)`."""
    along = []
    for x, y, wide in cols:
        dx, dy = x - a[0], y - a[1]
        if abs(dx * out[0] + dy * out[1]) < 1.1:
            along.append((dx * u[0] + dy * u[1], wide))
    along.sort()
    found = []
    for (s, w), (t, v) in zip(along[:-1], along[1:], strict=True):
        if 2.0 < t - s < BAY_M:
            lo, hi = max(s + w / 2 + 0.05, 0.05), min(t - v / 2 - 0.05, length - 0.05)
            if hi - lo > 0.8:
                found.append((lo, hi))
    return found


def clerestory(b, n: int, a, u, out, length: float, at, rect, runs) -> None:
    """The strip of windows over the doors along one gallery wall."""
    spec = b.style.clerestory
    z0 = b.z(n)
    za, zb = (z0 + v for v in spec["z"])
    drawn = [(lo, hi) for kind, lo, hi, _ in runs if kind in ("glass", "open")]
    for lo, hi in bays(columns(b, n), a, u, out, length):
        parts = [(lo, hi)]
        for p, q in drawn:                       # a window the plan does draw stays as it is
            parts = [(s, t) for c, d in parts for s, t in ((c, min(d, p - 0.1)),
                                                           (max(c, q + 0.1), d)) if t - s > 0.6]
        for s, t in parts:
            k = max(1, round((t - s) / 1.8))
            cuts = [s + (t - s) * i / k for i in range(1, k)]
            glazing.glaze(at, b.glass, b.blind, s, t, za, zb, 0.02, cuts, blinds=False)
            for v in (za, zb):
                rect(b.frame, s, t, v - 0.03, v + 0.03, 0.035)
            for v in (s, *cuts, t):
                rect(b.frame, v - 0.025, v + 0.025, za, zb, 0.035)
            b.count["windows"] += 1
            cooler = spec.get("cooler")
            x, y, _ = at((s + t) / 2, za)
            rng = np.random.default_rng(stable_seed("clerestory", round(x, 1), round(y, 1), n))
            if cooler and t - s > 1.6 and rng.random() < cooler["share"]:
                mesh = b.scene.mesh(b.group, "building", b.scene.color_material(
                    "cooler", cooler["color"], roughness=0.5))
                mesh.box(at(s + (t - s) * rng.uniform(0.2, 0.8), za + 0.02, 0.18),
                         (0.66, 0.42, 0.42), math.atan2(u[1], u[0]))


def edges(b, n: int):
    """The straight edges of a floor's open side, where a rail runs."""
    for line in b.floors[n].rails:
        yield from ((p, q) for p, q in zip(line[:-1], line[1:], strict=True)
                    if math.dist(p, q) > 1.0)


def cantilevers(b, n: int) -> int:
    """A tapered beam from each column out to the edge of the gallery it stands on."""
    spec, made = b.style.cantilevers, 0
    inside = b.rooms[n].buffer(-0.35)
    for x, y, wide in columns(b, n):
        for p, q in edges(b, n):
            size = math.dist(p, q)
            u = (q[0] - p[0]) / size, (q[1] - p[1]) / size
            s = (x - p[0]) * u[0] + (y - p[1]) * u[1]
            foot = p[0] + u[0] * s, p[1] + u[1] * s
            far = math.dist(foot, (x, y))
            if not (-0.3 < s < size + 0.3 and 0.9 < far < REACH_M):
                continue
            if LineString([(x, y), foot]).intersects(inside):
                continue
            made += _beam(b, n, (x, y), foot, far, min(wide, 0.5), spec)
    return made


def _beam(b, n: int, c, foot, far: float, wide: float, spec: dict) -> int:
    d = (foot[0] - c[0]) / far, (foot[1] - c[1]) / far
    mid = c[0] + d[0] * far * 0.6, c[1] + d[1] * far * 0.6
    up = n + 1
    if up in b.slab and b.slab[up].buffer(0.05).contains(Point(mid)):
        top = b.z(up) - SLAB_M
    else:
        top = b.top(n, *mid)[0] - FASCIA_M
    if top - b.z(n) < 2.4:
        return 0
    side = -d[1] * wide / 2, d[0] * wide / 2

    def at(s, h, z):
        return c[0] + d[0] * s + side[0] * h, c[1] + d[1] * s + side[1] * h, z

    end, lo, tip = far - 0.1, top - spec["deep_m"], top - spec["tip_m"]
    m = b.pier
    m.quad(at(0, -1, lo), at(end, -1, tip), at(end, -1, top), at(0, -1, top))
    m.quad(at(end, 1, tip), at(0, 1, lo), at(0, 1, top), at(end, 1, top))
    m.quad(at(0, 1, lo), at(end, 1, tip), at(end, -1, tip), at(0, -1, lo))
    m.quad(at(end, -1, tip), at(end, 1, tip), at(end, 1, top), at(end, -1, top))
    return 1


def rail_runs(b, n: int, line) -> list:
    """A rail's line cut where the kind of rail changes: `[(kind, points)]`."""
    usual = b.style.railing or "bars"
    if not b.style.rail_faces:
        return [(usual, list(line))]
    runs: list = []
    for p, q in zip(line[:-1], line[1:], strict=True):
        out = wall_normal(p, q)
        mid = (p[0] + q[0]) / 2, (p[1] + q[1]) / 2
        near = [b.slab[n].contains(Point(mid[0] + s * out[0] * 0.4, mid[1] + s * out[1] * 0.4))
                for s in (1, -1)]
        if near == [True, False]:
            out = -out[0], -out[1]
        kind = next((k for face, k in b.style.rail_faces.items()
                     if castframe.faces(out, [face])), usual)
        if runs and runs[-1][0] == kind:
            runs[-1][1].append(q)
        else:
            runs.append((kind, [p, q]))
    return runs
