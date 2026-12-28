"""Procedural building generator: massing + style sheet -> labelled meshes.

Every wall of every roof-level block gets a facade built floor by floor:
windows (grid, ribbon, curtain wall or slits), sun shading (fins, eyebrows
or open-air lanai corridors), a ground floor (solid, arcade or storefront),
then a roof, and doors where a door is mapped. Parts are labelled `building`, `window`, `door` and
`roof`, so segmentation ground truth comes for free.
"""

from __future__ import annotations

import math
from dataclasses import replace

import numpy as np
from shapely.geometry import LineString, Point

from . import arcade, dressing, fronts, glazing, hips, innercourt, signs
from .massing import Massing
from .meshkit import Scene, hex_to_linear, polygon_rings, stable_seed, wall_normal
from .style import BEARINGS, Style

MAX_DOOR_SNAP_M = 10.0   # a mapped door further than this from any wall is ignored
DEFAULT_ROOF = "#8c8c88"
SHORT_WALL_M = 0.3
JOG_M = 1.2             # a wall this short is no longer than the roof grid's cells
MIN_FACADE_M = 2.4      # shorter wall pieces stay blank
PARAPET_M = 0.45
FOUNDATION_M = 2.5      # walls reach below the base so slopes never show a gap
TYPICAL_FLOOR_M = 3.9


def floor_height(massing: Massing, style: Style) -> tuple[int, float]:
    """(number of floors, height of one floor).

    Without a floor count, the main roof level is divided into floors of about
    3.9 m. With a count from a floor plan or photo, the count belongs to the
    whole building, so it is matched to the roof level it explains best: a
    7-floor tower beside a 4-floor wing gives 4 m floors, not 2 m ones."""
    levels = [b.height for b in massing.blocks] or [massing.height]
    main = max(massing.blocks, key=lambda b: b.polygon.area).height if massing.blocks \
        else massing.height
    if massing.pitched:
        levels, main = [massing.eave], massing.eave
    if not style.floors:
        floors = max(1, round(main / TYPICAL_FLOOR_M))
        return floors, max(main / floors, 2.6)
    total = sum(b.polygon.area for b in massing.blocks) or 1.0
    big = [b.height for b in massing.blocks if b.polygon.area >= 0.05 * total] or levels
    if massing.pitched:
        big = levels
    best = min(big, key=lambda h: abs(h / style.floors - TYPICAL_FLOOR_M))
    if best / style.floors < 2.6:        # this footprint is only part of the building
        floors = max(1, round(best / TYPICAL_FLOOR_M))
        return floors, max(best / floors, 2.6)
    return style.floors, best / style.floors


def generate_building(scene: Scene, group: str, massing: Massing, style: Style,
                      door_points=(), roof_color: str | None = None,
                      open_faces=(), open_depth: float | None = None,
                      open_region=None, croft=None, ground_z=None, ground_rooms=None) -> dict:
    """Build one building. `door_points` are mapped door positions (x, y): doors are
    only placed there, never guessed. `roof_color` is used when the style sheet
    leaves the roof colour open (e.g. a grey measured from lidar).

    `open_faces` are the walls a photograph (or, failing that, UH's survey of where
    people walk) says stand open at the ground: those keep no ground-storey wall, and
    the floor above spans the gap on columns. `open_depth` is how far in the opening
    runs, one structural bay unless a photograph measured it -- see `openground`.
    `open_region` is UH's surveyed walking surface: without a floor plan it is the only
    thing that says where inside that band the ground is walked rather than built on,
    and the opening is clipped to it.
    `ground_rooms` are the ground floor's outlines off a floor plan, `(ring, runs)`, where there
    is one: the opening then ends at the rooms, whose walls and doors stand at its back.
    `croft` is the terrace the building stands over, from `undercroft.find_undercrofts`.
    `ground_z(x, y)` is where a post beside the building stands.
    """
    wall_mat = scene.color_material("wall", style.wall, roughness=0.9, texture="plaster",
                                   tint=True)
    trim_mat = scene.color_material("trim", style.trim, roughness=0.85, texture="plaster",
                                   tint=True)
    roof_mat = scene.color_material("roof", style.roof or roof_color or DEFAULT_ROOF,
                                    roughness=0.95,
                                    texture="roof_tiles" if massing.pitched else "gravel",
                                    tint=True)
    door_mat = scene.color_material("door", style.door, roughness=0.6)
    dark_mat = scene.material("shadow", (0.08, 0.08, 0.09), roughness=1.0)

    walls = skin = scene.mesh(group, "building", wall_mat)
    trim = scene.mesh(group, "building", trim_mat)
    dark = scene.mesh(group, "building", dark_mat)
    glass = glazing.glass(scene, group, style.glass)
    roof = scene.mesh(group, "roof", roof_mat)
    door = scene.mesh(group, "door", door_mat)

    extra = {"walls": walls, "blind": glazing.blind(scene, group)}
    if style.frame:
        extra["frame"] = scene.mesh(group, "window", scene.color_material(
            "frame", style.frame, roughness=0.5, metallic=0.2))
    if style.dark_row:
        extra["dark_row"] = scene.mesh(group, "window", scene.color_material(
            "panel", style.dark_row, roughness=0.3, metallic=0.2))
    if style.reveal_m or style.panel_faces:  # a groove in shade, not a painted black line
        extra["joint"] = scene.mesh(group, "building", scene.material(
            f"joint_{style.wall.lstrip('#').lower()}",
            tuple(0.32 * v for v in hex_to_linear(style.wall)), roughness=0.95))
    if style.infill:
        extra["infill"] = scene.mesh(group, "building", scene.color_material(
            "infill", style.infill, roughness=0.9, texture="ribbed", tint=True))
        extra["mullion"] = scene.mesh(group, "window", scene.color_material(
            "mullion", "#2b2a28", roughness=0.5, metallic=0.3))
    if style.downpipes_every:
        extra["pipe"] = scene.mesh(group, "building", scene.color_material(
            "pipe", "#E4E2DA", roughness=0.5))

    base = massing.base_z
    if style.canopy:
        massing = _without_canopy(massing, style)
    if style.top_m:
        massing = _under_top(massing, style.top_m)
    if style.hips:
        massing = hips.on_massing(massing, style.hips)
    if style.roof_lights:
        massing = fronts.flatten(massing, style.roof_lights)
    floors, fh = floor_height(massing, style)
    ground_edges = []   # (length, p, q) of walls that reach the ground, for doors
    n_windows = 0
    apron, apron_why = _open_apron(massing, style, open_faces, open_depth, open_region,
                                   ground_rooms)
    under = _Under(croft, massing, base, fh, style) if croft is not None else None
    if under is not None:
        apron = under.region
    column = scene.mesh(group, "building", trim_mat)
    soffit = scene.mesh(group, "building", trim_mat)
    open_strips: list = []
    posts: set = set()      # where a column already stands, so two runs do not share one
    piers = [f for front in style.fronts for f in arcade.footprints([front], "pier")]

    eaves = _eaves(massing, style)
    plain = _Generic(scene, group, style, massing, {
        "wall": skin, "trim": trim, "dark": dark, "glass": glass, "blind": extra["blind"],
        "roof": roof}) if style.generic else None
    reach: dict = {}
    porch = _porch(scene, group, massing, style, roof, trim, base)
    sloped = hips.sloped(massing) if style.hips else None    # a flat wing beside it has a roof too
    for block in massing.blocks:
        top = base + block.height
        flat = not massing.pitched
        cap_z = top - (PARAPET_M if flat and block.polygon.area > 40 else 0.0)
        outline = eaves.get(id(block), block.polygon)
        if id(block) in porch:
            outline = porch[id(block)]
            cap_z = top                                  # `_porch` drew the roof already
        elif massing.slopes and (sloped is None or block.polygon.intersection(sloped).area
                                 > 0.5 * block.polygon.area):
            cap_z = top                                  # `_sloped_roof` covers it
        elif id(block) in eaves:
            _roof_slab(roof, trim, block.polygon, top)
            cap_z = top                                  # the slab is the roof: no parapet
        else:
            roof.polygon_cap(block.polygon, cap_z)
        for which, ring in enumerate(polygon_rings(outline)):
            # Round a courtyard the open walkways show, whatever the outside is glazed with.
            face = replace(style, windows="grid") if (
                which and style.windows == "framed" and style.shading == "lanai") else style
            for edge in zip(ring, ring[1:] + ring[:1], strict=True):
              # An opening runs for part of a wall, not all of it, so the wall is cut at
              # the edge of the apron and each run is built on its own.
              for p, q, in_apron in _split_edge(apron, *edge,
                                                tall=block.height > fh + 1.0
                                                and (under is None or under.spans(block, *edge))):
                length = math.dist(p, q)
                if length < 1e-3:
                    continue
                nx, ny = wall_normal(p, q)
                gaps = fronts.holes(style.fronts, p, q)
                walls = fronts.Cut(skin, p, q, base, gaps) if gaps else skin
                if length < SHORT_WALL_M:
                    # a jog in the wall: too short for a window, but left out it is a slit
                    # one can see through
                    mx, my = (p[0] + q[0]) / 2 + nx * 0.8, (p[1] + q[1]) / 2 + ny * 0.8
                    low = 0.0 if id(block) in eaves or id(block) in porch \
                        else _roof_beside(massing, p, q, mx, my)
                    if in_apron:
                        low = max(low, fh)
                    if low < block.height - 0.6:
                        walls.wall(p, q, base - FOUNDATION_M if low < 1.0 else base + low, top)
                        if flat and cap_z < top:
                            walls.wall(q, p, cap_z, top)
                    continue
                look = face
                mx, my = (p[0] + q[0]) / 2 + nx * 0.8, (p[1] + q[1]) / 2 + ny * 0.8
                # Across a notch narrower than that stands this same block. The wall is not
                # buried in it: left out, one sees through the building.
                # (Under eaves the wall stands in from the roof's edge: asked of the roof, every
                # wall more than 0.8 m in was a notch and lost its windows.)
                notch = outline.contains(Point(mx, my))
                if notch or any(nx * BEARINGS[f][0] + ny * BEARINGS[f][1] > 0.82
                       for f in style.blank_faces) or fronts.covers(style.fronts, p, q,
                                                                reach):
                    look = replace(face, windows="none", ground_floor="solid", shading="none")
                # roof height just outside this wall
                outside = 0.0 if notch or id(block) in eaves or (
                    porch and (id(block) in porch
                               or block.polygon.intersection(porch["over"]).area < 1.0)
                    and _under(porch["over"], mx, my)) else _roof_beside(massing, p, q, mx, my)
                if outside >= block.height - 0.6:
                    continue                             # buried in a taller or equal block
                if under is not None and under.over_court(mx, my, outside):
                    # nothing under this roof here but the inner court: only the roof's own edge
                    deep = innercourt.EDGE_BEAM_M
                    walls.box((mx - nx * 0.96, my - ny * 0.96, top - deep), (length, 0.32, deep),
                              math.atan2(q[1] - p[1], q[0] - p[0]))
                    continue
                at_ground = outside < 1.0
                open_here = at_ground and in_apron
                if under is not None and in_apron:
                    first = under.opening(walls, p, q, top, outside)
                    if first is not None and length >= MIN_FACADE_M:
                        n_windows += _facade(p, q, length, base, fh, first,
                                             int((block.height + 0.4) // fh), look,
                                             glass, trim, dark, extra)
                    if flat and cap_z < top:
                        walls.wall(q, p, cap_z, top)
                    continue
                if open_here:
                    # the floor above spans the gap; the wall starts at its underside
                    walls.wall(p, q, base + fh, top)
                    for strip in _soffit_strip(apron, p, q, nx, ny):
                        soffit.polygon_cap(strip, base + fh, up=False)
                        open_strips.append(strip)
                    _columns(column, p, q, length, base, fh, style, posts, piers)
                else:
                    walls.wall(p, q, base - FOUNDATION_M if at_ground else base + outside, top)
                if flat and cap_z < top:                 # inside face of the parapet
                    walls.wall(q, p, cap_z, top)
                if plain and at_ground and not open_here:
                    plain.plinth(p, q, base)
                if length < MIN_FACADE_M:
                    continue
                if at_ground and not open_here and length >= 4.0:
                    ground_edges.append((length, p, q))
                first = 0 if at_ground and not open_here else \
                    1 if open_here else math.ceil((outside - 0.3) / fh)
                last = int((block.height + 0.4) // fh)
                if plain:
                    n_windows += plain.facade(p, q, length, base, fh, first, last,
                                              blank=look is not face)
                    continue
                n_windows += _facade(p, q, length, base, fh, first, last, look,
                                     glass, trim, dark, extra)

    walls, room_doors = skin, 0
    if open_strips and under is None:
        from shapely.ops import unary_union

        plate = unary_union([b.polygon for b in massing.blocks])
        if ground_rooms:
            room_doors = _rooms_behind(scene, group, walls, plate, apron, ground_rooms, style,
                                       base, fh)
        else:
            ground_edges += _behind_apron(walls, plate, apron, base, fh)
    if under is not None:
        def inner_wall(p, q, z, high):
            return _facade(p, q, math.dist(p, q), z, high, 0, 1, replace(style, glass_faces=[]),
                           glass, trim, dark, extra)

        n_windows += under.finish(scene, group, style, walls, soffit, inner_wall,
                                  extra.get("infill", walls))
    if style.canopy:
        _canopy(scene, group, massing, style)
    signs.build(scene, group, base, style.signs)
    if style.fronts:
        n_windows += fronts.build(scene, group, base, style.fronts, {
            "glass": style.glass, "frame": style.frame or style.trim, "trim": style.trim},
            ground_z or (lambda x, y: base), reach)
    if style.roof_lights:
        fronts.lights(scene, group, base, style.roof_lights, style.glass)
    if massing.slopes:
        _sloped_roof(massing, style, roof, trim, walls,
                     [eaves.get(id(b), b.polygon) for b in massing.blocks])
    elif massing.pitched and massing.roof is not None:
        before = len(roof.verts)
        _pitched_roof(roof, massing)
        if plain:
            _lighten(roof, before, BACKGROUND_ROOF_SHARE)
    if plain:
        plain.finish(base, floors)
    dressed = dressing.dress(scene, group, massing, style, base, trim, eaves)
    doors = _doors(ground_edges, base, door_points, door) + room_doors
    out = {"floors": floors, "floor_height": round(fh, 2), "blocks": len(massing.blocks),
           **({"trim": dressed} if dressed else {}),
           "windows": n_windows, "doors": doors, "pitched": massing.pitched}
    if under is not None:
        out["undercroft"] = under.report()
    elif apron is not None:
        out.update(open_ground_faces=list(open_faces),
                   open_ground_m2=round(_strip_area(open_strips), 1),
                   open_ground_columns=len(posts))
    if style.guesses:
        out["guesses"] = list(style.guesses)
    if apron_why:
        out["open_ground_refused"] = apron_why
    return out


BACKGROUND_ROOF_SHARE = 0.22     # of a sloped roof's 1 m raster that an unlooked-up building keeps
# Multipliers on the one plaster colour (linear light), so that a street of houses is not one
# house repeated: all muted, none of them read off any particular building.
BACKGROUND_TINTS = ((1.0, 1.0, 1.0), (1.14, 1.14, 1.13), (0.84, 0.86, 0.9), (1.08, 1.0, 0.86),
                    (0.86, 0.79, 0.7), (0.9, 0.98, 0.9), (1.06, 0.93, 0.86),
                    (0.72, 0.73, 0.74))


def _lighten(mesh, start: int, share: float) -> None:
    """The triangles added to `mesh` since its block `start`, in `share` as many."""
    from .surroundings import slim, weld

    if len(mesh.verts) <= start or mesh.shades is not None:
        return
    first = sum(len(v) for v in mesh.verts[:start])
    verts = np.vstack(mesh.verts[start:])
    faces = np.vstack(mesh.faces[start:]) - first
    verts, faces = slim(*weld(verts, faces), max(int(len(faces) * share), 12))
    del mesh.verts[start:], mesh.faces[start:]
    mesh.count = first
    mesh.add(verts, faces)


class _Generic:
    """What a building nobody has looked up gets in place of `_facade` (`Style.generic`).

    Every choice (the window rhythm, the wall's tint, which side has lanais) comes from the
    building's id alone and stands for no real facade. An "unverified" building, near a route,
    gets only its plinth, floor lines and roof edge."""

    def __init__(self, scene, group: str, style: Style, massing: Massing, meshes: dict) -> None:
        self.scene, self.group, self.style, self.massing = scene, group, style, massing
        self.m = meshes
        rng = np.random.default_rng(stable_seed("background", style.id))
        self.rng = rng
        self.far = style.generic == "far"
        self.known = style.generic != "unverified"
        self.bay = float(rng.choice([3.3, 3.8, 4.3, 4.9]))
        self.wide = float(rng.choice([0.36, 0.44, 0.52, 0.6]))
        self.sill = float(rng.choice([0.8, 0.95, 1.1]))
        self.tall = float(rng.choice([1.05, 1.2, 1.4]))
        self.area = sum(b.polygon.area for b in massing.blocks)
        high = not massing.pitched and massing.height >= 8.5 and self.area >= 200
        self.lanai = self.known and high and rng.random() < 0.65
        self.garage = self.known and self.area >= 450 and massing.height >= 5.5 \
            and rng.random() < 0.5
        self.tint = BACKGROUND_TINTS[int(rng.integers(len(BACKGROUND_TINTS)))]
        self.side = None             # which way the lanais face: the longest wall's side
        if self.lanai:
            walls = [(math.dist(p, q), wall_normal(p, q)) for b in massing.blocks
                     for ring in polygon_rings(b.polygon)
                     for p, q in zip(ring, ring[1:] + ring[:1], strict=True)]
            self.side = max(walls)[1]
        self.start = len(meshes["wall"].verts)
        self._frame = None

    def facade(self, p, q, length: float, base: float, fh: float, first: int, last: int,
               blank: bool = False) -> int:
        ux, uy = (q[0] - p[0]) / length, (q[1] - p[1]) / length
        nx, ny = wall_normal(p, q)

        def at(s: float, z: float, out: float = 0.0):
            return (p[0] + ux * s + nx * out, p[1] + uy * s + ny * out, z)

        def strip(mesh, s0, s1, z0, z1, out):
            mesh.quad(at(s0, z0, out), at(s1, z0, out), at(s1, z1, out), at(s0, z1, out))

        def shelf(z, deep, thick):      # front, top and underside of a slab along the wall
            trim = self.m["trim"]
            strip(trim, 0.0, length, z - thick, z, deep)
            trim.quad(at(0, z, deep), at(length, z, deep), at(length, z), at(0, z))
            trim.quad(at(0, z - thick), at(length, z - thick), at(length, z - thick, deep),
                      at(0, z - thick, deep))

        lanai = self.lanai and length >= 7.0 and abs(nx * self.side[0] + ny * self.side[1]) > 0.9
        windows = self.known and not blank and self.style.windows != "none" and fh >= 2.4
        bays = max(1, int(length // self.bay))
        margin = (length - bays * self.bay) / 2
        wide = min(self.bay * (0.68 if lanai else self.wide), length - 0.6)
        count = 0
        for k in range(first, last):
            z = base + k * fh
            if k and lanai and not self.far:
                shelf(z, 1.0, 0.18)
                strip(self.m["trim"], 0.0, length, z + 0.22, z + 1.05, 1.0)   # rail, a gap under
            elif k and (not self.known or (last >= 3 and not self.far)):
                shelf(z + 0.08, 0.09, 0.16)
            if not windows:
                continue
            if k == 0 and self.garage and length >= 5.0:
                for i in range(0, bays, 2):
                    s = margin + i * self.bay + 0.3
                    strip(self.m["dark"], s, s + min(self.bay - 0.5, length - 0.6), z + 0.02,
                          z + min(2.4, fh - 0.4), 0.02)
                continue
            low = z + (0.12 if lanai and k else self.sill)
            high = min(low + (2.1 if lanai and k else self.tall), z + fh - 0.35)
            if self.far:                 # too far for single windows: a dark strip a floor
                self._glass(at, 0.5, length - 0.5, low, high)
                count += 1
                continue
            for i in range(bays):
                s0 = margin + i * self.bay + (self.bay - wide) / 2
                s0 = min(max(s0, 0.3), length - wide - 0.3)
                self._window(at, s0, s0 + wide, low, high)
                count += 1
        return count

    def _glass(self, at, s0, s1, z0, z1) -> None:
        glazing.glaze(at, self.m["glass"], self.m["blind"], s0, s1, z0, z1, 0.02, blinds=False)

    def _window(self, at, s0, s1, z0, z1) -> None:
        """A pane set back inside a light surround that leans in to it: ten triangles."""
        if self._frame is None:
            self._frame = self.scene.mesh(self.group, "window", self.scene.color_material(
                "frame", "#dedbd2", roughness=0.7))
        self._glass(at, s0, s1, z0, z1)
        rim, out, back = 0.09, 0.11, 0.025
        outer = [at(s0 - rim, z0 - rim, out), at(s1 + rim, z0 - rim, out),
                 at(s1 + rim, z1 + rim, out), at(s0 - rim, z1 + rim, out)]
        inner = [at(s0, z0, back), at(s1, z0, back), at(s1, z1, back), at(s0, z1, back)]
        for i in range(4):
            j = (i + 1) % 4
            self._frame.quad(outer[i], outer[j], inner[j], inner[i])
        self._frame.quad(at(s0 - rim, z0 - rim), at(s1 + rim, z0 - rim),        # under the sill
                         outer[1], outer[0])

    def plinth(self, p, q, base: float) -> None:
        if math.dist(p, q) < 3.0 or self.far:
            return
        before = len(self.m["wall"].verts)
        self.m["wall"].wall(p, q, base - 0.3, base + 0.45, offset=0.03)
        if self.m["wall"].shades is None:
            self.m["wall"].shades = [np.ones(len(v)) for v in self.m["wall"].verts]
        self.m["wall"].shades[before] = np.full(4, 0.68)

    def finish(self, base: float, floors: int) -> None:
        """The roof's edge, what stands on a big flat roof, and the wall's own tint."""
        massing = self.massing
        for block in massing.blocks:
            pitched = massing.pitched
            top = base + (min(block.height, massing.eave) if pitched else block.height)
            outline = block.polygon.simplify(0.5)
            if pitched:
                self._edge(outline, block, base, top, out=float(self.rng.uniform(0.5, 0.9))
                           if self.known else 0.5, drop=0.12, thick=0.2, under=True)
            elif block.polygon.area > 25:
                self._edge(outline, block, base, top + 0.06, out=0.12, drop=0.0, thick=0.2,
                           inward=0.2)
                if self.known and not self.far and block.polygon.area > 300:
                    self._on_roof(block.polygon, top - PARAPET_M, floors)
        wall = self.m["wall"]
        if self.known and self.tint != (1.0, 1.0, 1.0):
            if wall.shades is None:
                wall.shades = [np.ones(len(v)) for v in wall.verts]
            for i in range(self.start, len(wall.verts)):
                shade = wall.shades[i]
                if shade.ndim == 1:
                    shade = np.repeat(shade[:, None], 3, axis=1)
                wall.shades[i] = shade * self.tint
            # one mesh, one shape of shade (`far` shares it between buildings)
            wall.shades = [s if s.ndim == 2 else np.repeat(s[:, None], 3, axis=1)
                           for s in wall.shades]
        elif wall.shades is not None and any(s.ndim == 2 for s in wall.shades):
            wall.shades = [s if s.ndim == 2 else np.repeat(s[:, None], 3, axis=1)
                           for s in wall.shades]

    def _edge(self, outline, block, base, z, out, drop, thick, under=False, inward=0.0) -> None:
        """An eave (with its underside) or a parapet's cap round `outline`, mitred."""
        for ring in polygon_rings(outline):
            normals = [wall_normal(p, q) for p, q in zip(ring, ring[1:] + ring[:1], strict=True)]

            def corner(i, d, ring=ring, normals=normals):
                a, b = normals[i - 1], normals[i % len(ring)]
                k = d / max(1.0 + a[0] * b[0] + a[1] * b[1], 0.5)
                p = ring[i % len(ring)]
                return p[0] + (a[0] + b[0]) * k, p[1] + (a[1] + b[1]) * k

            for i, (p, q) in enumerate(zip(ring, ring[1:] + ring[:1], strict=True)):
                if math.dist(p, q) < 0.05:
                    continue
                nx, ny = normals[i]
                mx, my = (p[0] + q[0]) / 2 + nx * 0.8, (p[1] + q[1]) / 2 + ny * 0.8
                if len(self.massing.blocks) > 1 and not block.polygon.contains(Point(mx, my)) \
                        and _roof_beside(self.massing, p, q, mx, my) >= block.height - 0.6:
                    continue                    # against a taller part: no edge there
                a, b = corner(i, out), corner(i + 1, out)
                c, d = corner(i, -inward), corner(i + 1, -inward)
                lid = self.m["roof" if under else "trim"]
                lid.quad((*a, z - drop), (*b, z - drop), (*d, z), (*c, z))
                self.m["trim"].quad((*a, z - drop - thick), (*b, z - drop - thick),
                                    (*b, z - drop), (*a, z - drop))
                if under:
                    self.m["trim"].quad((*c, z - drop - thick), (*d, z - drop - thick),
                                        (*b, z - drop - thick), (*a, z - drop - thick))

    def _on_roof(self, polygon, z: float, floors: int) -> None:
        """Air conditioning, and a stair head on a building of three floors: marked guesses."""
        room = polygon.buffer(-3.0)
        if room.is_empty:
            return
        x0, y0, x1, y1 = room.bounds
        ring = polygon_rings(polygon)[0]
        p, q = max(zip(ring, ring[1:] + ring[:1], strict=True), key=lambda e: math.dist(*e))
        yaw = math.atan2(q[1] - p[1], q[0] - p[0])
        wanted = [(3.2, 2.6, 2.6)] * (floors >= 3) + [(2.2, 1.5, 1.1)] * int(min(polygon.area
                                                                               // 350, 3))
        for size in wanted:
            for _ in range(6):
                x, y = self.rng.uniform(x0, x1), self.rng.uniform(y0, y1)
                if room.contains(Point(x, y)):
                    self.m["trim"].box((x, y, z), size, yaw)
                    break


def _roof_beside(massing: Massing, p, q, x: float, y: float) -> float:
    """The height of this building's own roof just outside the wall p-q, read at (x, y).

    The roof grid is coarse. Beside the jog of a pier its nearest cell is the pier's own roof,
    and a wall taken for buried in it left a slit one saw through (Marine Sciences, 54 of them).
    So a short wall is asked against the blocks themselves first."""
    from shapely.geometry import Point

    if math.dist(p, q) < JOG_M:
        nx, ny = wall_normal(p, q)
        at = Point((p[0] + q[0]) / 2 + nx * 0.08, (p[1] + q[1]) / 2 + ny * 0.08)
        if not any(b.polygon.contains(at) for b in massing.blocks):
            return 0.0
    return massing.height_at(x, y)


class _Under:
    """The terrace under a building (`undercroft.Undercroft`), as its walls are being drawn.

    The openings are the walls with surveyed walking surface behind them; the floor above them
    is the first floor line that leaves `CLEAR_M` over the terrace. The rooms UH surveyed on it
    get walls up to that ceiling, and the columns UH surveyed stand under it."""

    def __init__(self, croft, massing: Massing, base: float, fh: float, style: Style) -> None:
        from .undercroft import CLEAR_M

        spec = style.undercroft or {}
        self.court = innercourt.Court(croft, spec["court"]) if "court" in spec else None
        self.beams = innercourt.Beams(spec["beams"]) if "beams" in spec else None
        self.inside, self.court_report = spec.get("inside"), None

        self.croft, self.base, self.fh, self.massing = croft, base, fh, massing
        self.heads = [base + math.ceil((f.z + CLEAR_M - base) / fh) * fh for f in croft.floors]
        # A flight inside the outline that climbs to the terrace is open to the air like it.
        self.steps = None if croft.stairs is None else \
            croft.stairs.intersection(croft.footprint).buffer(0.0)
        self.region = croft.region if self.steps is None else \
            croft.region.union(self.steps.buffer(0.15, join_style=2)
                               .intersection(croft.footprint))
        self.runs: list = []            # (p, q, floor index) of each opening, for its posts
        self.tall: list = []            # (void, ceiling, p, q): open up through the next floor
        self.rail_m, self.lamps = 0.0, 0

    def _floor(self, p, q) -> int | None:
        nx, ny = wall_normal(p, q)
        x, y = (p[0] + q[0]) / 2 - nx * 0.3, (p[1] + q[1]) / 2 - ny * 0.3
        for i, f in enumerate(self.croft.floors):
            if _under(f.region, x, y):
                return i
        if self.steps is not None and _under(self.steps.buffer(0.2), x, y):
            return next((i for i, f in enumerate(self.croft.floors) if f.raised), None)
        return None

    def spans(self, block, p, q) -> bool:
        """Whether this block has a storey over the terrace, and is not the terrace itself."""
        return self.base + block.height > min(self.heads) + 1.0

    def over_court(self, x: float, y: float, outside: float) -> bool:
        """Whether the wall here would stand over the inner court's own low roofs."""
        from shapely.geometry import Point

        return self.court is not None and outside > self.fh + 1.0 and \
            self.court.side.contains(Point(x, y))

    def opening(self, walls, p, q, top: float, outside: float) -> int | None:
        """The wall over one opening; returns the first storey it has windows on, if any."""
        i = self._floor(p, q)
        if i is None:
            return None
        z, head = self.croft.floors[i].z, self.heads[i]
        if self.base + outside > z + 0.6:           # a lower roof stands against it
            walls.wall(p, q, self.base + outside, top)
            return math.ceil((outside - 0.3) / self.fh)
        self.runs.append((p, q, i))
        if any(self._near(at, p, q) for at in self.croft.tall_at) and math.dist(p, q) > 3.0:
            nx, ny = wall_normal(p, q)
            from shapely.geometry import Polygon

            void = Polygon([p, q, (q[0] - nx * TALL_BACK_M, q[1] - ny * TALL_BACK_M),
                            (p[0] - nx * TALL_BACK_M, p[1] - ny * TALL_BACK_M)]).buffer(0)
            self.tall.append((void, top - TOP_BEAM_M, p, q))
            walls.wall(p, q, top - TOP_BEAM_M, top)
            return None
        walls.wall(p, q, head, top)
        return int(round((head - self.base) / self.fh))

    @staticmethod
    def _near(at, p, q) -> bool:
        from shapely.geometry import LineString, Point

        return LineString([p, q]).distance(Point(at)) < 3.0

    def finish(self, scene, group: str, style: Style, walls, soffit, inner_wall, infill) -> int:
        import shapely
        from shapely.geometry import Point

        from .rails import add_rail
        from .undercroft import KERB_M, edge_strips, thin_strips

        croft, windows = self.croft, 0
        over = shapely.union_all([b.polygon.buffer(0.02) for b in self.massing.blocks
                                  if self.spans(b, None, None)])
        voids = shapely.union_all([t[0] for t in self.tall]) if self.tall else None
        court = self.court
        if court is not None:
            hall = court.region.buffer(0.02, join_style=2)
            voids = hall if voids is None else voids.union(hall)
        # A strip no wider than a kerb with only sky over it is the terrace's edge, not a room:
        # drawn as a wall it hid the tables on Campus Center's deck, where a rail stands.
        edges = edge_strips(croft.rooms, over)
        for part in edges:
            z = max(f.z for f in croft.floors) + KERB_M
            walls.prism_walls(part, z - KERB_M - 0.45, z)
            walls.polygon_cap(part, z)
        edge = shapely.union_all(edges).buffer(0.05)
        thin = shapely.union_all(thin_strips(croft.rooms)).buffer(0.05)     # too thin for a door
        for f, head in zip(croft.floors, self.heads, strict=True):
            lid = f.region.intersection(over)
            if f.raised and self.steps is not None:
                lid = lid.union(self.steps.buffer(0.15, join_style=2).intersection(over)
                                .intersection(self.region))
            if voids is not None:
                lid = lid.difference(voids)
            for part in getattr(lid, "geoms", [lid]):
                if part.geom_type == "Polygon" and part.area > 0.3:
                    soffit.polygon_cap(part, head, up=False)
            if self.beams is not None:
                self.lamps += innercourt.ceiling(scene, group, self.beams, lid, head,
                                                 lamps=f.raised)["lamps"]
            for room in croft.rooms:
                if court is not None and room is court.hole:
                    continue
                for ring in polygon_rings(room):
                    for a, b in zip(ring, ring[1:] + ring[:1], strict=True):
                        for p, q, faces in _runs_facing(f.region, a, b):
                            if not faces or math.dist(p, q) < 0.1 or edge.contains(
                                    Point((p[0] + q[0]) / 2, (p[1] + q[1]) / 2)):
                                continue
                            gaps = fronts.holes(style.fronts, p, q, through=True)
                            if gaps:        # the inner face of a parapet, open over it
                                fronts.Cut(walls, p, q, self.base, gaps).wall(
                                    p, q, f.z - 0.4, head)
                                continue
                            if self.inside:
                                nx, ny = wall_normal(p, q)
                                at = Point((p[0] + q[0]) / 2 + nx, (p[1] + q[1]) / 2 + ny)
                                windows += innercourt.room_front(
                                    scene, group, p, q, f.z, head, self.inside,
                                    court is not None and court.region.contains(at),
                                    plain=fronts.covers(style.fronts, p, q) or thin.contains(
                                        Point((p[0] + q[0]) / 2, (p[1] + q[1]) / 2)))
                                continue
                            walls.wall(p, q, f.z - 0.4, head)
                            if math.dist(p, q) >= MIN_FACADE_M:
                                windows += inner_wall(p, q, f.z, head - f.z)
            for c in croft.columns:
                if court is not None and any(c is d for d in court.columns):
                    continue                            # it goes up to the roof
                if f.region.buffer(0.3).intersects(c):
                    walls.prism_walls(c, f.z - 0.4, head)
        for void, high, p, q in self.tall:
            i = self._floor(p, q)
            low, front = self.heads[i], shapely.LineString([p, q]).buffer(0.3)
            soffit.polygon_cap(void, high, up=False)
            for ring in polygon_rings(void):
                for a, b in zip(ring, ring[1:] + ring[:1], strict=True):
                    if not front.contains(Point((a[0] + b[0]) / 2, (a[1] + b[1]) / 2)):
                        infill.wall(b, a, low, high)
        size, posts = POST_WIDE_M, set()
        for p, q, i in self.runs:                    # the frame's posts come down to the terrace
            if fronts.covers(style.fronts, p, q):
                continue                             # the sheet says what stands here
            long = math.dist(p, q)
            n = max(1, round(long / style.bay_m))
            ux, uy = (q[0] - p[0]) / long, (q[1] - p[1]) / long
            nx, ny = wall_normal(p, q)
            z = croft.floors[i].z
            for k in range(n + 1 if long > 2 * size else 0):
                s = min(max(k * long / n, size / 2), long - size / 2)
                x, y = p[0] + ux * s - nx * 0.2, p[1] + uy * s - ny * 0.2
                if any(math.dist((x, y), o) < size for o in posts):
                    continue
                posts.add((x, y))
                walls.box((x, y, z - 0.4), (size, size, self.heads[i] - z + 0.4),
                          math.atan2(uy, ux))
        for f in croft.floors:
            if f.raised:
                for part in getattr(f.region, "geoms", [f.region]):
                    walls.prism_walls(part, f.z - 0.45, f.z - 0.01)
        for line, z in croft_edges(croft, thin.difference(edge)):
            self.rail_m += add_rail(scene, group, line, z, style.rail or "#4c4f4d")
        self.posts = len(posts)
        if court is not None and self.beams is not None:
            tall = max((b for b in self.massing.blocks if self.spans(b, None, None)
                        and b.polygon.intersects(court.region)), key=lambda b: b.height)
            head = max(h for f, h in zip(croft.floors, self.heads, strict=True) if f.raised)
            self.court_report = innercourt.build(
                scene, group, court, self.beams, self.inside or {},
                self.base + tall.height - PARAPET_M, head + innercourt.SLAB_M,
                shapely.union_all([b.polygon.buffer(0.02) for b in self.massing.blocks
                                   if b.height > tall.height - 1.0]),
                style.rail or "#4c4f4d")
            windows += self.court_report["windows"]
        return windows

    def report(self) -> dict:
        return {"level_m": round(self.croft.z, 2), "open_m2": round(self.croft.region.area, 1),
                "rooms": len(self.croft.rooms), "columns": len(self.croft.columns),
                "openings": len(self.runs), "posts": self.posts,
                "rail_m": round(self.rail_m, 1),
                **({"ceiling_lamps": self.lamps} if self.beams is not None else {}),
                **({"court": self.court_report} if self.court_report else {})}


def _runs_facing(region, p, q, step: float = 0.5) -> list:
    """Cut a wall into the runs that have `region` just outside them and those that do not."""
    long = math.dist(p, q)
    if long < 0.05:
        return []
    nx, ny = wall_normal(p, q)
    n = max(int(round(long / step)), 1)
    at = [(p[0] + (q[0] - p[0]) * i / n, p[1] + (q[1] - p[1]) * i / n) for i in range(n + 1)]
    hit = [_under(region, (a[0] + b[0]) / 2 + nx * 0.35, (a[1] + b[1]) / 2 + ny * 0.35)
           for a, b in zip(at[:-1], at[1:], strict=True)]
    out, start = [], 0
    for i in range(1, n + 1):
        if i == n or hit[i] != hit[start]:
            out.append((at[start], at[i], hit[start]))
            start = i
    return out


def croft_edges(croft, walls=None) -> list:
    """Where a terrace ends in the open over a drop, as [(line, height)]: a guard rail's line.
    `walls`: thin walls along the edge that go up to the ceiling, where no rail is needed."""
    from shapely.geometry import Point

    falls = croft.falls
    out = []
    for f in croft.floors:
        if not f.raised:
            continue
        for part in getattr(f.region, "geoms", [f.region]):
            for ring in polygon_rings(part.simplify(0.08)):     # the survey's own small jogs
                for a, b in zip(ring, ring[1:] + ring[:1], strict=True):
                    long = math.dist(a, b)
                    if long < 0.4:
                        continue
                    nx, ny = wall_normal(a, b)
                    n = max(int(round(long / 0.5)), 1)
                    at = [(a[0] + (b[0] - a[0]) * i / n, a[1] + (b[1] - a[1]) * i / n)
                          for i in range(n + 1)]
                    run: list = []
                    for u, v in zip(at[:-1], at[1:], strict=True):
                        mx, my = (u[0] + v[0]) / 2, (u[1] + v[1]) / 2
                        shut = walls is not None and walls.contains(
                            Point(mx + nx * 0.1, my + ny * 0.1))
                        if not shut and falls(mx + nx, my + ny, f.z):
                            run = [*run, v] if run else [u, v]
                        elif run:
                            out.append(([run[0], run[-1]], f.z))
                            run = []
                    if run:
                        out.append(([run[0], run[-1]], f.z))
    return [([(x, y) for x, y in line], z) for line, z in out]


TALL_BACK_M = 6.0       # how far in an opening two storeys high runs: a named guess
TOP_BEAM_M = 1.25       # `panels`: the beam and parapet over the top floor, against a 2.1 m door
POST_WIDE_M = 0.75      # `panels`: its posts and the beam at a floor, read the same way
FRAME_OUT_M = 0.30      # `panels`: how far the frame and the panels stand out from the glass
PANEL_OUT_M = 0.18
SLOT_M = 0.55           # `panels`: the width of a slot of glass


STANDING_M2 = 12.0      # a hole in the walk this small is a pier or a seat, not a room
ROOM_DOOR_M = 2.4       # the head of a door a plan draws at the back of an opening
MAX_OPEN_SHARE = 0.5    # past this it is not a portico, and nothing says the building is
                        # on stilts: refused and reported rather than built


def _open_apron(massing: Massing, style: Style, open_faces, open_depth, open_region=None,
                rooms=None):
    """The band in from the walls read open, clipped to where UH surveyed people walking.

    Returns `(apron, why_not)`. A sheet-built building has no floor plan, so the band and
    the survey are the whole of the evidence: the band says how far in a portico reaches,
    the survey says where inside it the ground is walked on rather than built on. Where
    the two together would open more than half the plate, nothing in the evidence says
    the building stands on stilts, so it is refused and the reason recorded.
    """
    if not open_faces or not massing.blocks:
        return None, ""
    from shapely.geometry import Polygon
    from shapely.ops import unary_union

    from .openground import face_apron

    depth = float(open_depth or style.bay_m)
    plate = unary_union([b.polygon for b in massing.blocks])
    apron = face_apron(plate, list(open_faces), depth)
    if apron is None or apron.is_empty:
        return None, ""
    if rooms:                   # a floor plan says where the rooms behind the opening begin
        built = unary_union([Polygon(ring).buffer(0) for ring, _ in rooms])
        apron = apron.difference(built).buffer(-0.4).buffer(0.4, join_style="mitre")
        apron = apron.difference(built)
        if apron.is_empty:
            return None, "the plan's rooms fill the ground behind the walls read open"
    elif open_region is not None and not style.open_ground_depth_m:
        # a depth read off a photograph says it all: UH may have surveyed the floor as slab
        apron = apron.intersection(open_region.buffer(0.3))
        if apron.is_empty:
            return None, "no surveyed walking surface behind the walls read open"
    # a pier or a seat leaves a hole in the walk; the floor above runs over it all the same
    apron = unary_union([Polygon(g.exterior, [r for r in g.interiors
                                              if Polygon(r).area > STANDING_M2])
                         for g in getattr(apron, "geoms", [apron]) if g.geom_type == "Polygon"])
    share = apron.area / plate.area if plate.area else 0.0
    if share > MAX_OPEN_SHARE:
        return None, (f"the walls read open would take {share:.0%} of the ground plate,"
                      f" which is a building on stilts and not a portico")
    return apron, ""


def _behind_apron(walls, plate, apron, base: float, fh: float) -> list:
    """The wall at the back of an opening, facing out into it: `[(length, p, q)]`, for doors.
    Not along the building's own outline, where the opening is open."""
    from shapely.geometry import LineString
    from shapely.geometry.polygon import orient

    inside, made = plate.buffer(-0.4), []
    for part in getattr(apron, "geoms", [apron]):
        part = orient(part.simplify(0.05), 1.0)
        for ring in (part.exterior, *part.interiors):
            pts = [c[:2] for c in ring.coords]
            for q, p in zip(pts, pts[1:], strict=False):      # turned round, to face inward
                line = LineString((p, q))
                if line.length > 0.05 and inside.contains(line.centroid):
                    walls.wall(p, q, base - FOUNDATION_M, base + fh)
                    made.append((line.length, p, q))
    return made


def _rooms_behind(scene, group, walls, plate, apron, rooms, style: Style, base: float,
                  fh: float) -> int:
    """The same wall where a floor plan draws it: recesses, doors and windows in their places.

    `rooms` are the plan's ground-floor outlines, `(ring, runs)`. Returns the doors."""
    from shapely.geometry import LineString

    colors = {"glass": style.glass, "frame": style.frame or "#4a4a48", "trim": style.trim}
    inside, near, doors = plate.buffer(-0.4), apron.buffer(2.0), 0   # a niche is part of it
    for ring, runs in rooms:
        for i, (p, q) in enumerate(zip(ring, ring[1:] + ring[:1], strict=True)):
            line = LineString((p, q))
            if line.length < 0.02 or not inside.contains(line.centroid) \
                    or not near.intersects(line):
                continue
            w = fronts._Wall(scene, group, (*p[:2], *q[:2]), base)
            for kind, lo, hi, *_ in runs[i]:
                a, b = w.at(lo, 0)[:2], w.at(hi, 0)[:2]
                if kind not in ("door", "glass") or hi - lo < 0.3:
                    walls.wall(a, b, base - FOUNDATION_M, base + fh)
                    continue
                sill, head = (0.0, ROOM_DOOR_M) if kind == "door" else (0.12, fh - 0.45)
                fronts.grid(w, {"bay_m": 1.0, "rows": 1}, colors, lo, hi, sill, head, 0.0,
                            leaf=kind == "door")
                doors += kind == "door"
                if kind == "door":
                    fronts.grid(w, {"bay_m": 1.0, "rows": 1}, colors, lo, hi, head, fh - 0.45,
                                0.0)
                walls.wall(a, b, base - FOUNDATION_M, base + sill)
                walls.wall(a, b, base + fh - 0.45, base + fh)
    return doors


def _strip_area(strips) -> float:
    """The soffit area, counted once: two walls' bands overlap at every corner."""
    if not strips:
        return 0.0
    from shapely.ops import unary_union

    return unary_union(strips).area


def _split_edge(apron, p, q, tall: bool, step: float = 0.5) -> list:
    """Cut one wall into the runs the apron covers and the runs it does not.

    Returns `[(p, q, in_apron), ...]` along the wall. With no apron, or on a block too
    low to have a floor above to span the gap, the wall comes back whole and closed.
    """
    length = math.dist(p, q)
    if apron is None or not tall or length < 1.0:
        return [(p, q, False)]
    from shapely.geometry import Point

    from .meshkit import wall_normal

    nx, ny = wall_normal(p, q)
    n = max(int(round(length / step)), 1)
    hits = []
    for i in range(n):
        s = (i + 0.5) / n
        x = p[0] + (q[0] - p[0]) * s - nx * 0.3
        y = p[1] + (q[1] - p[1]) * s - ny * 0.3
        hits.append(bool(apron.contains(Point(x, y))))
    if not any(hits):
        return [(p, q, False)]
    out = []
    start = 0
    for i in range(1, n + 1):
        if i == n or hits[i] != hits[start]:
            a = (p[0] + (q[0] - p[0]) * start / n, p[1] + (q[1] - p[1]) * start / n)
            b = (p[0] + (q[0] - p[0]) * i / n, p[1] + (q[1] - p[1]) * i / n)
            out.append((a, b, hits[start]))
            start = i
    return out


def _soffit_strip(apron, p, q, nx: float, ny: float) -> list:
    """The underside of the floor above, over the part of the apron behind this wall.

    A list because an apron clipped to one wall's band can come back in pieces, and a
    courtyard can leave one with a hole in it; the caller caps each piece.
    """
    from shapely.geometry import Polygon

    reach = 40.0        # long enough to cross any apron; the intersection trims it
    quad = Polygon([p, q, (q[0] - nx * reach, q[1] - ny * reach),
                    (p[0] - nx * reach, p[1] - ny * reach)])
    if not quad.is_valid:
        return []
    strip = apron.intersection(quad)
    return [g for g in getattr(strip, "geoms", [strip])
            if g.geom_type == "Polygon" and g.area >= 1.0]


def _columns(mesh, p, q, length: float, base: float, fh: float, style: Style,
             posts: set, piers=()) -> None:
    """Posts along an opened wall, on the bay the style sheet measured off a photograph, but
    for where the sheet draws the real `piers`.

    `posts` carries the ones already standing: a wall cut into runs shares its ends, and
    two coincident boxes are a z-fighting seam in every renderer that sees them. A corner
    the lidar rounds into short pieces gets one, not one for each.
    """
    from shapely.geometry import Point

    bay = style.open_ground_bay_m or style.bay_m
    size = min(max(bay * 0.12, 0.25), 0.6)
    n = max(int(round(length / max(bay, 1.0))), 1)
    for k in range(n + 1):
        t = k / n
        x, y = p[0] + (q[0] - p[0]) * t, p[1] + (q[1] - p[1]) * t
        key = (round(x, 2), round(y, 2))
        if any(math.dist(key, k) < 0.3 * bay for k in posts) \
                or any(f.distance(Point(x, y)) < bay / 2 for f in piers):
            continue
        posts.add(key)
        foot = (x, y, base - FOUNDATION_M)
        if style.round_piers:
            mesh.cylinder(foot, 0.6 * size, fh + FOUNDATION_M, segments=16, cap=False)
        else:
            mesh.box(foot, (size, size, fh + FOUNDATION_M),
                     math.atan2(q[1] - p[1], q[0] - p[0]))      # square to its own wall


EAVE_THICK_M = 0.35     # the edge of a flat overhanging roof: an assumption, no photo sizes it


def _eaves(massing: Massing, style: Style) -> dict:
    """Wall outlines standing in under an overhanging flat roof, by block.

    Only the lowest wide block has eaves; plant rooms on top of it rise straight up."""
    if not style.eave_m or not massing.blocks or massing.pitched and not massing.slopes:
        return {}
    if massing.slopes:
        inner = {id(b): b.polygon.buffer(-style.eave_m, join_style=2) for b in massing.blocks}
        return {k: p for k, p in inner.items() if p.geom_type == "Polygon" and not p.is_empty}
    main = max(massing.blocks, key=lambda b: b.polygon.area)
    inner = main.polygon.buffer(-style.eave_m, join_style=2)
    inner = max(getattr(inner, "geoms", [inner]), key=lambda g: g.area)
    return {id(main): inner} if inner.area > 0.4 * main.polygon.area else {}


def _under(over, x: float, y: float) -> bool:
    from shapely.geometry import Point

    return over.intersects(Point(x, y).buffer(0.05))


def _porch(scene, group: str, massing: Massing, style: Style, roof, trim, base: float) -> dict:
    """The roof carried out over a terrace: its slab, its wooden underside and its posts.

    Returns the wall outline of the block it belongs to, by `id`, and `over`, the ground it
    covers. The block is the one with the longest outside wall on that side."""
    if not style.porch or not massing.blocks:
        return {}
    import shapely
    from shapely.geometry import Polygon

    face, depth = style.porch["face"], float(style.porch["depth_m"])
    want = BEARINGS[face]

    def edges(block):
        for ring in polygon_rings(block.polygon)[:1]:
            for p, q in zip(ring, ring[1:] + ring[:1], strict=True):
                if math.dist(p, q) < 2.0:
                    continue
                nx, ny = wall_normal(p, q)
                mid = (p[0] + q[0]) / 2 + nx * 0.8, (p[1] + q[1]) / 2 + ny * 0.8
                if nx * want[0] + ny * want[1] > 0.87 and massing.height_at(*mid) < 1.0:
                    yield p, q, nx, ny

    main = max(massing.blocks, key=lambda b: sum(math.dist(p, q) for p, q, *_ in edges(b)))
    sides = list(edges(main))
    # A plant room standing on this roof is a hole in its outline; the wall runs on under it.
    plate = Polygon(main.polygon.exterior)
    over = shapely.union_all([Polygon([
        p, q, (q[0] - nx * depth, q[1] - ny * depth), (p[0] - nx * depth, p[1] - ny * depth)])
        for p, q, nx, ny in sides]).intersection(plate).buffer(0)
    if over.is_empty:
        return {}
    walls = plate.difference(over.buffer(0.02))
    walls = max(getattr(walls, "geoms", [walls]), key=lambda g: g.area)
    if walls.area < 0.4 * main.polygon.area:
        return {}
    top = base + main.height
    roof.polygon_cap(main.polygon, top)
    wood = scene.mesh(group, "building", scene.color_material(
        "soffit", style.porch.get("soffit", style.trim), roughness=0.7))
    for piece in getattr(over, "geoms", [over]):
        if piece.geom_type == "Polygon":
            wood.polygon_cap(piece, top - EAVE_THICK_M, up=False)
    for ring in polygon_rings(main.polygon):
        for p, q in zip(ring, ring[1:] + ring[:1], strict=True):
            trim.wall(p, q, top - EAVE_THICK_M, top)
    post = scene.mesh(group, "building", scene.color_material("post", style.trim, roughness=0.5))
    for p, q, nx, ny in sides if "post_m" in style.porch else []:
        long = math.dist(p, q)
        n = max(round(long / float(style.porch["post_m"])), 1)
        for k in range(n):
            t = (k + 0.5) / n
            x = p[0] + (q[0] - p[0]) * t - nx * POST_IN_M
            y = p[1] + (q[1] - p[1]) * t - ny * POST_IN_M
            post.cylinder((x, y, base - FOUNDATION_M), POST_R_M,
                          main.height - EAVE_THICK_M + FOUNDATION_M, segments=10)
    return {id(main): walls, "over": over}


POST_IN_M, POST_R_M = 0.6, 0.11    # a slim steel post just in from the roof's edge: a guess


def _roof_slab(roof, edge, outline, top: float) -> None:
    """A flat roof that stands out past its walls: top, underside and the edge between."""
    roof.polygon_cap(outline, top)
    edge.polygon_cap(outline, top - EAVE_THICK_M, up=False)
    for ring in polygon_rings(outline):
        for p, q in zip(ring, ring[1:] + ring[:1], strict=True):
            edge.wall(p, q, top - EAVE_THICK_M, top)


def _without_canopy(massing: Massing, style: Style) -> Massing:
    """The same roof levels, less the strips of them that are the canopy's inner edge.

    The lidar sees a screen over the parapet as a level of its own along the wall, and built
    as one it is a solid wall standing on the roof. A level inside the canopy's own height
    band is taken down to the main roof under it."""
    lo, hi = float(style.canopy["inner_z"]) - 1.0, float(style.canopy["outer_z"]) + 0.6
    main = max(massing.blocks, key=lambda b: b.polygon.area)
    blocks = [replace(b, height=main.height)
              if b is not main and lo <= b.height <= hi and b.polygon.area < 200 else b
              for b in massing.blocks]
    return replace(massing, blocks=blocks)


def _under_top(massing: Massing, top_m: float) -> Massing:
    """What the lidar puts over `top_m` is a crown, not a roof: down to the main roof with it."""
    main = max((b for b in massing.blocks if b.height <= top_m), key=lambda b: b.polygon.area,
               default=None)
    if main is None:
        return massing
    return replace(massing, blocks=[replace(b, height=main.height) if b.height > top_m else b
                                    for b in massing.blocks])


def _faces(normal, bearings, within: float = 35.0) -> bool:
    """Whether a wall's outward normal points along one of the compass bearings."""
    at = math.degrees(math.atan2(normal[0], normal[1])) % 360
    return any(abs((at - b + 180) % 360 - 180) <= within for b in bearings)


def _canopy(scene: Scene, group: str, massing: Massing, style: Style) -> None:
    """A sloped ring of panels carried past the walls on ribs, one to a bay."""
    from shapely.ops import unary_union

    c = style.canopy
    outline = unary_union([b.polygon.buffer(0.05) for b in massing.blocks])
    outline = max(getattr(outline, "geoms", [outline]), key=lambda g: g.area)
    outline = outline.minimum_rotated_rectangle.buffer(0)
    inner = list(outline.exterior.coords)[:-1]
    if not outline.exterior.is_ccw:
        inner = inner[::-1]
    outer_ring = list(outline.buffer(float(c["out_m"]), join_style=2).exterior.coords)[:-1]
    outer = [min(outer_ring, key=lambda o, p=p: math.dist(o, p)) for p in inner]
    z0, z1 = massing.base_z + float(c["inner_z"]), massing.base_z + float(c["outer_z"])
    panel = scene.mesh(group, "roof", scene.color_material(
        "sunpanel", c.get("color", "#5A6072"), roughness=0.35, metallic=0.3))
    steel = scene.mesh(group, "building", scene.color_material("steel", "#A9ACAD",
                                                              roughness=0.5, metallic=0.3))
    for i in range(len(inner)):
        j = (i + 1) % len(inner)
        a, b, a1, b1 = (np.array([*inner[i], z0]), np.array([*inner[j], z0]),
                        np.array([*outer[i], z1]), np.array([*outer[j], z1]))
        n = max(int(round(math.dist(inner[i], inner[j]) / style.bay_m)), 1)
        for lo, hi in ((0.04, 0.47), (0.55, 0.98)):          # two bands of panels, a gap between
            for k in range(n):
                s0, s1 = (k + 0.03) / n, (k + 0.97) / n
                quad = [(a + (b - a) * s) * (1 - t) + (a1 + (b1 - a1) * s) * t
                        for s, t in ((s0, lo), (s0, hi), (s1, hi), (s1, lo))]
                panel.quad(*[tuple(v) for v in quad[::-1]])
                panel.quad(*[tuple(v - (0, 0, 0.05)) for v in quad])
        for k in range(n + 1):
            s = k / n
            foot, tip = a + (b - a) * s, a1 + (b1 - a1) * s
            _beam(steel, foot - (0, 0, 0.12), tip - (0, 0, 0.12), 0.14, 0.2)
        for t in (0.0, 0.51, 1.0):
            _beam(steel, a + (a1 - a) * t, b + (b1 - b) * t, 0.12, 0.12)


def _beam(mesh, p, q, wide: float, deep: float) -> None:
    """A square bar between two points in space."""
    p, q = np.asarray(p, float), np.asarray(q, float)
    along = (q - p) / max(float(np.linalg.norm(q - p)), 1e-9)
    side = np.cross(along, (0.0, 0.0, 1.0))
    side = side / max(float(np.linalg.norm(side)), 1e-9) * wide / 2
    up = np.cross(side, along)
    up = up / max(float(np.linalg.norm(up)), 1e-9) * deep / 2
    v = [e + sx * side + sy * up for e in (p, q)
         for sx, sy in ((-1, -1), (1, -1), (1, 1), (-1, 1))]
    f = [(0, 1, 2), (0, 2, 3), (4, 6, 5), (4, 7, 6)]
    for i in range(4):
        j = (i + 1) % 4
        f += [(i, 4 + j, j), (i, 4 + i, 4 + j)]
    mesh.add([tuple(x) for x in v], f)


def _facade(p, q, length, base, fh, first, last, style, glass, trim, dark,
            extra: dict | None = None) -> int:
    ux, uy = (q[0] - p[0]) / length, (q[1] - p[1]) / length
    nx, ny = wall_normal(p, q)
    yaw = math.atan2(uy, ux)
    extra = extra or {}
    walls, frame = extra.get("walls", trim), extra.get("frame")
    blinds = extra["blind"]
    bays = max(1, int(length // style.bay_m))
    bay = style.bay_m
    if style.windows == "framed":            # piers run corner to corner, so the bays fill it
        bays = max(1, round(length / style.bay_m))
        bay = length / bays
    margin = (length - bays * bay) / 2

    def at(s: float, z: float, out: float = 0.0):
        return (p[0] + ux * s + nx * out, p[1] + uy * s + ny * out, z)

    def rect(mesh, s0, s1, z0, z1, out):
        mesh.quad(at(s0, z0, out), at(s1, z0, out), at(s1, z1, out), at(s0, z1, out))

    def window(s0, s1, z0, z1, uprights=None):
        if uprights is None:                 # no bars known: a room changes every 2.4 m or so
            n = max(1, round((s1 - s0) / 2.4))
            uprights = [s0 + (s1 - s0) * i / n for i in range(1, n)]
            if n > 1:
                for a, b in zip([s0, *uprights], [*uprights, s1], strict=True):
                    glazing.glaze(at, glass, blinds, a, b, z0, z1, 0.04)
                return
        glazing.glaze(at, glass, blinds, s0, s1, z0, z1, 0.04, uprights)

    def slab(s0, s1, z, depth, thick):       # horizontal shelf sticking out of the wall
        c = at((s0 + s1) / 2, z, depth / 2)
        trim.box(c, (s1 - s0, depth, thick), yaw)

    def post(s, z0, z1, size, out):          # vertical column or fin
        c = at(s, z0, out)
        trim.box(c, (size[0], size[1], z1 - z0), yaw)

    def bars(s0, s1, z0, z1, across, up, out=0.10, wide=0.07):
        """Window bars: uprights at `across` and transoms at `up`, both as shares."""
        if frame is None:
            return
        for u in across:
            frame.box(at(s0 + (s1 - s0) * u, z0, out / 2), (wide, out, z1 - z0), yaw)
        for v in up:
            frame.box(at((s0 + s1) / 2, z0 + (z1 - z0) * v - wide / 2, out / 2),
                      (s1 - s0, out, wide), yaw)

    def block(mesh, s0, s1, z0, z1, depth):
        mesh.box(at((s0 + s1) / 2, z0, depth / 2), (s1 - s0, depth, z1 - z0), yaw)

    if style.windows == "panels":
        if last <= first or length < 1.0:
            return 0
        glazed = any(nx * BEARINGS[f][0] + ny * BEARINGS[f][1] > 0.82 for f in style.glass_faces)
        n = max(1, round(length / style.bay_m))
        bay, half = length / n, POST_WIDE_M / 2
        foot, end, count = base + first * fh, base + last * fh, 0
        beam = min(TOP_BEAM_M, 0.35 * fh)
        for i in range(n + 1):
            c = min(max(i * bay, half), length - half)
            block(walls, c - half, c + half, foot, end, FRAME_OUT_M)
        for k in range(first, last):
            z = base + k * fh
            low = z + (0.12 if k == 0 else 0.55)
            high = end - beam if k == last - 1 else z + fh - 0.2
            block(walls, 0.0, length, z if k == first else z - 0.2, low, FRAME_OUT_M - 0.02)
            if k == last - 1:
                block(walls, 0.0, length, high, end, FRAME_OUT_M - 0.02)
            for i in range(n):
                s0 = max(i * bay, half) + half
                s1 = min((i + 1) * bay, length - half) - half
                if s1 - s0 < 0.6:
                    continue
                if glazed:
                    m = max(1, round((s1 - s0) / 1.2))
                    ups = [s0 + (s1 - s0) * j / m for j in range(1, m)]
                    window(s0, s1, low, high, ups)
                    for u in ups:
                        block(extra["mullion"], u - 0.04, u + 0.04, low, high, 0.12)
                    count += 1
                    continue
                gaps = int(style.slots[(i + 2 * k) % len(style.slots)])
                gaps = min(gaps, int((s1 - s0) / (3 * SLOT_M)))
                each = (s1 - s0 - gaps * SLOT_M) / max(gaps, 1)
                at_s = s0
                for _ in range(max(gaps, 1)):
                    block(extra["infill"], at_s, at_s + each, low, high, PANEL_OUT_M)
                    at_s += each
                    if gaps:
                        window(at_s, at_s + SLOT_M, low, high, [])
                        at_s += SLOT_M
                        count += 1
        return count
    if style.reveal_m:                       # grooves cast across a blank wall
        for i in range(1, int((last * fh) // style.reveal_m) + 1):
            z = base + i * style.reveal_m
            rect(extra.get("joint", dark), 0.0, length, z - 0.012, z + 0.012, 0.012)
    count = 0
    blank = style.windows == "framed" and _faces((nx, ny), style.panel_faces)
    if style.windows == "framed" and last > max(first, 0):
        pier = bay * (1 - style.window_ratio)
        z0, z1 = base + first * fh, base + last * fh
        for i in range(bays + 1):
            s = i * bay
            half = pier / 2 if 0 < i < bays else pier / 4
            c = min(max(s, half), length - half)
            block(walls, c - half, c + half, z0, z1, 0.34)
            block(trim, c - half * 0.45, c + half * 0.45, z0, z1, 0.40)
            if style.downpipes_every and i % style.downpipes_every == 1 and "pipe" in extra:
                extra["pipe"].box(at(c, z0 + 0.3, 0.5), (0.16, 0.16, z1 - z0 - 0.4), yaw)
    for k in range(first, last):
        z = base + k * fh
        ground = k == 0
        if ground and style.ground_floor == "bays":
            for i in range(bays):
                pier = bay * (1 - style.window_ratio) * 1.25
                s0, s1 = i * bay + pier, (i + 1) * bay - pier
                block(walls, i * bay, (i + 1) * bay, z + fh * 0.76, z + fh, 0.55)   # lintel
                block(trim, s0, s1, z, z + 0.35, 0.30)                              # sill
                w0, w1, head = z + 0.35, z + fh * 0.55, z + fh * 0.72
                window(s0, s1, w0, w1)
                rect(trim, s0, s1, w1, head, 0.04)              # the glass-block strip
                bars(s0, s1, w0, w1, (0.0, 0.12, 0.5, 0.88, 1.0), (0.0, 1.0))
                bars(s0, s1, w1, head, [j / 10 for j in range(1, 10)], (0.5, 1.0), 0.06, 0.03)
                count += 1
            continue
        if ground and style.ground_floor == "piers":
            head = z + fh * 0.82
            window(0.0, length, z + 0.1, head)
            n = max(1, round(length / style.panel_m))
            for i in range(n + 1):
                s = min(max(i * length / n, 0.16), length - 0.16)
                block(trim, s - 0.16, s + 0.16, z, head, 0.42)
            block(walls, 0.0, length, head, z + fh, 0.46)
            count += n
            continue
        if not ground and blank:                 # panels: a joint between each, a band a floor
            n = max(1, round(length / style.panel_m))
            for i in range(1, n):
                s = i * length / n
                rect(extra.get("joint", dark), s - 0.015, s + 0.015, z, z + fh, 0.012)
            block(trim, 0.0, length, z + fh * 0.86, z + fh, 0.10)
            continue
        if not ground and style.windows == "framed":
            pier = bay * (1 - style.window_ratio)
            sill, lintel = style.window_band
            low, high = z + fh * sill, z + fh * lintel
            block(walls, 0.0, length, high, z + fh * (1 + sill) if k < last - 1 else z + fh, 0.26)
            if k == first:
                block(walls, 0.0, length, z, low, 0.26)
            rows = style.pane_rows or [1.0]
            for i in range(bays):
                s0, s1 = i * bay + pier / 2, (i + 1) * bay - pier / 2
                split = low + (high - low) * (rows[-1] if style.dark_row else 0.0)
                window(s0, s1, split, high,
                       [s0 + (s1 - s0) * j / style.pane_columns
                        for j in range(1, style.pane_columns)])
                if style.dark_row and "dark_row" in extra:
                    rect(extra["dark_row"], s0, s1, low, split, 0.04)
                block(trim, s0, s1, high + fh * 0.10, high + fh * 0.14, 0.32)   # ledges along
                if sill > 0.25 and k < last - 1:                                 # the band
                    block(trim, s0, s1, z + fh * (1 + sill) - fh * 0.06, z + fh * (1 + sill),
                          0.40)
                n = style.pane_columns
                ups, at_z = [0.0, 1.0], 1.0
                for share in rows[:-1]:
                    at_z -= share
                    ups.append(at_z)
                bars(s0, s1, low, high, [j / n for j in range(n + 1)], ups)
                count += 1
            continue
        if ground and style.ground_floor == "arcade":
            rect(dark, 0.25, length - 0.25, z + 0.05, z + fh - 0.55, 0.03)
            for i in range(bays + 1):
                post(margin + i * bay, z, z + fh - 0.55, (0.45, 0.45), 0.25)
            continue
        if ground and style.ground_floor == "storefront":
            window(0.3, length - 0.3, z + 0.15, z + fh - 0.7)
            for i in range(1, bays * 2):                # shopfront posts, and a bar over the doors
                post(margin + i * bay / 2, z + 0.15, z + fh - 0.7, (0.07, 0.08), 0.06)
            if fh > 3.3:
                bars(0.3, length - 0.3, z, z + 2.35, [], [1.0], out=0.08)
            slab(0.0, length, z + fh - 0.6, 1.2, 0.15)
            count += 1
            continue

        if style.shading == "lanai":
            # Open-air corridor: a dark opening above a solid railing, columns between bays.
            rect(dark, 0.2, length - 0.2, z + 1.05, z + fh - 0.5, 0.03)
            for i in range(bays + 1):
                post(margin + i * bay, z + 1.05, z + fh - 0.5, (0.3, 0.3), 0.1)
            continue

        sill, head = z + 0.95, z + min(fh - 0.6, 0.95 + fh * 0.48)
        if k + 1 in style.window_m:
            sill, head = (z + min(v, fh - 0.1) for v in style.window_m[k + 1])
        if style.windows == "grid":
            w = bay * style.window_ratio
            for i in range(bays):
                s = margin + i * bay + (bay - w) / 2
                window(s, s + w, sill, head)
            count += bays
        elif style.windows == "slit":
            for i in range(bays):
                s = margin + i * bay + bay / 2 - 0.35
                window(s, s + 0.7, z + 0.6, z + fh - 0.5)
            count += bays
        elif style.windows == "ribbon":
            window(max(margin * 0.5, 0.3), length - max(margin * 0.5, 0.3), sill, head)
            count += 1
        elif style.windows == "curtain":
            z0, z1 = z + 0.2, z + fh - 0.35
            window(0.25, length - 0.25, z0, z1)
            for i in range(1, bays * 2):
                post(margin + i * bay / 2, z0, z1, (0.08, 0.1), 0.08)
            # Cross bars: at the heights a photograph shows (`pane_rows`, from the top), or one
            # at the desk rail, a marked guess (`BAR_GUESS`).
            rows = np.cumsum(style.pane_rows or [0.68, 0.32])[:-1]
            bars(0.25, length - 0.25, z0, z1, [], [1 - float(v) for v in rows], out=0.08)
            count += 1

        if style.shading == "eyebrows" and style.windows != "none":
            slab(0.1, length - 0.1, head + 0.1, 0.8, 0.12)
    if style.shading == "fins" and last > first:
        z0, z1 = base + first * fh + 0.3, base + last * fh - 0.1
        for i in range(bays + 1):
            post(margin + i * bay, z0, z1, (0.16, 0.55), 0.27)
    return count


def _sloped_roof(massing: Massing, style: Style, roof, trim, walls, outlines) -> None:
    """The sides of a sloped roof, their edge, and the walls run on up to meet them."""
    from shapely.ops import unary_union

    from .drawnbuild import _tilted

    whole = unary_union([p.buffer(0.02, join_style=2) for p, _ in massing.slopes])
    rooms = unary_union(outlines).buffer(-0.05)
    base, top = massing.base_z, massing.base_z + massing.eave
    for part, (a, b, c) in massing.slopes:
        def up(x, y, a=a, b=b, c=c):
            return base + a * x + b * y + c

        _tilted(roof, part, up, 0.0)
        past = part.difference(rooms)
        for q in getattr(past, "geoms", [past]):
            if q.geom_type == "Polygon" and q.area > 0.1:
                _tilted(walls, q, up, -0.16, down=True)
        for ring in polygon_rings(part):
            for p, q in zip(ring, ring[1:] + ring[:1], strict=True):
                nx, ny = wall_normal(p, q)
                if math.dist(p, q) >= 0.05 and not whole.contains(Point(
                        (p[0] + q[0]) / 2 + nx * 0.06, (p[1] + q[1]) / 2 + ny * 0.06)):
                    z0, z1 = up(*p), up(*q)
                    trim.quad((*p, z0 - 0.2), (*q, z1 - 0.2), (*q, z1), (*p, z0))
        # where the next side lies lower, the wall between the two
        for other, (oa, ob, oc) in massing.slopes:
            if other is part or other.distance(part) > 0.1:
                continue
            near = other.buffer(0.12, join_style="mitre")
            for ring in polygon_rings(part):
                for p, q in zip(ring, ring[1:] + ring[:1], strict=True):
                    beside = LineString((p, q)).intersection(near)
                    for s in getattr(beside, "geoms", [beside]):
                        if s.geom_type != "LineString" or s.length < 0.3:
                            continue
                        u, v = s.coords[0], s.coords[-1]
                        if math.dist(p, u) > math.dist(p, v):
                            u, v = v, u
                        lo = [base + oa * x + ob * y + oc for x, y in (u, v)]
                        hi = [up(*u), up(*v)]
                        if max(hi[0] - lo[0], hi[1] - lo[1]) > 0.15:
                            walls.sloped_wall(u, v, min(lo[0], hi[0]) - 0.05, hi[0],
                                              min(lo[1], hi[1]) - 0.05, hi[1])
        # a gable, or the strip between the storey's top and the slope over it
        for outline in outlines:
            for ring in polygon_rings(outline):
                for p, q in zip(ring, ring[1:] + ring[:1], strict=True):
                    under = LineString((p, q)).intersection(part.buffer(1e-3))
                    for s in getattr(under, "geoms", [under]):
                        if s.geom_type != "LineString" or s.length < 0.05:
                            continue
                        u, v = s.coords[0], s.coords[-1]
                        if math.dist(p, u) > math.dist(p, v):
                            u, v = v, u
                        zu, zv = max(up(*u), top), max(up(*v), top)
                        if max(zu, zv) > top + 0.02:
                            walls.sloped_wall(u, v, top - 0.02, zu, top - 0.02, zv)


def _pitched_roof(roof, massing: Massing) -> None:
    """Roof surface straight from the lidar heights, sampled every meter.

    What stands on it behind a cliff all round is a tree over the roof, not part of it."""
    from scipy import ndimage

    step = max(1, round(1.0 / massing.res))
    grid = massing.roof[::step, ::step]
    cliff = ndimage.maximum_filter(grid, 3) - np.where(
        grid > 0, ndimage.minimum_filter(np.where(grid > 0, grid, np.inf), 3), 0) > 1.6
    part, _ = ndimage.label((grid > 0) & ~cliff)
    held = np.unique(part[(part > 0) & (grid <= massing.eave + 1.0)])
    grid = np.where((grid > 0) & ~np.isin(part, held), massing.eave, grid)
    solid = grid > 0
    z = massing.base_z + np.maximum(grid, massing.eave)
    rows, cols = grid.shape
    xs = massing.x0 + (np.arange(cols) * step + 0.5) * massing.res
    ys = massing.y0 + (np.arange(rows) * step + 0.5) * massing.res
    gx, gy = np.meshgrid(xs, ys)
    verts = np.c_[gx.ravel(), gy.ravel(), z.ravel()]
    ok = solid[:-1, :-1] & solid[1:, :-1] & solid[:-1, 1:] & solid[1:, 1:]
    r, c = np.nonzero(ok)
    a = r * cols + c
    b, d, e = a + 1, a + cols, a + cols + 1
    roof.add(verts, np.r_[np.c_[a, b, e], np.c_[a, e, d]])


def _doors(ground_edges, base, door_points, door) -> int:
    """One door per mapped door point, on the nearest ground-level wall."""
    placed = 0
    for px, py in door_points:
        best = None
        for length, p, q in ground_edges:
            ux, uy = (q[0] - p[0]) / length, (q[1] - p[1]) / length
            s = min(max((px - p[0]) * ux + (py - p[1]) * uy, 1.2), length - 1.2)
            d = math.dist((px, py), (p[0] + ux * s, p[1] + uy * s))
            if best is None or d < best[0]:
                best = (d, p, ux, uy, s, wall_normal(p, q))
        if best is None or best[0] > MAX_DOOR_SNAP_M:
            continue
        _, p, ux, uy, s, (nx, ny) = best

        def at(t, z, p=p, ux=ux, uy=uy, nx=nx, ny=ny):
            return (p[0] + ux * t + nx * 0.07, p[1] + uy * t + ny * 0.07, z)

        door.quad(at(s - 1.0, base), at(s + 1.0, base), at(s + 1.0, base + 2.3),
                  at(s - 1.0, base + 2.3))
        placed += 1
    return placed
