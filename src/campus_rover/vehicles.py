"""Cars drawn for this project: sedan, hatchback, SUV, minivan, pickup and delivery van.

The free car kits are toys -- square shoulders, painted-on windows -- and stretching one to a
real car's length does not change that. These are built the way a car's side view is drawn: a
silhouette in length and height, cut by its wheel arches and windows, then curved across the
width so the sides lean in above the belt line and round off at the nose and tail.

Sizes are the manufacturers' published figures for a common example of each kind on US roads.
The silhouettes are drawn to those sizes by eye, belong to no make, and carry no badge.
"""

from __future__ import annotations

import math

import numpy as np

from .assets import Asset, Primitive

# length x width x height in metres, and the wheelbase
CAR_SIZE_M = {
    "sedan": (4.88, 1.84, 1.45, 2.82),          # Toyota Camry
    "hatchback": (4.33, 1.80, 1.44, 2.74),      # Honda Civic hatchback
    "suv": (4.60, 1.86, 1.69, 2.69),            # Toyota RAV4
    "van": (5.17, 1.99, 1.80, 3.06),            # Toyota Sienna
    "pickup": (5.39, 1.90, 1.80, 3.24),         # Toyota Tacoma double cab
    "delivery": (5.59, 2.06, 2.54, 3.30),       # Ford Transit, medium roof
}

# Each outline runs from under the front bumper over the roof to under the back one:
# (share of the length from the tail, share of the height, what the strip after it is made of).
# `side` holds the windows seen from the side in the same shares; `front` is the share of the
# length at the front axle, `tyre` its radius in metres.
SHAPES = {
    "sedan": dict(
        front=0.800, tyre=0.335,
        top=[(0.965, 0.145, "dark"), (0.992, 0.21, "paint"), (1.0, 0.33, "grille"),
             (0.996, 0.43, "nose"), (0.982, 0.505, "paint"), (0.93, 0.565, "paint"),
             (0.82, 0.625, "paint"), (0.725, 0.665, "glass"), (0.575, 0.935, "paint"),
             (0.50, 0.985, "paint"), (0.42, 1.0, "paint"), (0.33, 0.985, "paint"),
             (0.265, 0.935, "glass"), (0.125, 0.745, "paint"), (0.06, 0.735, "paint"),
             (0.012, 0.715, "tail"), (0.0, 0.60, "paint"), (0.004, 0.42, "paint"),
             (0.0, 0.33, "dark"), (0.02, 0.17, "dark")],
        side=[[(0.695, 0.675), (0.575, 0.895), (0.46, 0.945), (0.46, 0.665)],
              [(0.445, 0.665), (0.445, 0.945), (0.34, 0.935), (0.285, 0.905), (0.225, 0.80),
               (0.235, 0.68)]]),
    "hatchback": dict(
        front=0.805, tyre=0.325,
        top=[(0.965, 0.145, "dark"), (0.992, 0.21, "paint"), (1.0, 0.33, "grille"),
             (0.996, 0.44, "nose"), (0.980, 0.52, "paint"), (0.92, 0.59, "paint"),
             (0.82, 0.65, "paint"), (0.745, 0.69, "glass"), (0.60, 0.935, "paint"),
             (0.50, 0.99, "paint"), (0.40, 1.0, "paint"), (0.25, 0.975, "paint"),
             (0.14, 0.925, "glass"), (0.03, 0.72, "paint"), (0.004, 0.69, "tail"),
             (0.0, 0.57, "paint"), (0.004, 0.40, "paint"), (0.0, 0.31, "dark"),
             (0.02, 0.17, "dark")],
        side=[[(0.715, 0.695), (0.60, 0.895), (0.47, 0.945), (0.47, 0.685)],
              [(0.455, 0.685), (0.455, 0.945), (0.27, 0.925), (0.175, 0.87), (0.165, 0.72)]]),
    "suv": dict(
        front=0.805, tyre=0.36,
        top=[(0.965, 0.15, "dark"), (0.992, 0.23, "paint"), (1.0, 0.36, "grille"),
             (0.998, 0.49, "nose"), (0.985, 0.565, "paint"), (0.93, 0.625, "paint"),
             (0.83, 0.66, "paint"), (0.755, 0.685, "glass"), (0.63, 0.93, "paint"),
             (0.53, 0.985, "paint"), (0.40, 1.0, "paint"), (0.18, 0.985, "paint"),
             (0.075, 0.95, "glass"), (0.022, 0.68, "paint"), (0.004, 0.64, "tail"),
             (0.0, 0.50, "paint"), (0.004, 0.38, "dark"), (0.0, 0.27, "dark"),
             (0.03, 0.17, "dark")],
        side=[[(0.725, 0.69), (0.625, 0.885), (0.49, 0.94), (0.49, 0.665)],
              [(0.475, 0.665), (0.475, 0.94), (0.285, 0.935), (0.285, 0.67)],
              [(0.265, 0.675), (0.265, 0.93), (0.14, 0.905), (0.095, 0.73)]]),
    "van": dict(
        front=0.805, tyre=0.355,
        top=[(0.97, 0.12, "dark"), (0.994, 0.19, "paint"), (1.0, 0.31, "grille"),
             (0.996, 0.43, "nose"), (0.98, 0.50, "paint"), (0.92, 0.565, "paint"),
             (0.85, 0.61, "paint"), (0.80, 0.64, "glass"), (0.645, 0.92, "paint"),
             (0.55, 0.975, "paint"), (0.40, 1.0, "paint"), (0.15, 0.985, "paint"),
             (0.05, 0.95, "glass"), (0.012, 0.65, "paint"), (0.002, 0.60, "tail"),
             (0.0, 0.46, "paint"), (0.004, 0.34, "paint"), (0.0, 0.25, "dark"),
             (0.03, 0.14, "dark")],
        side=[[(0.755, 0.655), (0.645, 0.86), (0.535, 0.915), (0.535, 0.62)],
              [(0.52, 0.62), (0.52, 0.915), (0.32, 0.925), (0.32, 0.625)],
              [(0.30, 0.63), (0.30, 0.925), (0.09, 0.895), (0.06, 0.70)]]),
    "pickup": dict(
        front=0.825, tyre=0.385, bed=(0.02, 0.385),
        top=[(0.965, 0.19, "dark"), (0.995, 0.26, "paint"), (1.0, 0.36, "grille"),
             (0.998, 0.53, "nose"), (0.988, 0.595, "paint"), (0.94, 0.635, "paint"),
             (0.83, 0.655, "paint"), (0.745, 0.675, "glass"), (0.645, 0.93, "paint"),
             (0.58, 0.985, "paint"), (0.50, 1.0, "paint"), (0.425, 0.985, "paint"),
             (0.40, 0.945, "glass"), (0.388, 0.70, "paint"), (0.386, 0.635, "paint"),
             (0.012, 0.635, "tail"), (0.004, 0.52, "paint"), (0.004, 0.35, "dark"),
             (0.0, 0.28, "dark"), (0.03, 0.21, "dark")],
        side=[[(0.715, 0.675), (0.64, 0.885), (0.545, 0.94), (0.545, 0.66)],
              [(0.53, 0.66), (0.53, 0.94), (0.435, 0.93), (0.415, 0.67)]]),
    "delivery": dict(
        front=0.815, tyre=0.35,
        top=[(0.965, 0.09, "dark"), (0.995, 0.145, "paint"), (1.0, 0.235, "grille"),
             (0.996, 0.345, "nose"), (0.98, 0.42, "paint"), (0.93, 0.47, "paint"),
             (0.885, 0.505, "glass"), (0.755, 0.82, "paint"), (0.70, 0.93, "paint"),
             (0.62, 0.985, "paint"), (0.45, 1.0, "paint"), (0.10, 0.99, "paint"),
             (0.012, 0.96, "paint"), (0.002, 0.55, "tail"), (0.0, 0.38, "paint"),
             (0.0, 0.18, "dark"), (0.02, 0.10, "dark")],
        side=[[(0.835, 0.525), (0.745, 0.745), (0.645, 0.745), (0.645, 0.50)]]),
}

# Colours a car park holds, with the share of cars that wear each: white, black, grey and
# silver lead every published count of car colours in North America, blue and red follow.
PAINTS = {
    "white": ((0.78, 0.78, 0.76), 0.34), "black": ((0.012, 0.012, 0.014), 0.20),
    "grey": ((0.10, 0.105, 0.115), 0.17), "silver": ((0.44, 0.45, 0.46), 0.13),
    "blue": ((0.025, 0.07, 0.20), 0.09), "red": ((0.30, 0.015, 0.015), 0.07),
}
# How often each kind turns up. No count of UH's car parks exists: an assumption.
KIND_SHARE = {"sedan": 0.27, "hatchback": 0.13, "suv": 0.31, "van": 0.08, "pickup": 0.18,
              "delivery": 0.03}
CHARACTER_M = 0.11       # the crease along the doors, this far below the windows
BEVEL_M = 0.055          # how far the rounded edge between the sides and the top reaches in
CREASE_DEG = 40.0        # corners of one look share a normal only across edges gentler than this
_DARK = ((0.017, 0.017, 0.018), 0.8, 0.0)
_METAL = ((0.42, 0.43, 0.44), 0.35, 0.7)
_LAMP = ((0.75, 0.77, 0.78), 0.12, 0.2)
# colour (linear), roughness, metallic. A car is drawn with six of them; "tyre", "rim" and
# "plate" are other names for one of the six.
LOOKS = {
    "glass": ((0.009, 0.012, 0.015), 0.08, 0.0), "dark": _DARK, "tyre": _DARK,
    "metal": _METAL, "rim": _METAL, "lamp": _LAMP, "plate": _LAMP,
    "tail": ((0.32, 0.01, 0.01), 0.2, 0.0),
}


class _Parts:
    """Triangles gathered by look, welded into one mesh a look at the end."""

    def __init__(self) -> None:
        self.tris: dict[str, list] = {}
        self.linings: dict[str, list[int]] = {}

    def add(self, look: str, tris) -> None:
        self.tris.setdefault(look, []).append(np.asarray(tris, float).reshape(-1, 3, 3))

    def quad(self, look: str, a, b, c, d) -> None:
        self.add(look, [(a, b, c), (a, c, d)])

    def both_sides(self, look: str, tris, lining: bool = False) -> None:
        """A piece of the left side and its mirror image on the right. A `lining` is the back of
        another piece: kept apart from it, or the shared corners would face nowhere at all."""
        t = np.asarray(tris, float).reshape(-1, 3, 3)
        for piece in (t, (t * (1, -1, 1))[:, ::-1]):
            self.add(look, piece)
            if lining:
                self.linings.setdefault(look, []).append(len(self.tris[look]) - 1)

    def facing(self, look: str, corners, out, mirrored: bool = True) -> None:
        """A flat, convex piece turned to face `out`, on the left and (mirrored) the right."""
        c = np.asarray(corners, float)
        normal = sum(np.cross(c[i] - c[0], c[i + 1] - c[0]) for i in range(1, len(c) - 1))
        if np.dot(normal, out) < 0:
            c = c[::-1]
        tris = [(c[0], c[i], c[i + 1]) for i in range(1, len(c) - 1)]
        tris = [t for t in tris
                if np.linalg.norm(np.cross(t[1] - t[0], t[2] - t[0])) > 1e-6]
        if tris:
            (self.both_sides if mirrored else self.add)(look, tris)

    def primitives(self, paint) -> list[Primitive]:
        out = []
        for look in sorted(self.tris):
            pts = np.vstack(self.tris[look]).reshape(-1, 3)
            back = self.linings.get(look, ())
            side = np.concatenate([np.full(len(t) * 3, float(i in back))
                                   for i, t in enumerate(self.tris[look])])
            _, index = np.unique(np.column_stack([np.round(pts, 4), side]), axis=0,
                                 return_inverse=True)
            corners, faces = _creased(pts, index.reshape(-1))
            ok = ((faces[:, 0] != faces[:, 1]) & (faces[:, 1] != faces[:, 2])
                  & (faces[:, 0] != faces[:, 2]))
            color, rough, metal = (paint, 0.28, 0.0) if look == "paint" else LOOKS[look]
            out.append(Primitive(corners, faces[ok], None, tuple(color),
                                 roughness=rough, metallic=metal))
        return out


def _creased(pts: np.ndarray, place: np.ndarray):
    """(vertices, faces) from triangle corners: corners in one place become one vertex only
    where their triangles turn less than `CREASE_DEG` from one another."""
    t = pts.reshape(-1, 3, 3)
    n = np.cross(t[:, 1] - t[:, 0], t[:, 2] - t[:, 0])
    n /= np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-12)
    limit = math.cos(math.radians(CREASE_DEG))
    seen: dict[int, list] = {}
    keep: list[int] = []
    index = np.empty(len(pts), int)
    for i, at in enumerate(place.tolist()):
        nx, ny, nz = n[i // 3].tolist()
        for mx, my, mz, vertex in seen.setdefault(at, []):
            if nx * mx + ny * my + nz * mz > limit:
                index[i] = vertex
                break
        else:
            seen[at].append((nx, ny, nz, len(keep)))
            index[i] = len(keep)
            keep.append(i)
    return pts[keep], index.reshape(-1, 3)


def _half_width(x, z, length, width, height, belt):
    """Half the car's width at a point of its side view."""
    x, z = np.asarray(x, float), np.asarray(z, float)
    ends = np.clip(np.abs(x) / (length / 2), 0.0, 1.0)
    plan = 1.0 - 0.17 * ends ** 7                      # rounded nose and tail, seen from above
    low = np.clip((0.55 * belt - z) / (0.55 * belt), 0.0, 1.0)
    lean = np.clip((z - belt) / max(height - belt, 0.1), 0.0, 1.0)
    shape = 1.0 - 0.07 * low ** 2 - 0.02 * np.clip(z / belt, 0, 1) ** 4 - 0.19 * lean ** 1.25
    # the character line: the doors stand a little proud below it
    line = (np.clip((belt - CHARACTER_M + 0.012 - z) / 0.012, 0.0, 1.0)
            * np.clip((z - 0.5 * belt) / (0.25 * belt), 0.0, 1.0))
    return width / 2 * plan * shape + 0.012 * line


def _cut(region, xs, zs):
    """A side-view region as triangles cut at the lines `xs` and `zs`, so that it can be bent
    across the width: lines stand close only where the surface bends."""
    import shapely
    from shapely.geometry import box

    from .meshkit import triangulate_polygon

    if region.is_empty:
        return np.zeros((0, 3, 2))
    x0, z0, x1, z1 = region.bounds
    xs = [x0, *[x for x in xs if x0 < x < x1], x1]
    zs = [z0, *[z for z in zs if z0 < z < z1], z1]
    out = []
    for xa, xb in zip(xs, xs[1:], strict=False):
        for za, zb in zip(zs, zs[1:], strict=False):
            piece = shapely.intersection(region, box(xa, za, xb, zb))
            for g in getattr(piece, "geoms", [piece]):
                if g.geom_type != "Polygon" or g.area < 1e-6:
                    continue
                v, f = triangulate_polygon(g)
                t = np.asarray(v, float)[:, :2][np.asarray(f)]
                a, b = t[:, 1] - t[:, 0], t[:, 2] - t[:, 0]
                turn = a[:, 0] * b[:, 1] - a[:, 1] * b[:, 0]
                t[turn < 0] = t[turn < 0][:, ::-1]
                out.append(t)
    return np.vstack(out) if out else np.zeros((0, 3, 2))


def _wheel(parts: _Parts, x: float, y: float, r: float, wide: float = 0.215, seg: int = 18,
           plain: bool = False):
    """A tyre, an alloy rim with five spokes and a dark brake behind them; outside at +y."""
    a = np.linspace(0, 2 * math.pi, seg, endpoint=False)
    ring = np.c_[np.cos(a), np.sin(a)]

    def row(rad, dy):
        return np.c_[x + ring[:, 0] * rad, np.full(seg, y + dy), r + ring[:, 1] * rad]

    def turned(look, profile):
        rows = [row(rad, dy) for rad, dy in profile]
        tris = []
        for p, q in zip(rows, rows[1:], strict=False):
            for i in range(seg):
                j = (i + 1) % seg
                tris += [(p[i], q[i], q[j]), (p[i], q[j], p[j])]
        parts.both_sides(look, tris)

    def cap(look, rad, dy, middle):
        p = row(rad, dy)
        hub = (x, y + middle, r)
        parts.both_sides(look, [(p[i], hub, p[(i + 1) % seg]) for i in range(seg)])

    rim = r * 0.66
    if plain:
        turned("dark", [(r, -wide), (r, 0.0), (rim, 0.0)])
        cap("metal", rim, 0.0, -0.01)
        return
    turned("dark", [(r * 0.90, -wide), (r, -wide + 0.03), (r, -0.03), (r * 0.95, -0.006),
                    (rim, 0.0)])
    turned("metal", [(rim, 0.0), (rim * 0.93, -0.012), (rim * 0.90, -0.06)])
    cap("dark", rim * 0.90, -0.06, -0.06)
    spokes = []
    for k in range(5):
        c, s = math.cos(2 * math.pi * k / 5 + 0.3), math.sin(2 * math.pi * k / 5 + 0.3)

        def at(along, across, dy, c=c, s=s):
            return (x + c * along - s * across, y + dy, r + s * along + c * across)

        spokes += [(at(0.0, 0.045, -0.018), at(rim * 0.94, 0.028, -0.010),
                    at(rim * 0.94, -0.028, -0.010)),
                   (at(0.0, 0.045, -0.018), at(rim * 0.94, -0.028, -0.010),
                    at(0.0, -0.045, -0.018))]
    parts.both_sides("metal", spokes)
    a = np.linspace(0, 2 * math.pi, 10, endpoint=False)
    parts.both_sides("metal", [((x + 0.06 * math.cos(p), y - 0.016, r + 0.06 * math.sin(p)),
                                (x, y - 0.006, r),
                                (x + 0.06 * math.cos(q), y - 0.016, r + 0.06 * math.sin(q)))
                               for p, q in zip(a, np.roll(a, -1), strict=True)])


class _End:
    """The nose (`end` 1) or tail (-1) as a surface, for what is laid on it: lamps, grille,
    plates. `a` runs across the car, 0 in the middle, 1 at the rounded edge."""

    def __init__(self, end: int, rows, length: float) -> None:
        keep = [(x, z, yt, ix, yin) for x, z, yt, ix, yin in rows if x * end > 0.33 * length]
        keep.sort(key=lambda k: k[1])
        self.end, self.length = end, length
        self.x, self.z, self.yt, self.ix, self.yin = (np.array(v) for v in zip(*keep, strict=True))

    def at(self, a: float, z: float, out: float = 0.0):
        x = float(np.interp(z, self.z, self.x))
        bow = 0.05 * (1 - a ** 2) * np.clip(abs(x) / (self.length / 2) - 0.8, 0, 0.2) / 0.2
        x += self.end * (float(bow) - 0.05 * (abs(x) > 0.4 * self.length) + out)
        return (x, a * float(np.interp(z, self.z, self.yt)), z)

    def a_of(self, y: float, z: float) -> float:
        return y / float(np.interp(z, self.z, self.yt))

    def shares(self, z0: float, z1: float) -> list[float]:
        """0 to 1 up the piece from `z0` to `z1`, broken where the face under it bends: a flat
        piece across a bend would sink into the body."""
        bends = [(z - z0) / (z1 - z0) for z in self.z if z0 + 0.008 < z < z1 - 0.008]
        return sorted({0.0, 1.0, *(float(b) for b in bends)})

    def patch(self, parts, look: str, a0: float, a1: float, z0: float, z1: float, out: float,
              steps: int = 2) -> None:
        """A rectangle on the face, `a` from `a0` to `a1` (mirrored)."""
        across = np.linspace(a0, a1, steps + 1)
        up = [z0 + (z1 - z0) * t for t in self.shares(z0, z1)]
        for p, q in zip(across, across[1:], strict=False):
            for za, zb in zip(up, up[1:], strict=False):
                parts.facing(look, [self.at(p, za, out), self.at(q, za, out),
                                    self.at(q, zb, out), self.at(p, zb, out)], (self.end, 0, 0))

    def wrap(self, parts, look: str, half, a0: float, z0: float, z1: float, back: float,
             out: float, fine: bool = True) -> None:
        """A lamp from `a0` across the face, round the corner and `back` along the side,
        narrowing as it goes."""
        up = self.shares(z0, z1)

        def on_face(a):
            return [self.at(a, z0 + (z1 - z0) * t, out) for t in up]

        def corner():
            points = []
            for t in up:
                z = z0 + (z1 - z0) * t
                ix = float(np.interp(z, self.z, self.ix))
                points.append((ix, float(half(ix, z)) + out + 0.002, z))
            return points

        def on_side(share):
            foot, head = z0 + (z1 - z0) * 0.45 * share, z1 - (z1 - z0) * 0.05 * share
            points = []
            for t in up:
                z = foot + (head - foot) * t
                x = float(np.interp(z, self.z, self.ix)) - self.end * back * share
                points.append((x, float(half(x, z)) + out, z))
            return points

        columns = [(on_face(a), (self.end, 0, 0))
                   for a in ([a0, (a0 + 1) / 2, 1.0] if fine else [a0, 1.0])]
        columns.append((corner(), (self.end, 1, 0)))
        columns += [(on_side(share), (0, 1, 0)) for share in ((0.5, 1.0) if fine else (1.0,))]
        for (p, n), (q, m) in zip(columns, columns[1:], strict=False):
            face = np.add(n, m)
            for i in range(len(up) - 1):
                parts.facing(look, [p[i], q[i], q[i + 1]], face)
                parts.facing(look, [p[i], q[i + 1], p[i + 1]], face)


def build(kind: str, paint: str = "white", lod: int = 0) -> Asset:
    """One car, nose toward +x, standing on z = 0. `lod` 1 is for a car park seen from afar:
    the same outline and materials with plain wheels and no small fittings.

    Lamps, grille, plates, handles, mirrors and wipers are drawn by eye where cars carry them
    (guesses: no make is copied); the plates are a US 12 x 6 inch plate, blank."""
    from shapely.geometry import LineString, Point, Polygon, box
    from shapely.ops import unary_union

    length, width, height, wheelbase = CAR_SIZE_M[kind]
    spec = SHAPES[kind]
    parts = _Parts()
    fine = not lod

    def to_m(p):
        return (p[0] - 0.5) * length, p[1] * height

    top = [(*to_m(p), p[2]) for p in spec["top"]]
    outline = np.array([p[:2] for p in top])
    windows = [Polygon([to_m(p) for p in w]) for w in spec["side"]]
    belt = min(w.bounds[1] for w in windows)

    def half(x, z):
        return _half_width(x, z, length, width, height, belt)

    # The side: the outline drawn in by the rounded edge, less arches and windows.
    body = Polygon(outline)
    side = body.buffer(-BEVEL_M, join_style=1, quad_segs=4)
    side = max(getattr(side, "geoms", [side]), key=lambda g: g.area)
    r = spec["tyre"]
    reach = r + 0.055
    axles = ((spec["front"] - 0.5) * length, (spec["front"] - 0.5) * length - wheelbase)
    arch = unary_union([Point(ax, r).buffer(reach, 6 if fine else 2) for ax in axles]
                       + [box(ax - reach, -1, ax + reach, r * 0.6) for ax in axles])
    glazed = unary_union(windows).intersection(side.buffer(-0.02))
    sill = min(z for _, z, _ in top)
    trim = box(-length, -1, length, sill + 0.085 * height).intersection(side)
    # Door edges, drawn as the thin dark gaps they are.
    gaps = []
    if fine:
        for w in windows[:2]:
            cx = w.bounds[0] - 0.012
            gaps.append(LineString([(cx, sill + 0.1 * height), (cx, belt)]).buffer(0.005, 1))
        front_edge = windows[0].bounds[2] - 0.03
        gaps.append(LineString([(front_edge, sill + 0.1 * height), (front_edge, belt)])
                    .buffer(0.005, 1))
    gaps = unary_union(gaps).intersection(side)
    regions = {"glass": glazed, "dark": unary_union([trim, gaps])}
    regions["paint"] = side.difference(unary_union(list(regions.values())))
    # lines close at the rounded nose and tail, wide along the flat of the doors
    ends = (0.08, 0.22, 0.34, 0.41, 0.465) if fine else (0.38,)
    xs = sorted(s * e * length for s in (-1, 1) for e in ends)
    line = belt - CHARACTER_M
    zs = [0.55 * belt, 0.75 * belt, line, line + 0.012, belt] if fine else [belt]
    zs += [belt + (height - belt) * k for k in ((0.35, 0.7) if fine else (0.55,))]
    for look, region in regions.items():
        t = _cut(region.difference(arch), xs, zs)
        if len(t):
            y = half(t[..., 0], t[..., 1])
            # (x, z) turning left seen from the left of the car means turning right from outside
            parts.both_sides(look, np.stack([t[..., 0], y, t[..., 1]], axis=-1)[:, ::-1])
    # Wheel wells: the arch edge turned inwards, and a dark wall behind the wheel.
    edge = arch.boundary.intersection(side)
    for part in getattr(edge, "geoms", [edge]):
        c = np.array(part.coords)
        for (xa, za), (xb, zb) in zip(c[:-1], c[1:], strict=True):
            ya, yb = float(half(xa, za)), float(half(xb, zb))
            q = [(xa, ya, za), (xb, yb, zb), (xb, yb - 0.3, zb), (xa, ya - 0.3, za)]
            parts.both_sides("dark", [(q[0], q[1], q[2]), (q[0], q[2], q[3])])
            if fine:
                parts.both_sides("dark", [(q[2], q[1], q[0]), (q[3], q[2], q[0])], lining=True)
    well = _cut(arch.intersection(side), [], [])
    parts.both_sides("dark", np.stack([well[..., 0], np.full(well.shape[:2], width / 2 - 0.29),
                                       well[..., 1]], axis=-1)[:, ::-1])
    if fine:                                # the lip of each arch: body colour, black on a truck
        lip = "dark" if kind in ("suv", "pickup") else "paint"
        start = math.asin((max(sill, 0.6 * r) + 0.01 - r) / reach)
        for ax in axles:
            for p, q in zip(*(lambda v: (v[:-1], v[1:]))(np.linspace(start, math.pi - start, 13)),
                            strict=True):
                def ring(a, rad, proud, ax=ax):
                    x, z = ax + rad * math.cos(a), r + rad * math.sin(a)
                    return (x, float(half(x, z)) + proud, z)

                inner = [ring(p, reach - 0.006, 0.014), ring(q, reach - 0.006, 0.014)]
                parts.facing(lip, [inner[0], inner[1], ring(q, reach + 0.04, 0.001),
                                   ring(p, reach + 0.04, 0.001)], (0, 1, 0))
                mid = (p + q) / 2
                parts.facing(lip, [inner[0], inner[1], ring(q, reach - 0.006, -0.03),
                                   ring(p, reach - 0.006, -0.03)],
                             (-math.cos(mid), 0, -math.sin(mid)))

    # Over the top, nose to tail: a strip across the car between the two rounded edges.
    # (its foot laps 15 mm over the side panel: two edges cut differently leave cracks)
    lap = body.buffer(-BEVEL_M - 0.015, join_style=1)
    lap = max(getattr(lap, "geoms", [lap]), key=lambda g: g.area).exterior
    inner = np.array([lap.interpolate(lap.project(Point(p))).coords[0] for p in outline])
    across = np.array([1.0, 0.72, -0.72, -1.0] if lod
                      else [1.0, 0.72, 0.36, 0.0, -0.36, -0.72, -1.0])
    rows, faces_of_ends = [], []
    for (x, z), (ix, iz) in zip(outline, inner, strict=True):
        y_in = float(half(ix, iz)) + 0.003
        y_top = max(y_in - BEVEL_M, 0.05)
        crown = 0.022 * (1 - across ** 2) if z > 0.6 * height else 0.0 * across
        # The nose and tail bow outwards in the middle, seen from above.
        bow = 0.05 * (1 - across ** 2) * np.clip(abs(x) / (length / 2) - 0.8, 0, 0.2) / 0.2
        rows.append((np.c_[x + np.sign(x) * bow - np.sign(x) * 0.05 * (abs(x) > 0.4 * length),
                           across * y_top, z + crown], (ix, y_in, iz)))
        faces_of_ends.append((x, z, y_top, ix, y_in))
    for i in range(len(rows) - 1):
        (p, pe), (q, qe) = rows[i], rows[i + 1]
        look = top[i][2]
        look = "paint" if look in ("grille", "nose", "tail") else look
        for k in range(len(across) - 1):
            outer = k in (0, len(across) - 2)
            if look == "glass" and outer:
                # a pillar beside the windscreen, two thirds of the strip glass
                m0, m1 = p[k] * 0.72 + p[k + 1] * 0.28, q[k] * 0.72 + q[k + 1] * 0.28
                if k:
                    m0, m1 = p[k] * 0.28 + p[k + 1] * 0.72, q[k] * 0.28 + q[k + 1] * 0.72
                first, second = ("paint", "glass") if k == 0 else ("glass", "paint")
                parts.quad(first, q[k], m1, m0, p[k])
                parts.quad(second, m1, q[k + 1], p[k + 1], m0)
                continue
            parts.quad(look, q[k], q[k + 1], p[k + 1], p[k])
        rim_look = "paint" if look == "glass" else look
        parts.both_sides(rim_look, [(q[0], p[0], pe), (qe, q[0], pe)])
    # Underneath, so that nobody sees through it.
    under = [(sx * length * 0.465, sy * width * 0.4, sill)
             for sx, sy in ((-1, -1), (-1, 1), (1, 1), (1, -1))]
    parts.quad("dark", *under)

    # ---- the two ends ------------------------------------------------------------------
    nose_i = next(i for i, p in enumerate(top) if p[2] == "nose")
    grille_i = next(i for i, p in enumerate(top) if p[2] == "grille")
    tail_i = next(i for i, p in enumerate(top) if p[2] == "tail")
    front, rear = _End(1, faces_of_ends, length), _End(-1, faces_of_ends, length)

    # headlamps: a dark housing with a bright lens in it, both wrapping round the corner
    z0, z1 = top[nose_i][1] - 0.025 * height, top[nose_i + 1][1]
    if fine:
        front.wrap(parts, "dark", half, 0.55, z0 - 0.015, z1 + 0.008, 0.30, 0.007)
        front.wrap(parts, "lamp", half, 0.62, z0 + 0.008, z1 - 0.012, 0.23, 0.013)
    else:
        front.wrap(parts, "lamp", half, 0.58, z0, z1, 0.26, 0.01, fine=False)
    # grille: a dark mouth in a bright frame with three bars; an intake under it
    g0, g1 = top[grille_i][1] + 0.01, z1 - 0.012
    front.patch(parts, "dark", 0.0, 0.50, g0, g1, 0.008, 2 if fine else 1)
    bars = [(g0, 0.014), (g1 - 0.014, 0.014)] + [(g0 + (g1 - g0) * k, 0.01)
                                                  for k in (0.27, 0.50, 0.73)]
    for z, thick in bars if fine else bars[1::2]:
        front.patch(parts, "metal", 0.0, 0.50, z, z + thick, 0.013, 2 if fine else 1)
    i0, i1 = top[1][1] + 0.015, top[grille_i][1] - 0.035
    if fine:
        front.patch(parts, "metal", 0.50, 0.525, g0, g1, 0.013, 1)
        front.patch(parts, "dark", 0.0, 0.62, i0, i1, 0.008)
        front.patch(parts, "dark", 0.74, 0.90, i0 + 0.02, i1, 0.008, 1)      # side vents
    # tail lamps, round the corner too, with the white reversing lamp at their foot
    t0, t1 = top[tail_i + 1][1], top[tail_i][1] - 0.01 * height
    if kind == "pickup":
        t0, t1 = 0.44 * height, top[tail_i][1] - 0.012
    rear.wrap(parts, "tail", half, 0.64, t0, t1, 0.22, 0.012, fine=fine)
    if fine:                                # a black surround: red lamps on red paint
        rear.wrap(parts, "dark", half, 0.60, t0 - 0.014, t1 + 0.012, 0.25, 0.006)
        rear.patch(parts, "lamp", 0.66, 0.84, t0 + 0.022, t0 + 0.05, 0.018, 1)
    # plates, framed, blank
    for surface, z in ((front, (i0 + g0) / 2 - 0.01),
                       (rear, (t0 - 0.09) if kind != "pickup" else 0.50 * height)):
        if fine:
            a = surface.a_of(0.17, z)
            surface.patch(parts, "dark", 0.0, a, z - 0.09, z + 0.09, 0.018, 1)
        a = surface.a_of(0.152, z)
        surface.patch(parts, "lamp", 0.0, a, z - 0.076, z + 0.076, 0.022 if fine else 0.014, 1)
    if kind == "pickup":                    # the tailgate: its gap all round, and the handle
        gate = (0.37 * height, t1 - 0.02)
        rear.patch(parts, "dark", 0.0, 0.60, gate[0], gate[0] + 0.012, 0.007, 1)
        if fine:
            rear.patch(parts, "dark", 0.60, 0.615, gate[0], gate[1], 0.007, 1)
            rear.patch(parts, "dark", 0.0, 0.60, gate[1], gate[1] + 0.012, 0.007, 1)
            rear.patch(parts, "dark", 0.0, 0.11, gate[1] - 0.075, gate[1] - 0.035, 0.018, 1)

    if "bed" in spec:                       # the pickup's open bed: a dark tray let into the top
        u0, u1 = spec["bed"]
        x0, x1 = (u0 - 0.5) * length + 0.05, (u1 - 0.5) * length - 0.06
        z = 0.635 * height + 0.028
        w = float(half((x0 + x1) / 2, z)) - BEVEL_M - 0.06
        parts.quad("dark", (x0, -w, z), (x1, -w, z), (x1, w, z), (x0, w, z))
    for ax in axles:
        _wheel(parts, ax, float(half(ax, r)) - 0.012, r, seg=8 if lod else 18, plain=bool(lod))

    def on_side(look, x0, x1, za, zb, proud):
        parts.facing(look, [(x, float(half(x, z)) + proud, z)
                            for x, z in ((x0, za), (x1, za), (x1, zb), (x0, zb))], (0, 1, 0))

    if fine:                                # door handles: a dark hollow and a grip over it
        for w in windows[:2]:
            x, z = w.bounds[0] + 0.07, belt - 0.052
            on_side("dark", x, x + 0.17, z - 0.026, z + 0.022, 0.004)
            y0 = float(half(x + 0.08, z)) + 0.004
            y1 = y0 + 0.022
            a, b = x + 0.015, x + 0.155
            grip = [(a, y0, z - 0.012), (b, y0, z - 0.012), (b, y0, z + 0.012),
                    (a, y0, z + 0.012)]
            proud = [(p[0] + (0.012 if p[0] == a else -0.012), y1, p[2]) for p in grip]
            parts.facing("paint", proud, (0, 1, 0))
            for i in range(4):
                j = (i + 1) % 4
                out = np.add(grip[i], grip[j]) / 2 - (x + 0.085, y0, z)
                parts.facing("paint", [grip[i], grip[j], proud[j], proud[i]], out)
    if kind == "van":                       # the rail the sliding door runs on
        on_side("dark", -length / 2 + 0.22, windows[1].bounds[0] - 0.02, belt - 0.07,
                belt - 0.048, 0.006)

    # Door mirrors at the foot of the windscreen: a body-coloured cap on a dark arm.
    mx, mz = windows[0].bounds[2] - 0.10, belt + 0.085
    my = float(half(mx, mz))
    cap = [(-0.055, -0.05), (0.04, -0.065), (0.095, -0.035), (0.095, 0.04), (0.05, 0.068),
           (-0.055, 0.055)] if fine else [(-0.055, -0.06), (0.095, -0.045), (0.095, 0.055),
                                          (-0.055, 0.06)]
    cy = my + (0.085 if fine else 0.06)      # far off the cap sits on the body, armless
    back = [(mx - 0.05, cy + u, mz + v) for u, v in cap]
    nose = [(mx + 0.05, cy + u * 0.6 + 0.008, mz + v * 0.6) for u, v in cap]
    parts.facing("glass", back, (-1, 0, 0))
    parts.facing("paint", nose, (1, 0, 0))
    for i in range(len(cap)):
        j = (i + 1) % len(cap)
        out = np.add(back[i], back[j]) / 2 - (mx - 0.05, cy, mz)
        parts.facing("paint", [back[i], back[j], nose[j], nose[i]], out)
    if fine:
        for dz, up in ((-0.03, -1), (0.005, 1)):
            parts.facing("dark", [(mx - 0.03, my - 0.02, mz + dz), (mx + 0.03, my - 0.02, mz + dz),
                                  (mx + 0.02, my + 0.04, mz + dz), (mx - 0.02, my + 0.04, mz + dz)],
                         (0, 0, up))
        lo, hi = mz - 0.03, mz + 0.005
        parts.facing("dark", [(mx + 0.03, my - 0.02, lo), (mx + 0.03, my - 0.02, hi),
                              (mx + 0.02, my + 0.04, hi), (mx + 0.02, my + 0.04, lo)], (1, 0, 0))

    if fine:                                # wipers lying at the foot of the windscreen
        i = next(i for i, p in enumerate(top) if p[2] == "glass")
        low, high = outline[i], outline[i + 1]
        slope = (high - low) / np.linalg.norm(high - low)
        normal = np.array([slope[1], 0.0, -slope[0]])

        def screen(a, t, proud=0.014):
            p = rows[i][0][:, :] * (1 - t) + rows[i + 1][0][:, :] * t
            order = np.argsort(p[:, 1])
            x = float(np.interp(a * p[:, 1].max(), p[order, 1], p[order, 0]))
            z = float(np.interp(a * p[:, 1].max(), p[order, 1], p[order, 2]))
            return np.array([x, a * p[:, 1].max(), z]) + normal * proud

        for a0, a1 in ((0.72, 0.02), (-0.04, -0.68)):
            p, q = screen(a0, 0.05), screen(a1, 0.18)
            parts.facing("dark", [p, q, screen(a1, 0.23), screen(a0, 0.085)], normal,
                         mirrored=False)
    if kind == "suv" and fine:              # roof rails
        xs_rail = np.linspace(-0.31 * length, 0.015 * length, 4)
        heights = sorted((x, z) for x, z in outline if z > 0.8 * height)
        y = 0.66 * float(half(-0.1 * length, height - 0.1))
        pts = [(x, float(np.interp(x, *zip(*heights, strict=True))) + 0.033) for x in xs_rail]
        for (xa, za), (xb, zb) in zip(pts, pts[1:], strict=False):
            for dy, out in ((-0.018, (0, -1, 0)), (0.018, (0, 1, 0))):
                parts.facing("dark", [(xa, y + dy, za - 0.012), (xb, y + dy, zb - 0.012),
                                      (xb, y + dy, zb + 0.012), (xa, y + dy, za + 0.012)], out)
            parts.facing("dark", [(xa, y - 0.018, za + 0.012), (xb, y - 0.018, zb + 0.012),
                                  (xb, y + 0.018, zb + 0.012), (xa, y + 0.018, za + 0.012)],
                         (0, 0, 1))
        for x, z in (pts[0], pts[-1]):
            for dx, out in ((-0.05, (-1, 0, 0)), (0.05, (1, 0, 0))):
                parts.facing("dark", [(x + dx, y - 0.018, z - 0.05), (x + dx, y + 0.018, z - 0.05),
                                      (x, y + 0.018, z + 0.012), (x, y - 0.018, z + 0.012)],
                             (out[0], 0, 1))
    name = f"car_{kind}_{paint}" + ("_far" if lod else "")
    return Asset(name, "car", parts.primitives(PAINTS[paint][0]),
                 {"source": "drawn for this project", "licence": "own work", "kind": kind,
                  "paint": paint, "size_m": list(CAR_SIZE_M[kind][:3])})


class Fleet:
    """Draws cars by the shares above, building each kind and colour once."""

    def __init__(self) -> None:
        self.built: dict[tuple[str, str, int], Asset] = {}

    def pick(self, rng, lod: int = 0) -> Asset:
        kinds, paints = list(KIND_SHARE), list(PAINTS)
        kind = kinds[rng.choice(len(kinds), p=[KIND_SHARE[k] for k in kinds])]
        paint = paints[rng.choice(len(paints), p=[PAINTS[p][1] for p in paints])]
        if kind == "delivery":
            paint = "white"
        key = (kind, paint, lod)
        if key not in self.built:
            self.built[key] = build(kind, paint, lod)
        return self.built[key]


# Mopeds, to Honda's published Metropolitan (NCW50): 1.65 m long, 0.67 wide, 1.03 high,
# wheelbase 1.18, seat 0.72, 80/100-10 tyres. Colours: black and tan stand in UH photo 1049_02;
# teal, red, pale blue and white in the walk photographs 115_114 and 114_115 (shades by eye).
MOPED_PAINTS = {"black": "#1d1e21", "tan": "#b79b84", "white": "#dcdcd6", "teal": "#4fc2b4",
                "red": "#a3161c", "blue": "#a9cfe0"}
MOPED_WHEEL_M, MOPED_BASE_M = 0.207, 1.18


def _loft(rings, ends: bool = True):
    """A skin over rings of as many points each, closed at both ends. The skin shares its
    corners, so it shades round; each end has its own, so its rim stays crisp."""
    rings = [np.asarray(r, float) for r in rings]
    n = len(rings[0])
    verts = np.vstack(rings)
    faces = []
    for k in range(len(rings) - 1):
        for i in range(n):
            a, b = k * n + i, k * n + (i + 1) % n
            faces += [(a, b, b + n), (a, b + n, a + n)]
    faces = np.array(faces)
    if ends:
        for ring, turn in ((rings[0], -1), (rings[-1], 1)):
            cap = [(0, i, i + 1) if turn > 0 else (0, i + 1, i) for i in range(1, n - 1)]
            faces = np.vstack([faces, np.array(cap) + len(verts)])
            verts = np.vstack([verts, ring])
    t = verts[faces]
    if np.einsum("ij,ij->i", t[:, 0], np.cross(t[:, 1], t[:, 2])).sum() < 0:
        faces = faces[:, ::-1]
    return verts, faces


def _round_ring(u0: float, u1: float, half: float):
    """An eight-cornered rounded section: (across, along the other way)."""
    mid, h = (u0 + u1) / 2, (u1 - u0) / 2
    return [(c * half, mid + s * h) for c, s in
            ((1, -0.55), (1, 0.55), (0.55, 1), (-0.55, 1), (-1, 0.55), (-1, -0.55),
             (-0.55, -1), (0.55, -1))]


def moped(paint: str = "black", crate: bool = False) -> Asset:
    """A step-through 50 cc scooter facing +x, upright; `crate` adds a milk crate on the rack.
    The shape of its cowls is drawn by eye from the photographs named at `MOPED_PAINTS`."""
    from .furniture import _box, _drawn, _prim, _rod, _slab, _wheel_ring

    r, rear, front = MOPED_WHEEL_M, -MOPED_BASE_M / 2, MOPED_BASE_M / 2

    def lengthwise(sections):          # (x, z low, z high, half width)
        return _loft([[(x, y, z) for y, z in _round_ring(lo, hi, w)] for x, lo, hi, w in sections])

    def upright(sections):             # (z, x back, x front, half width)
        return _loft([[(x, y, z) for y, x in _round_ring(lo, hi, w)] for z, lo, hi, w in sections])

    tyres = [_wheel_ring(x, r, r, 0.045, 12, 6) for x in (rear, front)]
    hubs = [_rod((x, -0.04, r), (x, 0.04, r), 0.12, 12) for x in (rear, front)]
    guard = []                                  # the front mudguard, an arc over the wheel
    for deg in (20, 50, 80, 110, 140):
        c, sn = math.cos(math.radians(deg)), math.sin(math.radians(deg))
        guard.append([(front + c * rad, y, r + sn * rad)
                      for rad, y in ((r + 0.025, -0.075), (r + 0.06, -0.045), (r + 0.06, 0.045),
                                     (r + 0.025, 0.075))])
    body = [
        lengthwise([(-0.81, 0.55, 0.66, 0.05), (-0.72, 0.44, 0.70, 0.13),
                    (-0.50, 0.33, 0.70, 0.175), (-0.25, 0.27, 0.68, 0.17),
                    (-0.08, 0.26, 0.64, 0.14)]),                        # tail and side panels
        upright([(0.22, 0.20, 0.36, 0.13), (0.34, 0.28, 0.45, 0.19), (0.62, 0.37, 0.53, 0.20),
                 (0.80, 0.39, 0.52, 0.14), (0.90, 0.38, 0.47, 0.08)]),  # leg shield and nose
        lengthwise([(0.28, 0.92, 0.99, 0.07), (0.38, 0.89, 1.04, 0.14),
                    (0.50, 0.91, 1.01, 0.09)]),                         # head cover
        _loft(guard)]
    black = [lengthwise([(-0.12, 0.20, 0.27, 0.16), (0.28, 0.20, 0.28, 0.14)]),   # floor
             lengthwise([(-0.68, 0.70, 0.75, 0.06), (-0.60, 0.69, 0.78, 0.13),
                         (-0.30, 0.68, 0.75, 0.13), (-0.10, 0.65, 0.73, 0.11),
                         (0.02, 0.63, 0.68, 0.06)]),                              # seat
             _rod((0.40, 0, 0.95), (0.37, -0.29, 0.97), 0.014),
             _rod((0.40, 0, 0.95), (0.37, 0.29, 0.97), 0.014),
             *[_rod((0.37, s * 0.22, 0.97), (0.367, s * 0.335, 0.973), 0.022, 8)
               for s in (-1, 1)],                                                 # grips
             *[_rod((0.44, s * 0.075, 0.45), (front, s * 0.075, r), 0.022) for s in (-1, 1)],
             _rod((-0.45, 0.09, 0.28), (rear, 0.09, r), 0.05),                  # swing arm
             _rod((-0.20, -0.12, 0.24), (-0.66, -0.14, 0.29), 0.04, 8),         # exhaust
             _rod((-0.15, -0.08, 0.24), (-0.20, -0.20, 0.012), 0.012),          # stand
             _rod((-0.15, 0.08, 0.24), (-0.20, 0.20, 0.012), 0.012),
             *[_rod((0.34, s * 0.30, 1.125), (0.362, s * 0.30, 1.125), 0.052, 8)
               for s in (-1, 1)]]                                                 # mirrors
    metal = [_rod((0.39, s * 0.16, 0.96), (0.35, s * 0.295, 1.11), 0.007, 4) for s in (-1, 1)]
    for s in (-1, 1):
        metal.append(_rod((-0.84, s * 0.11, 0.72), (-0.62, s * 0.11, 0.73), 0.012, 4))
    metal.append(_rod((-0.84, -0.11, 0.72), (-0.84, 0.11, 0.72), 0.012, 4))
    lamp = [_rod((0.49, 0, 0.955), (0.53, 0, 0.955), 0.05, 10),        # headlamp
            _box((-0.825, 0, 0.51), (0.012, 0.15, 0.09))]              # blank plate
    prims = [_prim("#111113", *tyres, rough=0.9), _prim("#6f7478", *hubs, rough=0.4),
             _prim(MOPED_PAINTS[paint], *body, rough=0.3), _prim("#151517", *black),
             _prim("#a8adb0", *metal, rough=0.35),
             _prim("#e8ecee", *lamp, rough=0.15),
             _prim("#9e1410", _slab([(-0.82, 0.57), (-0.80, 0.56), (-0.77, 0.64), (-0.80, 0.65)],
                                    0.065), rough=0.2)]
    if crate:                       # the black milk crate of 1049_02: a lattice, 0.33 m square
        x, z, h = -0.80, 0.745, 0.165
        bars = [_box((x, 0, z + 0.008), (0.33, 0.33, 0.016))]
        for dz in (0.14, 0.275):
            bars += [_box((x + s * h, 0, z + dz), (0.012, 0.342, 0.02)) for s in (-1, 1)]
            bars += [_box((x, s * h, z + dz), (0.342, 0.012, 0.02)) for s in (-1, 1)]
        for k in (-0.165, 0.0, 0.165):
            bars += [_box((x + s * h, k, z + 0.14), (0.01, 0.018, 0.28)) for s in (-1, 1)]
            bars += [_box((x + k, s * h, z + 0.14), (0.018, 0.01, 0.28)) for s in (-1, 1)]
        prims.append(_prim("#16161a", *bars, rough=0.6))
    name = f"moped_{paint}" + ("_crate" if crate else "")
    return _drawn(name, "bicycle", prims,
                  "UH photo 1049_02, walk photos 114_115 and 115_114; Honda NCW50 sizes")
