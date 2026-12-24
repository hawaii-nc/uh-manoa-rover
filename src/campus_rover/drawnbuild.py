"""Build a building from what UH drew: each wall, window, door, pier and railing in its place.

The floors come from `twin/drawn.py` (the floor plan's own line work, fitted to the ground) and
the roofs from the lidar. A style sheet read off photographs gives what a plan cannot: colours,
how high a window starts and stops, what a railing is made of.

What no source gives is a named constant here -- how deep a window is set into its wall, how
tall a door is, how wide its frame -- and is listed under `guesses` in the building's record.
Everything is one shell seen from outside: rooms are not built, only the open floors are.
"""

from __future__ import annotations

import math

import numpy as np
from shapely import prepare
from shapely.geometry import LineString, Point, Polygon
from shapely.ops import linemerge, unary_union

from . import castframe, fronts, gallery, glazing, signs, sunscreen, trimwork, wallstrips
from .hips import with_hips
from .meshkit import Scene, hex_to_linear, polygon_rings, wall_normal
from .rails import RAIL_H_M, add_rail
from .style import Style

BLIND_PLAN = 0.055        # a plan with less window than this in its outside walls draws none
SMALL_M2 = 25.0           # a closed shape bigger than this is a room: `not_walls` leaves it alone
REVEAL_M = 0.18           # how far glass stands back from the face of its wall
SLAB_M = 0.40             # the edge of a floor, as seen from outside
FASCIA_M = 0.55           # the edge of a roof
PARAPET_M = 0.45
DOOR_H_M = 2.13           # a standard 7 ft leaf
DOOR_BACK_M = 0.10
PANE_M = 1.5              # a mullion at least this often, where none is drawn
BAR_OUT_M = 0.03
RIM_M = 0.35              # the beam round the edge of a floor that stands on posts
POST_M = 2.6              # between those posts: a named guess, the photographs show 2-3 m
FOOTING_M = 0.6           # walls reach this far under the ground beside them
GUESSES = ("window reveals 0.18 m, door leaves 2.13 m high, guard rails 1.07 m high, slab "
           "edges 0.40 m: no plan or photograph gives them to scale; " + glazing.GUESS)


def window_heights(style: Style, storey: float, ground: bool,
                   level: int | None = None) -> tuple[float, float]:
    """Sill and head of a window, as metres over the floor."""
    if level in style.window_m:
        sill, head = style.window_m[level]
        return sill, min(head, storey - 0.15)
    if ground and style.ground_floor in ("storefront", "piers"):
        return 0.10, storey * 0.80
    if style.windows == "framed":
        return storey * style.window_band[0], storey * style.window_band[1]
    if style.windows == "curtain":
        return 0.15, storey - 0.45
    if style.windows == "slit":
        return 0.6, storey - 0.5
    return 0.95, min(storey - 0.6, 0.95 + storey * 0.48)


def outer_edges(doc: dict):
    """`(floor, ring, edge index, runs, length)` for every outside wall a plan draws."""
    for n, f in doc["floors"].items():
        for ring, edges in f.solid:
            if not Polygon(ring).exterior.is_ccw:
                continue
            for i, runs in enumerate(edges):
                yield n, ring, i, runs, math.dist(ring[i], ring[(i + 1) % len(ring)])


def glass_share(doc: dict) -> float:
    """How much of a plan's outside wall is drawn as window."""
    glass = whole = 0.0
    for *_, runs, length in outer_edges(doc):
        whole += length
        glass += sum(hi - lo for kind, lo, hi, _ in runs if kind in ("glass", "open"))
    return glass / whole if whole else 0.0


def windows_missing(doc: dict, style: Style) -> bool:
    """Did the draughtsman leave the windows out? A dozen of UH's sheets draw every outside
    wall as one unbroken line, on buildings whose photographs show glass on every side."""
    return style.windows != "none" and glass_share(doc) < BLIND_PLAN


def photo_windows(runs, style: Style) -> list:
    """A wall's runs with windows at the rhythm its photograph shows, in what is plain wall."""
    out = []
    for kind, lo, hi, posts in runs:
        width = hi - lo
        if kind != "wall" or width < 1.8:
            out.append((kind, lo, hi, posts))
            continue
        if style.windows in ("ribbon", "curtain"):
            spans = [(lo + 0.4, hi - 0.4)]
        else:
            n = max(1, int(width // style.bay_m))
            bay = min(style.bay_m, width / n)
            w = min(0.7 if style.windows == "slit" else bay * style.window_ratio, bay - 0.3)
            start = lo + (width - n * bay) / 2
            spans = [(start + (i + 0.5) * bay - w / 2, start + (i + 0.5) * bay + w / 2)
                     for i in range(n)]
        at = lo
        for a, b in spans:
            out += [("wall", at, a, []), ("glass", a, b, [])]
            at = b
        out.append(("wall", at, hi, []))
    return out


def _without(runs, lo: float, hi: float) -> list:
    """A wall's runs with one stretch taken out."""
    out = []
    for kind, a, b, posts in runs:
        if b <= lo or a >= hi:
            out.append((kind, a, b, posts))
            continue
        if lo - a > 0.02:
            out.append((kind, a, lo, posts))
        if b - hi > 0.02:
            out.append((kind, hi, b, posts))
    return out


def under(roofs: list, top_m: float) -> list:
    """The roofs without what a tree gave the lidar: over an open walk its highest return is the
    crown. A flat piece above `top_m` comes down to the building's own main roof; anything else up
    there (a stair house, a slope's stray end) is not there."""
    flat = [r for r in roofs if r["kind"] in ("roof", "cover") and r["z"] <= top_m]
    main = max(flat, key=lambda r: r["poly"].area)["z"] if flat else None
    return [{**r, "z": main} if r["z"] > top_m else r for r in roofs
            if r["z"] <= top_m or (main is not None and r["kind"] in ("roof", "cover"))]


def without(floors: dict, not_walls: list) -> tuple[dict, list]:
    """The plan's floors less what a photograph shows is no wall, and what was taken out."""
    from dataclasses import replace

    floors, out = dict(floors), []
    for spec in not_walls:
        f, at = floors[spec["level"]], Point(spec["at"])
        piers = [p for p in f.piers if p.distance(at) < 0.3]
        rings = [] if piers else [s for s in f.solid if Polygon(s[0]).buffer(0).contains(at)
                                  and Polygon(s[0]).area < SMALL_M2]
        if not piers and not rings:
            raise ValueError(f"not_walls: no pier and no small closed shape at {spec['at']}")
        floors[spec["level"]] = replace(f, piers=[p for p in f.piers if p not in piers],
                                        solid=[s for s in f.solid if s not in rings])
        out += [(spec, p) for p in piers] + [(spec, Polygon(r).buffer(0)) for r, _ in rings]
    return floors, out


def rounded(poly: Polygon, corner_m: float) -> Polygon:
    """A column's outline with its corners rounded, as far as its narrow side allows."""
    x, y = poly.minimum_rotated_rectangle.exterior.coords.xy
    narrow = min(math.dist((x[i], y[i]), (x[i + 1], y[i + 1])) for i in (0, 1))
    r = min(corner_m, 0.48 * narrow)
    out = poly.buffer(-r, join_style=2).buffer(r, quad_segs=3) if r > 0.02 else poly
    return out if out.geom_type == "Polygon" and not out.is_empty else poly


def _tilted(mesh, poly, height, drop: float, down: bool = False) -> None:
    """A flat-shaded polygon laid on a slope: capped flat, then each corner lifted."""
    before = len(mesh.verts)
    mesh.polygon_cap(poly, 0.0, up=not down)
    for chunk in mesh.verts[before:]:
        chunk[:, 2] = height(chunk[:, 0], chunk[:, 1]) + drop


def _corners(flight) -> list[tuple]:
    """A run of stairs as the four corners of its outline."""
    (x, y), (ax, ay), (wx, wy), _ = flight
    return [(x, y), (x + ax, y + ay), (x + ax + wx, y + ay + wy), (x + wx, y + wy)]


class Builder:
    """Writes one building into a scene."""

    def __init__(self, scene: Scene, group: str, doc: dict, style: Style, ground_z,
                 roof_color: str | None = None):
        self.scene, self.group, self.doc, self.style = scene, group, doc, style
        self.ground_z = ground_z
        self.floors, self.grade = doc["floors"], doc["grade"]
        if style.not_walls:
            self.floors, self.gone = without(self.floors, style.not_walls)
            doc = self.doc = {**doc, "floors": self.floors}
        else:
            self.gone = []
        self.lent = {}                 # (floor, ring, edge) -> runs, where the plan has no windows
        if windows_missing(doc, style):
            self.lent = {(n, id(ring), i): photo_windows(runs, style)
                         for n, ring, i, runs, _ in outer_edges(doc)}
        self.order = sorted(self.floors)
        wall = dict(roughness=0.9, texture="plaster", tint=True)
        self.walls = scene.mesh(group, "building", scene.color_material(
            "wall", style.wall, **{**wall, "texture": style.wall_texture}))
        self.trim = scene.mesh(group, "building", scene.color_material("trim", style.trim, **wall))
        self.pier = self.walls if not style.pier else scene.mesh(
            group, "building", scene.color_material("pier", style.pier, **wall))
        self.glass = glazing.glass(scene, group, style.glass)
        self.blind = glazing.blind(scene, group)
        self.frame = scene.mesh(group, "window", scene.color_material(
            "frame", style.frame or "#4a4a48", roughness=0.5, metallic=0.2))
        self.roof = scene.mesh(group, "roof", scene.color_material(
            "roof", style.roof or roof_color or "#8c8c88", roughness=0.95, texture="gravel",
            tint=True))
        self.door = scene.mesh(group, "door", scene.color_material("door", style.door,
                                                                 roughness=0.6))
        self.floor = scene.mesh(group, "building", scene.color_material(
            "floor", "#a8a49a", roughness=0.9, texture="concrete_wall", tint=True))
        self.dark = scene.mesh(group, "building", scene.material(
            "shadow", (0.05, 0.05, 0.055), roughness=1.0))
        self.count = dict(windows=0, doors=0, piers=0, rail_m=0.0, steps=0)
        self.slab = {n: unary_union(self.floors[n].slab).buffer(0) for n in self.order}
        self.rooms = {n: unary_union([Polygon(r).buffer(0) for r, _ in self.floors[n].solid
                                      if Polygon(r).exterior.is_ccw]) for n in self.order}
        for n in self.order:                       # a court inside a block is not part of it
            inner = [Polygon(r).buffer(0) for r, _ in self.floors[n].solid
                     if not Polygon(r).exterior.is_ccw]
            if inner:
                self.rooms[n] = self.rooms[n].difference(unary_union(inner))
            prepare(self.slab[n])
            prepare(self.rooms[n])
        self.fins = {}
        if any("beam" in c for c in style.cast):
            low = min(c.get("from", self.order[0] + 1) for c in style.cast if "beam" in c)
            self.fins = castframe.steady(self.floors, self.rooms,
                                         [n for n in self.order if n >= low])
        if style.piers_run:
            for n, more in wallstrips.run_through(self.floors, self.order).items():
                self.fins[n] = self.fins.get(n, []) + more
        self.roofs = doc["roofs"] if style.top_m is None else under(doc["roofs"], style.top_m)
        self.roofs = with_hips(self.roofs, style.hips)
        if style.cornice:              # what the lidar saw past the wall is the cornice
            self.roofs = [r for r in self.roofs if r["kind"] != "eave"]
        self.parapet_m = PARAPET_M if style.parapet_m is None else style.parapet_m
        if style.parapet_m:            # the wall's edge, where the lidar's median is the roof
            self.roofs = [{**r, "z": r["z"] + style.parapet_m}
                          if r["kind"] in ("roof", "cover") else r for r in self.roofs]
        if style.cornice:
            self.roofs = self.crowned(self.roofs)
        self.columns: list = []
        self.base = None if not style.base else scene.mesh(
            group, "building", scene.color_material("base", style.base["color"], **wall))
        self.flat_z = max((self.grade + r["z"] for r in self.roofs
                           if r["kind"] in ("roof", "cover")), default=math.inf)
        self.nearest: dict = {}
        self.slopes = [r for r in self.roofs if r["kind"] in ("slope", "drape")]
        for r in self.slopes:
            if r["kind"] == "drape":
                r["pts"] = np.asarray(r["net"][0], float)
        self.joint = scene.mesh(group, "building", scene.material(
            f"joint_{style.wall.lstrip('#').lower()}",
            tuple(0.45 * v for v in hex_to_linear(style.wall)), roughness=0.95))

    def crowned(self, roofs: list) -> list:
        """The main flat roofs with one outline each, the one the cornice and parapet follow."""
        flat = [r for r in roofs if r["kind"] in ("roof", "cover")]
        # a terrace or a porch lower down has no cornice
        main = max((r["z"] for r in flat if r["poly"].area > 40), default=math.inf) - 3.0
        out = [r for r in roofs if r not in flat or r["z"] <= main]
        top = self.order[-1]
        left = [r for r in flat if r["z"] > main]
        while left:                         # pieces of one roof come out a little apart
            z = max(left, key=lambda r: r["poly"].area)["z"]
            here = [r for r in left if abs(r["z"] - z) < 0.4]
            left = [r for r in left if abs(r["z"] - z) >= 0.4]
            over = max(r["over"] for r in here)
            for p in trimwork.crown([r["poly"] for r in here],
                                    self.floors[top].piers if over == top else []):
                if p.area <= 40:
                    continue
                out.append(dict(kind="roof", poly=p, z=z, over=over, crown=True))
                out += [dict(kind="soffit", poly=q, z=z, over=over) for q in trimwork.parts(
                    p.difference(self.rooms[over].buffer(0.05, join_style=2)))]
            # an open floor under the roof still finds it overhead
            out += [{**r, "kind": "soffit", "drawn": True} for r in here if r["over"] != over]
            out += [r for r in here if r["poly"].area <= 40 and not any(
                q["poly"].contains(r["poly"].representative_point())
                for q in out if q.get("crown"))]
        return out

    def cast_at(self, n: int, x: float, y: float) -> dict | None:
        """The sheet's `cast` entry for the part of the building over a point."""
        if not self.style.cast:
            return None
        here = Point(x, y)
        top = max((m for m in self.order if self.slab[m].distance(here) < 0.9), default=0)
        return next((c for c in self.style.cast
                     if c["top"] == top and n >= c.get("from", self.order[0] + 1)), None)

    # ------------------------------------------------------------------ heights
    def z(self, n: int) -> float:
        lift = self.style.raised_m if n == self.order[0] else 0.0
        return self.grade + lift + self.doc["floor_z"].get(n, (n - 1) * self.doc["storey_m"])

    def top(self, n: int, x: float, y: float) -> tuple[float, bool]:
        """Where a wall of floor `n` at a point stops, and whether that is a roof."""
        up = n + 1
        if up in self.slab and self.slab[up].buffer(0.05).contains(Point(x, y)):
            return self.z(up), False
        here = Point(x, y)
        slope = self.slope_at(x, y)
        if slope is not None and not self._beside_slope(n, here):
            return slope, True
        best = [r for r in self.roofs if r["over"] == n
                and r["kind"] in ("roof", "cover", "soffit") and r["poly"].distance(here) < 1.0]
        if best:
            r = min(best, key=lambda q: q["poly"].distance(here))
            return self.grade + r["z"], True
        z = self.z(n) + self.doc["storey_m"]
        return min(z, self.z(up)) if up in self.slab else z, True

    def _beside_slope(self, n: int, here: Point) -> bool:
        """Is this the wall of a low flat-roofed wing that only stands next to a sloped roof?"""
        flat = min((r["poly"].distance(here) for r in self.roofs
                    if r["over"] == n and r["kind"] == "roof"), default=math.inf)
        return flat < 0.3 and flat + 0.3 < min(r["poly"].distance(here) for r in self.slopes)

    def slope_at(self, x: float, y: float, reach: float = 1.0) -> float | None:
        """The underside of a sloped or curved roof over a point."""
        here = Point(x, y)
        best = min((r for r in self.slopes if r["poly"].distance(here) < reach),
                   key=lambda r: r["poly"].distance(here), default=None)
        if best is None:
            return None
        if best["kind"] == "drape":
            pts = best["pts"]
            k = int(np.argmin((pts[:, 0] - x) ** 2 + (pts[:, 1] - y) ** 2))
            return self.grade + float(pts[k, 2]) - 0.1
        a, b, px, py, z = best["plane"]
        return self.grade + z + a * (x - px) + b * (y - py) - 0.1

    def foot(self, p, q, z: float) -> float:
        """The bottom of a ground-floor wall: under the lowest ground along it."""
        ts = np.linspace(0, 1, max(2, int(math.dist(p, q) / 4) + 1))
        g = self.ground_z(p[0] + (q[0] - p[0]) * ts, p[1] + (q[1] - p[1]) * ts)
        g = np.asarray(g, float)
        low = float(np.nanmin(g)) if np.isfinite(g).any() else z
        return min(z, low) - FOOTING_M

    # -------------------------------------------------------------------- walls
    def wall_edge(self, n: int, a, b, runs) -> None:
        length = math.dist(a, b)
        if length < 0.05:
            return
        u = ((b[0] - a[0]) / length, (b[1] - a[1]) / length)
        nx, ny = wall_normal(a, b)
        lowest = n == self.order[0]
        z0 = self.z(n)
        # where a basement's sheet stops short of the wall over it, the wall goes on down
        under = lowest or not self.style.base or n != self.order[1] or self.slab[
            self.order[0]].buffer(0.6).contains(
                Point((a[0] + b[0]) / 2 - nx * 0.3, (a[1] + b[1]) / 2 - ny * 0.3))
        ground = lowest or not under
        mid = ((a[0] + b[0]) / 2 - nx * 0.6, (a[1] + b[1]) / 2 - ny * 0.6)
        z1, is_roof = self.top(n, *mid)
        if is_roof and self.style.cornice:        # a wall the roof runs on over ends under it
            on = Point((a[0] + b[0]) / 2, (a[1] + b[1]) / 2)
            z1 = min([z1, *(self.grade + r["z"] - self.parapet_m - 0.02 for r in self.roofs
                            if r.get("crown") and r["poly"].buffer(-0.15).contains(on))])
        tops = self.topline(n, a, b, (nx, ny), length) if is_roof and self.slopes else None
        if tops:                              # a gable end rises, an eave wall does not
            z1 = min(z for _, z in tops)
        storey = max(z1 - z0, 2.4)
        if is_roof:
            storey = min(storey, self.doc["storey_m"] + 0.6)
        raised = lowest and self.style.raised_m > 0
        base = z0 - RIM_M if raised else self.foot(a, b, z0) if ground else z0
        sill, head = window_heights(self.style, storey, lowest, n)
        # a wall that looks onto an open floor is not one of the fronts
        front = (a[0] + b[0]) / 2 + nx * 0.6, (a[1] + b[1]) / 2 + ny * 0.6
        inner = self.slab[n].contains(Point(front))
        cast = None if inner else self.cast_at(n, *mid)
        if cast and "window" in cast:
            sill, head = cast["window"][0], min(cast["window"][1], storey - 0.15)
        if cast and "strips" in cast:
            runs = castframe.strips(runs, cast["strips"])
        # a floor that is all painted base is drawn in its colour, a taller one only at its foot
        walls, foot_of = self.walls, self.style.base
        whole = foot_of and z1 <= self.grade + foot_of["to_m"] + 0.15
        if whole:
            self.walls = self.base
        clad = gallery.clad_at(self.style, n, *mid, (nx, ny)) if self.style.clad else None
        if clad:
            self.walls = gallery.skin(self, clad)
            if castframe.faces((nx, ny), clad.get("blank", [])):
                runs = [("wall" if k == "glass" else k, lo, hi, []) for k, lo, hi, _ in runs]
        # the back of these buildings is one long window from the sill to the roof
        glazed = sum(hi - lo for kind, lo, hi, _ in runs if kind == "glass")
        hood = self.style.hood_m > 0 and is_roof and glazed > 0.5 * length \
            and length > 6.0 and not any(r[0] == "door" for r in runs)
        if hood:
            head = z1 - z0 - 0.12
        yaw = math.atan2(u[1], u[0])

        def at(s, z, out=0.0):
            return (a[0] + u[0] * s + nx * out, a[1] + u[1] * s + ny * out, z)

        def rect(mesh, s0, s1, za, zb, out=0.0):
            if s1 - s0 > 1e-3 and zb - za > 1e-3:
                mesh.quad(at(s0, za, out), at(s1, za, out), at(s1, zb, out), at(s0, zb, out))

        def to_top(mesh, s0, s1, za):
            """Wall from `za` up to whatever is over it, sloped where the roof is."""
            if not tops:
                rect(mesh, s0, s1, za, z1)
                return
            for (sa, zc), (sb, zd) in zip(tops[:-1], tops[1:], strict=True):
                lo, hi = max(s0, sa), min(s1, sb)
                if hi - lo < 1e-3 or sb - sa < 1e-6:
                    continue
                zl, zh = (zc + (zd - zc) * (s - sa) / (sb - sa) for s in (lo, hi))
                if max(zl, zh) - za > 0.01:
                    mesh.quad(at(lo, za), at(hi, za), at(hi, max(zh, za)), at(lo, max(zl, za)))

        def hole(s0, s1, za, zb, back):
            """The four sides of an opening set `back` into the wall."""
            m = self.walls
            m.quad(at(s0, za), at(s0, za, -back), at(s0, zb, -back), at(s0, zb))
            m.quad(at(s1, za, -back), at(s1, za), at(s1, zb), at(s1, zb, -back))
            m.quad(at(s0, za, -back), at(s0, za), at(s1, za), at(s1, za, -back))
            m.quad(at(s0, zb), at(s0, zb, -back), at(s1, zb, -back), at(s1, zb))

        def bar(s0, s1, za, zb, back):
            """A window bar: only its face, standing just off the glass."""
            rect(self.frame, s0, s1, za, zb, -back + BAR_OUT_M)

        if self.style.wall_columns:
            runs, stand = wallstrips.columns(runs, self.style.wall_columns)
            flared = self.style.wall_columns.get("flared")
            if flared and n in flared["levels"] and not inner:
                wallstrips.flared(self, flared, stand, at, base)
        upright = self.walls if not self.style.spandrel or lowest or inner else self.scene.mesh(
            self.group, "building", self.scene.color_material(
                "spandrel", self.style.spandrel, roughness=0.7))
        fixed = self.fixtures_on(n, a, b, u, (nx, ny), length)
        for f in fixed:
            runs = _without(runs, f["lo"], f["hi"])
        flat = [[f["lo"], f["hi"]] for f in fixed if f["kind"] == "wall"]
        for f in fixed:
            if f["kind"] == "wall":
                continue
            lo, hi, za, zb = f["lo"], f["hi"], z0 + f["sill_m"], z0 + min(f["head_m"], z1 - z0)
            rect(self.walls, lo, hi, base, za)
            to_top(self.walls, lo, hi, zb)
            back = REVEAL_M if f["kind"] == "window" else 0.1
            hole(lo, hi, za, zb, back)
            if f["kind"] == "window":
                self.pane(at, rect, bar, lo, hi, za, zb, [])
                self.count["windows"] += 1
            elif f["kind"] == "door":
                skin = self.door if "color" not in f else self.scene.mesh(
                    self.group, "door", self.scene.color_material("leaf", f["color"],
                                                                  roughness=0.6))
                rect(skin, lo, hi, za, zb, -back)
                self.count["doors"] += 1
            else:
                self.louvre(at, rect, lo, hi, za, zb, back)
        if n in self.style.blank_floors:
            runs = [("wall" if k == "glass" else k, lo, hi, m) for k, lo, hi, m in runs]
        # nobody leaves a hole in the wall of a closed building above its ground floor
        if self.style.corridors == "enclosed" and n > max(self.order[0], 1):
            runs = [("wall" if k == "open" else k, lo, hi, m) for k, lo, hi, m in runs]
        # stretches of plain wall are joined before they are drawn
        for kind, lo, hi, posts in runs:
            lo, hi = max(lo, 0.0), min(hi, length)
            if hi - lo < 0.02:
                continue
            if kind == "glass" and self.style.windows != "none" and hi - lo > 0.35:
                za, zb = z0 + sill, z0 + head
                rect(upright, lo, hi, base, za)
                to_top(upright, lo, hi, zb)
                hole(lo, hi, za, zb, REVEAL_M)
                if cast and ("panel" in cast or "cooler" in cast):
                    castframe.bays(self, at, rect, bar, lo, hi, za, zb, REVEAL_M, cast,
                                   (nx, ny))
                else:
                    self.pane(at, rect, bar, lo, hi, za, zb, posts, hood)
                if self.style.sills_m and za - z0 > 0.2:
                    self.sill(at, max(lo - 0.08, 0.0), min(hi + 0.08, length), za)
                self.count["windows"] += 1
                if self.style.blades and not inner and hi - lo > 1.0:
                    wallstrips.blades(self, self.style.blades, at, rect, lo, hi, za, zb, yaw)
            elif kind == "door" and hi - lo > 0.6:
                zb = z0 + min(DOOR_H_M, storey - 0.3)
                over = z0 + head if head > DOOR_H_M + 0.35 and self._beside_glass(runs, lo, hi) \
                    else zb
                rect(self.walls, lo, hi, base, z0)
                to_top(self.walls, lo, hi, over)
                hole(lo, hi, z0, over, DOOR_BACK_M)
                rect(self.door, lo, hi, z0, zb, -DOOR_BACK_M)
                if over > zb:
                    rect(self.glass, lo, hi, zb, over, -DOOR_BACK_M)
                    bar(lo, hi, zb - 0.03, zb + 0.03, DOOR_BACK_M)
                leaves = 2 if hi - lo > 1.35 else 1
                for k in range(leaves + 1):
                    s = lo + (hi - lo) * k / leaves
                    w = 0.03 if 0 < k < leaves else 0.045
                    bar(max(s - w, lo), min(s + w, hi), z0, zb, DOOR_BACK_M)
                self.count["doors"] += 1
            elif kind == "open" and hi - lo > 1.2:
                zb = min(z0 + max(head, 2.4), z1 - 0.2)
                rect(self.walls, lo, hi, base, z0)
                to_top(self.walls, lo, hi, zb)
                hole(lo, hi, z0, zb, 1.2)
                rect(self.dark, lo, hi, z0, zb, -1.2)
            else:
                flat.append([lo, hi])
        joined = []
        for lo, hi in sorted(flat):
            if joined and lo - joined[-1][1] < 0.01:
                joined[-1][1] = hi
            else:
                joined.append([lo, hi])
        for lo, hi in joined:
            to_top(self.walls, lo, hi, base)
            if clad and "ribs" in clad and hi - lo > 0.3:
                gallery.ribs(self, clad, rect, lo, hi, base, z1)
            if self.style.joints_m and hi - lo > 1.6 * self.style.joints_m:
                k = max(2, round((hi - lo) / self.style.joints_m))
                for i in range(1, k):
                    s = lo + (hi - lo) * i / k
                    rect(self.joint, s - 0.015, s + 0.015, z0 + 0.1, z1 - 0.1, 0.006)
        if hood:
            lo = min(r[1] for r in runs if r[0] == "glass")
            hi = max(r[2] for r in runs if r[0] == "glass")
            self.hood(at, max(lo, 0.0), min(hi, length), z1 + 0.05)
        if n > 1 and length > 1.0:
            # a blank wall carries the same lines, but shallower
            full = any(kind == "glass" for kind, *_ in runs)
            for za, zb, out in self.style.ledges:
                self.ledge(at, length, z0 + za, z0 + zb, out if full else 0.35 * out)
        self.extras(n, at, length, z0, z1, storey, yaw, runs, sill, head)
        if self.style.clerestory and inner and not lowest and length > 1.0:
            gallery.clerestory(self, n, a, u, (nx, ny), length, at, rect, runs)
        if self.style.jambs and not lowest and not inner:
            wallstrips.jambs(self, self.style.jambs, runs, length, at, z0, z1)
        self.walls = walls
        if foot_of and not whole and base < self.grade + foot_of["to_m"]:
            top = self.grade + foot_of["to_m"]
            low = min([z0 + sill] if glazed else [top])
            for kind, lo, hi, _ in runs:
                zb = min(top, low) if kind == "glass" else top
                if kind in ("door", "open") or zb < base + 0.05:
                    continue
                lo = lo - 0.05 if lo < 0.05 else lo
                hi = hi + 0.05 if hi > length - 0.05 else hi
                self.base.quad(at(lo, base, 0.05), at(hi, base, 0.05), at(hi, zb, 0.05),
                               at(lo, zb, 0.05))
                self.base.quad(at(lo, zb, 0.05), at(hi, zb, 0.05), at(hi, zb), at(lo, zb))
        if self.style.pilasters:
            self.pilasters(at, runs, length, z0, z1)

    def pilasters(self, at, runs, length, z0, z1) -> None:
        """Flat pilasters on one storey of a wall, with a cap and a foot where they end."""
        spec = self.style.pilasters
        low, top = self.grade + spec["from_m"], self.grade + spec["to_m"]
        za, zb = max(z0, low), min(z1, top)
        if zb - za < 0.3:
            return
        skin = self.scene.mesh(self.group, "building", self.scene.color_material(
            "pilaster", spec.get("color", self.style.wall), roughness=0.9, texture="plaster",
            tint=True))

        def slab(mesh, s0, s1, a, b, out):
            mesh.quad(at(s0, a, out), at(s1, a, out), at(s1, b, out), at(s0, b, out))
            mesh.quad(at(s0, a), at(s0, a, out), at(s0, b, out), at(s0, b))
            mesh.quad(at(s1, a, out), at(s1, a), at(s1, b), at(s1, b, out))
            mesh.quad(at(s0, b, out), at(s1, b, out), at(s1, b), at(s0, b))
            mesh.quad(at(s0, a), at(s1, a), at(s1, a, out), at(s0, a, out))

        out = spec["out_m"]
        for s0, s1 in trimwork.pilasters(runs, length, spec):
            slab(skin, s0, s1, za, zb, out)
            if za <= low + 0.05:
                slab(self.trim, s0 - 0.03, s1 + 0.03, za, za + 0.35, out + 0.04)
            if zb >= top - 0.05:
                slab(self.trim, s0 - 0.05, s1 + 0.05, zb - 0.3, zb, out + 0.06)
            self.count["pilasters"] = self.count.get("pilasters", 0) + 1

    def sill(self, at, lo, hi, z) -> None:
        """The stone under a window."""
        m, out, deep = self.trim, self.style.sills_m, 0.11
        m.quad(at(lo, z - deep, out), at(hi, z - deep, out), at(hi, z, out), at(lo, z, out))
        m.quad(at(lo, z, out), at(hi, z, out), at(hi, z), at(lo, z))
        m.quad(at(lo, z - deep), at(hi, z - deep), at(hi, z - deep, out), at(lo, z - deep, out))
        m.quad(at(lo, z - deep), at(lo, z - deep, out), at(lo, z, out), at(lo, z))
        m.quad(at(hi, z - deep, out), at(hi, z - deep), at(hi, z), at(hi, z, out))

    def ledge(self, at, length, za, zb, out) -> None:
        """A cast band along a wall: face, top, soffit and ends."""
        m = self.trim
        m.quad(at(0, za, out), at(length, za, out), at(length, zb, out), at(0, zb, out))
        m.quad(at(0, zb, out), at(length, zb, out), at(length, zb), at(0, zb))
        m.quad(at(0, za), at(length, za), at(length, za, out), at(0, za, out))
        m.quad(at(0, za), at(0, za, out), at(0, zb, out), at(0, zb))
        m.quad(at(length, za, out), at(length, za), at(length, zb), at(length, zb, out))

    def hood(self, at, lo, hi, z) -> None:
        """A row of boards hung under the roof's edge, leaning out, open at the ends."""
        low, top, foot = z - self.style.hood_m, 0.35, 0.70
        k = max(1, round((hi - lo) / 1.2))
        for i in range(k):
            s0, s1 = lo + (hi - lo) * i / k + 0.01, lo + (hi - lo) * (i + 1) / k - 0.01
            self.walls.quad(at(s0, low, foot), at(s1, low, foot), at(s1, z, top), at(s0, z, top))
            self.trim.quad(at(s1, low, foot - 0.03), at(s0, low, foot - 0.03),
                           at(s0, z, top - 0.03), at(s1, z, top - 0.03))
        for s in (lo, hi):
            for a, b in ((0.0, foot), (0.0, top)):
                y = low + 0.12 if b == foot else z - 0.1
                self.trim.quad(at(s, y - 0.05, a), at(s, y - 0.05, b), at(s, y, b), at(s, y, a))
                self.trim.quad(at(s, y - 0.05, b), at(s, y - 0.05, a), at(s, y, a), at(s, y, b))

    def louvre(self, at, rect, lo, hi, za, zb, back) -> None:
        """Dark blades, each a sloped strip, over a dark back."""
        rect(self.dark, lo, hi, za, zb, -back)
        n = max(3, round((zb - za) / 0.16))
        step = (zb - za) / n
        for k in range(n):
            z = za + step * k
            up = z + step * 0.8
            self.frame.quad(at(lo, z, -0.01), at(hi, z, -0.01), at(hi, up, -back + 0.01),
                            at(lo, up, -back + 0.01))

    def fixtures_on(self, n, a, b, u, out, length) -> list:
        """The sheet's fixtures whose nearest wall on this floor is this one."""
        found = []
        for f in self.style.fixtures:
            if n not in f["levels"]:
                continue
            key = (n, tuple(f["at"]))
            if key not in self.nearest:
                here = Point(f["at"])
                walls = [(LineString([r[i], r[(i + 1) % len(r)]]).distance(here), r[i],
                          r[(i + 1) % len(r)]) for r, _ in self.floors[n].solid
                         for i in range(len(r))
                         if math.dist(r[i], r[(i + 1) % len(r)]) >= f["width_m"]]
                self.nearest[key] = min(walls, default=(math.inf, None, None),
                                        key=lambda w: w[0])
            far, p, q = self.nearest[key]
            if far > 3.0 or p is not a or q is not b:
                continue
            s = (f["at"][0] - a[0]) * u[0] + (f["at"][1] - a[1]) * u[1]
            half = f["width_m"] / 2
            s = min(max(s, half + 0.05), length - half - 0.05)
            found.append({**f, "lo": s - half, "hi": s + half})
        return sorted(found, key=lambda f: f["lo"])

    def topline(self, n, a, b, out, length) -> list | None:
        """`(distance along the wall, height)` of the roof over it, at every change of slope."""
        line = LineString([(p[0] - out[0] * 0.05, p[1] - out[1] * 0.05) for p in (a, b)])
        at = np.linspace(0.0, length, max(2, int(length / 0.2) + 1))
        got = []
        for s in at:
            p = line.interpolate(float(s))
            z = self.slope_at(p.x, p.y)
            if z is None:
                z = self.top(n, p.x, p.y)[0]
            got.append((float(s), max(z, self.z(n) + 1.0)))
        # only the points where it bends are kept
        return list(LineString(got).simplify(0.03).coords)

    def _beside_glass(self, runs, lo, hi) -> bool:
        return any(k == "glass" and (abs(b - lo) < 0.4 or abs(a - hi) < 0.4)
                   for k, a, b, _ in runs)

    def pane(self, at, rect, bar, lo, hi, za, zb, posts, back: bool = False) -> None:
        """Glass between its drawn mullions, and one a `PANE_M` where none is drawn."""
        if self.style.panel:
            split = za + min(zb - za, 2.2) * self.style.panel["share"]
            color = self.style.panel["color"]
            if back:
                color = self.style.panel.get("back", color)
            skin = self.scene.mesh(self.group, "building", self.scene.color_material(
                "panel", color, roughness=0.8))
            rect(skin, lo, hi, za, split, -0.05)
            rows_ = max(2, round((split - za) / 0.14))
            for i in range(1, rows_):
                v = za + (split - za) * i / rows_
                rect(self.joint, lo, hi, v - 0.008, v + 0.008, -0.045)
            for s in np.linspace(lo, hi, max(1, round((hi - lo) / 1.2)) + 1):
                rect(self.walls, max(s - 0.04, lo), min(s + 0.04, hi), za, split, -0.03)
            rect(self.walls, lo, hi, split - 0.03, split + 0.03, -0.03)
            za = split
        marks = [lo, *[p for p in posts if lo + 0.2 < p < hi - 0.2], hi]
        full = [lo]
        for p, q in zip(marks[:-1], marks[1:], strict=True):
            n = max(1, math.ceil((q - p) / PANE_M - 0.15))
            full += [p + (q - p) * k / n for k in range(1, n + 1)]
        glazing.glaze(at, self.glass, self.blind, lo, hi, za, zb, -REVEAL_M, full)
        w = 0.03
        for s in full:
            bar(max(s - w, lo), min(s + w, hi), za, zb, REVEAL_M)
        rows = self.style.pane_rows or ([1.0] if zb - za < 1.7 else [0.28, 0.72])
        at, ups = 1.0, [0.0, 1.0]
        for share in rows[:-1]:
            at -= share
            ups.append(at)
        for v in ups:
            z = za + (zb - za) * v
            bar(lo, hi, max(z - w, za), min(z + w, zb), REVEAL_M)

    def extras(self, n, at, length, z0, z1, storey, yaw, runs, sill, head) -> None:
        """Ledges a photograph shows along the floors: eyebrows over the windows."""
        if self.style.shading == "eyebrows" and any(r[0] == "glass" for r in runs):
            for kind, lo, hi, _ in runs:
                if kind == "glass":
                    c = at((lo + hi) / 2, z0 + head + 0.08, 0.35)
                    self.trim.box(c, (hi - lo + 0.3, 0.7, 0.12), yaw)
        glass = [r for r in runs if r[0] == "glass"]
        if self.style.shading == "ledges" and glass \
                and not self.slab[n].contains(Point(at(length / 2, 0.0, 0.6)[:2])):
            lo, hi = max(glass[0][1] - 0.3, 0.0), min(glass[-1][2] + 0.3, length)
            self.trim.box(at((lo + hi) / 2, z0 + head + 0.02, 0.28), (hi - lo, 0.56, 0.14), yaw)

    # ------------------------------------------------------------ slabs and roofs
    def deck(self, poly, z: float, thick: float, top, under=None, edge_off=None) -> None:
        """A horizontal slab whose top is at `z`: its top, its edge and its underside.

        `edge_off`: where a wall already covers the edge."""
        if top is not None:
            top.polygon_cap(poly, z)
        for ring in polygon_rings(poly):
            for p, q in zip(ring, ring[1:] + ring[:1], strict=True):
                line = LineString([p, q])
                if edge_off is not None:
                    line = line.difference(edge_off)
                for part in getattr(line, "geoms", [line]):
                    if part.is_empty or part.length < 0.1:
                        continue
                    a, b = part.coords[0], part.coords[-1]
                    if (b[0] - a[0]) * (q[0] - p[0]) + (b[1] - a[1]) * (q[1] - p[1]) < 0:
                        a, b = b, a
                    self.trim.wall(a, b, z - thick, z, offset=0.02)
        if under is not None and not under.is_empty:
            for part in getattr(under, "geoms", [under]):
                if part.geom_type == "Polygon" and part.area > 0.05:
                    self.trim.polygon_cap(part, z - thick, up=False)

    def build(self) -> dict:
        for n in self.order:
            f = self.floors[n]
            for ring, runs in f.solid:
                for i, edge in enumerate(runs):
                    self.wall_edge(n, ring[i], ring[(i + 1) % len(ring)],
                                   self.lent.get((n, id(ring), i), edge))
        for i, n in enumerate(self.order):
            below = self.rooms.get(self.order[i - 1]) if i else None
            self.open_floor(n, below, first=i == 0)
            self.piers(n)
            if self.style.cantilevers:
                self.count["cantilevers"] = self.count.get("cantilevers", 0) \
                    + gallery.cantilevers(self, n)
        if self.style.raised_m > 0:
            self.underfloor()
        self.cover()
        self.dress()
        out = {"floors": len(self.order), "floor_height": round(self.doc["storey_m"], 2),
               **{k: round(v, 1) if isinstance(v, float) else v for k, v in self.count.items()},
               "blocks": len(self.order), "fit_iou": round(self.doc["fit_iou"], 3),
               "guesses": GUESSES + (f"; {trimwork.GUESS}" if self.style.cornice else "")
               + (f"; {castframe.GUESS}" if any("cooler" in c for c in self.style.cast)
                  else "")
               + (f"; {wallstrips.GUESS}" if self.style.blades else "")
               + (f"; {gallery.GUESS}" if "cooler" in (self.style.clerestory or {}) else "")
               + (f"; {sunscreen.GUESS}" if any("post_m" in c for c in self.style.glass_canopy)
                  else "")}
        if self.lent:
            out["windows_from"] = "photograph: the floor plan draws none"
        if self.doc.get("windows_lent_m"):
            out["windows_from_next_floor_m"] = self.doc["windows_lent_m"]
        return out

    def dress(self) -> None:
        """Columns, belt courses and the cornice: what runs across storeys."""
        foot = self.grade + self.style.base["to_m"] if self.style.base else -math.inf
        for c in self.style.columns_at:
            (x, y), (low, top) = c["at"], (self.grade + z for z in c["z"])
            trimwork.column(self.pier, self.trim, x, y, c["r_m"], low, top)
            if "plinth_m" in c:
                (self.base or self.walls).box((x, y, self.z(self.order[0])), (
                    c["plinth_m"], c["plinth_m"], low - self.z(self.order[0])),
                    trimwork.bearing(self.rooms[self.order[-1]]))
            self.count["columns"] = self.count.get("columns", 0) + 1
        for x, y, r, low, top in trimwork.stack(self.columns):
            if low < foot < top - 1.5:          # it stands on a block of the painted base
                yaw = trimwork.bearing(self.rooms[self.order[-1]])
                self.base.box((x, y, low), (2.7 * r, 2.7 * r, foot - low), yaw)
                low = foot
            trimwork.column(self.pier, self.trim, x, y, r, low, top)
            self.count["columns"] = self.count.get("columns", 0) + 1
        for za, zb, out, *color in self.style.belts:
            za, zb = za + self.grade, zb + self.grade
            skin = self.trim if not color else self.scene.mesh(
                self.group, "building", self.scene.color_material(
                    "belt", color[0], roughness=0.9, texture="plaster", tint=True))
            # on the floor whose wall passes this height, or on the edge of its open floor
            n = max((m for m in self.order if self.z(m) - 0.5 <= za), default=self.order[0])
            outline = self.slab[n] if abs(self.z(n) - za) <= 0.5 else self.rooms[n]
            if any(r["kind"] == "roof" and r["over"] == n and za < self.grade + r["z"] < zb
                   for r in self.roofs):       # the edge of the roof, over its galleries too
                outline = self.slab[n]
            if self.slopes and za > self.z(self.order[-1]) + 2.0:      # the eave of the roof
                outline = unary_union([r["poly"] for r in self.slopes]).buffer(
                    -out, join_style=2)
            # a storey below whose own wall still stands at this height has the course too
            wings = [r["poly"] for r in self.roofs if r["kind"] == "roof" and r["over"] < n
                     and self.grade + r["z"] >= zb and r["poly"].area > 3.0]
            if wings:
                outline = unary_union([outline, *wings]).buffer(0.05, join_style=2).buffer(
                    -0.05, join_style=2)
            for p in trimwork.closed([outline]):
                trimwork.skirt(skin, p, out, za, zb)
        if self.style.veil:
            self.count["veil_m"] = sunscreen.veil(self.scene, self.group, self.rooms, self.z,
                                                  self.style.veil)
        for w in self.style.shutters:
            self.shutter(w)
        signs.build(self.scene, self.group, self.grade, self.style.signs)
        if self.style.fronts:          # a portal or a porch standing before the plan's own wall
            fronts.build(self.scene, self.group, self.grade, self.style.fronts,
                         {"glass": self.style.glass, "frame": self.style.frame or "#4a4a48",
                          "trim": self.style.trim}, self.ground_z)
        for strip in self.style.glass_canopy:
            self.count["canopy_posts"] = self.count.get("canopy_posts", 0) + sunscreen.canopy(
                self.scene, self.group, strip, self.grade, self.ground_z)
        if any("beam" in c for c in self.style.cast):
            self.count["beam_m"] = castframe.beams(self)
        for cast in self.style.cast:
            if "edge" not in cast:
                continue
            n = cast["top"]
            over = [r for r in self.roofs if r["over"] == n and r["poly"].area > 3.0
                    and r["kind"] in ("roof", "cover")]
            if not over:
                continue
            z = max(over, key=lambda r: r["poly"].area)["z"]
            off = self.slab[n + 1].buffer(1.0) if n + 1 in self.slab else None
            whole = unary_union([r["poly"].buffer(0.4, join_style=2) for r in over]).buffer(
                -0.4, join_style=2).simplify(0.2)
            for p in getattr(whole, "geoms", [whole]):
                if p.area > 40:
                    castframe.edge(self.trim, p, self.grade + z, cast["edge"], off)
        spec = self.style.cornice
        if not spec:
            return
        crowns = [r for r in self.roofs if r.get("crown")]
        for r in crowns:
            taller = unary_union([q["poly"].buffer(0.05) for q in crowns
                                  if q["z"] > r["z"] + 0.5])
            self.count["brackets"] = self.count.get("brackets", 0) + trimwork.cornice(
                self.trim, Polygon(r["poly"].exterior), self.grade + r["z"] - spec["drop_m"],
                spec, taller)              # nobody has shown one in a court

    def shutter(self, spec: dict) -> None:
        """A wall with doors in it across an opening on the ground floor."""
        a, b = tuple(spec["line"][:2]), tuple(spec["line"][2:])
        length, n = math.dist(a, b), self.order[0]
        z0 = self.z(n)
        top = self.z(self.order[1]) if len(self.order) > 1 else self.top(n, *a)[0]
        low = self.foot(a, b, z0)

        def at(s):
            return a[0] + (b[0] - a[0]) * s / length, a[1] + (b[1] - a[1]) * s / length

        s = 0.0
        for lo, hi, head, color in sorted(spec["doors"]):
            self.walls.wall(at(s), at(lo), low, top)
            self.walls.wall(at(lo), at(hi), z0 + head, top)
            self.walls.wall(at(lo), at(hi), low, z0)
            leaf = self.scene.mesh(self.group, "door", self.scene.color_material(
                "leaf", color, roughness=0.6))
            leaf.wall(at(lo), at(hi), z0, z0 + head, offset=-0.1)
            if hi - lo > 2.0:                   # the slats of a roller door
                for z in np.arange(z0 + 0.3, z0 + head - 0.1, 0.3):
                    leaf.wall(at(lo), at(hi), z, z + 0.03, offset=-0.07)
            self.count["doors"] += 1
            s = hi
        self.walls.wall(at(s), b, low, top)

    def open_floor(self, n: int, below, first: bool) -> None:
        z = self.z(n)
        f = self.floors[n]
        wells = self._wells(n)
        if first and self.style.raised_m > 0:
            inside = self.rooms[n].buffer(0.05)
            for p in f.air:
                self.deck(p, z, 0.2, self.floor, p, inside)
            self.open_rails(n, z)
        elif first:
            for p in f.air:
                self.floor.polygon_cap(p, z + 0.02)
                for ring in polygon_rings(p):
                    for a, b in zip(ring, ring[1:] + ring[:1], strict=True):
                        self.floor.wall(a, b, self.foot(a, b, z), z + 0.02)
        else:
            flush = self.rooms[n].boundary.buffer(0.12)
            if below is not None and not below.is_empty:
                flush = flush.intersection(below.boundary.buffer(0.35))
            for p in getattr(self.slab[n], "geoms", [self.slab[n]]):
                if p.is_empty:
                    continue
                under = p if below is None else p.difference(below)
                self.deck(p.difference(wells), z, SLAB_M, None, under.difference(wells), flush) \
                    if p.difference(wells).geom_type == "Polygon" else \
                    self.deck(p, z, SLAB_M, None, under, flush)
            open_air = unary_union(f.air).difference(wells) if f.air else Polygon()
            for p in getattr(open_air, "geoms", [open_air]):
                if p.geom_type == "Polygon" and p.area > 0.2:
                    self.floor.polygon_cap(p, z + 0.01)
            self.open_rails(n, z)
        for flight in f.flights:
            if (first or n == self.order[1]) and not self.slab[n].buffer(-0.3).intersects(
                    Polygon(_corners(flight)).centroid):
                self.steps_down(n, flight)
            else:
                self.flight(n, flight)

    def open_rails(self, n: int, z: float) -> None:
        """The railings of a floor, left open where a stair arrives."""
        f = self.floors[n]
        gone = []
        for (x, y), (ax, ay), across, _ in f.flights:      # and 1.5 m past either end of it
            run = max(math.hypot(ax, ay), 1e-6)
            bx, by = 1.5 * ax / run, 1.5 * ay / run
            gone.append(Polygon(_corners(((x - bx, y - by), (ax + 2 * bx, ay + 2 * by),
                                          across, 0))).buffer(0.2, join_style=2))
        off = unary_union(gone) if gone else Polygon()
        for line in f.rails:
            left = LineString(line).difference(off)
            for g in getattr(left, "geoms", [left]):
                if g.is_empty or g.length <= 0.4:
                    continue
                mid = g.interpolate(0.5, normalized=True)
                cast = self.cast_at(n, mid.x, mid.y)
                if cast and "screen" in cast:
                    top = self.top(n, mid.x, mid.y)[0] - FASCIA_M
                    for part in castframe.clear_of(g.coords, f.piers):
                        self.count["screen_m"] = self.count.get("screen_m", 0.0) \
                            + castframe.screen(self, part, z, top, cast["screen"])
                else:
                    for kind, part in gallery.rail_runs(self, n, list(g.coords)):
                        self.rail(part, z, kind)

    def _wells(self, n: int):
        """The holes the stairs of the floor below come up through."""
        if n - 1 not in self.floors:
            return Polygon()
        out = []
        for (x, y), (ax, ay), (wx, wy), _ in self.floors[n - 1].flights:
            out.append(Polygon([(x, y), (x + ax, y + ay), (x + ax + wx, y + ay + wy),
                                (x + wx, y + wy)]))
        return unary_union([p.buffer(0.02) for p in out if p.is_valid]) if out else Polygon()

    def piers(self, n: int) -> None:
        z0, first = self.z(n), n == self.order[0]
        for p in self.floors[n].piers + self.fins.get(n, []):
            c = p.representative_point()
            z1, is_roof = self.top(n, c.x, c.y)
            if is_roof and n + 1 in self.floors and any(
                    q.distance(p) < 0.3 for q in self.floors[n + 1].piers):
                z1, is_roof = self.z(n + 1), False      # before the wall: the next sheet draws
                (self.pier if p.area < 1.2 else self.walls).polygon_cap(p, z1)      # it going on
            # a fin against a wall stops where the wall does, not at a storey's guess
            low = z0
            if first:
                low = self.foot((c.x, c.y), (c.x + 0.1, c.y), z0)
            if self.style.raised_m and not self.slab[n].buffer(0.3).intersects(p):
                continue                # a footing beside a raised floor, not a column
            side = trimwork.square_side(p) if self.style.round_piers else None
            if side:
                frieze = (self.style.cornice or {}).get("frieze_m")
                self.columns.append((c.x, c.y, side / 2 * 1.13, low, self.under_cornice(
                    z1, low, frieze) if is_roof else z1))
                continue
            z1 = self.under_cornice(z1, low) if is_roof else z1
            if self.style.pier_corner_m and p.area < 1.2:
                p = rounded(p, self.style.pier_corner_m)
            mesh = self.pier if p.area < 1.2 else self.walls
            clad = gallery.clad_at(self.style, n, c.x, c.y) if self.style.clad else None
            if clad:                            # a wall standing by itself, faced like the rest
                mesh = gallery.skin(self, clad)
            foot = self.grade + self.style.base["to_m"] if self.style.base else -math.inf
            if low < foot < z1:                 # the painted base goes round it too
                self.base.prism_walls(p, low, foot)
            mesh.prism_walls(p, max(low, min(foot, z1)), z1)
            if is_roof:
                mesh.polygon_cap(p, z1)
                cast = self.cast_at(n, c.x, c.y)
                if cast and cast.get("tips_m") and p.area < 0.3:
                    castframe.horn(mesh, p, z1, cast["tips_m"], self.rooms[n])
            self.count["piers"] += 1
        for spec, p in self.gone:              # a planter where the plan drew a closed shape
            if spec["level"] == n and spec.get("low_m"):
                c = p.centroid
                low = self.foot((c.x, c.y), (c.x + 0.1, c.y), z0) if first else z0
                rim = (low + FOOTING_M if first else low) + spec["low_m"]
                bed = p.buffer(-0.18, join_style=2)
                self.walls.prism_walls(p, low, rim)
                self.walls.polygon_cap(p.difference(bed), rim)
                self.walls.prism_walls(p.difference(bed), rim - 0.12, rim)
                self.scene.mesh(self.group, "building", self.scene.color_material(
                    "soil", "#5a4a38", roughness=1.0)).polygon_cap(bed, rim - 0.1)
        for p in self.floors[n].posts:         # free-standing: up to the first floor over it
            c = p.centroid
            up = next((m for m in self.order if m > n
                       and self.slab[m].buffer(0.4).contains(c)), None)
            top = self.z(up) - SLAB_M if up else self.top(n, c.x, c.y)[0]
            low = self.foot((c.x, c.y), (c.x + 0.1, c.y), z0) if first else z0
            self.pier.prism_walls(p, low, top)
            self.count["piers"] += 1
        for cross in self.floors[n].crosses:
            x, y = cross[:2]
            low = self.foot((x, y), (x + 0.1, y), z0) if first else z0
            top = self.top(n, x, y)[0]
            top = top if n + 1 not in self.floors else top - SLAB_M
            spec = next((c["columns"] for c in self.style.cast if "columns" in c
                         and self.cast_at(c.get("from", n + 1), x, y) is c), None)
            castframe.cross_column(self.pier, cross, low, top, spec)
            self.count["columns"] = self.count.get("columns", 0) + 1
        for x, y, r in self.floors[n].rounds:
            above = self.floors.get(n + 1)
            low = self.foot((x, y), (x + 0.1, y), z0) if first else z0
            if above and any(math.dist((x, y), c[:2]) < 0.6 for c in above.rounds):
                z1, is_roof = self.z(n + 1), False      # the next sheet draws it carrying on
            else:
                z1, is_roof = self.top(n, x, y)
                near = [q for q in self.roofs if q["kind"] in ("roof", "cover")
                        and q["over"] >= n and q["poly"].distance(Point(x, y)) < 2.5]
                if is_roof and near and self.style.cornice:   # clear of the wall, under its eave
                    z1 = self.grade + max(q["z"] for q in near)
            if is_roof:
                z1 = self.under_cornice(z1, low, (self.style.cornice or {}).get("frieze_m"))
            self.columns.append((x, y, r, low, z1))

    def under_cornice(self, z: float, low: float, frieze: float | None = None) -> float:
        """Where a pier or a column stops under the roof: what lies on it is not cut by it."""
        spec = self.style.cornice
        if not spec:
            return z
        return max(z - (frieze or spec["drop_m"] + spec["deep_m"]), low + 1.0)

    # ----------------------------------------------------------- rails and stairs
    def rail(self, line, z: float, kind: str | None = None) -> None:
        self.count["rail_m"] += add_rail(
            self.scene, self.group, line, z, self.style.rail or self.style.trim,
            kind or self.style.railing or "bars", solid=self.trim, kerb=self.style.kerb_m)

    def flight(self, n: int, flight) -> None:
        """A run of stairs, at the treads UH drew. Two runs side by side share a storey."""
        (x, y), (ax, ay), (wx, wy), treads = flight
        rise = (self.z(n + 1) if n + 1 in self.floors else self.z(n) + self.doc["storey_m"]) \
            - self.z(n)
        mates = [g for g in self.floors[n].flights if g is not flight
                 and math.dist(g[0], (x, y)) < 2.6 * math.hypot(wx, wy) + math.hypot(ax, ay)
                 and abs(ax * g[1][1] - ay * g[1][0]) < 0.1 * math.hypot(ax, ay)
                 * max(math.hypot(*g[1]), 1e-6)]
        run = math.hypot(ax, ay)
        if run < 0.5 or treads < 3:
            return
        half = bool(mates)
        # which of a pair goes first is not drawn: a named guess, the one nearer the way in
        upper = half and (x, y) > min(tuple(g[0]) for g in mates)
        per = min(rise * (0.5 if half else 1.0) / treads, 0.19)
        z = self.z(n) + (rise / 2 if upper else 0.0)
        steps = treads - 1
        for k in range(steps):
            t0, t1 = k / steps, (k + 1) / steps
            if upper:
                t0, t1 = 1 - t1, 1 - t0
            p = [(x + ax * t0, y + ay * t0), (x + ax * t0 + wx, y + ay * t0 + wy),
                 (x + ax * t1 + wx, y + ay * t1 + wy), (x + ax * t1, y + ay * t1)]
            tread = Polygon(p)
            hi = z + per * (k + 1)
            self.floor.polygon_cap(tread, hi)
            self.floor.prism_walls(tread, max(hi - per - 0.18, self.z(n) - 0.05), hi)
            self.count["steps"] += 1

    def steps_down(self, n: int, flight) -> None:
        """Steps outside, from the ground up to the floor, at the treads UH drew."""
        (x, y), (ax, ay), (wx, wy), treads = flight
        slab = self.slab[n]
        mid = (x + wx / 2, y + wy / 2)
        if slab.distance(Point(mid[0] + ax, mid[1] + ay)) < slab.distance(Point(mid)):
            x, y, ax, ay = x + ax, y + ay, -ax, -ay          # from the floor outwards
        z1 = self.z(n)
        far = (x + ax + wx / 2, y + ay + wy / 2)
        g = float(self.ground_z(*far))
        g = g if math.isfinite(g) else self.grade
        run = math.hypot(ax, ay)
        if z1 - g < 0.12 or z1 - g > 4.0 or run < 0.5 or treads < 3:
            return
        steps = max(treads - 1, 1)
        rise = (z1 - g) / (steps + 1)
        gap = slab.distance(LineString([(x, y), (x + wx, y + wy)]))
        if 0.15 < gap < 4.5:                # the sheet leaves the landing before the door white
            bx, by = (-v / run * (gap + 0.6) for v in (ax, ay))
            landing = Polygon([(x, y), (x + wx, y + wy), (x + wx + bx, y + wy + by),
                               (x + bx, y + by)]).difference(slab.buffer(0.01))
            for p in getattr(landing, "geoms", [landing]):
                if p.geom_type == "Polygon" and p.area > 0.1:
                    self.floor.polygon_cap(p, z1)
                    self.floor.prism_walls(p, g - 0.3, z1)
        if n != self.order[0] and rise > 0.24:      # too few treads to come from the ground
            return
        for k in range(steps):
            t0, t1 = k / steps, (k + 1) / steps
            tread = Polygon([(x + ax * t0, y + ay * t0), (x + ax * t0 + wx, y + ay * t0 + wy),
                             (x + ax * t1 + wx, y + ay * t1 + wy), (x + ax * t1, y + ay * t1)])
            hi = z1 - rise * (k + 1)
            self.floor.polygon_cap(tread, hi)
            self.floor.prism_walls(tread, max(hi - rise - 0.1, g - 0.3)
                                   if self.style.raised_m > 0 else g - 0.3, hi)
            self.count["steps"] += 1
        # a sloped rail down each side, where the steps are high enough to need one
        if z1 - g > 0.7:
            for px, py in ((x, y), (x + wx, y + wy)):
                self.slope_rail((px, py, z1), (px + ax, py + ay, g + rise))

    def slope_rail(self, p, q) -> None:
        color = self.style.rail or self.style.trim
        metal = self.scene.mesh(self.group, "rail", self.scene.color_material(
            "metal", color, roughness=0.5, metallic=0.2))
        length = math.dist(p[:2], q[:2])
        yaw = math.atan2(q[1] - p[1], q[0] - p[0])
        nx, ny = -math.sin(yaw) * 0.035, math.cos(yaw) * 0.035
        for up in (RAIL_H_M, 0.55 * RAIL_H_M):
            a, b, c, d = ((p[0] + s * nx, p[1] + s * ny, p[2] + up + h) for s, h in
                          ((-1, -0.07), (-1, 0.0), (1, 0.0), (1, -0.07)))
            e, f, g, h = ((q[0] + s * nx, q[1] + s * ny, q[2] + up + h) for s, h in
                          ((-1, -0.07), (-1, 0.0), (1, 0.0), (1, -0.07)))
            metal.quad(a, e, f, b)
            metal.quad(b, f, g, c)
            metal.quad(c, g, h, d)
            metal.quad(d, h, e, a)
        for t in (0.02, 0.5, 0.98):
            x, y, z = (p[i] + (q[i] - p[i]) * t for i in range(3))
            metal.box((x, y, z - 0.2), (0.08, 0.08, RAIL_H_M + 0.18), yaw)
        self.count["rail_m"] += length

    def underfloor(self) -> None:
        """What a raised floor stands on: a rim beam, and posts in rows or slats all round."""
        n = self.order[0]
        z = self.z(n)
        for ring, _ in self.floors[n].solid:
            for a, b in zip(ring, ring[1:] + ring[:1], strict=True):
                if math.dist(a, b) > 0.05:
                    self.walls.wall(a, b, z - RIM_M, z - 0.02, offset=0.03)
        whole = self.slab[n]
        for p in getattr(whole, "geoms", [whole]):
            if p.is_empty:
                continue
            self.dark.polygon_cap(p, z - 0.22, up=False)
            box = p.minimum_rotated_rectangle
            c = list(box.exterior.coords)
            size = [math.dist(c[0], c[1]), math.dist(c[1], c[2])]
            axis = [((c[i + 1][0] - c[i][0]) / size[i], (c[i + 1][1] - c[i][1]) / size[i])
                    for i in (0, 1)]
            k = [max(1, round((s - 0.6) / POST_M)) for s in size]
            yaw = math.atan2(axis[0][1], axis[0][0])
            for i in range(k[0] + 1):
                for j in range(k[1] + 1):
                    s, t = 0.3 + (size[0] - 0.6) * i / k[0], 0.3 + (size[1] - 0.6) * j / k[1]
                    x = c[0][0] + axis[0][0] * s + axis[1][0] * t
                    y = c[0][1] + axis[0][1] * s + axis[1][1] * t
                    if not p.contains(Point(x, y)):
                        continue
                    g = float(self.ground_z(x, y))
                    if math.isfinite(g) and z - 0.2 - g > 0.05:
                        self.floor.box((x, y, g - 0.2), (0.24, 0.24, z - 0.2 - g + 0.2), yaw)
            if self.style.raised == "slats":
                for ring in polygon_rings(p):
                    for a, b in zip(ring, ring[1:] + ring[:1], strict=True):
                        low = self.foot(a, b, z) + FOOTING_M
                        top = z - RIM_M - 0.05
                        while top - 0.14 > low and math.dist(a, b) > 0.05:
                            self.trim.wall(a, b, top - 0.14, top, offset=0.02)
                            top -= 0.24

    # ---------------------------------------------------------------------- roofs
    def cover(self) -> None:
        self.cover_slopes()
        glazed = unary_union([Polygon([*(q[:2] for q in c["line"]),
                                       *(q[2:] for q in c["line"][::-1])]).buffer(0.3)
                              for c in self.style.glass_canopy])
        for r in self.roofs:
            # the plan's covered walk and the glass over it are one roof, not two
            if r["kind"] in ("cover", "canopy") and r["over"] <= self.order[0] \
                    and r["poly"].intersection(glazed).area > 0.4 * r["poly"].area:
                continue
            z, p = self.grade + r["z"], r["poly"]
            if r in self.slopes:
                continue
            if r["kind"] == "house":
                for ring in polygon_rings(p):
                    for a, b in zip(ring, ring[1:] + ring[:1], strict=True):
                        self.walls.wall(a, b, self.grade + r["stands_on"] - self.parapet_m, z)
                self.roof.polygon_cap(p, z)
                continue
            if r["kind"] == "roof":
                # a roof that carries on past its walls has no wall standing round it
                hangs = any(q["kind"] == "eave" and abs(q["z"] - r["z"]) < 0.1
                            and q["poly"].distance(p) < 0.3 for q in self.roofs)
                walled = p.area > 40 and not hangs
                self.roof.polygon_cap(p, z - (self.parapet_m if walled else 0.02))
                if walled:
                    self.parapet(p, z, r)
                self.upstand(p, z, r["over"])
                if r["over"] in self.style.terraces:
                    self.terrace(p, z, r["over"])
                continue
            if r["kind"] == "soffit":           # what the roof carries past the walls
                if not r.get("drawn"):
                    top = z - self.parapet_m
                    deep = self.style.cornice.get("frieze_m", 0.0) - self.parapet_m
                    walls = self.rooms[r["over"]].buffer(0.06, join_style=2)
                    self.deck(p, top - 0.01, max(deep, self.style.cornice["deep_m"]), None, p,
                              walls)
                    self.deck(p, z, self.parapet_m, None, None,
                              unary_union([walls, *(q["poly"].buffer(-0.02) for q in self.roofs
                                                    if q.get("crown"))]))
                continue
            beside = unary_union([q["poly"].buffer(0.2) for q in self.roofs
                                  if q is not r and q["kind"] != "house"
                                  and abs(q["z"] - r["z"]) < 0.1])
            thick = (self.style.cornice or {}).get("frieze_m", FASCIA_M) \
                if r["kind"] == "cover" and z > self.flat_z - 1.0 else FASCIA_M
            self.deck(p, z - 0.02, thick if r["kind"] != "canopy" else 0.3, self.roof, p,
                      beside)
            if r["kind"] == "eave" and self.style.beams_m:
                self.beams(p, z - FASCIA_M)
            if r["kind"] == "canopy":
                self.posts(p, z - 0.3)

    def upstand(self, p, z: float, n: int) -> None:
        """The wall between a low roof and the floor beside it that starts higher up."""
        if n + 1 not in self.floors or self.z(n + 1) - z < 0.25:
            return
        over = self.slab[n + 1].buffer(-0.02, join_style=2)
        for ring in (r for part in getattr(over, "geoms", [over]) for r in polygon_rings(part)):
            for a, b in zip(ring, ring[1:] + ring[:1], strict=True):
                line = LineString((a, b)).intersection(p.buffer(0.5, join_style=2))
                for q in getattr(line, "geoms", [line]):
                    if q.geom_type == "LineString" and q.length > 0.3:
                        c = list(q.coords)
                        self.walls.wall(c[0], c[-1], z - 0.1, self.z(n + 1))

    def cover_slopes(self) -> None:
        """The sloped roofs: their planes, the edge all round, and the underside past the walls."""
        if not self.slopes:
            return
        rooms = unary_union([self.rooms[n].buffer(-0.1) for n in self.order[-1:]]
                            + [self.rooms[n].buffer(-0.1).difference(self.slab[m])
                               for n, m in zip(self.order[:-1], self.order[1:], strict=True)])
        outline = unary_union([r["poly"].buffer(0.02, join_style=2) for r in self.slopes])
        for r in self.slopes:
            if r["kind"] == "drape":
                pts = r["pts"] + [0, 0, self.grade]
                self.roof.add(pts, np.asarray(r["net"][1], int))
                continue
            a, b, px, py, z = r["plane"]

            def up(x, y, a=a, b=b, px=px, py=py, z=z):
                return self.grade + z + a * (x - px) + b * (y - py)

            level = self.style.roof_flat and math.hypot(a, b) < 0.05
            _tilted(self.roof if not level else self.scene.mesh(
                self.group, "roof", self.scene.color_material(
                    "roof_flat", self.style.roof_flat, roughness=0.95, texture="gravel",
                    tint=True)), r["poly"], up, 0.0)
            past = r["poly"].difference(rooms)
            for q in getattr(past, "geoms", [past]):
                if q.geom_type == "Polygon" and q.area > 0.1:
                    _tilted(self.walls, q, up, -0.16, down=True)
            for ring in polygon_rings(r["poly"]):
                for p, q in zip(ring, ring[1:] + ring[:1], strict=True):
                    m = ((p[0] + q[0]) / 2, (p[1] + q[1]) / 2)
                    nx, ny = wall_normal(p, q)
                    if math.dist(p, q) < 0.05 or outline.contains(
                            Point(m[0] + nx * 0.06, m[1] + ny * 0.06)):
                        continue
                    z0, z1 = up(*p), up(*q)
                    self.trim.quad((*p, z0 - 0.2), (*q, z1 - 0.2), (*q, z1), (*p, z0))
            self.gable_ends(r, up)

    def gable_ends(self, r, up) -> None:
        """The upright face where one side of a roof ends above another: a gable's end over a
        hip, a taller wing's end. The lidar gives both sides; what stands between them is this."""
        others = [q for q in self.slopes if q is not r and q["kind"] == "slope"]
        for ring in polygon_rings(r["poly"]):
            for p, q in zip(ring, ring[1:] + ring[:1], strict=True):
                size = math.dist(p, q)
                if size < 0.05:
                    continue
                n = max(1, math.ceil(size / 0.4))
                nx, ny = wall_normal(p, q)
                steps = [(p[0] + (q[0] - p[0]) * k / n, p[1] + (q[1] - p[1]) * k / n)
                         for k in range(n + 1)]
                for a, b in zip(steps, steps[1:], strict=False):
                    m = Point((a[0] + b[0]) / 2 + nx * 0.12, (a[1] + b[1]) / 2 + ny * 0.12)
                    low = next((o["plane"] for o in others if o["poly"].contains(m)), None)
                    if low is None:
                        continue
                    foot = [self.grade + low[4] + low[0] * (x - low[2]) + low[1] * (y - low[3])
                            for x, y in (a, b)]
                    top = [up(*a), up(*b)]
                    if max(top[0] - foot[0], top[1] - foot[1]) < 0.06:
                        continue
                    foot = [min(f, t) for f, t in zip(foot, top, strict=True)]
                    self.walls.quad((*a, foot[0]), (*b, foot[1]), (*b, top[1]), (*a, top[0]))
                    if not self.style.gable_louvres:
                        continue
                    out = (nx * 0.07, ny * 0.07)
                    lo, hi = max(foot) + 0.12, min(top) - 0.1
                    for z in np.arange(math.ceil(lo / 0.2) * 0.2, hi, 0.2):
                        a1, b1 = ((x + out[0], y + out[1]) for x, y in (a, b))
                        self.trim.quad((*a1, z - 0.07), (*b1, z - 0.07), (*b, z + 0.03),
                                       (*a, z + 0.03))
                        self.trim.quad((*a, z - 0.07), (*b, z - 0.07), (*b1, z - 0.07),
                                       (*a1, z - 0.07))

    def beams(self, p, z: float) -> None:
        """Beams under an overhang, square to the wall it hangs off."""
        rect = p.minimum_rotated_rectangle
        c = list(rect.exterior.coords)
        a, b = max(zip(c[:-1], c[1:], strict=True), key=lambda e: math.dist(*e))
        size = math.dist(a, b)
        u = ((b[0] - a[0]) / size, (b[1] - a[1]) / size)
        deep = rect.area / size
        if size < self.style.beams_m or deep > 6.0:
            return
        k = max(1, round(size / self.style.beams_m))
        mid = rect.centroid
        for i in range(k):
            s = size * ((i + 0.5) / k - 0.5)
            x, y = mid.x + u[0] * s, mid.y + u[1] * s
            if p.contains(Point(x, y)):
                self.trim.box((x, y, z - 0.35), (0.3, deep, 0.36), math.atan2(u[1], u[0]))

    def parapet(self, p, z: float, r) -> None:
        """The inside of the wall standing round a flat roof, and its coping."""
        taller = [q["poly"].buffer(0.6) for q in self.roofs if q["z"] > r["z"] + 0.5
                  and q["kind"] == "roof"]
        flush = [q["poly"].buffer(0.3) for q in self.roofs if q is not r
                 and abs(q["z"] - r["z"]) < 0.1 and q["kind"] in ("eave", "cover", "roof")]
        off = unary_union([*taller, *flush]) if taller or flush else Polygon()
        inner = p.buffer(-0.2, join_style=2)
        band = p.difference(inner).difference(off)
        for part in getattr(band, "geoms", [band]):
            if part.geom_type == "Polygon" and part.area > 0.05:
                self.trim.polygon_cap(part, z)
        for ring in polygon_rings(inner) if inner.geom_type == "Polygon" else []:
            for a, b in zip(ring, ring[1:] + ring[:1], strict=True):
                m = Point((a[0] + b[0]) / 2, (a[1] + b[1]) / 2)
                if not off.contains(m):
                    self.walls.wall(b, a, z - self.parapet_m, z)

    def terrace(self, p, z: float, over: int) -> None:
        """A rail along the open edge of a roof that the storey above steps out onto.

        The roof's own wall is a piped rail's low wall; any other kind stands on the roof."""
        above = [self.slab[n].buffer(0.8) for n in self.order if n > over]
        inner = p.buffer(-0.1, join_style=2)
        if inner.geom_type != "Polygon" or not above:
            return
        left = LineString(inner.exterior.coords).difference(unary_union(above))
        base = z - (self.style.kerb_m if self.style.railing == "piped" else self.parapet_m)
        left = linemerge(left) if left.geom_type == "MultiLineString" else left
        for g in getattr(left, "geoms", [left]):
            if g.length > 1.0:
                self.rail(list(g.simplify(0.05).coords), base)

    def posts(self, p, z: float) -> None:
        """A canopy the plan does not draw stands on something: one post near each corner."""
        ring = polygon_rings(p.buffer(-0.25, join_style=2))[0] if p.buffer(-0.25).area > 1 \
            and p.buffer(-0.25, join_style=2).geom_type == "Polygon" else []
        near = unary_union([self.slab[n] for n in self.order]).buffer(1.0)
        for x, y in ring[:8]:
            if near.contains(Point(x, y)):
                continue
            g = float(self.ground_z(x, y))
            if math.isfinite(g) and 1.5 < z - g < 6.0:
                self.trim.box((x, y, g - 0.3), (0.2, 0.2, z - g + 0.3))


def build_drawn(scene: Scene, group: str, doc: dict, style: Style, ground_z,
                roof_color: str | None = None) -> dict:
    """Put one building into the scene and say what was made."""
    return Builder(scene, group, doc, style, ground_z, roof_color).build()
