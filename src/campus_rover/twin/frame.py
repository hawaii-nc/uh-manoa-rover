"""An exposed concrete frame with open walkways, built the way the photographs show it.

`facade.wall` lays a repeating window bay along every wall. That suits a building with
punched windows. It does not suit Holmes Hall, or the other 1960s-70s blocks on campus
that are a concrete frame first: bands and columns at the front, walkways open to the air
behind them, the real wall 4 to 5 m back, and sun shelves hung in each bay. Laid out by
the generic rule those read as a flat office block, whatever colour they are painted.

What stands where comes from UH's own drawing, not from a rhythm:

- columns and doors at the points `marks.py` read off the PDF
- walkways, lobbies and open courts from the plan's NON fill and the holes in its plates
- glazing only where a room reaches the outside wall on a face a photograph shows glazed

The sizes of the parts (band, shelf, rail, joints) are on the building's sheet, each
measured off a photograph with the plan's column spacing as the ruler. `DEFAULTS` holds
Holmes Hall's, because that is the building they were measured on. Anything on the sheet's
`guesses` list is a detail no photograph settles; the owner allowed those on 2026-12-22 for
small details only, and they travel in the spec's notes so the world can report them.
"""

from __future__ import annotations

import math

import numpy as np
import shapely
from shapely import affinity
from shapely.geometry import LineString, Point, Polygon, box
from shapely.geometry.polygon import orient
from shapely.ops import unary_union

from . import facade as fc
from .data import polys

DEFAULTS = {
    "band_up_m": 0.78,          # parapet top above the floor
    "band_down_m": 0.27,        # and how far the band hangs below it
    "band_thick_m": 0.45,
    "slab_m": 0.25,
    "column_m": 0.61,           # used only where the plan drew no size
    "post": {"width_m": 0.46, "drop_m": 0.94},              # hung mid-bay
    "shelf": {"below_m": 0.75, "thick_m": 0.14, "out_m": 0.61, "in_m": 0.61},
    "rail": {"above_m": 0.27, "roof_above_m": 0.42, "radius_m": 0.035,
             "inset_m": 0.38, "post_m": 1.5},
    "beam": {"width_m": 0.40, "depth_m": 0.45},
    "panel": {"joint_m": 0.61, "joint_width_m": 0.025, "plain_m": 0.8},
    "dado_m": 0.0,              # a darker lower part of the ground-floor wall
    "glazed_faces": [],         # compass bearings a photograph shows glazed at the wall
    "glass_back_m": 0.42,       # from the band's face to the pane, off the plan
    "panes": [1.21, 1.62, 1.30],                 # window widths in one half bay, ditto
    "fin_m": 0.10,              # the concrete blade at mid-bay in front of the glazing
    "door_height_m": 2.13,
    "drain_m": 0.09,            # weep holes at the quarter points of each bay; 0 for none
    "lights": False,            # small dark fixtures on the walkway walls
    "penthouse": "panel",       # or "corrugated"
    "rib_m": 0.17,              # pitch of the corrugation
    "min_court_m2": 60.0,       # a hole in the plate smaller than this is a shaft
}
PROUD = 0.008                   # how far a drawn joint stands off its wall


def settings(cfg: dict) -> dict:
    """The sheet's `facade.frame` over the defaults, one level into each part."""
    out = {k: (dict(v) if isinstance(v, dict) else v) for k, v in DEFAULTS.items()}
    given = cfg["facade"].get("frame")
    for k, v in (given if isinstance(given, dict) else {}).items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k].update(v)
        else:
            out[k] = v
    return out


# -------------------------------------------------------------- cleaning up the plan

class Grid:
    """A fine raster lined up with the building, so what comes off it is square to it.

    The plan is traced from pixels at whatever angle the building sits, so a 40 m wall
    comes back as thirty short jogs and offsetting it throws up diagonals. In the
    building's own frame the same clean-up is a square brush on a grid, and every wall it
    leaves runs one of two ways.
    """

    CELL = 0.10

    def __init__(self, extent, angle_deg: float):
        self.angle = angle_deg
        x0, y0, x1, y1 = self.local(extent).bounds
        self.x0, self.y1 = x0 - 2.0, y1 + 2.0
        self.shape = (int((y1 - y0 + 4.0) / self.CELL) + 1, int((x1 - x0 + 4.0) / self.CELL) + 1)

    def local(self, geom):
        return affinity.rotate(geom, -self.angle, origin=(0, 0))

    def mask(self, geom) -> np.ndarray:
        """The cells whose centre is inside. (`cv2.fillPoly` also fills those it touches.)"""
        if geom is None or geom.is_empty:
            return np.zeros(self.shape, np.uint8)
        geom = self.local(geom)
        shapely.prepare(geom)
        x = self.x0 + (np.arange(self.shape[1]) + 0.5) * self.CELL
        y = self.y1 - (np.arange(self.shape[0]) + 0.5) * self.CELL
        return shapely.contains_xy(geom, *np.meshgrid(x, y)).astype(np.uint8)

    def brush(self, mask, how: str, size_m: float) -> np.ndarray:
        """`open` drops what is narrower than `size_m`, `close` fills gaps that narrow."""
        import cv2

        # an odd brush only: an even one has no middle cell, and each pass with it slides
        # the whole picture by one (three passes put the walls 0.35 m from the plan)
        k = np.ones((2 * int(size_m / self.CELL / 2) + 1,) * 2, np.uint8)
        op = {"open": cv2.MORPH_OPEN, "close": cv2.MORPH_CLOSE, "grow": cv2.MORPH_DILATE}[how]
        return cv2.morphologyEx(mask, op, k)

    def pieces(self, mask) -> list[np.ndarray]:
        import cv2

        n, labels = cv2.connectedComponents(mask, connectivity=4)
        return [(labels == i).astype(np.uint8) for i in range(1, n)]

    def outline(self, mask, jog: float = 0.6) -> Polygon:
        """The outside of one piece as a square-cornered polygon in world metres."""
        runs = []                     # in whole cells, so that neighbours really do touch
        for r in np.flatnonzero(mask.any(1)):
            edge = np.flatnonzero(np.diff(np.concatenate([[0], mask[r], [0]]).astype(int)))
            runs += [box(lo, r, hi, r + 1) for lo, hi in zip(edge[0::2], edge[1::2],
                                                              strict=True)]
        shape = max(polys(unary_union(runs)), key=lambda p: p.area)
        ring = [(self.x0 + x * self.CELL, self.y1 - y * self.CELL)
                for x, y in Polygon(shape.exterior).simplify(0).exterior.coords][:-1]
        square = Polygon(drop_jogs(ring, jog)).buffer(0)
        return affinity.rotate(square, self.angle, origin=(0, 0))


def drop_jogs(ring, jog: float) -> list[tuple]:
    """A square-cornered ring without its steps shorter than `jog`.

    The ring is held as the line each side lies on, x and y in turn. A side too short to be
    a wall goes, and the two it stood between become one, at their length-weighted mean.
    """
    n = len(ring)
    vertical = abs(ring[1][0] - ring[0][0]) < abs(ring[1][1] - ring[0][1])
    line = [ring[i][0 if vertical == (i % 2 == 0) else 1] for i in range(n)]

    def span(i):
        return abs(line[(i + 1) % len(line)] - line[i - 1])

    while len(line) > 4:
        i = min(range(len(line)), key=span)
        if span(i) >= jog:
            break
        before, after = (i - 1) % len(line), (i + 1) % len(line)
        w0, w1 = span(before), span(after)
        line[before] = ((line[before] * w0 + line[after] * w1) / (w0 + w1) if w0 + w1 > 0
                        else line[before])
        for k in sorted((i, after), reverse=True):
            del line[k]
        if after == 0:                  # the pair wrapped round the start: every place moves
            vertical = not vertical
    out = []
    for i in range(len(line)):
        here, prev = line[i], line[i - 1]
        out.append((here, prev) if vertical == (i % 2 == 0) else (prev, here))
    return out


def plate_angle(plate) -> float:
    """Which way the building runs, in degrees within a quarter turn of east."""
    r = plate.minimum_rotated_rectangle
    c = list(r.exterior.coords)
    a, b = max(zip(c[:-1], c[1:], strict=True), key=lambda e: math.dist(*e))
    d = math.degrees(math.atan2(b[1] - a[1], b[0] - a[0])) % 180
    return d - 180 if d > 90 else d


def fill_marks(non, labels, doors=()):
    """The NON fill with the holes that lettering and door swings knocked in it closed.

    A label printed over a corridor blanks a patch the size of the words, and a door drawn
    open cuts across a narrow one. Either reads as a small room standing in the walkway.
    Only a patch with corridor round most of it is filled: a label inside a room, or a door
    that opens into one, is left alone.
    """
    if non is None or non.is_empty:
        return non
    patches = []

    def among(patch, share) -> bool:
        ring = patch.buffer(0.5, join_style=2).difference(patch)
        return ring.intersection(non).area > share * ring.area

    for pts in labels:
        patch = Polygon(pts).buffer(0.35, join_style=2)
        if among(patch, 0.6):
            patches.append(patch.buffer(0.3, join_style=2))
    for d in doors:
        if len(d) < 6:
            continue
        # the square the leaf sweeps, a little wider and deeper, but never back through
        # the wall it hangs in: that would open the room behind to the walkway
        hinge, far, tip = d[:2], d[2:4], d[4:6]
        r = math.dist(hinge, far)
        side = [(far[k] - hinge[k]) / r * 0.35 for k in (0, 1)]
        out = [(tip[k] - hinge[k]) * (1 + 0.4 / r) for k in (0, 1)]
        patch = Polygon([(hinge[0] - side[0], hinge[1] - side[1]),
                         (far[0] + side[0], far[1] + side[1]),
                         (far[0] + side[0] + out[0], far[1] + side[1] + out[1]),
                         (hinge[0] - side[0] + out[0], hinge[1] - side[1] + out[1])]).buffer(0)
        if among(patch, 0.4):
            patches.append(patch)
    return unary_union([non, *patches]) if patches else non


def open_parts(plate, non, angle: float, min_court: float = 60.0) -> tuple:
    """`(outline, courts, solid)` of one floor.

    `outline` is the slab's outer edge, `courts` the holes open to the sky, and `solid`
    what stands behind walls. Everything else on the floor is walkway: the plan's NON fill
    where it reaches the outside edge or a court. A door is a gap in a wall, so the fill
    leaks through one into a stair or a plant room; closing gaps under 1.9 m first keeps
    those rooms shut.
    """
    big = max(polys(plate), key=lambda p: p.area)
    g = Grid(big, angle)
    whole = g.brush(g.brush(g.mask(Polygon(big.exterior)), "close", 2.4), "open", 2.4)
    court = np.zeros(g.shape, np.uint8)
    courts = []
    for hole in big.interiors:
        if Polygon(hole).area < min_court:
            continue
        # a stair or a railing drawn into a court does not divide it
        m = g.brush(g.brush(g.mask(Polygon(hole)), "open", 2.2), "close", 2.2)
        for piece in g.pieces(m):
            if piece.sum() * g.CELL ** 2 >= min_court:
                court |= piece
                courts.append(g.outline(piece, 1.0))
    # a door is up to 1.9 m wide; nothing narrower than that counts as walkway
    fill = g.brush(g.mask(non), "open", 1.95)
    near = 1 - g.brush(1 - g.brush(whole, "grow", 0.1), "grow", 2.6)      # well inside
    reach = (1 - near) | g.brush(court, "grow", 2.6)
    walk = np.zeros(g.shape, np.uint8)
    for piece in g.pieces(fill):
        if (piece & reach).any():
            walk |= piece
    rest = whole & (1 - court) & (1 - walk)
    # what is left of a parapet or a wall's thickness round the open part is not a room,
    # and the smallest thing with walls is a stair or a lift, about 25 m2
    rest = g.brush(g.brush(rest, "open", 1.6), "close", 1.0) & whole & (1 - court)
    solid = [g.outline(p) for p in g.pieces(rest) if p.sum() * g.CELL ** 2 >= 14.0]
    return g.outline(whole, 1.5), courts, solid


def stand_towers(parts: dict, largest: float = 45.0) -> None:
    """Carry each stair and lift tower through every floor, in place.

    A tower is a few small rooms, and on one sheet or another its lettering can swallow it.
    Read alone, that floor would have the rest of the tower hanging over an empty lobby.
    """
    towers: list[Polygon] = []
    for _, _, solid in parts.values():
        for q in solid:
            if q.area < largest and all(q.intersection(t).area < 0.3 * q.area for t in towers):
                towers.append(q)
    for _, courts, solid in parts.values():
        here = unary_union([*solid, *courts]) if solid or courts else Polygon()
        solid += [t for t in towers if t.intersection(here).area < 0.3 * t.area]


# ------------------------------------------------------------------ walking the edges

def _edges(poly: Polygon):
    """`(a, b, u, n, length)` round a polygon's outside, interior on the left."""
    c = list(orient(poly, 1.0).exterior.coords)
    for a, b in zip(c[:-1], c[1:], strict=True):
        u, n, length = fc._frame2d(a, b)
        if u is not None and length > 0.05:
            yield a, b, u, n, length


def _at(a, u, n, s: float, out: float = 0.0) -> tuple:
    return a[0] + u[0] * s + n[0] * out, a[1] + u[1] * s + n[1] * out


def _bar(a, u, n, s0, s1, out0, out1) -> Polygon:
    """A rectangle along an edge: `s` along it, `out` away from the building."""
    return Polygon([_at(a, u, n, s0, out0), _at(a, u, n, s1, out0),
                    _at(a, u, n, s1, out1), _at(a, u, n, s0, out1)]).buffer(0)


def _quad(spec, kind, a, u, n, s0, s1, z0, z1, out=0.0) -> None:
    if s1 - s0 > 1e-3 and z1 - z0 > 1e-3:
        p, q = _at(a, u, n, s0, out), _at(a, u, n, s1, out)
        spec.face(kind, kind, [(*p, z0), (*q, z0), (*q, z1), (*p, z1)])


def stations(a, u, n, length: float, columns, reach: float = 1.4) -> list[float]:
    """Where columns stand along an edge, as distances from its start."""
    found = []
    for c in columns:
        dx, dy = c[0] - a[0], c[1] - a[1]
        s, off = dx * u[0] + dy * u[1], dx * n[0] + dy * n[1]
        if -0.6 <= s <= length + 0.6 and abs(off) <= reach:
            found.append(s)
    out: list[float] = []
    for s in sorted(found):
        if not out or s - out[-1] > 2.0:
            out.append(s)
    return out


def bays(at: list[float], length: float, column: float, end_min: float = 3.0):
    """`(mid-bay post positions, shelf spans)` for the columns along one edge.

    A post hangs halfway between two columns, and at a corner the slab carries past the
    last column by about half a bay. A shelf runs from each column to the post beside it.
    """
    if len(at) < 3:
        return [], []
    posts = [(p + q) / 2 for p, q in zip(at[:-1], at[1:], strict=True) if q - p < 13.0]
    if at[0] >= end_min:
        posts.insert(0, 0.0)
    if length - at[-1] >= end_min:
        posts.append(length)
    marks = sorted([(s, "c") for s in at] + [(s, "p") for s in posts])
    spans = []
    for (s0, k0), (s1, k1) in zip(marks[:-1], marks[1:], strict=True):
        if k0 != k1:
            spans.append((s0, k0, s1, k1))
    return posts, spans


def pipe(spec, kind, path, radius: float, sides: int = 8) -> None:
    """A round bar through a list of 3D points, each run its own straight length."""
    for p, q in zip(path[:-1], path[1:], strict=True):
        d = [q[i] - p[i] for i in range(3)]
        length = math.sqrt(sum(v * v for v in d))
        if length < 1e-6:
            continue
        d = [v / length for v in d]
        side = (-d[1], d[0], 0.0) if abs(d[2]) < 0.9 else (1.0, 0.0, 0.0)
        k = math.sqrt(sum(v * v for v in side))
        side = [v / k for v in side]
        up = [d[1] * side[2] - d[2] * side[1], d[2] * side[0] - d[0] * side[2],
              d[0] * side[1] - d[1] * side[0]]
        ring = [[radius * (math.cos(t) * side[i] + math.sin(t) * up[i]) for i in range(3)]
                for t in (2 * math.pi * k / sides for k in range(sides))]
        for r0, r1 in zip(ring, ring[1:] + ring[:1], strict=True):
            spec.face(kind, kind, [tuple(p[i] + r0[i] for i in range(3)),
                                   tuple(p[i] + r1[i] for i in range(3)),
                                   tuple(q[i] + r1[i] for i in range(3)),
                                   tuple(q[i] + r0[i] for i in range(3))])


def handrail(spec, a, u, n, s0, s1, z_foot, z_rail, r: dict, inset: float) -> None:
    if s1 - s0 < 0.5:
        return
    line = [(*_at(a, u, n, s, -inset), z_rail) for s in (s0, s1)]
    pipe(spec, fc.RAIL, line, r["radius_m"])
    n_post = max(int(round((s1 - s0) / r["post_m"])), 1)
    for k in range(n_post):
        s = s0 + (k + 0.5) * (s1 - s0) / n_post
        p = _at(a, u, n, s, -inset)
        pipe(spec, fc.RAIL, [(*p, z_foot), (*p, z_rail)], r["radius_m"] * 0.7, sides=6)


# --------------------------------------------------------------------- the back walls

def door_spans(a, u, n, length: float, doors, reach: float = 0.75) -> list[tuple]:
    """The doors in one wall as `(s0, s1)`; two leaves that meet become one opening."""
    spans = []
    for x0, y0, x1, y1, *_ in doors:
        s, off = zip(*((((x - a[0]) * u[0] + (y - a[1]) * u[1]),
                        ((x - a[0]) * n[0] + (y - a[1]) * n[1]))
                       for x, y in ((x0, y0), (x1, y1))), strict=True)
        lo, hi = min(s), max(s)
        if max(map(abs, off)) > reach or hi - lo < 0.5 or lo < 0.1 or hi > length - 0.1:
            continue
        spans.append((lo, hi))
    out: list[tuple] = []
    for lo, hi in sorted(spans):
        if out and lo - out[-1][1] < 0.35:
            out[-1] = (out[-1][0], max(hi, out[-1][1]))
        else:
            out.append((lo, hi))
    return out


def door(spec, a, u, n, s0, s1, z0, z1, deep: float = 0.10) -> None:
    """A flush painted door set into its wall: one leaf, or a pair with a meeting line."""
    for s, flip in ((s0, False), (s1, True)):
        p, q = _at(a, u, n, s), _at(a, u, n, s, -deep)
        jamb = [(*p, z0), (*q, z0), (*q, z1), (*p, z1)]
        spec.face(fc.FRAME, fc.FRAME, jamb if not flip else jamb[::-1])
    p, q = _at(a, u, n, s0), _at(a, u, n, s1)
    pi, qi = _at(a, u, n, s0, -deep), _at(a, u, n, s1, -deep)
    spec.face(fc.FRAME, fc.FRAME, [(*p, z1), (*pi, z1), (*qi, z1), (*q, z1)])
    t = 0.05
    _quad(spec, fc.FRAME, a, u, n, s0, s0 + t, z0, z1, -deep + 0.01)
    _quad(spec, fc.FRAME, a, u, n, s1 - t, s1, z0, z1, -deep + 0.01)
    _quad(spec, fc.FRAME, a, u, n, s0, s1, z1 - t, z1, -deep + 0.01)
    _quad(spec, fc.LEAF, a, u, n, s0, s1, z0, z1, -deep)
    if s1 - s0 > 1.3:
        m = (s0 + s1) / 2
        _quad(spec, fc.JOINT, a, u, n, m - 0.008, m + 0.008, z0, z1 - t, -deep + 0.006)
    for m in ([(s0 + s1) / 2 - 0.12, (s0 + s1) / 2 + 0.12] if s1 - s0 > 1.3 else [s1 - 0.17]):
        spec.prism(fc.METAL, fc.METAL, _bar(a, u, n, m - 0.02, m + 0.02, -deep, -deep + 0.06),
                   z0 + 0.92, z0 + 1.14)


def panel_wall(spec, a, u, n, length, z0, z1, F: dict, doors=(), floor=None,
               dado: float = 0.0, lights: bool = False) -> int:
    """A wall of precast panels with vertical joints, its doors cut in. Returns the doors."""
    floor = z0 if floor is None else floor
    p = F["panel"]
    head = min(floor + F["door_height_m"], z1 - 0.1)
    spans = door_spans(a, u, n, length, doors)
    split = floor + dado if dado and floor + dado < z1 - 0.1 else None

    def sheet(s0, s1, lo, hi):
        if split is None or lo >= split:
            _quad(spec, fc.PANEL, a, u, n, s0, s1, lo, hi)
        elif hi <= split:
            _quad(spec, fc.DADO, a, u, n, s0, s1, lo, hi)
        else:
            _quad(spec, fc.DADO, a, u, n, s0, s1, lo, split)
            _quad(spec, fc.PANEL, a, u, n, s0, s1, split, hi)

    at = 0.0
    for s0, s1 in spans:
        sheet(at, s0, z0, z1)
        sheet(s0, s1, head, z1)
        if floor > z0:
            sheet(s0, s1, z0, floor)
        door(spec, a, u, n, s0, s1, floor, head)
        at = s1
    sheet(at, length, z0, z1)

    if p["joint_m"] and length > 1.0:
        w = p["joint_width_m"] / 2
        top = z1 - p["plain_m"] if z1 - floor > 2.0 + p["plain_m"] else z1
        count = max(int(round(length / p["joint_m"])), 1)
        for k in range(1, count):
            s = k * length / count
            hit = next((d for d in spans if d[0] - w < s < d[1] + w), None)
            _quad(spec, fc.JOINT, a, u, n, s - w, s + w, head + 0.02 if hit else floor,
                  top, PROUD)
        if top < z1 - 0.05:
            _quad(spec, fc.JOINT, a, u, n, 0, length, top - w, top + w, PROUD)
        if split is not None:
            _quad(spec, fc.JOINT, a, u, n, 0, length, split - w, split + w, PROUD)
    if lights and length > 6.0:
        for k in range(int(length // 9.1) or 1):
            s = min((k + 0.33) * 9.14, length - 0.4)
            spec.prism(fc.FIXTURE, fc.FIXTURE, _bar(a, u, n, s - 0.13, s + 0.13, 0.0, 0.18),
                       floor + 2.25, floor + 2.55)
    return len(spans)


def ribbed_wall(spec, a, u, n, length, z0, z1, pitch: float) -> None:
    """Corrugated metal siding: a trapezoid rib every `pitch`, as real relief."""
    count = max(int(round(length / pitch)), 1)
    step = length / count
    deep = 0.035
    path = []
    for k in range(count):
        s = k * step
        path += [(s, 0.0), (s + 0.42 * step, 0.0), (s + 0.55 * step, deep),
                 (s + 0.87 * step, deep)]
    path.append((length, 0.0))
    for (s0, o0), (s1, o1) in zip(path[:-1], path[1:], strict=True):
        p, q = _at(a, u, n, s0, o0), _at(a, u, n, s1, o1)
        spec.face(fc.METAL, fc.METAL, [(*p, z0), (*q, z0), (*q, z1), (*p, z1)])


def glazed_wall(spec, a, u, n, length, z_floor, z_next, at, F: dict, column: float) -> None:
    """Offices glazed at the wall: panes between the columns, a solid strip over the shelf."""
    sill = z_floor + F["band_up_m"]
    top = z_next - F["band_down_m"]
    mid = top - F["shelf"]["below_m"] - F["shelf"]["thick_m"] / 2
    back = F["glass_back_m"]
    posts, _ = bays(at, length, column)
    solid = sorted([(max(s - column / 2, 0), min(s + column / 2, length)) for s in at]
                   + [(max(s - F["fin_m"] / 2, 0), min(s + F["fin_m"] / 2, length))
                      for s in posts if 0 < s < length])
    edges = [0.0] + [v for pair in solid for v in pair] + [length]
    bar = 0.03
    for s0, s1 in zip(edges[0::2], edges[1::2], strict=True):
        if s1 - s0 < 0.4:
            _quad(spec, fc.PANEL, a, u, n, s0, s1, z_floor, top, -back)
            continue
        total = sum(F["panes"])
        count = max(1, int(round((s1 - s0) / (total / len(F["panes"])))))
        parts = (F["panes"] if count == len(F["panes"]) else [1.0] * count)
        cuts, run = [s0], s0
        for w in parts:
            run += w * (s1 - s0) / sum(parts)
            cuts.append(run)
        _quad(spec, fc.FRAME, a, u, n, s0, s1, mid, top, -back + 0.03)
        for c0, c1 in zip(cuts[:-1], cuts[1:], strict=True):
            _quad(spec, fc.GLASS, a, u, n, c0, c1, sill, mid, -back)
            _quad(spec, fc.INTERIOR, a, u, n, c0, c1, sill, mid, -back - 0.6)
        for c in cuts:
            spec.prism(fc.FRAME, fc.FRAME, _bar(a, u, n, c - bar, c + bar, -back - 0.03,
                                                -back + 0.07), sill, mid)
        for z in (sill, mid - 2 * bar):
            spec.prism(fc.FRAME, fc.FRAME, _bar(a, u, n, s0, s1, -back - 0.03, -back + 0.06),
                       z, z + 2 * bar)
    for s0, s1 in solid:
        if s1 - s0 < column * 0.9:                   # the blade; columns are built elsewhere
            spec.prism(fc.COLUMN, fc.COLUMN, _bar(a, u, n, s0, s1, -back, -0.05), sill, mid)


# -------------------------------------------------------------------- the whole thing

def _band(spec, ring: Polygon, hole: bool, z_floor: float, F: dict) -> None:
    t = F["band_thick_m"]
    shape = (ring.buffer(t, join_style=2).difference(ring) if hole
             else ring.difference(ring.buffer(-t, join_style=2)))
    spec.prism(fc.BAND, fc.BAND, shape, z_floor - F["band_down_m"], z_floor + F["band_up_m"])


def _near(bearing: float, faces) -> bool:
    return any(abs(((bearing - f) + 180) % 360 - 180) < 45 for f in faces)


def _box(c, size: float, angle: float) -> Polygon:
    h = size / 2
    return affinity.rotate(box(c[0] - h, c[1] - h, c[0] + h, c[1] + h), angle)


def frame_building(levels: dict, storeys: dict, non: dict, marks: dict, cfg: dict,
                   roof_uv=None, doors=()):
    """One building as a concrete frame. Same inputs as `facade.plan_building`, plus marks."""
    F = settings(cfg)
    spec = fc.Spec()
    order = sorted(levels, key=int)
    grade = storeys["grade"]
    base = min(grade, storeys.get("ground_low", grade)) - 0.35
    z = {L: grade + storeys["floor_z"][L] for L in order}
    angle = plate_angle(max(levels.values(), key=lambda p: p.area))
    main = [L for L in order if levels[L].area > 0.6 * levels[order[0]].area]
    top = main[-1]
    deck = grade + storeys["regions"][top]["roof_used"]
    parts = {}
    for L in main:
        drawn = marks.get(L, {})
        fill = fill_marks(non.get(L), drawn.get("labels", []), drawn.get("doors", []))
        parts[L] = open_parts(levels[L], fill, angle, F["min_court_m2"])
    stand_towers(parts)
    # the slabs above stand on one frame; they differ by centimetres of tracing
    upper = main[1:] or main
    outline = parts[upper[0]][0]
    courts = parts[upper[0]][1]
    every = [c for L in main for c in marks.get(L, {}).get("columns", [])]
    grid: list = []
    for c in every:
        if all(math.dist(c[:2], g[:2]) > 1.2 for g in grid):
            grid.append(c)
    faces = [float(b) for b in F["glazed_faces"]]
    beam, shelf, post, rail = F["beam"], F["shelf"], F["post"], F["rail"]
    placed = {"doors": 0, "shelves": 0, "columns": 0}

    for i, L in enumerate(main):
        ground = i == 0
        z_floor = z[L]
        z_next = z[main[i + 1]] if i + 1 < len(main) else deck
        under = z_next - F["slab_m"]
        solid = parts[L][2]
        walls = unary_union(solid) if solid else Polygon()
        slab = outline.difference(unary_union(courts)) if courts else outline
        here = marks.get(L, {}).get("doors", [])
        if ground:
            here = list(here) + [_door_at(d, solid) for d in doors if _door_at(d, solid)]

        # the ceiling over every open part, and the floor of it
        gap = slab.difference(walls.buffer(-0.02))
        # (a deck, not a soffit: Blender rounds the arrises of a soffit, and rounding the
        # edges of a flat ceiling leaves black wedges in it)
        spec.flat(fc.DECK, fc.DECK, gap, under, up=False)
        if not ground:
            spec.flat(fc.DECK, fc.DECK, gap, z_floor)
            _band(spec, outline, False, z_floor, F)
            for c in courts:
                _band(spec, c, True, z_floor, F)

        # columns: along the edge and out in the open, never buried in a room
        for c in grid:
            size = max(c[2], c[3]) if c[2] else F["column_m"]
            size = next((max(m[2], m[3]) for m in marks.get(L, {}).get("columns", [])
                         if math.dist(m[:2], c[:2]) < 1.2), size)
            size = min(max(size, 0.4), 1.0)
            foot = _box(c, size, angle)
            if not outline.buffer(0.3).contains(Point(c[:2])) \
                    or walls.buffer(-0.35).contains(Point(c[:2])):
                continue
            foot = foot.intersection(outline)
            if foot.area > 0.05:
                spec.prism(fc.COLUMN, fc.COLUMN, foot, base if ground else z_floor, under,
                           cap="none")
                placed["columns"] += 1

        # the walls behind: panels and doors, or glazing where a room meets the outside
        for q in solid:
            for a, b, u, n, length in _edges(q):
                bearing = math.degrees(math.atan2(n[0], n[1])) % 360
                mid = Point((a[0] + b[0]) / 2, (a[1] + b[1]) / 2)
                # the outside wall is right in front of it, not merely beside it
                at_edge = length > 2.5 and not outline.contains(
                    Point(mid.x + n[0] * 1.0, mid.y + n[1] * 1.0))
                if at_edge and not ground and _near(bearing, faces):
                    glazed_wall(spec, a, u, n, length, z_floor, z_next,
                                stations(a, u, n, length, grid), F, F["column_m"])
                    continue
                court = any(c.distance(mid) < 1.0 for c in courts)
                placed["doors"] += panel_wall(
                    spec, a, u, n, length, base if ground else z_floor, under, F, here,
                    floor=grade if ground else z_floor,
                    dado=F["dado_m"] if ground else 0.0,
                    lights=bool(F["lights"]) and not court)

        # shelves and hung posts under the band above, beams under its slab
        if ground:
            _beams(spec, outline, slab, walls, grid, under, beam, F)
            continue
        lid = z_next - F["band_down_m"]
        for a, _, u, n, length in _edges(outline):
            at = stations(a, u, n, length, grid)
            posts, spans = bays(at, length, F["column_m"])
            w = post["width_m"]
            for s in posts:
                s = min(max(s, w / 2), length - w / 2)
                spec.prism(fc.COLUMN, fc.COLUMN, _bar(a, u, n, s - w / 2, s + w / 2, -w, 0.0),
                           lid - post["drop_m"], lid + 0.02)
            z_shelf = lid - shelf["below_m"]
            for s0, k0, s1, k1 in spans:
                s0 += F["column_m"] / 2 if k0 == "c" else (w if s0 <= 0 else w / 2)
                s1 -= F["column_m"] / 2 if k1 == "c" else (w if s1 >= length else w / 2)
                reach = shelf["out_m"]             # its outer corners are cut on the skew
                plank = Polygon([_at(a, u, n, s0, -shelf["in_m"]), _at(a, u, n, s0, 0.0),
                                 _at(a, u, n, s0 + 0.12, reach), _at(a, u, n, s1 - 0.12, reach),
                                 _at(a, u, n, s1, 0.0), _at(a, u, n, s1, -shelf["in_m"])])
                spec.prism(fc.SHADE, fc.SHADE, plank, z_shelf - shelf["thick_m"], z_shelf)
                placed["shelves"] += 1
        _beams(spec, outline, slab, walls, grid, under, beam, F)

    # bands' joints and weep holes, and the rails, floor by floor and round the roof
    for k, z_band in enumerate([z[L] for L in main[1:]] + [deck]):
        roof = k == len(main) - 1
        solid = unary_union(parts[main[k + 1]][2]) if not roof else Polygon()
        z_top = z_band + F["band_up_m"]
        for ring, hole in [(outline, False)] + [(c, True) for c in courts]:
            for a, _, u, n, length in _edges(ring):
                if hole:                                # a court is looked at from inside
                    a, u, n = _at(a, u, n, length), (-u[0], -u[1]), (-n[0], -n[1])
                at = stations(a, u, n, length, grid) if not hole else []
                if not hole:
                    _band_marks(spec, a, u, n, length, at, z_band, F)
                gone = [(s - F["column_m"] / 2 - 0.1, s + F["column_m"] / 2 + 0.1) for s in at] \
                    if not roof else []
                z_rail = z_top + (rail["roof_above_m"] if roof else rail["above_m"])
                inset = rail["inset_m"]
                for s0, s1 in _free(length, gone, 0.15):
                    for t0, t1 in _open_runs(a, u, n, s0, s1, solid, inset):
                        handrail(spec, a, u, n, t0, t1, z_top - 0.02, z_rail, rail, inset)
    _band(spec, outline, False, deck, F)
    slab = outline
    for c in courts:
        _band(spec, c, True, deck, F)
        slab = slab.difference(c)
    spec.flat(fc.ROOF, fc.ROOF, slab.buffer(-F["band_thick_m"] * 0.9, join_style=2), deck + 0.02,
              uv=roof_uv)
    roofs = [(slab, deck)]

    # what stands on the main roof
    for L in order[order.index(top) + 1:]:
        high = grade + storeys["regions"][L]["roof_used"]
        g = Grid(outline, angle)
        body = g.brush(g.brush(g.mask(levels[L]), "open", 1.6), "close", 1.0)
        blocks = sorted((g.outline(p, 0.8) for p in g.pieces(body)), key=lambda p: -p.area)
        for rank, q in enumerate(b for b in blocks if b.area > 15):
            for c in courts:
                q = max(polys(q.difference(c)), key=lambda p: p.area)
            metal = F["penthouse"] == "corrugated" and rank == 0
            shells = [Polygon(q.exterior)]
            for a, _, u, n, length in _edges(shells[0]):
                if metal:
                    ribbed_wall(spec, a, u, n, length, deck, high, F["rib_m"])
                else:
                    panel_wall(spec, a, u, n, length, deck, high, F,
                               marks.get(L, {}).get("doors", []))
            for h in q.interiors:
                for a, _, u, n, length in _edges(Polygon(h)):
                    p = _at(a, u, n, length)
                    panel_wall(spec, p, (-u[0], -u[1]), (-n[0], -n[1]), length, deck, high, F)
            rim = q.difference(q.buffer(-0.25, join_style=2))
            spec.prism(fc.PARAPET, fc.PARAPET, rim, high - 0.05, high + 0.10)
            spec.flat(fc.ROOF, fc.ROOF, q.buffer(-0.2, join_style=2), high + 0.02, uv=roof_uv)
            roofs.append((q, high))

    spec.notes.update(
        roofs=[(round(h - grade, 2), round(r.area)) for r, h in roofs],
        main_roof_m=round(deck - grade, 2), frame=placed,
        guesses=list(F.get("guesses") or []), doors_placed=placed["doors"])
    return spec


def _door_at(d, solid, width: float = 1.9):
    """UH's mapped automatic door as an opening in the nearest wall, if one is near."""
    here = Point(d["x"], d["y"])
    best = None
    for q in solid:
        for a, b, u, _n, length in _edges(q):
            line = LineString([a, b])
            if length > width + 0.6 and line.distance(here) < 3.0:
                s = min(max(line.project(here), width / 2 + 0.2), length - width / 2 - 0.2)
                got = (line.distance(here), a[0] + u[0] * (s - width / 2),
                       a[1] + u[1] * (s - width / 2), a[0] + u[0] * (s + width / 2),
                       a[1] + u[1] * (s + width / 2))
                best = min(best, got) if best else got
    return best[1:] if best else None


def _beams(spec, outline, slab, walls, grid, under: float, beam: dict, F: dict) -> None:
    """Beams under an open slab: three to a bay behind a colonnade, else on the grid."""
    space = slab.buffer(-F["band_thick_m"] - 0.35, join_style=2).difference(walls)
    strips = []
    for a, _, u, n, length in _edges(outline):
        at = stations(a, u, n, length, grid)
        if len(at) >= 3:
            step = (at[-1] - at[0]) / (len(at) - 1) / 3
            first = at[0] - step * int(at[0] / step)
            where = [first + k * step for k in range(int((length - first) / step) + 1)]
        else:
            where = stations(a, u, n, length, grid, reach=14.0)
        half = beam["width_m"] / 2
        strips += [_bar(a, u, n, s - half, s + half, -5.2, 0.0) for s in where
                   if 0.8 < s < length - 0.8]
    for q in polys(unary_union(strips).intersection(space).buffer(0)) if strips else []:
        if q.area > 0.4:
            spec.prism(fc.SOFFIT, fc.SOFFIT, q, under - beam["depth_m"], under + 0.02)


def _band_marks(spec, a, u, n, length, at, z_floor, F: dict) -> None:
    """The joints between precast lengths of band, and the weep holes with their slots."""
    lo, hi = z_floor - F["band_down_m"], z_floor + F["band_up_m"]
    for s in at:
        _quad(spec, fc.JOINT, a, u, n, s - 0.008, s + 0.008, lo + 0.01, hi - 0.01, PROUD)
    d = F["drain_m"]
    if not d:
        return
    where = ([p + (q - p) * k for p, q in zip(at[:-1], at[1:], strict=True) for k in (0.25, 0.75)]
             if len(at) >= 3 else
             [(k + 0.5) * length / max(int(length / 4.57), 1)
              for k in range(max(int(length / 4.57), 1))])
    for s in where:
        _quad(spec, fc.FIXTURE, a, u, n, s - d / 2, s + d / 2, z_floor + 0.24,
              z_floor + 0.24 + d, PROUD)
        _quad(spec, fc.JOINT, a, u, n, s - 0.008, s + 0.008, lo + 0.01, z_floor + 0.24, PROUD)


def _free(length: float, gone, end: float) -> list[tuple]:
    """What is left of `0..length` once the columns are taken out of it."""
    out, at = [], end
    for lo, hi in sorted(gone):
        if lo - at > 0.5:
            out.append((at, lo))
        at = max(at, hi)
    if length - end - at > 0.5:
        out.append((at, length - end))
    return out


def _open_runs(a, u, n, s0: float, s1: float, solid, inset: float) -> list[tuple]:
    """The stretches of an edge with walkway behind them, not a room."""
    if solid.is_empty:
        return [(s0, s1)]
    line = LineString([_at(a, u, n, s0, -inset), _at(a, u, n, s1, -inset)])
    left = line.difference(solid.buffer(0.05))
    out = []
    for g in getattr(left, "geoms", [left]):
        if g.is_empty or g.length < 0.5:
            continue
        ends = sorted((p[0] - a[0]) * u[0] + (p[1] - a[1]) * u[1]
                      for p in (g.coords[0], g.coords[-1]))
        out.append((ends[0], ends[1]))
    return out
