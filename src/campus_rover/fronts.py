"""A wall put together from the parts a photograph shows, for buildings without a usable plan.

A style sheet's `fronts` lists walls. Each has the line it stands on, outward to the right of its
direction, and `parts`, each a stretch of the wall (`s`, from the start, in metres; the whole
wall when left out) and of its height (`z`, over the ground floor):

    fronts:
    - line: [E, N, E, N]
      parts:
      - {kind: doors, z: [0, 2.45], bay_m: 0.95}
      - {kind: glass, z: [2.75, 4.6], rows: 3, bay_m: 1.5}
      - {kind: box, s: [1.9, 30.9], z: [4.6, 9.9], out_m: 2.2, rows: 5, bay_m: 1.5}
      - {kind: roof, z: [10.3, 10.1], out_m: 8.5, soffit: '#6f4126', posts: 6, post_in_m: 1.5}
      - {kind: roof, z: [11.9, 10.4], out_m: 3, hip: true}      # sloped on three sides
      - {kind: pediment, s: [2, 11], z: [11, 12.2], deep_m: 0.4, top: '#c7b08c', wide_m: 1.2}
      - {kind: panel, z: [0, 4.3], at: [0.3, 3.8, 7.3], wide_m: 0.7, out_m: 0.12}   # repeated

A pediment is the low triangle on a parapet: `deep_m` thick, its coping in `top`, and a block
`wide_m` wide at its peak. A panel may have a `texture`: `pierced` is a cast screen with holes.
With `deep_m` it stands free, that far back from `out_m`: a beam, a column, a roof's edge.

A brace is two bars `bar_m` wide crossing between the corners of `s` and `z`, `count` of them side
by side; `out_m` is its outer face and `deep_m` its thickness.

A `walk_roof` is a covered walk standing free: `line` is its back edge, `out_m` its width, `z` the
underside and top over the ground, with a slim post under each edge `every_m` apart. It follows
the ground post by post.

      - {kind: brace, z: [1, 3.8], out_m: 0.1, deep_m: 0.2, bar_m: 0.25, count: 2}
      - {kind: walk_roof, z: [2.6, 2.75], out_m: 3.8, every_m: 3.5}

The sills, seats, ceiling frames and lamps of a covered walk are in `arcade.py`; arches, corner
stones, trellises, rails, steps and skylights in `frontkit.py`; murals, stained glass, reliefs,
picture boards and painted floor strips in `wallart.py`.

A `loggia` is a balcony that lies inside the building: the wall is cut open over its `s` and
`z`, and a room `deep_m` deep stands behind the hole, its back wall in `color` and its ceiling in
`soffit`. What stands in the opening (a parapet, a pier) is a part of its own.

      - {kind: loggia, s: [0.8, 7.5], z: [7.85, 10.3], deep_m: 3, color: '#7c8075'}
      - {kind: loggia, z: [4.4, 7.3], rows: 3, every_m: 3.9, bay_m: 3.2, rail_m: 1.0, bars: true}

With `deep_m: 0` there is no room: one looks through, onto a terrace or a walk behind the wall.
`rows` are as many floors of it, `every_m` apart. `bay_m` puts a dark window or a door (one in
three, which is a guess) in each bay of the back wall, `rail_m` a parapet in the opening, or with
`bars` a steel railing.

A front with `keep: true` is added to the wall, which keeps the windows the generator gives it.

`roof_lights` are the curved ones on a hall: a profile measured across one (distance from its
upright face, height) carried along each line.
"""

from __future__ import annotations

import math
from dataclasses import replace

import numpy as np
from shapely.geometry import LineString, Point, Polygon
from shapely.ops import unary_union

from . import arcade, frontkit, glazing, wallart
from .meshkit import wall_normal

KINDS = {"glass", "doors", "box", "panel", "ledge", "fins", "blades", "ribs", "roof", "awning",
         "pediment", "brace", "walk_roof", "loggia"} | arcade.KINDS | frontkit.KINDS | wallart.KINDS
OPTIONS = {"kind", "s", "z", "rows", "bay_m", "out_m", "deep_m", "head_m", "every_m", "wide_m",
           "color", "frame", "soffit", "top", "posts", "post_in_m", "count", "at", "hip", "texture",
           "bar_m", "nose", "rail_m", "bars"} | frontkit.OPTIONS | wallart.OPTIONS
TEXTURES = {"plaster", "ribbed", "ribs_wide", "pierced", "rock_wall",
            "split_block"}
THICK_M = 0.35               # the edge of a roof carried out over a terrace


def check(front: dict) -> str | None:
    if set(front) - {"keep", "from_plan"} != {"line", "parts"} or len(front["line"]) != 4:
        return "a front needs line [E, N, E, N] and parts"
    for p in front["parts"]:
        if p.get("kind") not in KINDS or not set(p) <= OPTIONS or len(p.get("z", ())) != 2:
            return f"front part {p}: kind is one of {sorted(KINDS)}, with z: [from, to]"
        if p["kind"] in {"box", "roof", "awning", "fins", "blades",
                         "walk_roof"} | arcade.KINDS and "out_m" not in p:
            return f"front part {p['kind']} needs out_m"
        if p.get("texture", "plaster") not in TEXTURES:
            return f"a front panel's texture is one of {sorted(TEXTURES)}"
        if "at" in p and "wide_m" not in p:
            return "a front part repeated `at` several places needs its wide_m"
        if p["kind"] in ("lamp", "pier") and "wide_m" not in p:
            return f"a {p['kind']} needs its wide_m"
        if p["kind"] == "pier" and "deep_m" not in p:
            return "a pier needs its deep_m"
        if p["kind"] in frontkit.KINDS and frontkit.check(p):
            return frontkit.check(p)
        if p["kind"] in wallart.KINDS and wallart.check(p):
            return wallart.check(p)
    return None


def check_lights(spec: dict) -> str | None:
    if set(spec) != {"foot_m", "profile", "lines", "color"} or len(spec["profile"]) < 3:
        return "roof_lights needs foot_m, profile, lines and color"
    if any(len(v) != 4 for v in spec["lines"]) or any(len(v) != 2 for v in spec["profile"]):
        return "roof_lights: lines are [E, N, E, N], profile is [[distance, height], ...]"
    return None


def covers(fronts, p, q, reach: dict | None = None) -> bool:
    """Is this wall of the footprint one that a front describes? `reach` collects how far each
    front's walls stand out past its line, so that the front can be drawn clear of them."""
    mid = Point((p[0] + q[0]) / 2, (p[1] + q[1]) / 2)
    n = wall_normal(p, q)
    for i, f in enumerate(fronts):
        if f.get("keep"):
            continue
        a, b = f["line"][:2], f["line"][2:]
        m = wall_normal(a, b)
        if n[0] * m[0] + n[1] * m[1] > 0.95 and LineString((a, b)).distance(mid) < 1.6:
            if reach is not None:
                past = max((e[0] - a[0]) * m[0] + (e[1] - a[1]) * m[1] for e in (p, q))
                reach[i] = max(reach.get(i, -1.0), past)
            return True
    return False


def _floors(part: dict) -> list[tuple[float, float]]:
    """The heights of each floor of a loggia."""
    (z0, z1), up = part["z"], part.get("every_m", 0.0)
    return [(z0 + i * up, z1 + i * up) for i in range(part.get("rows", 1) if up else 1)]


def holes(fronts, p, q, through: bool = False) -> list[tuple[float, float, float, float]]:
    """Where a loggia opens this wall of the building: (from, to) along p-q, (from, to) in height
    over the ground floor. A short jog of the wall inside the opening goes whole. `through`: only
    the openings with no room behind them, which go through whatever stands there."""
    out, long = [], math.dist(p, q)
    mid = Point((p[0] + q[0]) / 2, (p[1] + q[1]) / 2)
    for f in fronts:
        parts = [part for part in f["parts"] if part["kind"] == "loggia"
                 and not (through and part.get("deep_m", 3.0))]
        if not parts:
            continue
        a, b = f["line"][:2], f["line"][2:]
        if LineString((a, b)).distance(mid) > 1.6:
            continue
        w = _Wall(None, "", f["line"], 0.0)
        sp, sq = ((e[0] - a[0]) * w.u[0] + (e[1] - a[1]) * w.u[1] for e in (p, q))
        for part in parts:
            s0, s1 = part.get("s", (0.0, w.length))
            if abs(sq - sp) < 0.6 * long:
                if s0 - 0.1 < (sp + sq) / 2 < s1 + 0.1:
                    out += [(0.0, long, *z) for z in _floors(part)]
                continue
            t0, t1 = sorted((s - sp) / (sq - sp) * long for s in (s0, s1))
            t0, t1 = max(t0, 0.0), min(t1, long)
            if t1 - t0 > 0.02:
                out += [(t0, t1, *z) for z in _floors(part)]
    return out


class Cut:
    """A wall's mesh that leaves the `holes` of one wall p-q open, and passes the rest on."""

    def __init__(self, mesh, p, q, base: float, gaps: list) -> None:
        self.mesh, self.p, self.q, self.base, self.gaps = mesh, p, q, base, gaps

    def __getattr__(self, name):
        return getattr(self.mesh, name)

    def wall(self, p, q, z0: float, z1: float, offset: float = 0.0) -> None:
        if (p, q) != (self.p, self.q) or z1 <= z0:
            return self.mesh.wall(p, q, z0, z1, offset)
        long = math.dist(p, q)
        def at(s):
            return (p[0] + (q[0] - p[0]) * s / long, p[1] + (q[1] - p[1]) * s / long)

        cuts = sorted({0.0, long, *(s for g in self.gaps for s in g[:2])})
        for a, b in zip(cuts[:-1], cuts[1:], strict=True):
            z, mid = z0, (a + b) / 2
            for lo, hi in sorted((self.base + g[2], self.base + g[3]) for g in self.gaps
                                 if g[0] <= mid <= g[1]):
                if lo > z:
                    self.mesh.wall(at(a), at(b), z, min(lo, z1), offset)
                z = max(z, hi)
            if z < z1:
                self.mesh.wall(at(a), at(b), z, z1, offset)


class _Wall:
    """One wall's own frame: metres along it, out from it and up."""

    def __init__(self, scene, group, line, base):
        self.scene, self.group, self.base = scene, group, base
        self.a, self.b = tuple(line[:2]), tuple(line[2:])
        self.length = math.dist(self.a, self.b)
        self.u = ((self.b[0] - self.a[0]) / self.length, (self.b[1] - self.a[1]) / self.length)
        self.n = wall_normal(self.a, self.b)
        self.yaw = math.atan2(self.u[1], self.u[0])

    def at(self, s, z, out=0.0):
        return (self.a[0] + self.u[0] * s + self.n[0] * out,
                self.a[1] + self.u[1] * s + self.n[1] * out, self.base + z)

    def mesh(self, prefix, color, cls="building", **kw):
        return self.scene.mesh(self.group, cls, self.scene.color_material(prefix, color, **kw))

    def bar(self, mesh, s0, s1, z0, z1, o0, o1):
        """A box between two stations, two heights and two distances from the wall."""
        x, y, z = self.at((s0 + s1) / 2, z0, (o0 + o1) / 2)
        mesh.box((x, y, z), (s1 - s0, abs(o1 - o0), z1 - z0), self.yaw)


def grid(w: _Wall, p: dict, colors: dict, s0, s1, z0, z1, out, leaf: bool = False) -> int:
    """Glass in a frame of bars, `out` from the wall. With `leaf`, each pane is a door."""
    glass = glazing.glass(w.scene, w.group, p.get("color", colors["glass"]))
    blind = glazing.blind(w.scene, w.group)
    frame = w.mesh("frame", p.get("frame", colors["frame"]), "window", roughness=0.5,
                   metallic=0.2)
    n = max(1, round((s1 - s0) / p.get("bay_m", 1.5)))
    step = (s1 - s0) / n
    rows = p.get("rows", 1)
    shares = [1 / rows] * rows if isinstance(rows, int) else list(rows)
    levels = z0 + (z1 - z0) * np.concatenate([[0.0], np.cumsum(shares)]) / sum(shares)
    for i in range(0, n, 2):                 # a room is two panes wide
        a, b = s0 + i * step, min(s0 + (i + 2) * step, s1)
        glazing.glaze(w.at, glass, blind, a, b, z0, z1, out, [a + step], blinds=False)
    wide, deep = (min(0.09, 0.11 * step), 0.05) if leaf else (min(0.05, 0.045 * step), 0.09)
    for i in range(n + 1):
        s = s0 + i * step
        w.bar(frame, max(s - wide, s0), min(s + wide, s1), z0, z1, out - 0.02, out + deep)
    for k, z in enumerate(levels):
        up = 0.24 if leaf and k == 0 else 2 * wide if step < 1.0 else 0.05
        lo, hi = (z, z + up) if k == 0 else (z - up, z) if k == len(levels) - 1 \
            else (z - up / 2, z + up / 2)
        w.bar(frame, s0, s1, lo, hi, out - 0.02, out + deep)
    return n


def _part(w: _Wall, p: dict, colors: dict, ground_z) -> int:
    kind = p["kind"]
    s0, s1 = p.get("s", (0.0, w.length))
    s1 = min(s1, w.length + 6.0)
    z0, z1 = p["z"]
    out = p.get("out_m", 0.05)
    trim = p.get("color", colors["trim"])
    if kind in ("glass", "doors"):
        return grid(w, p, colors, s0, s1, z0, z1, out, leaf=kind == "doors")
    if kind == "box":                         # a glazed bay standing out over what is below it
        skin = w.mesh("band", colors["frame"], roughness=0.6, metallic=0.2)
        w.bar(skin, s0, s1, z0, z0 + 0.45, 0.0, out)
        w.bar(skin, s0, s1, z1 - 0.12, z1, 0.0, out)
        lo, hi = z0 + 0.45, z1 - 0.12
        made = grid(w, p, colors, s0, s1, lo, hi, out - 0.08)
        for s, way in ((s0, -1), (s1, 1)):
            a, b = w.at(s, 0, 0.0), w.at(s, 0, out - 0.08)
            line = (*b[:2], *a[:2]) if way > 0 else (*a[:2], *b[:2])
            side = _Wall(w.scene, w.group, line, w.base)
            made += grid(side, p, colors, 0.0, side.length, lo, hi, 0.0)
        return made
    if kind == "panel":
        look = p.get("texture", "plaster")
        skin = w.mesh("panel" if look == "plaster" else f"panel_{look}", trim, roughness=0.85,
                      texture=look, tint=True)
        back = out - p["deep_m"] if "deep_m" in p else -0.05
        if "head_m" in p:                     # a post that widens towards its top
            _flared(w, skin, s0, s1, z0, z1, back, out, p["head_m"])
        else:
            w.bar(skin, s0, s1, z0, z1, back, out)
    elif kind == "ledge":
        w.bar(w.mesh("ledge", trim, roughness=0.9, texture="plaster", tint=True),
              s0, s1, z0, z1, -0.05, p.get("deep_m", 0.8))
    elif kind == "fins":
        skin, deep = w.mesh("fin", trim, roughness=0.8), p.get("deep_m", 0.45)
        n = max(1, round((s1 - s0) / p.get("every_m", 1.25)))
        half = p.get("wide_m", 0.08) / 2
        for i in range(n + 1):
            s = s0 + half + (s1 - s0 - 2 * half) * i / n
            w.bar(skin, s - half, s + half, z0, z1, out - deep, out)
    elif kind == "blades":
        skin, deep = w.mesh("blade", trim, roughness=0.5, metallic=0.2), p.get("deep_m", 0.12)
        for z in np.linspace(z0, z1, p.get("count", 8)):
            w.bar(skin, s0, s1, z - 0.03, z + 0.03, out - deep, out)
        n = max(1, round((s1 - s0) / p.get("every_m", 1.6)))
        for i in range(n + 1):
            s = s0 + 0.04 + (s1 - s0 - 0.08) * i / n
            w.bar(skin, s - 0.04, s + 0.04, z0 - 0.1, z1 + 0.1, out - deep - 0.05, out - deep)
    elif kind == "ribs":
        skin = w.mesh("rib", trim, roughness=0.75)
        w.bar(skin, s0, s1, z0, z1, 0.0, out - 0.1)
        n = max(1, round((s1 - s0) / p.get("every_m", 0.4)))
        for i in range(n + 1):
            s = s0 + 0.04 + (s1 - s0 - 0.08) * i / n
            w.bar(skin, s - 0.035, s + 0.035, z0, z1, out - 0.1, out)
    elif kind in ("roof", "awning"):
        _carried(w, p, colors, s0, s1, ground_z)
    elif kind == "pediment":
        _pediment(w, p, colors, s0, s1)
    elif kind == "brace":
        _brace(w, p, trim, s0, s1)
    elif kind == "walk_roof":
        _walk_roof(w, p, colors, s0, s1, ground_z)
    elif kind == "loggia":
        return sum(_loggia(w, p, colors, s0, s1, *z) for z in _floors(p))
    elif kind in arcade.KINDS:
        arcade.draw(w, p, colors)
    elif kind in frontkit.KINDS:
        return frontkit.draw(w, p, colors, ground_z)
    elif kind in wallart.KINDS:
        return wallart.draw(w, p, colors, ground_z)
    return 0


def _flared(w: _Wall, mesh, s0, s1, z0, z1, back, out, head) -> None:
    """A post from its foot to a wider head `[wide, out from the line]`, its back upright."""
    mid, half = (s0 + s1) / 2, head[0] / 2
    lo = [w.at(s, z0, o) for s, o in ((s0, out), (s1, out), (s1, back), (s0, back))]
    hi = [w.at(s, z1, o) for s, o in ((mid - half, head[1]), (mid + half, head[1]),
                                      (mid + half, back), (mid - half, back))]
    for i in range(4):
        j = (i + 1) % 4
        mesh.quad(lo[i], lo[j], hi[j], hi[i])
    mesh.quad(*hi)


def _brace(w: _Wall, p: dict, color: str, s0, s1) -> None:
    """Crossing bars, their ends cut upright so that they stay inside `s` and `z`."""
    skin = w.mesh("brace", color, roughness=0.85)
    z0, z1, out = *p["z"], p.get("out_m", 0.1)
    back, n = out - p.get("deep_m", 0.2), p.get("count", 1)
    wide, high = (s1 - s0) / n, z1 - z0
    t = min(p.get("bar_m", 0.25) * math.hypot(wide, high) / wide, high / 2)
    for i in range(n):
        a, b = s0 + i * wide, s0 + (i + 1) * wide
        for lo, hi in ((z0, z1 - t), (z1 - t, z0)):       # under each end: rising, then falling
            c = [(a, lo), (b, hi), (b, hi + t), (a, lo + t)]
            front = [w.at(s, z, out) for s, z in c]
            rear = [w.at(s, z, back) for s, z in c]
            skin.quad(*front)
            skin.quad(*rear[::-1])
            for j in range(4):
                k = (j + 1) % 4
                skin.quad(front[k], front[j], rear[j], rear[k])


def _walk_roof(w: _Wall, p: dict, colors: dict, s0, s1, ground_z) -> None:
    """A thin roof on two rows of slim posts, over the ground where each pair stands."""
    under, top, out = *p["z"], p["out_m"]
    roof = w.mesh("walk_roof", p.get("color", colors["trim"]), "roof", roughness=0.6,
                  metallic=0.3)
    soffit = w.mesh("soffit", p.get("soffit", colors["trim"]), roughness=0.7)
    post = w.mesh("metal", p.get("frame", colors["frame"]), roughness=0.5, metallic=0.2)
    n = max(1, round((s1 - s0) / p.get("every_m", 3.5)))
    edge = min(0.25, out / 4)
    stations = []
    for i in range(n + 1):
        s = s0 + (s1 - s0) * i / n
        x, y, _ = w.at(s, 0, out / 2)
        g = float(ground_z(x, y))
        g = g if math.isfinite(g) else w.base
        stations.append((s, g - w.base))
        for o in (edge, out - edge):
            x, y, _ = w.at(min(max(s, s0 + 0.1), s1 - 0.1), 0, o)
            post.cylinder((x, y, g - 0.3), 0.05, under + 0.3, segments=8)
    for (a, ga), (b, gb) in zip(stations[:-1], stations[1:], strict=True):
        def ring(z, a=a, b=b, ga=ga, gb=gb):
            return [w.at(a, ga + z, 0.0), w.at(b, gb + z, 0.0), w.at(b, gb + z, out),
                    w.at(a, ga + z, out)]
        lo, hi = ring(under), ring(top)
        roof.quad(*hi[::-1])
        soffit.quad(*lo)
        for j in range(4):
            k = (j + 1) % 4
            roof.quad(lo[k], lo[j], hi[j], hi[k])


def _loggia(w: _Wall, p: dict, colors: dict, s0, s1, z0, z1) -> int:
    """The room behind a hole in the wall, seen from outside. Returns its windows."""
    d, made = p.get("deep_m", 3.0), 0
    if not d:
        return 0
    back = w.mesh("loggia", p.get("color", colors["trim"]), roughness=0.9, texture="plaster",
                  tint=True)
    over = w.mesh("soffit", p.get("soffit", colors["trim"]), roughness=0.8)
    floor = w.mesh("loggia_floor", p.get("top", "#8a857a"), roughness=0.95)
    a, b, c, e = ((s0, 0.0), (s1, 0.0), (s1, -d), (s0, -d))
    lo, hi = ([w.at(s, z, o) for s, o in (a, b, c, e)] for z in (z0, z1))
    back.quad(lo[3], lo[2], hi[2], hi[3])
    back.quad(lo[0], lo[3], hi[3], hi[0])
    back.quad(lo[2], lo[1], hi[1], hi[2])
    floor.quad(*lo)
    over.quad(*hi[::-1])
    if "bay_m" in p:
        pane = w.mesh("loggia_glass", colors["glass"], "window", roughness=0.15, metallic=0.1)
        leaf = w.mesh("loggia_door", "#5a4a3c", "door", roughness=0.7)
        n = max(1, round((s1 - s0) / p["bay_m"]))
        bay = (s1 - s0) / n
        for i in range(n):
            mid = s0 + (i + 0.5) * bay
            if i % 3 == 1:
                w.bar(leaf, mid - 0.48, mid + 0.48, z0, min(z0 + 2.1, z1), -d, -d + 0.05)
            else:
                w.bar(pane, mid - 0.4 * bay, mid + 0.4 * bay, z0 + 0.95,
                      min(z0 + 2.3, z1 - 0.1), -d, -d + 0.05)
                made += 1
    if p.get("rail_m") and p.get("bars"):
        from .rails import add_rail

        x0, y0, z = w.at(s0, z0, -0.12)
        x1, y1, _ = w.at(s1, z0, -0.12)
        add_rail(w.scene, w.group, [(x0, y0), (x1, y1)], z, p.get("frame", "#4c4f4d"))
    elif p.get("rail_m"):
        w.bar(w.mesh("panel", colors["trim"], roughness=0.85, texture="plaster", tint=True),
              s0, s1, z0, z0 + p["rail_m"], -0.2, 0.0)
    return made


def _pediment(w: _Wall, p: dict, colors: dict, s0, s1) -> None:
    z0, z1, d, mid = *p["z"], p.get("deep_m", 0.4), (s0 + s1) / 2
    wall = w.mesh("front", p.get("color", colors["trim"]), roughness=0.9)
    cope = w.mesh("front", p.get("top", p.get("color", colors["trim"])), roughness=0.9)
    wall.add([w.at(s0, z0), w.at(s1, z0), w.at(mid, z1)], [[0, 1, 2]])
    wall.add([w.at(s1, z0, -d), w.at(s0, z0, -d), w.at(mid, z1, -d)], [[0, 1, 2]])
    for a, b in ((s0, mid), (mid, s1)):         # the coping up each side, standing out a little
        za, zb = (z0, z1) if a < mid else (z1, z0)
        c = [(a, za), (b, zb)]
        for out, turn in ((0.08, 1), (-d - 0.08, -1)):
            face = [w.at(s, z, out) for s, z in c] + [w.at(s, z + 0.18, out) for s, z in c[::-1]]
            cope.quad(*face[::turn])
        cope.quad(w.at(a, za + 0.18, 0.08), w.at(b, zb + 0.18, 0.08),
                  w.at(b, zb + 0.18, -d - 0.08), w.at(a, za + 0.18, -d - 0.08))
        cope.quad(w.at(b, zb, 0.08), w.at(a, za, 0.08), w.at(a, za, 0.0), w.at(b, zb, 0.0))
    if "wide_m" in p:
        h = p["wide_m"] / 2
        x, y, _ = w.at(mid, 0, -d / 2)
        cope.box((x, y, w.base + z1 - 0.35), (2 * h, d + 0.24, 0.62), w.yaw)


def _carried(w: _Wall, p: dict, colors: dict, s0, s1, ground_z) -> None:
    """A roof carried out from the wall: a solid one on posts, or glass strips in a frame."""
    z0, z1, out = *p["z"], p["out_m"]
    frame = w.mesh("metal", p.get("frame", colors["frame"]), roughness=0.5, metallic=0.2)

    def z_at(o):
        return z0 + (z1 - z0) * o / out

    if p["kind"] == "awning":
        clear = w.mesh("frosted", p.get("color", "#cfe0db"), "roof", roughness=0.35)
        for s in (s0, s1 - 0.12):
            w.bar(frame, s, s + 0.12, z1 - 0.3, z1, 0.0, out)
        n = max(2, round(out / p.get("bay_m", 0.8)))
        for i in range(n + 1):
            o = out * i / n
            w.bar(frame, s0, s1, z1 - 0.25, z1 - 0.02, max(o - 0.06, 0.0), min(o + 0.06, out))
        c = [w.at(s0, z1 - 0.06), w.at(s1, z1 - 0.06), w.at(s1, z1 - 0.06, out),
             w.at(s0, z1 - 0.06, out)]
        clear.quad(*c[::-1])
        clear.quad(*[(x, y, z - 0.02) for x, y, z in c])
        return
    grain = dict(texture="gravel", tint=True) if p.get("hip") else {}    # like the main roof
    top = w.mesh("roof_top", p.get("top", "#b9bab6"), "roof", roughness=0.9, **grain)
    wood = w.mesh("soffit", p.get("soffit", colors["trim"]), roughness=0.7)
    c = [(s0, 0.0), (s1, 0.0), (s1, out), (s0, out)]
    if p.get("hip"):                    # down to an eave on its two sides as well
        up = [w.at(s, z1, o) for s, o in c]
        run = min(out, (s1 - s0) / 2)
        a, b = w.at(s0 + run, z0), w.at(s1 - run, z0)
        top.quad(up[3], up[2], b, a)
        top.add([up[0], up[3], a], [[0, 1, 2]])
        top.add([up[2], up[1], b], [[0, 1, 2]])
    else:
        up = [w.at(s, z_at(o), o) for s, o in c]
        top.quad(*up[::-1])
    wood.quad(*[(x, y, z - THICK_M) for x, y, z in up])
    for i in range(4):
        j = (i + 1) % 4
        a, b = up[i], up[j]
        frame.quad((*b[:2], b[2] - THICK_M), (*a[:2], a[2] - THICK_M), a, b)
    n, inset = p.get("posts", 0), p.get("post_in_m", 1.0)
    for i in range(n):
        s = s0 + inset + (s1 - s0 - 2 * inset) * (i / (n - 1) if n > 1 else 0.5)
        x, y, z = w.at(s, z_at(out - inset), out - inset)
        g = float(ground_z(x, y))
        g = g if math.isfinite(g) and abs(g - w.base) < 3.0 else w.base
        frame.cylinder((x, y, g - 0.3), 0.11, z - THICK_M - g + 0.3, segments=10)


def build(scene, group: str, base: float, fronts, colors: dict, ground_z,
          reach: dict | None = None) -> int:
    """Every part of every front. Returns the number of panes."""
    made = 0
    for i, f in enumerate(fronts):
        a, b = f["line"][:2], f["line"][2:]
        n, d = wall_normal(a, b), max((reach or {}).get(i, 0.0), 0.0)
        line = [a[0] + n[0] * d, a[1] + n[1] * d, b[0] + n[0] * d, b[1] + n[1] * d]
        w = _Wall(scene, group, line, base)
        for p in f["parts"]:
            half = p.get("wide_m", 0.0) / 2
            places = [{**p, "s": [s - half, s + half]} for s in p["at"]] if "at" in p else [p]
            made += sum(_part(w, q, colors, ground_z) for q in places)
    return made


# ------------------------------------------------------------------------------- roof lights

def _light_region(spec: dict):
    deep = max(d for d, _ in spec["profile"])
    out = []
    for v in spec["lines"]:
        a, b = v[:2], v[2:]
        n = wall_normal(a, b)                 # the light falls away to the right of its line
        out.append(Polygon([a, b, (b[0] + n[0] * deep, b[1] + n[1] * deep),
                            (a[0] + n[0] * deep, a[1] + n[1] * deep)]))
    return unary_union(out).buffer(0.6, join_style=2)


def flatten(massing, spec: dict):
    """The roof under the lights at its own height, instead of the steps the lidar's levels
    make of a curve."""
    from .massing import Block

    region, foot = _light_region(spec), float(spec["foot_m"])
    under = [b for b in massing.blocks
             if b.polygon.intersection(region).area > 0.5 * b.polygon.area]
    if not under:
        return massing
    whole = unary_union([b.polygon for b in under]).minimum_rotated_rectangle
    under += [b for b in massing.blocks if not any(b is u for u in under)
              and b.polygon.area < 60 and b.polygon.intersection(whole).area
              > 0.6 * b.polygon.area]
    # The slits and holes the lidar's levels leave between them are closed: the hall fills its
    # own rectangle, and pieces of one height grow together.
    def knit(blocks, grow: float):
        g = unary_union([b.polygon.buffer(grow, join_style=2) for b in blocks]).buffer(
            -grow, join_style=2)
        return unary_union([Polygon(q.exterior, [h for h in q.interiors if Polygon(h).area > 40])
                            for q in getattr(g, "geoms", [g]) if q.geom_type == "Polygon"])

    keep: list = []
    rest = [b for b in massing.blocks if not any(b is u for u in under)]
    for b in sorted(rest, key=lambda b: -b.polygon.area):
        same = next((k for k in keep if abs(k[0].height - b.height) < 0.4), None)
        keep.append([b]) if same is None else same.append(b)
    solid = knit(massing.blocks, 0.8)
    keep = [Block(q, k[0].height) for k in keep for g in [knit(k, 0.8)]
            for q in getattr(g, "geoms", [g]) if q.area > 1.0]
    whole = whole.intersection(solid).difference(unary_union([b.polygon for b in keep]))
    whole = whole.buffer(-0.05, join_style=2).buffer(0.05, join_style=2)
    parts = [Block(g, foot) for g in getattr(whole, "geoms", [whole]) if g.area > 4.0]
    roof = massing.roof
    if roof is not None:
        import shapely
        r, c = np.nonzero(roof > foot)
        inside = shapely.contains_xy(region, massing.x0 + (c + 0.5) * massing.res,
                                     massing.y0 + (r + 0.5) * massing.res)
        roof = roof.copy()
        roof[r[inside], c[inside]] = foot
    return replace(massing, blocks=[*keep, *parts], roof=roof)


def lights(scene, group: str, base: float, spec: dict, glass_color: str) -> int:
    """Each light: an upright glazed face, a curved back and louvred ends."""
    skin = scene.mesh(group, "roof", scene.color_material(
        "light", spec["color"], roughness=0.5, metallic=0.2))
    end = scene.mesh(group, "building", scene.color_material(
        "grille", "#6f7678", roughness=0.6, metallic=0.2))
    profile = [(float(d), float(h)) for d, h in spec["profile"]]
    foot = float(spec["foot_m"])
    for v in spec["lines"]:
        w = _Wall(scene, group, v, base)
        glass = glazing.glass(scene, group, glass_color)
        back = [w.at(w.length, foot), w.at(0.0, foot)]
        top = profile[0][1]
        n = max(1, round(w.length / 2.0))
        for i in range(n):                    # the upright face, seen from behind the line
            a, b = w.length * i / n, w.length * (i + 1) / n
            glass.quad(w.at(b, foot + 0.3), w.at(a, foot + 0.3), w.at(a, top - 0.15),
                       w.at(b, top - 0.15))
        skin.quad(*back, w.at(0.0, foot + 0.3), w.at(w.length, foot + 0.3))
        skin.quad(w.at(w.length, top - 0.15), w.at(0.0, top - 0.15), w.at(0.0, top),
                  w.at(w.length, top))
        for (d0, h0), (d1, h1) in zip(profile[:-1], profile[1:], strict=True):
            skin.quad(w.at(0.0, h0, d0), w.at(0.0, h1, d1), w.at(w.length, h1, d1),
                      w.at(w.length, h0, d0))
            end.quad(w.at(0.0, foot, d0), w.at(0.0, foot, d1), w.at(0.0, h1, d1),
                     w.at(0.0, h0, d0))
            end.quad(w.at(w.length, foot, d1), w.at(w.length, foot, d0), w.at(w.length, h0, d0),
                     w.at(w.length, h1, d1))
    return len(spec["lines"])
