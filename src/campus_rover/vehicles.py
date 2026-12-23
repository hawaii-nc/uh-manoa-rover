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
BEVEL_M = 0.055          # how far the rounded edge between the sides and the top reaches in
LOOKS = {                # colour (linear), roughness, metallic
    "glass": ((0.012, 0.016, 0.018), 0.08, 0.0), "dark": ((0.018, 0.018, 0.019), 0.7, 0.0),
    "tyre": ((0.016, 0.016, 0.016), 0.9, 0.0), "rim": ((0.42, 0.43, 0.44), 0.35, 0.7),
    "lamp": ((0.75, 0.77, 0.78), 0.12, 0.2), "tail": ((0.32, 0.01, 0.01), 0.2, 0.0),
    "plate": ((0.62, 0.62, 0.60), 0.6, 0.0),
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

    def primitives(self, paint) -> list[Primitive]:
        out = []
        for look in sorted(self.tris):
            pts = np.vstack(self.tris[look]).reshape(-1, 3)
            back = self.linings.get(look, ())
            side = np.concatenate([np.full(len(t) * 3, float(i in back))
                                   for i, t in enumerate(self.tris[look])])
            _, first, index = np.unique(np.column_stack([np.round(pts, 4), side]), axis=0,
                                        return_index=True, return_inverse=True)
            faces = index.reshape(-1, 3)
            ok = ((faces[:, 0] != faces[:, 1]) & (faces[:, 1] != faces[:, 2])
                  & (faces[:, 0] != faces[:, 2]))
            color, rough, metal = (paint, 0.28, 0.0) if look == "paint" else LOOKS[look]
            out.append(Primitive(pts[first], faces[ok], None, tuple(color),
                                 roughness=rough, metallic=metal))
        return out


def _half_width(x, z, length, width, height, belt):
    """Half the car's width at a point of its side view."""
    x, z = np.asarray(x, float), np.asarray(z, float)
    ends = np.clip(np.abs(x) / (length / 2), 0.0, 1.0)
    plan = 1.0 - 0.17 * ends ** 7                      # rounded nose and tail, seen from above
    low = np.clip((0.55 * belt - z) / (0.55 * belt), 0.0, 1.0)
    lean = np.clip((z - belt) / max(height - belt, 0.1), 0.0, 1.0)
    shape = 1.0 - 0.07 * low ** 2 - 0.02 * np.clip(z / belt, 0, 1) ** 4 - 0.19 * lean ** 1.25
    return width / 2 * plan * shape


def _cut(region, step: float):
    """A side-view region as small triangles, so it can be bent across the width."""
    import shapely
    from shapely.geometry import box

    from .meshkit import triangulate_polygon

    if region.is_empty:
        return np.zeros((0, 3, 2))
    x0, z0, x1, z1 = region.bounds
    out = []
    xs = np.arange(math.floor(x0 / step), math.ceil(x1 / step)) * step
    zs = np.arange(math.floor(z0 / step), math.ceil(z1 / step)) * step
    for x in xs:
        for z in zs:
            piece = shapely.intersection(region, box(x, z, x + step, z + step))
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


def _wheel(parts: _Parts, x: float, y: float, r: float, wide: float = 0.215, seg: int = 24,
           plain: bool = False):
    """A tyre, an alloy rim with five spokes and a dark brake behind them; outside at +y."""
    a = np.linspace(0, 2 * math.pi, seg, endpoint=False)
    ring = np.c_[np.cos(a), np.sin(a)]

    def turned(look, profile):
        rows = [np.c_[x + ring[:, 0] * rad, np.full(seg, y + dy), r + ring[:, 1] * rad]
                for rad, dy in profile]
        tris = []
        for p, q in zip(rows, rows[1:], strict=False):
            for i in range(seg):
                j = (i + 1) % seg
                tris += [(p[i], q[i], q[j]), (p[i], q[j], p[j])]
        parts.both_sides(look, tris)

    rim = r * 0.66
    if plain:
        turned("tyre", [(r, -wide), (r, 0.0), (rim, 0.0)])
        turned("rim", [(rim, 0.0), (0.001, -0.01)])
        return
    turned("tyre", [(r * 0.90, -wide), (r, -wide + 0.03), (r, -0.03), (r * 0.95, -0.006),
                    (rim, 0.0)])
    turned("rim", [(rim, 0.0), (rim * 0.93, -0.012), (rim * 0.90, -0.06)])
    turned("dark", [(rim * 0.90, -0.06), (0.001, -0.06)])
    spokes = []
    for k in range(5):
        c, s = math.cos(2 * math.pi * k / 5 + 0.3), math.sin(2 * math.pi * k / 5 + 0.3)

        def at(along, across, dy, c=c, s=s):
            return (x + c * along - s * across, y + dy, r + s * along + c * across)

        spokes += [(at(0.0, 0.045, -0.018), at(rim * 0.94, 0.028, -0.010),
                    at(rim * 0.94, -0.028, -0.010)),
                   (at(0.0, 0.045, -0.018), at(rim * 0.94, -0.028, -0.010),
                    at(0.0, -0.045, -0.018))]
    parts.both_sides("rim", spokes)
    turned("rim", [(0.055, -0.016), (0.001, -0.008)])


def build(kind: str, paint: str = "white", lod: int = 0) -> Asset:
    """One car, nose toward +x, standing on z = 0. `lod` 1 is for a car park seen from afar:
    the same outline with plain wheels and flatter sides, at a fifth of the triangles."""
    from shapely.geometry import LineString, Point, Polygon, box
    from shapely.ops import unary_union

    length, width, height, wheelbase = CAR_SIZE_M[kind]
    spec = SHAPES[kind]
    parts = _Parts()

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
    side = body.buffer(-BEVEL_M, join_style=1)
    side = max(getattr(side, "geoms", [side]), key=lambda g: g.area)
    r = spec["tyre"]
    axles = ((spec["front"] - 0.5) * length, (spec["front"] - 0.5) * length - wheelbase)
    arch = unary_union([Point(ax, r).buffer(r + 0.055, 3 if lod else 12) for ax in axles]
                       + [box(ax - r - 0.055, -1, ax + r + 0.055, r * 0.6) for ax in axles])
    glazed = unary_union(windows).intersection(side.buffer(-0.02))
    sill = min(z for _, z, _ in top)
    nose = next(i for i, p in enumerate(top) if p[2] == "nose")
    lamp_z = (top[nose][1] - 0.02 * height, top[nose + 1][1])
    tail_i = next(i for i, p in enumerate(top) if p[2] == "tail")
    tail_z = (top[tail_i + 1][1], top[tail_i][1] - 0.01 * height)
    lamps = box(length / 2 - 0.34, lamp_z[0], length / 2, lamp_z[1]).intersection(side)
    tails = box(-length / 2, tail_z[0], -length / 2 + 0.24, tail_z[1]).intersection(side)
    trim = box(-length, -1, length, sill + 0.085 * height).intersection(side)
    # Door edges, drawn as the thin dark gaps they are.
    gaps = []
    for w in windows[:0 if lod else 2]:
        cx = w.bounds[0] - 0.012
        gaps.append(LineString([(cx, sill + 0.1 * height), (cx, belt)]).buffer(0.006))
    if not lod:
        front_edge = windows[0].bounds[2] - 0.03
        gaps.append(LineString([(front_edge, sill + 0.1 * height), (front_edge, belt)])
                    .buffer(0.006))
    gaps = unary_union(gaps).intersection(side)
    regions = {"glass": glazed, "lamp": lamps, "tail": tails.difference(lamps),
               "dark": unary_union([trim, gaps]).difference(unary_union([lamps, tails]))}
    regions["paint"] = side.difference(unary_union(list(regions.values())))
    for look, region in regions.items():
        t = _cut(region.difference(arch), 0.9 if lod else 0.18)
        if len(t):
            y = half(t[..., 0], t[..., 1])
            # (x, z) turning left seen from the left of the car means turning right from outside
            parts.both_sides(look, np.stack([t[..., 0], y, t[..., 1]], axis=-1)[:, ::-1])
    # Wheel wells: the arch edge turned inwards, and a dark wall behind the wheel.
    edge = arch.boundary.intersection(side)
    for line in getattr(edge, "geoms", [edge]):
        c = np.array(line.coords)
        for (xa, za), (xb, zb) in zip(c[:-1], c[1:], strict=True):
            ya, yb = float(half(xa, za)), float(half(xb, zb))
            q = [(xa, ya, za), (xb, yb, zb), (xb, yb - 0.3, zb), (xa, ya - 0.3, za)]
            parts.both_sides("dark", [(q[0], q[1], q[2]), (q[0], q[2], q[3])])
            parts.both_sides("dark", [(q[2], q[1], q[0]), (q[3], q[2], q[0])], lining=True)
    well = _cut(arch.intersection(side), 0.5)
    parts.both_sides("dark", np.stack([well[..., 0], np.full(well.shape[:2], width / 2 - 0.29),
                                       well[..., 1]], axis=-1)[:, ::-1])

    # Over the top, nose to tail: a strip across the car between the two rounded edges.
    # (its foot laps 15 mm over the side panel: two edges cut differently leave cracks)
    lap = body.buffer(-BEVEL_M - 0.015, join_style=1)
    lap = max(getattr(lap, "geoms", [lap]), key=lambda g: g.area).exterior
    inner = np.array([lap.interpolate(lap.project(Point(p))).coords[0] for p in outline])
    across = np.array([1.0, 0.72, -0.72, -1.0] if lod
                      else [1.0, 0.72, 0.36, 0.0, -0.36, -0.72, -1.0])
    rows = []
    for (x, z), (ix, iz) in zip(outline, inner, strict=True):
        y_in = float(half(ix, iz)) + 0.003
        y_top = max(y_in - BEVEL_M, 0.05)
        crown = 0.022 * (1 - across ** 2) if z > 0.6 * height else 0.0 * across
        # The nose and tail bow outwards in the middle, seen from above.
        bow = 0.05 * (1 - across ** 2) * np.clip(abs(x) / (length / 2) - 0.8, 0, 0.2) / 0.2
        rows.append((np.c_[x + np.sign(x) * bow - np.sign(x) * 0.05 * (abs(x) > 0.4 * length),
                           across * y_top, z + crown], (ix, y_in, iz)))
    for i in range(len(rows) - 1):
        (p, pe), (q, qe) = rows[i], rows[i + 1]
        look = top[i][2]
        for k in range(len(across) - 1):
            outer = k in (0, len(across) - 2)
            what = {"grille": "dark", "nose": "lamp" if outer else "dark",
                    "tail": "tail" if outer else "paint"}.get(look, look)
            if look == "glass" and outer:
                # a pillar beside the windscreen, two thirds of the strip glass
                m0, m1 = p[k] * 0.72 + p[k + 1] * 0.28, q[k] * 0.72 + q[k + 1] * 0.28
                if k:
                    m0, m1 = p[k] * 0.28 + p[k + 1] * 0.72, q[k] * 0.28 + q[k + 1] * 0.72
                first, second = ("paint", "glass") if k == 0 else ("glass", "paint")
                parts.quad(first, q[k], m1, m0, p[k])
                parts.quad(second, m1, q[k + 1], p[k + 1], m0)
                continue
            parts.quad(what, q[k], q[k + 1], p[k + 1], p[k])
        rim_look = {"glass": "paint", "grille": "paint", "nose": "lamp"}.get(look, look)
        parts.both_sides(rim_look, [(q[0], p[0], pe), (qe, q[0], pe)])
    # Underneath, so that nobody sees through it.
    under = [(sx * length * 0.465, sy * width * 0.4, sill)
             for sx, sy in ((-1, -1), (-1, 1), (1, 1), (1, -1))]
    parts.quad("dark", *under)

    if "bed" in spec:                       # the pickup's open bed: a dark tray let into the top
        u0, u1 = spec["bed"]
        x0, x1 = (u0 - 0.5) * length + 0.05, (u1 - 0.5) * length - 0.06
        z = 0.635 * height + 0.028
        w = float(half((x0 + x1) / 2, z)) - BEVEL_M - 0.06
        parts.quad("dark", (x0, -w, z), (x1, -w, z), (x1, w, z), (x0, w, z))
    for ax in axles:
        _wheel(parts, ax, float(half(ax, r)) - 0.012, r, seg=10 if lod else 24, plain=bool(lod))
    # Door mirrors at the foot of the windscreen, and the plates.
    mx, mz = windows[0].bounds[2] - 0.10, belt + 0.07
    my = float(half(mx, mz))
    for x0, x1, look in ((mx - 0.07, mx - 0.065, "glass"), (mx - 0.065, mx + 0.06, "paint")):
        c = [(x0, my - 0.02, mz - 0.03), (x1, my - 0.02, mz - 0.03), (x1, my + 0.17, mz - 0.03),
             (x0, my + 0.17, mz - 0.03)]
        d = [(a, b, h + 0.13) for a, b, h in c]
        box_tris = [(c[0], c[2], c[1]), (c[0], c[3], c[2]), (d[0], d[1], d[2]), (d[0], d[2], d[3])]
        for i in range(4):
            j = (i + 1) % 4
            box_tris += [(c[i], c[j], d[j]), (c[i], d[j], d[i])]
        parts.both_sides(look, box_tris)
    for sign, z in ((1, 0.27 * height), (-1, tail_z[0] - 0.02)):
        x = sign * (length / 2 + 0.012)
        a, b = (x, -0.15 * sign, z - 0.075), (x, 0.15 * sign, z - 0.075)
        parts.quad("plate", a, b, (x, b[1], z + 0.075), (x, a[1], z + 0.075))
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
# white is an assumption.
MOPED_PAINTS = {"black": "#1d1e21", "tan": "#b79b84", "white": "#dcdcd6"}
MOPED_WHEEL_M, MOPED_BASE_M = 0.207, 1.18


def moped(paint: str = "black", crate: bool = False) -> Asset:
    """A step-through 50 cc scooter facing +x, upright; `crate` adds a milk crate on the rack."""
    from .furniture import _box, _drawn, _prim, _rod, _slab, _wheel_ring

    r, rear, front = MOPED_WHEEL_M, -MOPED_BASE_M / 2, MOPED_BASE_M / 2
    tyres = [_wheel_ring(x, r, r, 0.045, 16, 6) for x in (rear, front)]
    hubs = [_rod((x, -0.035, r), (x, 0.035, r), 0.115, 10) for x in (rear, front)]
    body = [  # tail and side panels, rising from the floor under the seat
        _slab([(-0.80, 0.56), (-0.70, 0.40), (-0.42, 0.30), (-0.08, 0.24), (-0.02, 0.60),
               (-0.20, 0.66), (-0.74, 0.69)], 0.15),
        # the leg shield, curving up from the floor to the head
        _slab([(0.24, 0.22), (0.40, 0.24), (0.50, 0.52), (0.45, 0.88), (0.38, 0.88),
               (0.40, 0.55), (0.30, 0.33), (0.22, 0.30)], 0.2),
        _slab([(0.44, 0.50), (0.56, 0.56), (0.50, 0.80), (0.45, 0.84)], 0.09),   # nose
        _slab([(0.40, 0.44), (0.52, 0.47), (0.70, 0.43), (0.83, 0.31), (0.78, 0.29),
               (0.66, 0.39), (0.52, 0.42)], 0.08),                              # front mudguard
        _slab([(0.30, 0.90), (0.50, 0.90), (0.52, 0.99), (0.34, 1.03)], 0.12)]   # head cover
    black = [_slab([(-0.10, 0.20), (0.28, 0.20), (0.28, 0.28), (-0.10, 0.28)], 0.18),
             _slab([(-0.66, 0.68), (-0.10, 0.63), (0.02, 0.69), (-0.02, 0.75), (-0.30, 0.74),
                    (-0.64, 0.76)], 0.13),                                       # seat
             _rod((0.40, 0, 0.94), (0.37, -0.335, 0.96), 0.018),
             _rod((0.40, 0, 0.94), (0.37, 0.335, 0.96), 0.018),
             *[_rod((0.44, s * 0.07, 0.62), (front, s * 0.07, r), 0.022) for s in (-1, 1)],
             _rod((-0.45, 0.09, 0.28), (rear, 0.09, r), 0.05),                  # swing arm
             _rod((-0.15, -0.08, 0.24), (-0.20, -0.20, 0.012), 0.012),          # stand
             _rod((-0.15, 0.08, 0.24), (-0.20, 0.20, 0.012), 0.012),
             *[_box((0.345, s * 0.30, 1.125), (0.025, 0.11, 0.07)) for s in (-1, 1)]]  # mirrors
    metal = [_rod((0.39, s * 0.16, 0.95), (0.35, s * 0.29, 1.10), 0.007, 4) for s in (-1, 1)]
    for s in (-1, 1):
        metal.append(_rod((-0.84, s * 0.11, 0.72), (-0.62, s * 0.11, 0.73), 0.012, 4))
    metal.append(_rod((-0.84, -0.11, 0.72), (-0.84, 0.11, 0.72), 0.012, 4))
    prims = [_prim("#111113", *tyres, rough=0.9), _prim("#6f7478", *hubs, rough=0.4),
             _prim(MOPED_PAINTS[paint], *body, rough=0.3), _prim("#151517", *black),
             _prim("#a8adb0", *metal, rough=0.35),
             _prim("#e8ecee", _box((0.515, 0, 0.74), (0.04, 0.13, 0.09)), rough=0.15),
             _prim("#9e1410", _box((-0.80, 0, 0.60), (0.04, 0.16, 0.07)), rough=0.2)]
    if crate:                       # the black milk crate of 1049_02: a lattice, 0.33 m square
        x, z, h = -0.80, 0.745, 0.165
        bars = [_box((x, 0, z + 0.008), (0.33, 0.33, 0.016))]
        for dz in (0.1, 0.19, 0.275):
            bars += [_box((x + s * h, 0, z + dz), (0.012, 0.342, 0.02)) for s in (-1, 1)]
            bars += [_box((x, s * h, z + dz), (0.342, 0.012, 0.02)) for s in (-1, 1)]
        for k in (-0.165, -0.0825, 0.0, 0.0825, 0.165):
            bars += [_box((x + s * h, k, z + 0.14), (0.01, 0.018, 0.28)) for s in (-1, 1)]
            bars += [_box((x + k, s * h, z + 0.14), (0.018, 0.01, 0.28)) for s in (-1, 1)]
        prims.append(_prim("#16161a", *bars, rough=0.6))
    name = f"moped_{paint}" + ("_crate" if crate else "")
    return _drawn(name, "bicycle", prims, "UH photo 1049_02; Honda NCW50 sizes")
