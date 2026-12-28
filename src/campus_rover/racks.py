"""Bicycle racks, lockers, the cage and the skateboard rack: what they look like, which way they
stand, and where the bikes go in them.

UH's "Bicycle Parking" layer gives each point's position and type (rack static, rack movable,
locker, cage); it gives no heading or size. What the owner's walk photographs show:

- the fixed rack is a row of dark teal inverted-U hoops on ground rails (48_50, 50_48, 183_182),
  about as high as a bike's wheel top plus a hand;
- the movable rack is a galvanised grid rack, two ground rails, upright bars and a rounded end
  frame (160_159; a darker one of the same make at 19_15 is not told apart here).

Marked guesses: every size not scaled from those pictures (48 to 56 mm tube, 0.6 m hoop pitch,
0.11 m bar pitch), and the whole look of the locker, the cage and the skateboard rack, which no
photograph shows. Headings: a rack in a row lies along the row, a lone one parallel to the nearest
wall or walk or road edge, else east. That is inferred, not surveyed.

`stands` is pure (points, lines and walls in, headings and bike places out); `site_stands` reads
the lines from the site's cache.
"""

from __future__ import annotations

import json
import math
from dataclasses import dataclass, replace
from functools import cache

import numpy as np

from .assets import Asset, Primitive
from .meshkit import hex_to_linear

ROW_M = 4.0             # neighbours this near make a row
EDGE_M = 6.0            # how far a lone rack looks for a wall or edge to lie along
MAX_NUDGE_M = 0.8
BIKE_HALF_M = 0.87      # half a parked bike's length

HOOP_PITCH, HOOP_W, HOOP_H, HOOP_R = 0.6, 0.54, 0.85, 0.025
HOOP_SIDE = 0.12        # a bike's middle from the hoop it leans on
COMB_PITCH, COMB_BAY, COMB_H = 0.11, 0.55, 0.75
COMB_STAND_M = 0.55     # a bike's middle from the comb its front wheel is in
LOCKER_LONG, LOCKER_H = 1.9, 1.25
CAGE_X, CAGE_Y, CAGE_H = 2.6, 2.2, 2.2

TEAL, GALV, DARK = "#2f6a62", "#a3a8ab", "#3c3f41"


@dataclass(frozen=True)
class Stand:
    """One mapped point as it is built: where, which way, what, and the places for bikes."""

    x: float
    y: float
    yaw: float                  # the heading of its long side (the row)
    kind: str                   # hoop | comb | locker | cage | skate
    size: float = 0             # hoops or bike places; a locker's width in m
    slots: tuple = ()           # (x, y, heading) of each bike it can hold


def kind_of(cls: str, type_text: str | None = None) -> str:
    """The kind of thing UH's `TYPE` names."""
    if cls == "skateboard_rack":
        return "skate"
    text = (type_text or "").lower()
    if "locker" in text:
        return "locker"
    if "cage" in text:
        return "cage"
    return "comb" if "mov" in text else "hoop"


def footprint(kind: str, size: float) -> tuple[float, float]:
    """(along the row, across it) in metres."""
    if kind == "hoop":
        return (size - 1) * HOOP_PITCH + 0.2, HOOP_W + 0.08
    if kind == "comb":
        return size * COMB_BAY + 0.15, 0.45
    if kind == "locker":
        return size, LOCKER_LONG
    if kind == "cage":
        return CAGE_X, CAGE_Y
    return 1.2, 0.45


# ---- which way each stands, and the bikes in it --------------------------------------


def _family(kind: str) -> str:
    return kind if kind in ("locker", "cage") else "rack"


def _row_axis(point: np.ndarray, others: np.ndarray) -> float | None:
    """The heading of the row `point` stands in: the line through it that most of its neighbours
    are on (the shortest step where that is a tie, so two rows side by side stay two rows)."""
    best = None
    steps = others - point
    for d in steps:
        length = float(np.hypot(*d))
        if length < 0.2:
            continue
        on = np.abs(steps @ (-d[1], d[0])) / length < 0.7
        score = (int(on.sum()), -length)
        if best is None or score > best[0]:
            best = score, np.vstack([point, others[on]])
    if best is None:
        return None
    line = best[1] - best[1].mean(axis=0)
    vectors = np.linalg.eigh(line.T @ line)[1]
    return float(math.atan2(vectors[1, 1], vectors[0, 1]) % math.pi)


def _nearest_edge(p: np.ndarray, lines: np.ndarray):
    """(heading, foot) of the nearest line within EDGE_M, or None."""
    if not len(lines):
        return None
    a, d = lines[:, 0], lines[:, 1] - lines[:, 0]
    t = np.clip(((p - a) * d).sum(axis=1) / np.maximum((d * d).sum(axis=1), 1e-9), 0, 1)
    foot = a + t[:, None] * d
    dist = np.hypot(*(foot - p).T)
    i = int(dist.argmin())
    if dist[i] > EDGE_M:
        return None
    return float(math.atan2(d[i, 1], d[i, 0]) % math.pi), foot[i]


def _turn(x, y, yaw, along, across) -> tuple[float, float]:
    c, s = math.cos(yaw), math.sin(yaw)
    return x + along * c - across * s, y + along * s + across * c


def _rect(x, y, yaw, along, across):
    from shapely.geometry import Polygon

    return Polygon([_turn(x, y, yaw, a * along / 2, b * across / 2)
                    for a, b in ((-1, -1), (1, -1), (1, 1), (-1, 1))])


def _off_the_wall(x, y, yaw, along, across, walls) -> tuple[float, float]:
    """The point, moved as little as it takes (and never far) for the thing not to be in a wall."""
    def clear(px, py):
        shape = _rect(px, py, yaw, along + 0.06, across + 0.06)
        return not any(shape.intersects(w) for w in walls)

    if clear(x, y):
        return x, y
    for k in range(1, int(MAX_NUDGE_M / 0.1) + 1):
        for da, db in ((0, 1), (0, -1), (1, 0), (-1, 0)):
            px, py = _turn(x, y, yaw, da * k * 0.1, db * k * 0.1)
            if clear(px, py):
                return px, py
    return x, y


def _places(kind: str, size: int, x, y, yaw) -> list[tuple[float, float, float]]:
    """Where a bike can stand in this rack: (x, y, heading), heading being its front."""
    out = []
    for i in range(int(size)):
        if kind == "hoop":              # beside a hoop, alternate sides, alternate ways round
            hoop = (i - (size - 1) / 2) * HOOP_PITCH
            along, across = hoop + (HOOP_SIDE if i % 2 == 0 else -HOOP_SIDE), 0.0
            face = yaw + (math.pi / 2 if i % 2 == 0 else -math.pi / 2)
        else:                           # front wheel between two bars, from either side
            along = (i - (size - 1) / 2) * COMB_BAY
            side = 1 if i % 2 == 0 else -1
            across, face = side * COMB_STAND_M, yaw - side * math.pi / 2
        px, py = _turn(x, y, yaw, along, across)
        out.append((px, py, face % (2 * math.pi)))
    return out


def stands(points, lines=(), walls=()) -> list[Stand]:
    """`points`: [(x, y, kind)]; `lines`: [((x0, y0), (x1, y1))] of walls and edges; `walls`:
    polygons nothing may stand in. One `Stand` per point, in order."""
    from shapely.geometry import LineString

    xy = np.array([(p[0], p[1]) for p in points], float).reshape(-1, 2)
    lines = np.asarray(lines, float).reshape(-1, 2, 2)
    family = [_family(p[2]) for p in points]
    out = []
    for i, (x, y, kind) in enumerate(points):
        d = np.hypot(*(xy - xy[i]).T)
        near = [j for j in range(len(points)) if d[j] <= ROW_M and family[j] == family[i]]
        gap = min((d[j] for j in near if j != i), default=ROW_M)
        edge = _nearest_edge(xy[i], lines)
        yaw = _row_axis(xy[i], xy[[j for j in near if j != i]])
        if yaw is None:
            yaw = edge[0] if edge else 0.0
        size = 0
        if kind == "hoop":
            size = int(np.clip((gap - 0.2) // HOOP_PITCH + 1, 1, 4))
        elif kind == "comb":
            size = int(np.clip((gap - 0.15) // COMB_BAY, 1, 4))
        elif kind == "locker":
            size = round(float(np.clip(gap - 0.02, 0.72, 1.0)) / 0.04) * 0.04
            size = round(min(size, max(gap - 0.01, 0.72)), 2)
            # the door (local +y) faces away from the nearest wall
            if edge and ((edge[1] - xy[i]) @ (-math.sin(yaw), math.cos(yaw))) > 0:
                yaw += math.pi
        x, y = _off_the_wall(float(x), float(y), yaw, *footprint(kind, size), walls)
        out.append(Stand(x, y, yaw % (2 * math.pi), kind, size))

    bodies = [_rect(s.x, s.y, s.yaw, *footprint(s.kind, s.size)) for s in out]
    taken: list[tuple[int, object]] = []
    for i, s in enumerate(out):
        if s.kind not in ("hoop", "comb"):
            continue
        slots = []
        for px, py, face in _places(s.kind, s.size, s.x, s.y, s.yaw):
            c, n = math.cos(face) * BIKE_HALF_M, math.sin(face) * BIKE_HALF_M
            bike = LineString([(px - c, py - n), (px + c, py + n)])
            if (any(bike.distance(w) < 0.12 for w in walls)
                    or any(j != i and bike.distance(b) < 0.08 for j, b in enumerate(bodies))
                    or any(j != i and bike.distance(other) < 0.22 for j, other in taken)):
                continue
            slots.append((px, py, face))
            taken.append((i, bike))
        out[i] = replace(s, slots=tuple(slots))
    return out


# ---- the site's walls and edges ------------------------------------------------------

EDGE_SURFACES = ("Walkways", "Curbs", "Wall", "Rock Wall", "Planter beds", "Hardscape cement")
SOLID_SURFACES = ("Wall", "Rock Wall")


def site_lines(site, model, near: np.ndarray):
    """(edge segments, solid polygons) within reach of the points `near`."""
    from shapely.geometry import Polygon

    lines, walls = [], []

    def add(ring, solid: bool, holes=()) -> None:
        for hole in holes:
            add(hole, False)
        ring = np.asarray(ring, float)[:, :2]
        if len(ring) < 2:
            return
        lo, hi = ring.min(axis=0) - EDGE_M, ring.max(axis=0) + EDGE_M
        if not ((near >= lo) & (near <= hi)).all(axis=1).any():
            return
        lines.extend((a, b) for a, b in zip(ring, ring[1:], strict=False)
                     if math.dist(a, b) >= 0.8)
        if solid and len(ring) >= 4:
            walls.append(Polygon(ring, [np.asarray(h, float)[:, :2] for h in holes]).buffer(0))

    for building in model.buildings:
        outer, *yards = [list(r) + [r[0]] for r in building.rings]
        add(outer, True, yards)                      # racks stand in courtyards too
    cache = site.root / "cache" / "opendata"
    for name in ("uh_landcover.json", "uh_roads.json"):
        if not (cache / name).exists():
            continue
        for f in json.loads((cache / name).read_text()):
            geom = f.get("geometry") or {}
            kind = (f.get("properties") or {}).get("SURFACE_TYPE")
            if geom.get("type") == "Polygon" and kind in EDGE_SURFACES:
                add(geom["coordinates"][0], kind in SOLID_SURFACES, geom["coordinates"][1:])
            elif geom.get("type") == "LineString" and name == "uh_roads.json":
                add(geom["coordinates"], False)
    return lines, walls


def site_stands(site, model) -> dict[tuple, Stand]:
    """The stand of every mapped rack out of doors, by the point's own (x, y)."""
    from .campus_model import inside_any_building

    if model is None:
        return {}
    props = [p for p in model.props if p.cls in ("bike_rack", "skateboard_rack")
             and not inside_any_building(model, p.xy)]
    if not props:
        return {}
    points = [(p.xy[0], p.xy[1], kind_of(p.cls, (p.props or {}).get("type"))) for p in props]
    lines, walls = site_lines(site, model, np.array([p[:2] for p in points]))
    return {p.xy: s for p, s in zip(props, stands(points, lines, walls), strict=True)}


# ---- what they look like -------------------------------------------------------------


def _sweep(path, radius: float, seg: int = 8):
    """A round tube along a path, closed at both ends; the sides share corners, being round."""
    path = np.asarray(path, float)
    step = np.diff(path, axis=0)
    step /= np.linalg.norm(step, axis=1)[:, None]
    tangent = np.vstack([step[:1], step[:-1] + step[1:], step[-1:]])
    tangent /= np.linalg.norm(tangent, axis=1)[:, None]
    u = np.cross(tangent[0], (0, 0, 1) if abs(tangent[0][2]) < 0.9 else (1, 0, 0))
    ang = np.linspace(0, 2 * math.pi, seg, endpoint=False)
    rings = []
    for p, t in zip(path, tangent, strict=True):
        u = u - t * (u @ t)                              # carried along, so it does not twist
        u /= np.linalg.norm(u)
        v = np.cross(t, u)
        rings.append(p + radius * (np.cos(ang)[:, None] * u + np.sin(ang)[:, None] * v))
    n = len(path)
    i = np.arange(seg)
    j = (i + 1) % seg
    faces = [np.r_[np.c_[i, j, j + seg], np.c_[i, j + seg, i + seg]] + k * seg
             for k in range(n - 1)]
    caps = [rings[0], rings[-1]]
    base = n * seg
    for end in range(len(caps)):
        fan = np.c_[np.full(seg - 2, 0), np.arange(1, seg - 1), np.arange(2, seg)]
        faces.append((fan if end else fan[:, ::-1]) + base + end * seg)
    return np.vstack(rings + caps), np.vstack(faces)


def _box(center, size):
    """A box with its own corners on every face, so the edges stay crisp."""
    from .furniture import _box as solid

    v, f = solid(center, size)
    # the triangles of one face share corners, faces do not
    verts, faces = [], []
    for k in range(0, len(f), 2):
        used = list(dict.fromkeys(f[k:k + 2].ravel().tolist()))
        faces += [[used.index(i) + len(verts) for i in tri] for tri in f[k:k + 2]]
        verts += [v[i] for i in used]
    verts, faces = np.array(verts), np.array(faces)
    a = verts[faces]
    outward = np.einsum("ij,ij->i", np.cross(a[:, 1] - a[:, 0], a[:, 2] - a[:, 0]),
                        a.mean(axis=1) - np.asarray(center, float))
    faces[outward < 0] = faces[outward < 0][:, ::-1]
    return verts, faces


def _bend(corner, toward_a, toward_b, r: float, n: int = 5):
    """A rounded corner of radius `r` between two straight runs at right angles."""
    corner, a, b = (np.asarray(v, float) for v in (corner, toward_a, toward_b))
    centre = corner + (a + b) * r
    return [centre - b * r * math.cos(q) - a * r * math.sin(q)
            for q in np.linspace(0, math.pi / 2, n + 1)]


def _part(hex_colour: str, parts, rough=0.55, metal=0.4) -> Primitive:
    verts, faces, n = [], [], 0
    for v, f in parts:
        verts.append(v)
        faces.append(f + n)
        n += len(v)
    return Primitive(np.vstack(verts), np.vstack(faces), None, hex_to_linear(hex_colour),
                     roughness=rough, metallic=metal)


def _hoop_parts(n: int):
    tubes, plates = [], []
    half, top, bend = HOOP_W / 2, HOOP_H - HOOP_R, 0.13
    xs = [(i - (n - 1) / 2) * HOOP_PITCH for i in range(n)]
    for x in xs:
        path = [(x, -half, 0.0), *_bend((x, -half, top), (0, 0, -1), (0, 1, 0), bend),
                *_bend((x, half, top), (0, -1, 0), (0, 0, -1), bend), (x, half, 0.0)]
        tubes.append(_sweep(path, HOOP_R))
        plates += [_box((x, y, 0.005), (0.11, 0.09, 0.01)) for y in (-half, half)]
    for y in (-half, half):
        tubes.append(_sweep([(xs[0] - 0.1, y, 0.022), (xs[-1] + 0.1, y, 0.022)], 0.022, 6))
    return [_part(TEAL, tubes + plates)]


def _comb_parts(n: int):
    length = n * COMB_BAY + 0.15
    half, top, parts = length / 2, COMB_H, []
    # the frame: up one end, round, along the top, round, down the other
    path = [(-half, 0, 0.03), *_bend((-half, 0, top), (0, 0, -1), (1, 0, 0), 0.1),
            *_bend((half, 0, top), (-1, 0, 0), (0, 0, -1), 0.1), (half, 0, 0.03)]
    parts.append(_sweep(path, 0.025))
    parts.append(_sweep([(-half, 0, 0.17), (half, 0, 0.17)], 0.018, 6))
    first = -(n - 1) / 2 * COMB_BAY + COMB_PITCH / 2
    for k in range(-10, int(length / COMB_PITCH) + 10):
        x = first + k * COMB_PITCH
        if abs(x) < half - 0.06:
            parts.append(_sweep([(x, 0, 0.17), (x, 0, top)], 0.008, 5))
    for y in (-0.17, 0.17):                                     # the two ground rails
        parts.append(_sweep([(-half - 0.03, y, 0.024), (half + 0.03, y, 0.024)], 0.024, 6))
    for x in (-half, half):                                     # the feet
        parts.append(_sweep([(x, -0.22, 0.022), (x, 0.22, 0.022)], 0.022, 6))
    return [_part(GALV, parts, 0.45, 0.6)]


def _locker_parts(width: float):
    w, deep, high = width - 0.01, LOCKER_LONG, LOCKER_H
    front = deep / 2
    shell = [_box((0, 0, 0.05 + (high - 0.1) / 2), (w, deep, high - 0.1)),
             _box((0, 0, high - 0.02), (w + 0.008, deep + 0.02, 0.04))]
    door = [_box((0, front + 0.008, high / 2 - 0.01), (w - 0.1, 0.016, high - 0.22))]
    dark = [_box((0, 0, 0.025), (w - 0.06, deep - 0.06, 0.05))]
    dark += [_box((0, front + 0.018, z), (w * 0.45, 0.006, 0.018))       # vents
             for z in (0.3, 0.34, 0.38, 0.92, 0.96, 1.0)]
    dark += [_box((w / 2 - 0.12, front + 0.026, 0.68), (0.035, 0.022, 0.11))]     # the lock
    return [_part("#7f878b", shell, 0.5, 0.35), _part("#949b9f", door, 0.5, 0.35),
            _part("#24272a", dark, 0.6, 0.3)]


def _cage_parts():
    hx, hy, top = CAGE_X / 2, CAGE_Y / 2, CAGE_H
    corners = [(-hx, -hy), (hx, -hy), (hx, hy), (-hx, hy)]
    frame = [_sweep([(x, y, 0), (x, y, top)], 0.03, 6) for x, y in corners]
    wires = []
    for k, (a, b) in enumerate(zip(corners, corners[1:] + corners[:1], strict=True)):
        a, b = np.array(a, float), np.array(b, float)
        length = float(np.linalg.norm(b - a))
        u = (b - a) / length

        def at(s, z, a=a, u=u):
            return np.array([*(a + u * s), z])

        for z in (0.08, top):
            frame.append(_sweep([at(0, z), at(length, z)], 0.022, 6))
        if k == 2:                                  # the gate: a post, its frame and a latch
            for s in (length / 2 - 0.5, length / 2 + 0.5):
                frame.append(_sweep([at(s, 0.08), at(s, top)], 0.025, 6))
            frame.append(_box((*at(length / 2 - 0.42, 1.0)[:2], 1.0), (0.08, 0.07, 0.14)))
        # chain link: flat wires both diagonals, seen from either side
        pitch, low, rise = 0.2, 0.1, top - 0.12
        for slope in (1, -1):
            for c in np.arange(-rise, length + rise, pitch):
                s0, s1 = max(c, 0.0), min(c + rise, length)
                if s1 - s0 < 0.03:
                    continue
                z0, z1 = s0 - c, s1 - c
                if slope < 0:
                    z0, z1 = rise - z0, rise - z1
                p, q = at(s0, low + z0), at(s1, low + z1)
                side = np.cross(q - p, (-u[1], u[0], 0.0))
                side *= 0.005 / np.linalg.norm(side)
                v = np.array([p - side, q - side, q + side, p + side])
                wires.append((v, np.array([(0, 1, 2), (0, 2, 3), (0, 2, 1), (0, 3, 2)])))
    return [_part("#6e7478", frame, 0.5, 0.5), _part(GALV, wires, 0.45, 0.6)]


def _skate_parts():
    frame = [_sweep([(-0.6, y, 0.025), (0.6, y, 0.025)], 0.024, 6) for y in (-0.19, 0.19)]
    for i in range(8):                              # a hoop either side of each slot
        x = -0.525 + i * 0.15
        path = [(x, -0.19, 0.02), *_bend((x, -0.19, 0.38), (0, 0, -1), (0, 1, 0), 0.08),
                *_bend((x, 0.19, 0.38), (0, -1, 0), (0, 0, -1), 0.08), (x, 0.19, 0.02)]
        frame.append(_sweep(path, 0.012, 6))
    return [_part(DARK, frame, 0.5, 0.5)]


@cache
def asset(kind: str, size: float = 0) -> Asset:
    """The shared model of one stand, its long side along x, origin on the ground."""
    prims = (_hoop_parts(int(size)) if kind == "hoop" else
             _comb_parts(int(size)) if kind == "comb" else
             _locker_parts(float(size)) if kind == "locker" else
             _cage_parts() if kind == "cage" else _skate_parts())
    cls = "skateboard_rack" if kind == "skate" else "bike_rack"
    name = f"rack_{kind}" + (f"_{size:g}" if size else "")
    return Asset(name, cls, prims,
                 {"source": "drawn for this project", "licence": "own work",
                  "from": "walk photos 48_50, 50_48, 183_182, 160_159",
                  "guess": "sizes not scaled from them; locker, cage and skateboard rack"})
