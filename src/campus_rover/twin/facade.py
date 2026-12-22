"""Stage 5a: the facade as geometry, not as a picture of one.

A repeating window texture on a flat wall reads as wallpaper from a camera a metre off
the ground, which is where this rover's camera is. So every opening here is real
geometry: the glass sits back behind the wall face and the four surfaces of the reveal
(two jambs, the head soffit and the sill) connect it to the face, which is what casts
the shadow that makes a wall look like a wall.

A wall is laid out the way it is actually built, segment by segment around each floor's
outline:

    head band        solid, under the floor above
    window band      piers and openings, the openings recessed
    sill band        solid spandrel above the floor
    plinth           on the ground floor only, carried down past grade

Bands, piers and parapets are built from the floor polygon with shapely, so corners
mitre properly instead of leaving a notch; openings are planar within one segment, so
they never straddle a corner.

This module computes geometry and nothing else - no Blender, no files - so it is
testable offline. `blend.py` turns what it returns into meshes, materials and a GLB.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

import numpy as np
from shapely.geometry import LineString, Point, Polygon
from shapely.geometry.polygon import orient
from shapely.ops import unary_union

from ..openground import face_apron
from .data import FT, polys

# Every surface the rover's camera can see, and the material it carries. These names
# become the semantic classes in the training labels, so they stay stable.
WALL = "wall"
GROUND_WALL = "ground_wall"
BAND = "band"
PIER = "pier"
REVEAL = "reveal"
GLASS = "glass"
FRAME = "frame"
DOOR = "door"
ROOF = "roof"
PARAPET = "parapet"
SOFFIT = "soffit"
COLUMN = "column"
DECK = "deck"
BALUSTRADE = "balustrade"
SHADE = "shade"            # eyebrows and fins: sun shading off the facade
INTERIOR = "interior"
# What `frame.py` adds: the parts of an exposed concrete frame with open walkways.
PANEL = "panel"            # precast wall panels at the back of a walkway
DADO = "dado"              # the darker lower part of a ground-floor wall
JOINT = "joint"            # the dark line where two precast pieces meet
RAIL = "rail"              # a painted pipe handrail
METAL = "metal"            # corrugated siding, door pulls
LEAF = "leaf"              # a painted door leaf, as against a glazed one
FIXTURE = "fixture"        # a small lamp or speaker on a wall

MIN_GALLERY_M2 = 9.0        # a smaller edge strip of NON fill is a lobby, not a walkway
MIN_OPENING_M = 0.45        # narrower than this is a pier, not a window
MIN_BAND_M = 0.60           # shorter than this is a solid wall, not a window band
TRANSOM_ABOVE_M = 2.40      # glazing taller than this gets a horizontal bar


@dataclass
class Mesh:
    """N-gon geometry for one surface kind, in site-CRS metres with Z up."""

    kind: str
    material: str
    verts: list = field(default_factory=list)
    faces: list = field(default_factory=list)
    uvs: list = field(default_factory=list)      # one (u, v) per face corner, or empty

    def add(self, points, uv=None) -> None:
        base = len(self.verts)
        self.verts.extend([(float(p[0]), float(p[1]), float(p[2])) for p in points])
        self.faces.append(list(range(base, base + len(points))))
        if uv is not None:
            self.uvs.extend([(float(a), float(b)) for a, b in uv])

    @property
    def n_faces(self) -> int:
        return len(self.faces)


@dataclass
class Spec:
    """Everything one building is made of, grouped by surface kind and material."""

    meshes: dict = field(default_factory=dict)
    notes: dict = field(default_factory=dict)

    def mesh(self, kind: str, material: str) -> Mesh:
        key = (kind, material)
        if key not in self.meshes:
            self.meshes[key] = Mesh(kind, material)
        return self.meshes[key]

    def face(self, kind, material, points, uv=None) -> None:
        if len(points) >= 3:
            self.mesh(kind, material).add(points, uv)

    def prism(self, kind, material, geom, z0: float, z1: float, cap: str = "both") -> None:
        """A solid between two heights. Corners mitre; holes are punched out.

        `cap` is "both", "top" or "none". A band's underside sits on the band below it
        and its base is under the terrain, so capping those costs faces nobody sees.
        """
        if geom is None or geom.is_empty or z1 - z0 < 1e-4:
            return
        for p in polys(geom.buffer(0)):
            if p.area < 1e-3:
                continue
            p = orient(p, 1.0)                      # exterior CCW, holes CW
            for ring, outward in [(p.exterior, True)] + [(h, False) for h in p.interiors]:
                coords = list(ring.coords)
                for a, b in zip(coords[:-1], coords[1:], strict=True):
                    if abs(a[0] - b[0]) < 1e-9 and abs(a[1] - b[1]) < 1e-9:
                        continue
                    quad = [(a[0], a[1], z0), (b[0], b[1], z0),
                            (b[0], b[1], z1), (a[0], a[1], z1)]
                    self.face(kind, material, quad if outward else quad[::-1])
            if cap in ("both", "top"):
                self._cap(kind, material, p, z1, up=True)
            if cap == "both":
                self._cap(kind, material, p, z0, up=False)

    def _cap(self, kind, material, poly, z: float, up: bool) -> None:
        tris = triangulate(poly)
        for tri in tris:
            pts = [(x, y, z) for x, y in tri]
            self.face(kind, material, pts if up else pts[::-1])

    def flat(self, kind, material, geom, z: float, uv=None, up: bool = True) -> None:
        """A horizontal surface: a roof or a landing (`up`), or a soffit (`up=False`).

        A soffit is looked at from underneath, so its triangles are wound the other way.
        Cycles shades both sides and would not show the difference, but the explorer and
        Isaac cull back faces, and an upward-facing soffit is a hole in the ceiling there.
        """
        if geom is None or geom.is_empty:
            return
        for p in polys(geom.buffer(0)):
            if p.area < 1e-3:
                continue
            for tri in triangulate(orient(p, 1.0)):
                pts = [(x, y, z) for x, y in tri]
                if not up:
                    pts = pts[::-1]
                self.face(kind, material, pts, [uv(x, y, z) for x, y, z in pts] if uv else None)

    def counts(self) -> dict:
        out: dict[str, int] = {}
        for (kind, _), m in self.meshes.items():
            out[kind] = out.get(kind, 0) + m.n_faces
        return out


def triangulate(poly: Polygon) -> list:
    """Triangles of a polygon with holes, as lists of (x, y)."""
    try:
        import mapbox_earcut as earcut
    except ImportError:                                  # pragma: no cover - optional
        from shapely.ops import triangulate as shapely_tri
        return [list(t.exterior.coords)[:3] for t in shapely_tri(poly)
                if t.representative_point().within(poly)]
    rings = [np.array(poly.exterior.coords[:-1], dtype=np.float64)]
    for h in poly.interiors:
        rings.append(np.array(h.coords[:-1], dtype=np.float64))
    verts = np.concatenate(rings)
    ends = np.cumsum([len(r) for r in rings]).astype(np.uint32)
    idx = earcut.triangulate_float64(verts, ends)
    return [[tuple(verts[i]) for i in idx[k:k + 3]] for k in range(0, len(idx), 3)]


# ----------------------------------------------------------------- wall panelisation

@dataclass
class Bay:
    """One opening on one wall segment: where it is and how tall."""

    p0: tuple           # outer face, start corner (x, y)
    p1: tuple           # outer face, end corner
    z0: float
    z1: float
    kind: str = "window"


def segment_bays(p, q, pier: float, module: float) -> list[tuple[float, float]]:
    """Along-segment ranges of the openings, leaving a pier at each end and between.

    `L = n*opening + (n+1)*pier`, with `n` chosen so the bay pitch is closest to
    `module`. Returns [] when the segment is too short to hold an opening.
    """
    L = math.dist(p, q)
    if L < max(1.2, 2 * pier + MIN_OPENING_M):
        return []
    n = max(1, int(round((L - pier) / max(module, 0.3))))
    width = (L - (n + 1) * pier) / n
    if width < MIN_OPENING_M:
        n = max(1, int((L - pier) // (MIN_OPENING_M + pier)))
        width = (L - (n + 1) * pier) / n
        if width < MIN_OPENING_M:
            return []
    return [(pier + k * (width + pier), pier + k * (width + pier) + width) for k in range(n)]


def _frame2d(p, q):
    """Along-segment unit vector and the outward normal, for a CCW ring."""
    dx, dy = q[0] - p[0], q[1] - p[1]
    L = math.hypot(dx, dy)
    if L < 1e-9:
        return None, None, 0.0
    u = (dx / L, dy / L)
    return u, (u[1], -u[0]), L          # CCW ring: interior is to the left, so this is out


def opening(spec: Spec, p, q, s0: float, s1: float, z0: float, z1: float,
            reveal: float, materials: dict, kind: str = "window",
            mullion: float = 1.6, transom: bool = True, back: float = 0.6) -> None:
    """One recessed opening: four reveal surfaces, the glass behind them, its bars."""
    u, n, L = _frame2d(p, q)
    if u is None or s1 - s0 < 1e-3 or z1 - z0 < 1e-3:
        return

    def at(s, depth, z):
        return (p[0] + u[0] * s - n[0] * depth, p[1] + u[1] * s - n[1] * depth, z)

    glass_mat = materials[GLASS] if kind == "window" else materials[DOOR]
    # jambs: the two sides of the hole, outer face back to the glass plane
    spec.face(REVEAL, materials[REVEAL],
              [at(s0, 0, z0), at(s0, reveal, z0), at(s0, reveal, z1), at(s0, 0, z1)])
    spec.face(REVEAL, materials[REVEAL],
              [at(s1, 0, z1), at(s1, reveal, z1), at(s1, reveal, z0), at(s1, 0, z0)])
    # head soffit, looking down
    spec.face(REVEAL, materials[REVEAL],
              [at(s0, 0, z1), at(s0, reveal, z1), at(s1, reveal, z1), at(s1, 0, z1)])
    # sill, looking up (a door has a threshold instead)
    spec.face(REVEAL, materials[REVEAL],
              [at(s1, 0, z0), at(s1, reveal, z0), at(s0, reveal, z0), at(s0, 0, z0)])
    # the frame around the opening, and the glass a little behind it
    bar = 0.045
    face = reveal                  # the frame sits at the back of the reveal
    deep = reveal + 0.035          # the glass, behind the frame
    fw = 0.055                     # frame width seen face-on
    a0, a1 = s0 + fw, s1 - fw
    b0, b1 = z0 + fw, z1 - fw
    if a1 - a0 > 0.05 and b1 - b0 > 0.05:
        ring = [((s0, z0), (s1, z0), (a1, b0), (a0, b0)),        # sill member
                ((s1, z0), (s1, z1), (a1, b1), (a1, b0)),        # right jamb
                ((s1, z1), (s0, z1), (a0, b1), (a1, b1)),        # head member
                ((s0, z1), (s0, z0), (a0, b0), (a0, b1))]        # left jamb
        for quad in ring:
            spec.face(FRAME, materials[FRAME], [at(u, face, v) for u, v in quad])
        # the frame's inner return, back to the glass
        for (u0, v0), (u1, v1) in (((a0, b0), (a1, b0)), ((a1, b0), (a1, b1)),
                                   ((a1, b1), (a0, b1)), ((a0, b1), (a0, b0))):
            spec.face(FRAME, materials[FRAME],
                      [at(u0, face, v0), at(u0, deep, v0), at(u1, deep, v1), at(u1, face, v1)])
        g0, g1, h0, h1 = a0, a1, b0, b1
    else:
        g0, g1, h0, h1 = s0, s1, z0, z1
    spec.face(GLASS if kind == "window" else DOOR, glass_mat,
              [at(g0, deep, h0), at(g1, deep, h0), at(g1, deep, h1), at(g0, deep, h1)])
    # Something behind the pane. Glass is a dielectric: face-on it reflects about four
    # per cent and shows whatever is behind, and with an empty shell that is nothing, so
    # every window the camera looks at squarely renders as a black hole. This one quad is
    # a stand-in for the room, not a modelled interior - it carries its own class so the
    # training labels never call it a wall.
    if back > 0:
        spec.face(INTERIOR, materials[INTERIOR],
                  [at(g1, deep + back, h0), at(g0, deep + back, h0),
                   at(g0, deep + back, h1), at(g1, deep + back, h1)])

    width = s1 - s0

    def bar_box(a, b, za, zb):
        spec.prism(FRAME, materials[FRAME],
                   Polygon([at(a, deep - bar, 0)[:2], at(b, deep - bar, 0)[:2],
                            at(b, deep + bar, 0)[:2], at(a, deep + bar, 0)[:2]]),
                   za, zb, cap="both")

    if kind == "door":
        bar_box(s0 + width / 2 - bar, s0 + width / 2 + bar, h0, h1)      # meeting stiles
        bar_box(g0, g1, h0, h0 + 0.09)                                   # bottom rail
        bar_box(g0, g1, h1 - 0.09, h1)                                   # top rail
        # the push bar, at the height a hand reaches
        bar_box(g0 + 0.10, g1 - 0.10, z0 + 1.02, z0 + 1.10)
        return

    lights = max(1, int(round(width / max(mullion, 0.4))))
    for k in range(1, lights):
        s = g0 + k * (g1 - g0) / lights
        bar_box(s - bar, s + bar, h0, h1)
    if transom and z1 - z0 > TRANSOM_ABOVE_M:
        mid = (h0 + h1) / 2
        bar_box(g0, g1, mid - bar, mid + bar)


def wall(spec: Spec, geom, z_base: float, z_floor: float, z_top: float,
         cfg: dict, materials: dict, wall_mat: str, doors=(), grade: float | None = None):
    """One floor's enclosing wall: bands from shapely, openings laid out per segment.

    `z_base` is where the wall starts (below grade on the ground floor), `z_floor` the
    floor level and `z_top` the underside of the floor above.
    """
    f = cfg["facade"]
    sill = f["sill_ft"] * FT
    head = f["head_ft"] * FT
    thick = f["wall_m"]
    reveal = f["reveal_m"]
    pier = f["pier_ft"] * FT
    module = f["module_ft"] * FT
    mullion = f["mullion_ft"] * FT
    band_proj = f.get("band_proj_m", 0.07)
    # sun shading, only ever what a photograph recorded in the style sheet
    shading = f.get("shading") or "none"

    geom = geom.buffer(0)
    if geom.is_empty:
        return
    z_sill = min(z_floor + sill, z_top - 0.05)
    z_head = max(z_top - head, z_sill + 0.05)
    # `blank` is the sheet saying this face carries no windows at all (a shop, a
    # warehouse, an auditorium, a parking deck). Cutting the default bay rhythm into it
    # would invent openings the photograph says are not there.
    blank = bool(f.get("blank"))
    # ... and a blank face whose corridors are open is an open deck: a spandrel beam at
    # each level with nothing above it, not a solid wall. Both facts come off the sheet.
    open_deck = blank and bool(f.get("gallery"))
    glazed = (z_head - z_sill >= MIN_BAND_M) and not blank

    ring = geom.difference(geom.buffer(-thick, join_style=2))
    out_ring = geom.buffer(band_proj, join_style=2)
    band_ring = out_ring.difference(geom.buffer(-thick, join_style=2))

    door_cuts, door_bays = _door_bays(geom, doors, z_floor, f)
    # What the facade actually cut. A mapped door more than 8 m from any wall long
    # enough to hold one is dropped, so this is not always the number the map holds.
    spec.notes["doors_placed"] = spec.notes.get("doors_placed", 0) + len(door_bays)

    # the projecting spandrel below the glass, and the band under the floor above
    spec.prism(BAND, materials[BAND],
               band_ring.difference(unary_union(door_cuts)) if door_cuts else band_ring,
               z_base, z_sill, cap="top")
    if glazed:
        spec.prism(BAND, materials[BAND], band_ring, z_head, z_top, cap="none")
    elif open_deck:
        return                      # the spandrel is the whole wall; the deck is open
    else:
        spec.prism(wall_mat, materials[wall_mat], ring, z_sill, z_top, cap="top")
        return

    # piers: one at every ring vertex so corners stay solid, plus one between bays
    rects: list[Polygon] = []
    for p in polys(geom):
        p = orient(p, 1.0)
        for r in [p.exterior] + list(p.interiors):
            coords = list(r.coords)
            for a, b in zip(coords[:-1], coords[1:], strict=True):
                u, n, L = _frame2d(a, b)
                if u is None:
                    continue
                if _turns(coords, a, b):
                    half = max(pier, thick) * 0.70
                    rects.append(Polygon([(a[0] - half, a[1] - half), (a[0] + half, a[1] - half),
                                          (a[0] + half, a[1] + half), (a[0] - half, a[1] + half)]))
                spans = segment_bays(a, b, pier, module)
                if not spans:
                    rects.append(_strip(a, u, n, 0.0, L, thick))
                    continue
                edges = [0.0] + [s for span in spans for s in span] + [L]
                for lo, hi in zip(edges[0::2], edges[1::2], strict=True):
                    if hi - lo > 1e-3:
                        rects.append(_strip(a, u, n, lo, hi, thick))
                for s0, s1 in spans:
                    bay = _clip_bay(a, u, s0, s1, z_sill, z_head, door_bays)
                    if bay is None:
                        rects.append(_strip(a, u, n, s0, s1, thick))
                        continue
                    opening(spec, a, b, s0, s1, z_sill, z_head, reveal, materials,
                            "window", mullion, f.get("transom", True),
                            back=f.get("glass_back_m", 0.6))
                    if shading in ("eyebrows", "fins"):
                        sunshade(spec, a, b, s0, s1, z_sill, z_head, f,
                                 materials, shading)
    piers = unary_union(rects).intersection(geom)
    if door_cuts:
        piers = piers.difference(unary_union(door_cuts))
    spec.prism(wall_mat, materials[wall_mat], piers, z_sill, z_head, cap="none")

    # the mapped doors, full height from the floor
    for (a, b, s0, s1) in door_bays:
        opening(spec, a, b, s0, s1, z_floor + 0.02, z_floor + f["door_height_m"],
                reveal, materials, "door", mullion, False,
                back=f.get("glass_back_m", 0.6))
        spec.prism(wall_mat, materials[wall_mat],
                   _strip(a, _frame2d(a, b)[0], _frame2d(a, b)[1], s0, s1, thick),
                   z_floor + f["door_height_m"], z_sill)


def gallery_bands(plate: Polygon, non, depth: float) -> Polygon:
    """Where an open walkway runs along the facade, taken from the plan's own NON fill.

    UH draws corridors, lobbies and open areas as the light grey NON fill. On a building
    whose photograph shows open galleries, the part of that fill lying within one walkway
    depth of the outside wall *is* the gallery, so its extent is read rather than guessed:
    only the elevations the plan shows as open get one. Small patches are dropped, because
    a lobby or a stair landing also touches the edge.
    """
    if non is None or non.is_empty or plate.is_empty:
        return Polygon()
    edge = plate.difference(plate.buffer(-depth, join_style=2))
    keep = [q for q in polys(non.intersection(edge).buffer(0)) if q.area >= MIN_GALLERY_M2]
    return unary_union(keep) if keep else Polygon()


def gallery(spec: Spec, band: Polygon, plate: Polygon, z_floor: float, z_top: float,
            f: dict, materials: dict) -> None:
    """The slab, balustrade and columns of an open walkway: the frame seen from outside.

    The enclosing wall is built on the plate with this strip removed, so the glazing
    lands at the back of the walkway and reads as deeply shaded, which is what the
    photograph shows. Nothing here invents a railing: the balustrade is the slab edge
    carried up, the way a board-formed concrete frame of this period is built.
    """
    rail = f.get("balustrade_m", 1.05)
    slab = f.get("gallery_slab_m", 0.35)
    outer = band.intersection(plate.difference(plate.buffer(-0.28, join_style=2)))

    spec.prism(DECK, materials[DECK], band, z_floor - slab, z_floor, cap="both")
    if not outer.is_empty:
        spec.prism(BALUSTRADE, materials[BALUSTRADE], outer, z_floor, z_floor + rail,
                   cap="top")
    spec.prism(SOFFIT, materials[SOFFIT], band, z_top - 0.22, z_top, cap="none")
    spec.flat(SOFFIT, materials[SOFFIT], band, z_top - 0.22, up=False)

    # the frame columns: at the walkway's outer edge, on the spacing the sheet records
    spacing = max(f.get("column_spacing_ft", 20) * FT, 2.0)
    half = max(f.get("column_m", 0.30), 0.18)
    for q in polys(outer):
        line = q.exterior
        n = max(int(round(line.length / spacing)), 1)
        for k in range(n):
            c = line.interpolate((k + 0.5) / n, normalized=True)
            box = Polygon([(c.x - half, c.y - half), (c.x + half, c.y - half),
                           (c.x + half, c.y + half), (c.x - half, c.y + half)])
            box = box.intersection(band)
            if box.area > 0.02:
                spec.prism(COLUMN, materials[COLUMN], box, z_floor + rail, z_top,
                           cap="none")


def _turns(coords, a, b, limit_deg: float = 15.0) -> bool:
    """True where the wall changes direction enough to need a corner pier.

    A plan traced from a raster has short stair-step jogs along a straight run; those
    need no pier, and putting one at every vertex buries the wall in geometry.
    """
    try:
        i = coords.index(tuple(a))
    except ValueError:
        return True
    prev = coords[i - 1] if i > 0 else coords[-2]
    u0, _, l0 = _frame2d(prev, a)
    u1, _, l1 = _frame2d(a, b)
    if u0 is None or u1 is None or l0 < 1e-6 or l1 < 1e-6:
        return True
    dot = max(-1.0, min(1.0, u0[0] * u1[0] + u0[1] * u1[1]))
    return math.degrees(math.acos(dot)) > limit_deg


def sunshade(spec: Spec, p, q, s0: float, s1: float, z0: float, z1: float,
             f: dict, materials: dict, kind: str) -> None:
    """Sun shading standing out from the facade, where a photograph records it.

    Two kinds show up on UH's buildings from the path: an *eyebrow*, the horizontal slab
    over a window head, and *fins*, the vertical blades beside the jambs. Both read
    strongly at close range -- they are what stops a 1960s concrete classroom block from
    looking like a flat ribbon of glass, and they throw the hard shadow the camera sees.

    Neither is in the Space Inventory sheets, which draw rooms and not openings, and
    neither survives in the lidar. The projections are therefore named assumptions in
    `twin/config.py`, and a building overrides them only from its own photograph. The
    material is the band's: these are the same poured concrete as the spandrel, and no
    photograph has been read for a separate sunshade colour.
    """
    u, n, L = _frame2d(p, q)
    if u is None or s1 - s0 < 1e-3 or z1 - z0 < 1e-3:
        return
    if kind == "eyebrows":
        depth = f.get("eyebrow_depth_ft", 2.0) * FT
        thick = f.get("eyebrow_thick_ft", 0.5) * FT
        over = f.get("eyebrow_overhang_ft", 0.5) * FT
        if depth > 1e-3 and thick > 1e-3:
            spec.prism(SHADE, materials[BAND],
                       _strip(p, u, n, max(s0 - over, 0.0), min(s1 + over, L), -depth),
                       z1, z1 + thick, cap="both")
    elif kind == "fins":
        depth = f.get("fin_depth_ft", 1.5) * FT
        width = f.get("fin_width_ft", 0.5) * FT
        if depth > 1e-3 and width > 1e-3:
            for s in (s0, s1):
                spec.prism(SHADE, materials[BAND],
                           _strip(p, u, n, s - width / 2, s + width / 2, -depth),
                           z0, z1, cap="both")


def _strip(origin, u, n, s0: float, s1: float, depth: float) -> Polygon:
    """The solid behind a stretch of wall face: from the face inward by `depth`."""
    a = (origin[0] + u[0] * s0, origin[1] + u[1] * s0)
    b = (origin[0] + u[0] * s1, origin[1] + u[1] * s1)
    return Polygon([a, b,
                    (b[0] - n[0] * depth, b[1] - n[1] * depth),
                    (a[0] - n[0] * depth, a[1] - n[1] * depth)]).buffer(0)


def _door_bays(geom, doors, z_floor: float, f: dict):
    """Place each mapped door on the nearest wall segment of this floor.

    UH publishes only its automatic (accessible) exterior doors, so a building without
    one gets no door bay. Nothing here invents a position.
    """
    cuts: list[Polygon] = []
    bays: list[tuple] = []
    if not doors:
        return cuts, bays
    width = f["door_width_m"]
    thick = f["wall_m"]
    segments = []
    for p in polys(geom):
        p = orient(p, 1.0)
        for r in [p.exterior] + list(p.interiors):
            coords = list(r.coords)
            for a, b in zip(coords[:-1], coords[1:], strict=True):
                if math.dist(a, b) >= width + 0.5:
                    segments.append((a, b))
    for d in doors:
        here = Point(d["x"], d["y"])
        best = None
        for a, b in segments:
            line = LineString([a, b])
            dist = line.distance(here)
            if dist > 8.0:
                continue
            if best is None or dist < best[0]:
                best = (dist, a, b, line.project(here))
        if best is None:
            continue
        _, a, b, s = best
        L = math.dist(a, b)
        s = min(max(s, width / 2 + 0.25), L - width / 2 - 0.25)
        s0, s1 = s - width / 2, s + width / 2
        u, n, _ = _frame2d(a, b)
        bays.append((a, b, s0, s1))
        cuts.append(_strip(a, u, n, s0 - 0.02, s1 + 0.02, thick + 0.4))
    return cuts, bays


def _clip_bay(origin, u, s0: float, s1: float, z0: float, z1: float, door_bays) -> bool | None:
    """None when a door already occupies this stretch of wall."""
    a = (origin[0] + u[0] * s0, origin[1] + u[1] * s0)
    b = (origin[0] + u[0] * s1, origin[1] + u[1] * s1)
    mid = Point((a[0] + b[0]) / 2, (a[1] + b[1]) / 2)
    for (da, db, ds0, ds1) in door_bays:
        du, _, _ = _frame2d(da, db)
        p0 = Point(da[0] + du[0] * ds0, da[1] + du[1] * ds0)
        p1 = Point(da[0] + du[0] * ds1, da[1] + du[1] * ds1)
        if LineString([p0, p1]).buffer(0.35).contains(mid):
            return None
    return True


# ------------------------------------------------------------------ whole buildings

def plan_building(levels: dict, storeys: dict, footprint, non, doors, cfg: dict,
                  materials: dict, roof_uv=None) -> Spec:
    """A building from its floor plans: a wall per floor, roofs where a floor is the top.

    `levels` are the world-placed plates keyed by level number, `storeys` the output of
    stage 4, `non` the NON fill per level. Roofs sit at the height the lidar measured over
    the part of each floor that nothing covers, so a penthouse and a main roof end up at
    their own heights.
    """
    f = cfg["facade"]
    spec = Spec()
    order = sorted(levels, key=int)
    if not order:
        raise RuntimeError("NO_PLAN: no floor to build")
    grade = storeys["grade"]
    base = min(grade, storeys.get("ground_low", grade)) - 0.35
    parapet = cfg["heights"]["parapet_m"]
    roofs: list[tuple] = []

    for i, level in enumerate(order):
        plate = levels[level]
        z_floor = grade + storeys["floor_z"][level]
        z_top = (grade + storeys["floor_z"][order[i + 1]] if i + 1 < len(order)
                 else grade + storeys["regions"][level]["roof_used"])
        ground = i == 0
        solid = plate
        wall_mat = GROUND_WALL if ground else WALL
        level_non = non.get(level) if isinstance(non, dict) else (non if ground else None)

        # an open gallery along this floor's facade, where the plan's NON fill shows one
        if not ground and f.get("gallery") and level_non is not None:
            band = gallery_bands(plate, level_non, f.get("gallery_depth_m", 2.4))
            if not band.is_empty:
                gallery(spec, band, plate, z_floor, z_top, f, materials)
                solid = plate.difference(band.buffer(0.02))
                if solid.is_empty or solid.area < plate.area * 0.15:
                    solid = plate       # the whole floor read as walkway: not credible

        if ground and f.get("open_ground_from_non") and f.get("open_ground_faces") \
                and level_non is not None and not level_non.is_empty:
            # One structural bay in, unless the photograph measured the depth itself.
            depth = f.get("open_ground_depth_m") or \
                (f.get("module_ft", 10.0) + f.get("pier_ft", 3.0)) * FT
            apron = face_apron(plate, f["open_ground_faces"], float(depth))
            solid, columns = _open_ground(plate, level_non, f, apron=apron)
            spec.notes["open_ground_faces"] = list(f.get("open_ground_faces") or [])
            spec.notes["open_ground_depth_m"] = round(float(depth), 2)
            # What a photograph bought: the share of the ground storey now standing on
            # columns. A reading that opens nearly the whole plate, or none of it, is one to
            # look at, so the number is in the report rather than only in the geometry.
            spec.notes["open_ground_m2"] = round(plate.area - solid.area, 1)
            spec.notes["open_ground_share"] = (round(1 - solid.area / plate.area, 3)
                                               if plate.area else 0.0)
            for c in columns:
                spec.prism(COLUMN, materials[COLUMN], c, base, z_top)
            # the underside of the floor above, over the part left open
            spec.prism(SOFFIT, materials[SOFFIT], plate, z_top - 0.35, z_top, cap="none")
            spec.flat(SOFFIT, materials[SOFFIT], plate.difference(solid), z_top - 0.35,
                      up=False)

        wall(spec, solid, base if ground else z_floor - 0.35, z_floor, z_top,
             cfg, materials, wall_mat, doors=doors if ground else (), grade=grade)

        # where this floor is the top floor, it has a roof
        above = (unary_union([levels[m] for m in order[i + 1:]])
                 if i + 1 < len(order) else None)
        region = plate if above is None else plate.difference(above.buffer(0.05))
        if region.is_empty or region.area <= 1.0:
            continue
        measured = grade + storeys["regions"][level]["roof_used"]
        top = max(measured, z_top)
        if measured > z_top + 0.3:
            # a hall or gym: this floor is taller than the nominal storey
            spec.prism(wall_mat, materials[wall_mat],
                       region.difference(region.buffer(-f["wall_m"], join_style=2)),
                       z_top, top)
        deck = region.buffer(-0.3, join_style=2)
        spec.flat(ROOF, materials[ROOF], deck, top + 0.02, uv=roof_uv)
        spec.prism(PARAPET, materials[PARAPET], region.difference(deck), top, top + parapet)
        roofs.append((region, top))

    spec.notes["roofs"] = [(round(top - grade, 2), round(r.area)) for r, top in roofs]
    spec.notes["main_roof_m"] = (round(max(roofs, key=lambda t: t[0].area)[1] - grade, 2)
                                 if roofs else None)
    return spec


def massing_building(steps: list, footprint, cfg: dict, materials: dict,
                     grade: float, roof_uv=None, doors=()) -> Spec:
    """A building with no usable plan: stepped volumes at the heights lidar measured.

    The footprint and every roof height are real; only the floor-by-floor shape is
    missing. The walls are still panelised, so it does not read as a bare box, with the
    bays set out on a nominal storey because no plan says where the floors are.

    UH's mapped automatic doors are cut into the ground floor here as well. The wall
    they land on is the surveyed footprint, so the door point and the wall plane are
    both measured; it is only the storeys above that are inferred.
    """
    spec = Spec()
    base = grade - 0.35
    storey = cfg["heights"].get("tier_b_floor_m", 3.8)
    parapet = cfg["heights"].get("parapet_m", 0.9) * 0.7
    # A door belongs to one volume: the step whose wall it stands closest to. Handing
    # the whole list to every step would cut the same mapped door into each of them.
    mine: dict[int, list] = {}
    for d in doors:
        here = Point(d["x"], d["y"])
        mine.setdefault(min(range(len(steps)),
                            key=lambda i: steps[i][0].distance(here)), []).append(d)
    for idx, (region, top) in enumerate(steps):
        floors = max(1, int(round((top - grade) / storey)))
        pitch = (top - grade) / floors
        for k in range(floors):
            z0 = grade + k * pitch
            wall(spec, region, base if k == 0 else z0 - 0.35, z0, z0 + pitch,
                 cfg, materials, GROUND_WALL if k == 0 else WALL,
                 doors=mine.get(idx, ()) if k == 0 else ())
        deck = region.buffer(-0.3, join_style=2)
        spec.flat(ROOF, materials[ROOF], deck, top + 0.02, uv=roof_uv)
        spec.prism(PARAPET, materials[PARAPET], region.difference(deck), top, top + parapet)
    spec.notes["roofs"] = [(round(top - grade, 2), round(r.area)) for r, top in steps]
    spec.notes["main_roof_m"] = (round(max(steps, key=lambda t: t[0].area)[1] - grade, 2)
                                 if steps else None)
    return spec


def _open_ground(plate, non, f: dict, apron=None):
    """The piloti ground floor: NON areas open to the air, on columns.

    Only used where the building's style sheet says the ground is open, read off a
    photograph. A floor plan does not say whether a space is open to the air, so `apron`
    -- the band in from the faces that photograph shows open -- bounds how far the
    opening may reach. Without it the plan's NON fill opens whatever it likes: built that
    way Bachman Hall lost the whole corridor ring round its court.
    """
    if apron is None or apron.is_empty:
        return plate, []            # no face read open: nothing bounds the opening
    region = non.intersection(plate).intersection(apron)
    if region.is_empty:
        return plate, []
    edge = plate.boundary.buffer(1.0)
    openings = [q for q in polys(region) if q.intersects(edge) and q.area > 15]
    if not openings:
        return plate, []
    opened = unary_union(openings)
    solid = plate.difference(opened.buffer(0.2))
    spacing = max(f.get("column_spacing_ft", 20) * FT, 2.0)
    half = 0.38
    columns = []
    for q in polys(opened):
        length = q.exterior.length
        n = max(1, int(round(length / spacing)))
        for k in range(n):
            pt = q.exterior.interpolate(k * length / n)
            if plate.buffer(-0.3).contains(pt) or plate.boundary.distance(pt) < 1.5:
                columns.append(Polygon([(pt.x - half, pt.y - half), (pt.x + half, pt.y - half),
                                        (pt.x + half, pt.y + half), (pt.x - half, pt.y + half)]))
    return solid, columns


# --------------------------------------------------------------- handing it to Blender

def save_spec(spec: Spec, out_dir, materials: dict, meta: dict | None = None) -> dict:
    """Write a spec where `blend.py` can pick it up: arrays in .npz, the index in .json.

    Blender runs in its own interpreter, so nothing is passed in memory. `blend.py`
    needs only numpy and bpy to read this, and never imports campus_rover.
    """
    import json
    from pathlib import Path

    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    arrays: dict[str, np.ndarray] = {}
    index = []
    for i, ((kind, material), m) in enumerate(sorted(spec.meshes.items())):
        if not m.faces:
            continue
        # Doubles, not floats: these are map coordinates, and at a northing of 2,355,446 m
        # a 32-bit float can only step by 0.25 m. Saved that way a 0.22 m window reveal, a
        # joint or a handrail collapsed onto the wall it stood off.
        arrays[f"m{i}_v"] = np.asarray(m.verts, dtype=np.float64)
        arrays[f"m{i}_l"] = np.asarray([v for f in m.faces for v in f], dtype=np.int32)
        arrays[f"m{i}_c"] = np.asarray([len(f) for f in m.faces], dtype=np.int32)
        has_uv = len(m.uvs) == len(arrays[f"m{i}_l"])
        if has_uv:
            arrays[f"m{i}_uv"] = np.asarray(m.uvs, dtype=np.float32)
        index.append(dict(slot=i, kind=kind, material=material,
                          faces=len(m.faces), verts=len(m.verts), uv=has_uv))
    np.savez_compressed(out_dir / "spec.npz", **arrays)
    doc = dict(meshes=index, materials=materials, notes=spec.notes, meta=meta or {})
    (out_dir / "spec.json").write_text(json.dumps(doc, indent=1, default=float))
    return doc


def material_table(cfg: dict, roof_image=None, pbr_dir=None, roof_grey: bool = False) -> dict:
    """How each surface kind is shaded, and which photographed texture it carries.

    Colours come from the building's own config, which has to cite the photograph they
    were measured from. The concrete and plaster maps are the CC0 sets `fetch-pbr`
    downloads; without them every surface still builds, just flat-tinted.
    """
    from pathlib import Path

    from ..pbr import tint_in

    m = cfg["materials"]
    textured = bool(m.get("wall_texture", True)) and pbr_dir is not None

    def tex(name):
        """Name the set to use, and make sure its tint map is on disk for Blender.

        A wall surface takes the tint, not the albedo: the colour here was measured off
        UH's own photograph of this building and the stock photo is for the variation.
        `concrete` is `concrete_floor_02`, a floor, and stays on the ground; a wall takes
        `concrete_wall`, which is a photograph of poured concrete."""
        if not textured:
            return None
        if not (Path(pbr_dir) / f"{name}_albedo.jpg").exists():
            return None
        tint_in(pbr_dir, name)
        return name

    stone = dict(roughness=0.85, metallic=0.0, texture=tex("concrete_wall"),
                 texture_scale_m=2.71, tint=True)
    render = dict(roughness=0.80, metallic=0.0, texture=tex("plaster"),
                  texture_scale_m=2.2, tint=True)
    return {
        WALL: dict(base=m["wall"], **render),
        GROUND_WALL: dict(base=m["ground_wall"], **stone),
        BAND: dict(base=m.get("roof_parapet", m["wall"]), **stone),
        # Eyebrows and fins are the same poured concrete as the spandrel band, and
        # deliberately carry its colour: no photograph has been read for a separate
        # sunshade colour, so inventing one would be a guess.
        SHADE: dict(base=m.get("roof_parapet", m["wall"]), **stone),
        PIER: dict(base=m["wall"], **render),
        REVEAL: dict(base=m["wall"], roughness=0.88, metallic=0.0,
                     texture=tex("concrete_wall"), texture_scale_m=1.3, tint=True),
        PARAPET: dict(base=m.get("roof_parapet", m["wall"]), **stone),
        SOFFIT: dict(base=m.get("soffit", m.get("roof_parapet", m["wall"])), **stone),
        COLUMN: dict(base=m.get("column", m.get("ground_wall", m["wall"])), **stone),
        DECK: dict(base=m.get("soffit", m.get("roof_parapet", m["wall"])), **stone),
        BALUSTRADE: dict(base=m.get("roof_parapet", m["wall"]), **stone),
        INTERIOR: dict(base=m.get("interior", "#2A2724"), roughness=0.95, metallic=0.0,
                       texture=None),
        GLASS: dict(base=m["glass"], roughness=m.get("glass_rough", 0.35), metallic=0.0,
                    specular=m.get("glass_specular", 0.25), shade="glass", texture=None),
        DOOR: dict(base=m["glass"], roughness=0.25, metallic=0.0,
                   specular=m.get("glass_specular", 0.25), shade="glass", texture=None),
        FRAME: dict(base=m["frame"], roughness=0.45, metallic=0.35, texture=None),
        PANEL: dict(base=m.get("panel", m["ground_wall"]), **stone),
        DADO: dict(base=m.get("dado", m["ground_wall"]), **stone),
        JOINT: dict(base=m.get("joint", "#3B3833"), roughness=0.95, metallic=0.0,
                    texture=None),
        RAIL: dict(base=m.get("rail", m["frame"]), roughness=0.45, metallic=0.0, texture=None),
        METAL: dict(base=m.get("metal", "#A3A7AB"), roughness=0.42, metallic=0.55,
                    texture=None),
        LEAF: dict(base=m.get("leaf", m["frame"]), roughness=0.45, metallic=0.0, texture=None),
        FIXTURE: dict(base=m.get("fixture", "#1C1C1C"), roughness=0.5, metallic=0.0,
                      texture=None),
        # A roof colour is only in the table when a photograph measured one; otherwise
        # the lidar's own lightness stands in. `image_grey` says the image is return
        # strength, not colour, so Blender multiplies it by the base instead of
        # replacing it: the lidar gives the vents, seams and parapets, the sheet the
        # colour.
        ROOF: dict(base=m.get("roof") or "#9A9A96", roughness=0.90, metallic=0.0,
                   texture=None, image=str(roof_image) if roof_image else None,
                   image_grey=bool(roof_image) and roof_grey),
    }
