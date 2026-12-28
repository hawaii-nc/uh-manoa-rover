"""The open hall inside a building that stands over a terrace, and the terrace round it.

UH's Campus Center is hollow: its terrace runs in under the upper floor and opens, at the west
end, into a court two storeys high. The court has the building's own roof over it, a grid of deep
beams with skylights, but no walls under that roof on its two outer sides: one looks out between
the roof and the parapet. Flags hang along the parapets, tables stand on the floor.

An `undercroft` in a style sheet (see `undercroft.py`) may describe it:

    undercroft:
      level_at: [E, N]
      beams: {through: [E, N], along: [E, N, E, N], every_m: 2.87, deep_m: 0.5, wide_m: 0.28,
              color: '#d9d6cc', lamp: '#fff1d0'}
      inside: {wall: '#cfc0ab', frame: '#3a3733', door: '#7a4f2c', board: '#c9d6c6'}
      court:
        edge: [E, N, E, N]          # the floor above ends at this line; the court is on its left
        parapet_m: 1.0
        skylights: [[E, N], ...]
        flags_m: 0.42               # one every so far; left out = none
        opening: [E, N]             # the surveyed "room" here is really a hole with stairs in it

Where each number comes from is on the sheet. Named guesses, the same on every build: which bay
of an inside wall has a window, a door or a notice board; which flag hangs where; the depth of
the walk along the upper floor (`GALLERY_M`); where exactly a table stands.
"""

from __future__ import annotations

import math

import numpy as np
import shapely
from shapely.geometry import LineString, Point, Polygon

from .meshkit import Scene, polygon_rings, stable_seed, wall_normal

GALLERY_M = 3.0             # the upper floor's walk along the court
SLAB_M = 0.45               # what shows of a floor's edge
LID_M = 0.35                # the roof over the beams
COURT_BEAM_M = 0.85         # the beams under the roof, against a 2.1 m door in the photograph
EDGE_BEAM_M = 1.15          # the roof's edge, seen from outside
RUN_M = 4.3                 # one bay of an inside wall
CLEAR_M = 1.45              # a table's middle from any line people walk, or a wall
DOWN_M = 3.6                # how far the stair opening shows
FLAG = (0.62, 0.95)         # a flag's width along the pole and its fall
POLE_M = 0.95

# Flags of plain stripes: colours from the hoist (upright) or from the top (level).
STRIPES = {
    "fr": ("up", "#0055a4", "#ffffff", "#ef4135"), "it": ("up", "#009246", "#ffffff", "#ce2b37"),
    "ie": ("up", "#169b62", "#ffffff", "#ff883e"), "be": ("up", "#1a1a1a", "#fae042", "#ed2939"),
    "ro": ("up", "#002b7f", "#fcd116", "#ce1126"), "ng": ("up", "#008751", "#ffffff", "#008751"),
    "pe": ("up", "#d91023", "#ffffff", "#d91023"), "ml": ("up", "#14b53a", "#fcd116", "#ce1126"),
    "de": ("on", "#1a1a1a", "#dd0000", "#ffce00"), "nl": ("on", "#ae1c28", "#ffffff", "#21468b"),
    "at": ("on", "#ed2939", "#ffffff", "#ed2939"), "ee": ("on", "#0072ce", "#1a1a1a", "#ffffff"),
    "lt": ("on", "#fdb913", "#006a44", "#c1272d"), "bg": ("on", "#ffffff", "#00966e", "#d62612"),
    "hu": ("on", "#cd2a3e", "#ffffff", "#436f4d"), "co": ("on", "#fcd116", "#003893", "#ce1126"),
    "id": ("on", "#ff0000", "#ffffff"), "ua": ("on", "#0057b7", "#ffd700"),
    "th": ("on", "#a51931", "#f4f5f8", "#2d2a4a", "#f4f5f8", "#a51931"),
    "mu": ("on", "#ea2839", "#1a206d", "#ffd500", "#00a551"),
}


def check(spec: dict) -> str | None:
    """What is wrong with a sheet's `undercroft`, if anything."""
    if not {"level_at"} <= set(spec) <= {"level_at", "tall_at", "beams", "inside", "court"} or \
            any(len(p) != 2 for p in [spec.get("level_at", ()), *spec.get("tall_at", [])]):
        return "undercroft needs level_at [E, N] and maybe tall_at, a list of [E, N]"
    beams, court = spec.get("beams"), spec.get("court")
    if beams is not None and (
            not {"through", "along", "every_m"} <= set(beams) <= {
                "through", "along", "every_m", "deep_m", "wide_m", "color", "lamp"}
            or len(beams["through"]) != 2 or len(beams["along"]) != 4 or beams["every_m"] < 0.8):
        return "undercroft beams need through [E, N], along [E, N, E, N] and every_m, 0.8 or more"
    if not set(spec.get("inside") or {}) <= {"wall", "frame", "door", "glass", "board", "stripe",
                                             "skirting"}:
        return "undercroft inside: colours for wall, frame, door, glass, board, stripe, skirting"
    if court is not None and (
            beams is None or not {"edge"} <= set(court) <= {
                "edge", "parapet_m", "skylights", "flags_m", "opening", "band"}
            or len(court["edge"]) != 4 or any(len(p) != 2 for p in court.get("skylights", []))):
        return "an undercroft's court needs beams, an edge [E, N, E, N] and skylights as [E, N]"
    return None


def _parts(geom, least: float = 0.05) -> list:
    return [g for g in getattr(geom, "geoms", [geom])
            if g.geom_type == "Polygon" and g.area > least]


def _lines(geom, least: float = 0.15) -> list:
    return [g for g in getattr(geom, "geoms", [geom])
            if g.geom_type == "LineString" and g.length > least]


def _left_of(edge, far: float = 200.0) -> Polygon:
    """Everything on the left of a line, a long way out."""
    (x0, y0), (x1, y1) = edge[:2], edge[2:]
    long = math.dist((x0, y0), (x1, y1))
    ux, uy = (x1 - x0) / long, (y1 - y0) / long
    a, b = (x0 - ux * far, y0 - uy * far), (x1 + ux * far, y1 + uy * far)
    return Polygon([a, b, (b[0] - uy * far, b[1] + ux * far), (a[0] - uy * far, a[1] + ux * far)])


class Court:
    """Where the court is, read from the terrace's own survey; everything else hangs off it."""

    def __init__(self, croft, spec: dict) -> None:
        self.spec, self.croft = spec, croft
        self.side = _left_of(spec["edge"])
        floor = shapely.union_all([f.region for f in croft.floors if f.raised])
        holes = [r for r in croft.rooms if "opening" in spec
                 and r.distance(Point(spec["opening"])) < 1.0]
        self.hole = holes[0] if holes else None
        solid = [r for r in croft.rooms if r is not self.hole]
        whole = shapely.union_all([Polygon(p.exterior) for p in _parts(floor)])
        inside = whole.intersection(self.side)
        for r in solid:
            inside = inside.difference(r.buffer(0.01))
        found = max(_parts(inside), key=lambda p: p.area)
        self.region = Polygon(found.exterior, [h for h in found.interiors
                                               if Polygon(h).area > 60.0])
        (x0, y0), (x1, y1) = spec["edge"][:2], spec["edge"][2:]
        n = wall_normal((x0, y0), (x1, y1))              # away from the court
        self.gallery = shapely.intersection(
            Polygon([(x0, y0), (x1, y1), (x1 + n[0] * GALLERY_M, y1 + n[1] * GALLERY_M),
                     (x0 + n[0] * GALLERY_M, y0 + n[1] * GALLERY_M)]), whole.buffer(0.0))
        self.columns = [c for c in croft.columns
                        if self.region.buffer(0.6).contains(c.centroid)]


class Beams:
    """A square grid of beams, laid through a point along a line, cut to a polygon."""

    def __init__(self, spec: dict) -> None:
        a, b = spec["along"][:2], spec["along"][2:]
        long = math.dist(a, b)
        self.u = np.array([(b[0] - a[0]) / long, (b[1] - a[1]) / long])
        self.v = np.array([-self.u[1], self.u[0]])
        self.at, self.step = np.array(spec["through"], float), float(spec["every_m"])
        self.spec, self.yaw = spec, math.atan2(self.u[1], self.u[0])

    def local(self, x, y):
        d = np.array([x, y], float) - self.at
        return float(d @ self.u), float(d @ self.v)

    def world(self, s, t):
        p = self.at + self.u * s + self.v * t
        return float(p[0]), float(p[1])

    def cells(self, poly) -> list[tuple[float, float]]:
        """The middles of the coffers over a polygon: `through` is the middle of one."""
        s, t = zip(*[self.local(*p) for p in poly.exterior.coords], strict=True)
        k = [range(math.floor(min(w) / self.step), math.ceil(max(w) / self.step) + 1)
             for w in (s, t)]
        out = [self.world(i * self.step, j * self.step) for i in k[0] for j in k[1]]
        return [p for p in out if poly.contains(Point(p))]

    def draw(self, mesh, poly, under: float, deep: float, wide: float) -> float:
        """Beams hanging `deep` below `under`. Returns their length."""
        s, t = zip(*[self.local(*p) for p in poly.exterior.coords], strict=True)
        total = 0.0
        for turn, (across, run) in enumerate(((t, s), (s, t))):
            lo, hi = math.floor(min(across) / self.step), math.ceil(max(across) / self.step)
            for j in range(lo, hi + 1):
                c = (j + 0.5) * self.step
                ends = [(min(run) - 1, c), (max(run) + 1, c)]
                line = LineString([self.world(*(e if not turn else e[::-1])) for e in ends])
                for piece in _lines(line.intersection(poly), 0.4):
                    (x0, y0), (x1, y1) = piece.coords[0], piece.coords[-1]
                    long = piece.length
                    # crossing beams differ by a hair, or their undersides would flicker
                    mesh.box(((x0 + x1) / 2, (y0 + y1) / 2, under - deep + 0.004 * turn),
                             (long, wide, deep), math.atan2(y1 - y0, x1 - x0))
                    total += long
        return total


def _glow(scene: Scene, name: str, color: str) -> str:
    """A surface as bright as a lamp's face or the sky through a skylight."""
    return scene.color_material(name, color, roughness=1.0)


def ceiling(scene: Scene, group: str, beams: Beams, poly, under: float, lamps: bool) -> dict:
    """The coffered ceiling of the low part of a terrace, with a round lamp in every other one."""
    spec = beams.spec
    mesh = scene.mesh(group, "building", scene.color_material(
        "beam", spec.get("color", "#d9d6cc"), roughness=0.9))
    deep, wide = spec.get("deep_m", 0.5), spec.get("wide_m", 0.28)
    out = {"beam_m": 0.0, "lamps": 0}
    lamp = scene.mesh(group, "building", _glow(scene, "lamp_face", spec.get("lamp", "#fff1d0")))
    for part in _parts(poly, 4.0):
        out["beam_m"] += beams.draw(mesh, part, under, deep, wide)
        for x, y in beams.cells(part.buffer(-0.5)) if lamps else []:
            i, j = (round(c / beams.step) for c in beams.local(x, y))
            if (i + j) % 2 == 0:
                lamp.cylinder((x, y, under - 0.12), 0.21, 0.11, segments=10)
                out["lamps"] += 1
    return out


def _flag(scene: Scene, group: str, at, out, along, z: float, which: str) -> None:
    """One flag on a pole that stands out level over the court, the cloth hanging from it."""
    turn, *colors = STRIPES[which]
    wide, fall = FLAG
    pole = scene.mesh(group, "prop", scene.color_material("flag_pole", "#26282a", roughness=0.5))
    x, y = at
    yaw = math.atan2(out[1], out[0])
    pole.box((x + out[0] * POLE_M / 2, y + out[1] * POLE_M / 2, z), (POLE_M, 0.03, 0.03), yaw)
    n = len(colors)
    for i, c in enumerate(colors):
        mesh = scene.mesh(group, "prop", scene.color_material("flag", c, roughness=0.95))
        a, b = i / n, (i + 1) / n
        # hung by one side, so what is level on the flag hangs upright
        (o0, o1), (z0, z1) = (((a, b), (0, 1)) if turn == "on" else ((0, 1), (a, b)))
        p = []
        for o, d in ((o0, z0), (o1, z0), (o1, z1), (o0, z1)):
            far, bend = POLE_M - wide + wide * o, 0.05 * math.sin(3.0 * o + 2.0 * d)
            p.append((x + out[0] * far + along[0] * bend, y + out[1] * far + along[1] * bend,
                      z - fall * d))
        mesh.quad(*p)
        mesh.quad(*p[::-1])


def _parapet(scene: Scene, group: str, court: Court, line, low: float, high: float,
             seed: int) -> int:
    """A parapet along one side of the court with its row of flags; the court is on the right."""
    p, q = line
    long = math.dist(p, q)
    if long < 0.3:
        return 0
    n = wall_normal(p, q)
    u = ((q[0] - p[0]) / long, (q[1] - p[1]) / long)
    skin = scene.mesh(group, "building", scene.color_material(
        "court_band", court.spec.get("band", "#e4e0d4"), roughness=0.9))
    mid = ((p[0] + q[0]) / 2 - n[0] * 0.12, (p[1] + q[1]) / 2 - n[1] * 0.12)
    skin.box((*mid, low), (long, 0.24, high - low), math.atan2(u[1], u[0]))
    every = court.spec.get("flags_m")
    if not every or long < 1.5:
        return 0
    rng = np.random.default_rng(seed)
    names, count = sorted(STRIPES), int((long - 0.6) / every)
    for k in range(count):
        s = 0.3 + (k + 0.5) * (long - 0.6) / count
        _flag(scene, group, (p[0] + u[0] * s, p[1] + u[1] * s), n, u, high - 0.1,
              names[int(rng.integers(len(names)))])
    return count


def room_front(scene: Scene, group: str, p, q, z: float, high: float, look: dict,
               court: bool, plain: bool = False) -> int:
    """An inside wall seen from the terrace: plain plaster with dark windows, wooden doors and
    notice boards in turn. Which bay has which is a guess, the same on every build. `plain` is
    a wall the sheet's `fronts` describe."""
    long = math.dist(p, q)
    wall = scene.mesh(group, "building", scene.color_material(
        "inside", look.get("wall", "#cfc0ab"), roughness=0.92, texture="plaster", tint=True))
    wall.wall(p, q, z - 0.4, high)
    if long < 1.6 or plain:
        return 0
    n = wall_normal(p, q)
    u = ((q[0] - p[0]) / long, (q[1] - p[1]) / long)
    yaw = math.atan2(u[1], u[0])

    def bar(prefix, color, s0, s1, z0, z1, out, cls="building", **kw):
        mesh = scene.mesh(group, cls, scene.color_material(prefix, color, **kw))
        s = (s0 + s1) / 2
        mesh.box((p[0] + u[0] * s + n[0] * out / 2, p[1] + u[1] * s + n[1] * out / 2, z + z0),
                 (s1 - s0, out, z1 - z0), yaw)

    frame, glass = look.get("frame", "#3a3733"), look.get("glass", "#23282b")
    windows, count = 0, max(1, int(long // RUN_M))
    bay = long / count
    turn = stable_seed("inside", round(p[0], 1), round(p[1], 1)) % 3
    bar("skirting", look.get("skirting", "#5d4a3c"), 0.0, long, 0.0, 0.14, 0.02)
    for k in range(count):
        a, b = k * bay, (k + 1) * bay
        kind = (k + turn) % 3 if long > 6.0 else 1 + (k + turn) % 2
        mid = (a + b) / 2
        if kind == 0 or (court and kind == 2):
            w0, w1 = a + 0.35, b - 0.35
            bar("window_frame", frame, w0, w1, 0.85, 2.55, 0.05, roughness=0.5)
            panes = max(1, round((w1 - w0) / 1.2))
            for i in range(panes):
                s0 = w0 + 0.06 + i * (w1 - w0 - 0.06) / panes
                s1 = w0 + (i + 1) * (w1 - w0 - 0.06) / panes
                bar("court_glass", glass, s0, s1, 0.91, 2.49, 0.065, "window",
                    roughness=0.12, metallic=0.1)
            if court and look.get("stripe"):
                bar("stripe", look["stripe"], w0, w1, 0.72, 0.85, 0.055)
            windows += panes
        elif kind == 1:
            half = min(0.5, bay / 2 - 0.15)
            bar("door_frame", frame, mid - half - 0.07, mid + half + 0.07, 0.0, 2.2, 0.04)
            bar("inside_door", look.get("door", "#7a4f2c"), mid - half, mid + half, 0.0, 2.12,
                0.06, "door", roughness=0.6)
        else:
            half = min(1.5, bay / 2 - 0.3)
            bar("board_frame", frame, mid - half, mid + half, 0.95, 2.2, 0.05, roughness=0.6)
            bar("board", look.get("board", "#c9d6c6"), mid - half + 0.07, mid + half - 0.07,
                1.02, 2.13, 0.062)
    return windows


def _stair_opening(scene: Scene, group: str, hole, z: float, rail: str) -> None:
    """A hole in the floor with steps going down in it, and a glass guard round it."""
    pit = scene.mesh(group, "building", scene.color_material("stairwell", "#8f8a7e"))
    ring = hole.minimum_rotated_rectangle
    c = list(ring.exterior.coords)[:4]
    if Polygon(c).exterior.is_ccw is False:
        c = c[::-1]
    if math.dist(c[0], c[1]) < math.dist(c[1], c[2]):
        c = [*c[1:], c[0]]
    for a, b in zip(c, c[1:] + c[:1], strict=True):
        pit.wall(b, a, z - DOWN_M, z)
    pit.polygon_cap(Polygon(c), z - DOWN_M)
    long, wide = math.dist(c[0], c[1]), math.dist(c[1], c[2])
    ux, uy = (c[1][0] - c[0][0]) / long, (c[1][1] - c[0][1]) / long
    vx, vy = (c[2][0] - c[1][0]) / wide, (c[2][1] - c[1][1]) / wide
    count = int(min(DOWN_M / 0.17, (long - 0.3) / 0.28))
    step = scene.mesh(group, "stairs", scene.color_material("stair_tread", "#6f6a60"))
    for k in range(count):                       # down from the first corner, half the width
        top, s = z - (k + 1) * 0.17, 0.15 + (k + 0.5) * 0.28
        x, y = (c[0][i] + (ux, uy)[i] * s + (vx, vy)[i] * wide * 0.27 for i in (0, 1))
        step.box((x, y, z - DOWN_M), (0.28, wide * 0.5, top - z + DOWN_M),
                 math.atan2(uy, ux))
    steel = scene.mesh(group, "railing", scene.color_material("court_rail", rail, roughness=0.4,
                                                              metallic=0.4))
    pane = scene.mesh(group, "railing", scene.material(
        "guard_glass", (0.45, 0.62, 0.55), roughness=0.06, opacity=0.28))
    for i, (a, b) in enumerate(zip(c, c[1:] + c[:1], strict=True)):
        if i == 3:                               # the steps' head, half of it
            b = (b[0] + vx * wide * 0.52, b[1] + vy * wide * 0.52)
        run = math.dist(a, b)
        yaw = math.atan2(b[1] - a[1], b[0] - a[0])
        mid = ((a[0] + b[0]) / 2, (a[1] + b[1]) / 2)
        steel.box((*mid, z + 1.03), (run, 0.05, 0.05), yaw)
        pane.wall(a, b, z + 0.1, z + 1.0)
        pane.wall(b, a, z + 0.1, z + 1.0)
        for k in range(int(run // 1.3) + 2):
            s = k / (int(run // 1.3) + 1)
            steel.box((a[0] + (b[0] - a[0]) * s, a[1] + (b[1] - a[1]) * s, z),
                      (0.045, 0.045, 1.05), yaw)


def build(scene: Scene, group: str, court: Court, beams: Beams, look: dict, top: float,
          upper: float, over, rail: str) -> dict:
    """Everything of the court that stands still. `top` is the main roof, `upper` the level of
    the floor above, `over` the ground the main roof covers."""
    spec, out = court.spec, {"flags": 0}
    under = top - LID_M
    skin = scene.mesh(group, "building", scene.color_material(
        "beam", beams.spec.get("color", "#d9d6cc"), roughness=0.9))
    band = scene.mesh(group, "building", scene.color_material(
        "court_band", spec.get("band", "#e4e0d4"), roughness=0.9))
    lid = shapely.union_all([over.intersection(court.side), court.gallery, court.region])
    for part in _parts(lid, 0.3):
        skin.polygon_cap(part, under, up=False)
        out["beam_m"] = round(out.get("beam_m", 0.0)
                              + beams.draw(skin, part, under, COURT_BEAM_M, 0.32), 1)
    sky = scene.mesh(group, "building", _glow(scene, "skylight", "#f4f8ff"))
    half = beams.step / 2 - 0.3
    for x, y in spec.get("skylights", []):
        i, j = (round(c / beams.step) for c in beams.local(x, y))
        cx, cy = beams.world(i * beams.step, j * beams.step)
        sky.box((cx, cy, under - 0.05), (2 * half, 2 * half, 0.04), beams.yaw)
    floor_z = max(f.z for f in court.croft.floors if f.raised)
    low, high = upper - SLAB_M, upper + spec.get("parapet_m", 1.0)
    # the rooms' own roof, a terrace behind the parapet, and the upper floor's walk
    solid = [r for r in court.croft.rooms if r is not court.hole]
    for part in _parts(shapely.union_all(solid).intersection(over).intersection(court.side)):
        band.polygon_cap(part, upper)
    deck = scene.mesh(group, "building", scene.color_material("gallery_floor", "#8a857a"))
    for part in _parts(court.gallery):
        deck.polygon_cap(part, upper + 0.02)
    ring = polygon_rings(court.region)[0]
    line = LineString([court.spec["edge"][:2], court.spec["edge"][2:]])
    for k, (a, b) in enumerate(zip(ring, ring[1:] + ring[:1], strict=True)):
        # the ring runs counter-clockwise, so its walls face away: turned round, the court is
        # on their right
        out["flags"] += _parapet(scene, group, court, (b, a), low, high,
                                 stable_seed("flags", k))
    # the wall at the back of the upper walk
    (x0, y0), (x1, y1) = line.coords[0], line.coords[-1]
    n = wall_normal((x0, y0), (x1, y1))
    back = ((x1 + n[0] * GALLERY_M, y1 + n[1] * GALLERY_M),
            (x0 + n[0] * GALLERY_M, y0 + n[1] * GALLERY_M))
    out["windows"] = room_front(scene, group, *back, upper, under, look, True)
    for c in court.columns:
        band.prism_walls(c, floor_z - 0.4, under)
    if court.hole is not None:
        _stair_opening(scene, group, court.hole, floor_z, rail)
    out["area_m2"] = round(court.region.area, 1)
    out["height_m"] = round(under - floor_z, 2)
    return out


def seats(court: Court, beams: Beams, paths, spacing: float = 2.87) -> list:
    """Where tables stand in the court: on the ceiling's own grid, clear of every line people
    walk, the walls, the columns and the stairs. [(x, y, yaw)]"""
    free = court.region.buffer(-CLEAR_M)
    for c in [*court.columns, *([court.hole] if court.hole is not None else [])]:
        free = free.difference(c.buffer(CLEAR_M))
    if paths:
        free = free.difference(shapely.union_all(list(paths)).buffer(CLEAR_M))
    out: list = []
    s, t = zip(*[beams.local(*p) for p in court.region.exterior.coords], strict=True)
    fine = spacing / 4
    for i in range(math.floor(min(s) / fine), math.ceil(max(s) / fine) + 1):
        for j in range(math.floor(min(t) / fine), math.ceil(max(t) / fine) + 1):
            p = beams.world(i * fine, j * fine)
            if free.contains(Point(p)) and all(math.dist(p, o[:2]) >= 2.55 for o in out):
                out.append((*p, beams.yaw))
    return out


def hall_seats(croft, spec: dict, graph) -> list:
    """`seats` for a sheet's `undercroft`, clear of the walk network: none without a court."""
    if "court" not in spec:
        return []
    paths = []
    if graph is not None:
        x0, y0, x1, y1 = croft.footprint.bounds
        for a, b in graph.g.edges():
            (ax, ay), (bx, by) = ((graph.g.nodes[n]["x"], graph.g.nodes[n]["y"]) for n in (a, b))
            if max(ax, bx) > x0 and min(ax, bx) < x1 and max(ay, by) > y0 and min(ay, by) < y1:
                paths.append(LineString([(ax, ay), (bx, by)]))
    return seats(Court(croft, spec["court"]), Beams(spec["beams"]), paths)
