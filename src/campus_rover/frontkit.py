"""Arches, corner stones, columns, trellises, rails, steps, cheeks and skylights for `fronts`.

Eight more kinds of part (see `fronts.py` for how a front is written), each read off a photograph:

    - {kind: arch, at: [6.2], wide_m: 1.8, z: [0, 3.4], out_m: 0.3, deep_m: 0.25, bar_m: 0.3}
    - {kind: arch, ..., rise_m: 0.5, fill: doors}          # a flat arch; glass, doors, blind, open
    - {kind: quoins, s: [0, 0.9], z: [0, 9], every_m: 0.4, out_m: 0.06}
    - {kind: column, at: [0.4, 8], wide_m: 0.7, z: [0, 3.2], out_m: 0.4, foot: [0.95, 0.5]}
    - {kind: trellis, z: [2.6, 2.8], out_m: 3.0, every_m: 0.6, posts: 4, post_in_m: 0.3}
    - {kind: rail, z: [0, 0.95], out_m: 1.5, every_m: 1.5, count: 2, bar_m: 0.12}
    - {kind: steps, s: [2, 6], z: [-0.6, 0], out_m: 3.0, deep_m: 1.8, count: 4}
    - {kind: cheek, s: [0, 5], z: [0.9, 5.2], deep_m: 0.3}
    - {kind: skylight, s: [3, 6], z: [4.1, 4.9], out_m: -2.0, deep_m: 1.5}

An arch is as wide as its opening; `bar_m` is the band round it, and what fills it lies `deep_m`
behind its face. `quoins` are long and short by turns, flush at the end nearer the corner. A
`column` is round, `wide_m` thick with its middle `out_m` off the line; `foot` is the square block
under it, how wide and how high, in the `foot_color`. A
`trellis` is beams `every_m` apart, open to the sky. A `rail` follows the ground, with `count`
pipes, and upright bars `bar_m` apart where that is given. `steps` come down from a landing
`deep_m` wide. A `cheek` is the wall beside a flight: its top climbs from the first `z` to the
second, and it goes down to the ground.
A `skylight` is a ridge of glass on the roof: `out_m` is its outer edge, so it is
below zero.
"""

from __future__ import annotations

import math

import numpy as np

from . import glazing

KINDS = {"arch", "quoins", "column", "trellis", "rail", "steps", "cheek", "skylight"}
OPTIONS = {"rise_m", "fill", "foot", "foot_color"}
FILLS = {"glass", "doors", "blind", "open"}
NEEDS = {"arch": {"wide_m"}, "column": {"wide_m", "out_m"}, "trellis": {"out_m"}, "rail": {"out_m"},
         "steps": {"out_m", "count"}, "skylight": {"out_m", "deep_m"}}


def check(p: dict) -> str | None:
    missing = NEEDS.get(p["kind"], set()) - set(p)
    if missing:
        return f"a front's {p['kind']} needs {', '.join(sorted(missing))}"
    if p.get("fill", "glass") not in FILLS:
        return f"an arch is filled with one of {sorted(FILLS)}"
    return None


def draw(w, p: dict, colors: dict, ground_z) -> int:
    s0, s1 = p.get("s", (0.0, w.length))
    make = {"arch": _arch, "quoins": _quoins, "column": _column, "trellis": _trellis,
            "rail": _rail, "steps": _steps, "cheek": _cheek, "skylight": _skylight}[p["kind"]]
    return make(w, p, colors, s0, s1, ground_z) or 0


def _ground(w, ground_z, s, out) -> float:
    """The ground's height over the building's floor, or the floor's where nothing is known."""
    x, y, _ = w.at(s, 0, out)
    g = float(ground_z(x, y))
    return g - w.base if math.isfinite(g) and abs(g - w.base) < 6.0 else 0.0


def _stone(w, p, colors, **kw):
    return w.mesh("panel", p.get("color", colors["trim"]), roughness=0.85, texture="plaster",
                  tint=True, **kw)


def _cheek(w, p, colors, s0, s1, ground_z) -> None:
    out, deep, skin = p.get("out_m", 0.0), p.get("deep_m", 0.3), _stone(w, p, colors)
    foot = min(_ground(w, ground_z, s, out) for s in (s0, (s0 + s1) / 2, s1)) - 0.3
    front, back = ([w.at(s0, foot, o), w.at(s1, foot, o), w.at(s1, p["z"][1], o),
                    w.at(s0, p["z"][0], o)] for o in (out, out - deep))
    skin.quad(*front)
    skin.quad(*back[::-1])
    for i in range(1, 4):
        j = (i + 1) % 4
        skin.quad(front[j], front[i], back[i], back[j])


def _column(w, p, colors, s0, s1, ground_z) -> None:
    (x, y, _), (z0, z1) = w.at((s0 + s1) / 2, 0, p["out_m"]), p["z"]
    if p.get("foot"):
        side, high = p["foot"]
        block = _stone(w, {"color": p.get("foot_color", p.get("color", colors["trim"]))}, colors)
        w.bar(block, (s0 + s1 - side) / 2, (s0 + s1 + side) / 2, z0, z0 + high,
              p["out_m"] - side / 2, p["out_m"] + side / 2)
        z0 += high
    _stone(w, p, colors).cylinder((x, y, w.base + z0), (s1 - s0) / 2, z1 - z0, 20)


def _arch(w, p, colors, s0, s1, ground_z) -> int:
    z0, z1 = p["z"]
    mid, r = (s0 + s1) / 2, (s1 - s0) / 2
    rise = min(p.get("rise_m", r), z1 - z0)
    out, band = p.get("out_m", 0.12), p.get("bar_m", 0.2)
    back, spring = out - p.get("deep_m", 0.1), z1 - rise
    turn = np.linspace(math.pi, 0, 17)
    inner = [(s0, z0)] + [(mid + r * math.cos(t), spring + rise * math.sin(t)) for t in turn] \
        + [(s1, z0)]
    outer = [(s0 - band, z0)] + [(mid + (r + band) * math.cos(t),
                                  spring + (rise + band) * math.sin(t)) for t in turn] \
        + [(s1 + band, z0)]
    stone = _stone(w, p, colors)
    for i in range(len(inner) - 1):
        a, b, c, d = inner[i], inner[i + 1], outer[i + 1], outer[i]
        stone.quad(*(w.at(*q, out) for q in (a, b, c, d)))                           # its face
        stone.quad(*(w.at(*q) for q in ((*a, back), (*b, back), (*b, out), (*a, out))))
        stone.quad(*(w.at(*q) for q in ((*d, out), (*c, out), (*c, -0.05), (*d, -0.05))))
    fill = p.get("fill", "glass")
    if fill == "open":
        return 0
    head = [w.at(mid, spring, back)] + [w.at(*q, back) for q in inner[1:-1]]
    fan = [(0, i + 1, i) for i in range(1, len(head) - 1)]
    if fill == "blind":
        skin = w.mesh("front", p.get("top", colors["trim"]), roughness=0.9)
        skin.quad(w.at(s0, z0, back), w.at(s1, z0, back), w.at(s1, spring, back),
                  w.at(s0, spring, back))
        skin.add(head, fan)
        return 0
    from .fronts import grid

    glazing.glass(w.scene, w.group, colors["glass"]).add(head, fan)
    bar = w.mesh("frame", p.get("frame", colors["frame"]), "window", roughness=0.5, metallic=0.2)
    for t in (0.25, 0.5, 0.75):                                # its bars, out from the middle
        e = (math.cos(t * math.pi) * r, math.sin(t * math.pi) * rise)
        n = math.hypot(*e)
        c, k = (-e[1] / n * 0.025, e[0] / n * 0.025), back + 0.03
        bar.quad(*(w.at(mid + a, spring + b, k) for a, b in (
            (-c[0], -c[1]), (e[0] - c[0], e[1] - c[1]), (e[0] + c[0], e[1] + c[1]), c)[::-1]))
    if spring - z0 < 0.3:
        return 1
    sub = {"bay_m": 0.95 if fill == "doors" else 1.2, **{k: v for k, v in p.items()
                                                        if k in ("bay_m", "rows", "frame")}}
    return 1 + grid(w, sub, colors, s0, s1, z0, spring, back, leaf=fill == "doors")


def _quoins(w, p, colors, s0, s1, ground_z) -> None:
    z0, z1 = p["z"]
    stone, out = _stone(w, p, colors), p.get("out_m", 0.06)
    n = max(1, round((z1 - z0) / p.get("every_m", 0.4)))
    high, left = (z1 - z0) / n, s0 < w.length - s1
    for i in range(n):
        wide = (s1 - s0) * (1.0 if i % 2 == 0 else 0.62)
        a, b = (s0, s0 + wide) if left else (s1 - wide, s1)
        w.bar(stone, a, b, z0 + i * high + 0.015, z0 + (i + 1) * high - 0.015, -0.05, out)


def _trellis(w, p, colors, s0, s1, ground_z) -> None:
    z0, z1, out = *p["z"], p["out_m"]
    wood = w.mesh("soffit", p.get("color", colors["trim"]), roughness=0.8)
    half = p.get("bar_m", 0.08) / 2
    n = max(1, round((s1 - s0) / p.get("every_m", 0.6)))
    for i in range(n + 1):
        s = s0 + half + (s1 - s0 - 2 * half) * i / n
        w.bar(wood, s - half, s + half, z0, z1, 0.0, out)
    inset, posts = p.get("post_in_m", 0.3), p.get("posts", 0)
    w.bar(wood, s0, s1, z0 - (z1 - z0), z0, out - inset - half, out - inset + half)
    post = w.mesh("metal", p.get("frame", colors["frame"]), roughness=0.6, metallic=0.1)
    for i in range(posts):
        s = s0 + 0.15 + (s1 - s0 - 0.3) * (i / (posts - 1) if posts > 1 else 0.5)
        w.bar(post, s - 0.06, s + 0.06, _ground(w, ground_z, s, out - inset) - 0.2,
              z0 - (z1 - z0), out - inset - 0.06, out - inset + 0.06)


def _rail(w, p, colors, s0, s1, ground_z) -> None:
    z0, z1, o = *p["z"], p["out_m"]
    pipe = w.mesh("metal", p.get("color", colors["frame"]), roughness=0.5, metallic=0.3)
    n = max(1, round((s1 - s0) / p.get("every_m", 1.5)))
    at = [(s0 + (s1 - s0) * i / n) for i in range(n + 1)]
    foot = [_ground(w, ground_z, s, o) for s in at]

    def bar(a, ga, b, gb, lo, hi, half=0.022):
        """A run between two posts, sloping with the ground."""
        c = [w.at(s, g + z, o + k) for s, g in ((a, ga), (b, gb))
             for k, z in ((half, lo), (half, hi), (-half, hi), (-half, lo))]
        pipe.add(c, [(0, 4, 5), (0, 5, 1), (2, 6, 7), (2, 7, 3), (1, 5, 6), (1, 6, 2),
                     (0, 3, 7), (0, 7, 4)])

    for s, g in zip(at, foot, strict=True):
        w.bar(pipe, s - 0.025, s + 0.025, g + z0 - 0.1, g + z1, o - 0.025, o + 0.025)
    levels = [z0 + (z1 - z0) * (k + 1) / p.get("count", 2) for k in range(p.get("count", 2))]
    for (a, ga), (b, gb) in zip(zip(at, foot, strict=True), list(zip(at, foot, strict=True))[1:],
                                strict=False):
        for z in levels:
            bar(a, ga, b, gb, z - 0.045, z)
        if "bar_m" in p:
            m = max(1, round((b - a) / p["bar_m"]))
            bar(a, ga, b, gb, z0 + 0.08, z0 + 0.12)
            for k in range(1, m):
                t = k / m
                g = ga + (gb - ga) * t
                s = a + (b - a) * t
                w.bar(pipe, s - 0.008, s + 0.008, g + z0 + 0.1, g + z1 - 0.03, o - 0.008, o + 0.008)


def _steps(w, p, colors, s0, s1, ground_z) -> None:
    z0, z1, out, n = *p["z"], p["out_m"], p["count"]
    stone = w.mesh("step", p.get("color", "#a9a49a"), "stairs", roughness=0.9,
                   texture="concrete_wall", tint=True)
    landing = p.get("deep_m", 0.3)
    for i in range(n):                                         # the top one is the landing
        reach = landing + (out - landing) * i / max(n - 1, 1)
        top = z1 - (z1 - z0) * i / n
        w.bar(stone, s0, s1, z0 - 0.3, top, 0.0, reach)


def _skylight(w, p, colors, s0, s1, ground_z) -> int:
    z0, z1, o1 = *p["z"], p["out_m"]
    o0 = o1 - p["deep_m"]
    mid = (o0 + o1) / 2
    glass = glazing.glass(w.scene, w.group, p.get("color", colors["glass"]))
    bar = w.mesh("frame", p.get("frame", colors["frame"]), "window", roughness=0.5, metallic=0.2)
    glass.quad(w.at(s0, z0, o1), w.at(s1, z0, o1), w.at(s1, z1, mid), w.at(s0, z1, mid))
    glass.quad(w.at(s1, z0, o0), w.at(s0, z0, o0), w.at(s0, z1, mid), w.at(s1, z1, mid))
    glass.add([w.at(s1, z0, o1), w.at(s1, z0, o0), w.at(s1, z1, mid)], [(0, 1, 2)])
    glass.add([w.at(s0, z0, o0), w.at(s0, z0, o1), w.at(s0, z1, mid)], [(0, 1, 2)])
    for o in (o0, o1 - 0.06):
        w.bar(bar, s0, s1, z0 - 0.1, z0 + 0.08, o, o + 0.06)
    w.bar(bar, s0, s1, z1 - 0.03, z1 + 0.04, mid - 0.04, mid + 0.04)
    return 2
