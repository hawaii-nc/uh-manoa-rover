"""What stands in a covered walk along a building: the sill under its glass, the seats between its
columns, the piers, the frames on its ceiling and the lamps.

Five kinds of part for a sheet's `fronts` (see `fronts.py`), each read off a photograph:

    - {kind: roll, s: [0, 7.9], z: [0, 0.56], out_m: 0.45}        # half-round sill on a plinth
    - {kind: seat, s: [0.5, 5.7], z: [0, 0.45], out_m: 4.1, deep_m: 0.55}   # rounded, on blocks
    - {kind: pier, at: [6.1], wide_m: 1.8, z: [0, 3.5], out_m: 4.7, deep_m: 1.3, nose: [0.7, 0.1]}
    - {kind: coffer, s: [0.6, 5.5], z: [3.35, 3.57], out_m: 3.2, deep_m: 2.7}
    - {kind: coffer, ..., every_m: 0.3, soffit: '#78492c'}        # an open lattice in the frame
    - {kind: lamp, at: [0.1, 6.2], z: [2.3, 2.6], out_m: 4.3, wide_m: 0.3}

`out_m` is the outer edge of each, measured from the front's line, and `deep_m` how far it runs
back from there. A pier's `nose` is a narrower strip on its inner side: how wide, how deep. UH's
survey draws most such seats as a low wall; `without_seats` takes those off the ground, so that a
seat is not drawn twice.
"""

from __future__ import annotations

import math

import numpy as np
from shapely.geometry import Polygon

KINDS = {"roll", "seat", "pier", "coffer", "lamp"}
BLOCK_M = 0.45               # the length of each of the two blocks a seat rests on


def _extrude(w, mesh, profile, s0: float, s1: float) -> None:
    """A convex section, counter-clockwise in (out, height), run from one station to another."""
    a = [w.at(s0, z, o) for o, z in profile]
    b = [w.at(s1, z, o) for o, z in profile]
    n = len(profile)
    for j in range(n):
        k = (j + 1) % n
        mesh.quad(a[j], b[j], b[k], a[k])
    for i in range(1, n - 1):
        mesh.add([a[0], a[i], a[i + 1]], [(0, 1, 2)])
        mesh.add([b[0], b[i + 1], b[i]], [(0, 1, 2)])


def _rounded(o0: float, o1: float, z0: float, z1: float, both: bool = True, steps: int = 6):
    """A slab whose outer edge, or both edges, are half round."""
    r = (z1 - z0) / 2
    zc = (z0 + z1) / 2
    right = [(o1 - r + r * math.cos(t), zc + r * math.sin(t))
             for t in np.linspace(-math.pi / 2, math.pi / 2, steps + 1)]
    left = [(o0 + r + r * math.cos(t), zc + r * math.sin(t))
            for t in np.linspace(math.pi / 2, 3 * math.pi / 2, steps + 1)] if both \
        else [(o0, z1), (o0, z0)]
    return right + left


def _slab(o0, o1, z0, z1):
    return [(o0, z0), (o1, z0), (o1, z1), (o0, z1)]


def draw(w, p: dict, colors: dict) -> None:
    kind = p["kind"]
    s0, s1 = p.get("s", (0.0, w.length))
    z0, z1 = p["z"]
    out = p["out_m"]
    skin = w.mesh("cast_stone", p.get("color", colors["trim"]), roughness=0.85,
                  texture="plaster", tint=True)
    if kind == "roll":
        high = z1 - z0
        a, b = z0 + 0.2 * high, z0 + 0.36 * high       # two steps, then the half-round
        _extrude(w, skin, _slab(-0.05, out, z0, a), s0, s1)
        _extrude(w, skin, _slab(-0.05, out - 0.08, a, b), s0, s1)
        _extrude(w, skin, _rounded(-0.05, out - 0.02, b, z1, both=False), s0, s1)
    elif kind == "seat":
        deep, mid = p.get("deep_m", 0.5), (z0 + z1) / 2
        _extrude(w, skin, _rounded(out - deep, out, mid, z1), s0, s1)
        for s in (s0, s1 - BLOCK_M):
            _extrude(w, skin, _slab(out - deep + 0.08, out - 0.08, z0, mid), s, s + BLOCK_M)
    elif kind == "pier":
        _pier(w, p, skin, s0, s1, z0, z1, out)
    elif kind == "coffer":
        _coffer(w, p, skin, s0, s1, z0, z1, out)
    elif kind == "lamp":
        r = p["wide_m"] / 2
        x, y, z = w.at((s0 + s1) / 2, (z0 + z1) / 2, out - r)
        w.mesh("lamp_globe", p.get("color", "#e8e8e2"), roughness=0.35).blob(
            (x, y, z), (r, r, (z1 - z0) / 2), detail=2, wobble=0.0)
        w.bar(w.mesh("lamp_arm", colors["frame"], roughness=0.5),
              (s0 + s1) / 2 - 0.04, (s0 + s1) / 2 + 0.04, (z0 + z1) / 2 - 0.04,
              (z0 + z1) / 2 + 0.04, out - p.get("deep_m", 0.4), out - r)


def _pier(w, p: dict, mesh, s0, s1, z0, z1, out) -> None:
    """A foot half a metre high, a sunk joint over it, and the shaft."""
    back, mid = out - p["deep_m"], (s0 + s1) / 2
    wide, deep = p.get("nose", (0.0, 0.0))
    ring = [(s0, back), (s0, out), (s1, out), (s1, back)]
    if deep:
        ring += [(mid + wide / 2 + 0.07, back), (mid + wide / 2, back - deep),
                 (mid - wide / 2, back - deep), (mid - wide / 2 - 0.07, back)]
    foot = min(0.52, (z1 - z0) / 3)
    for a, b, less in ((z0, z0 + foot, 0.0), (z0 + foot, z0 + foot + 0.05, 0.05),
                       (z0 + foot + 0.05, z1, 0.02)):
        shape = Polygon([w.at(s, 0, o)[:2] for s, o in ring]).buffer(-less, join_style="mitre")
        mesh.prism_walls(shape, w.base + a, w.base + b)
        mesh.polygon_cap(shape, w.base + b)


def _coffer(w, p: dict, skin, s0, s1, z0, z1, out) -> None:
    """A moulded frame under the ceiling, round a lattice or a plain sunk panel."""
    back, wide = out - p.get("deep_m", 2.5), 0.26
    section = _rounded(0.0, wide, z0, z1)
    for o in (back, out - wide):
        _extrude(w, skin, [(o + a, z) for a, z in section], s0, s1)
    for s in (s0, s1 - wide):
        w.bar(skin, s, s + wide, z0 + 0.02, z1, back + wide / 2, out - wide / 2)
    a, b, c, d = s0 + wide, s1 - wide, back + wide, out - wide
    if not p.get("every_m"):
        return
    under = z1 - 0.012                                 # the dark of the void over the lattice
    w.mesh("void", "#1c1a18", roughness=1.0).quad(
        w.at(a, under, c), w.at(a, under, d), w.at(b, under, d), w.at(b, under, c))
    bars, lo, hi = w.mesh("lattice", p.get("soffit", "#78492c"), roughness=0.9), z1 - 0.1, z1 - 0.03
    for s in np.linspace(a, b, max(2, round((b - a) / p["every_m"])) + 1)[1:-1]:
        w.bar(bars, s - 0.025, s + 0.025, lo, hi, c, d)
    for o in np.linspace(c, d, max(2, round((d - c) / p["every_m"])) + 1)[1:-1]:
        w.bar(bars, a, b, lo + 0.02, hi, o - 0.025, o + 0.025)


def footprints(fronts) -> list[Polygon]:
    """The ground each seat takes up, for the walk network and the traversability labels."""
    from .fronts import _Wall

    out = []
    for f in fronts:
        w = _Wall(None, "", f["line"], 0.0)
        for p in f["parts"]:
            if p["kind"] != "seat":
                continue
            half = p.get("wide_m", 0.0) / 2
            for s0, s1 in ([(s - half, s + half) for s in p["at"]] if "at" in p
                           else [p.get("s", (0.0, w.length))]):
                o1 = p["out_m"]
                o0 = o1 - p.get("deep_m", 0.5)
                out.append(Polygon([w.at(s, 0, o)[:2] for s, o in
                                    ((s0, o0), (s1, o0), (s1, o1), (s0, o1))]))
    return out


def without_seats(features, fronts) -> list:
    """Land-cover features less each wall that one of the sheets' seats is standing on."""
    seats = [s for f in fronts for s in footprints(f)]
    return [f for f in features if f[1] != "wall" or not any(
        s.intersects(f[0]) and s.intersection(f[0]).area > 0.5 * f[0].area for s in seats)]
