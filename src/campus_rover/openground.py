"""Which walls of a building stand open at the ground, and how far the opening reaches.

A building whose own photograph says the ground is open (`walkway_under: open` on its
style sheet) still does not say *where*. Three sources were tried for the extent and
measured on UH's data; two cannot give it:

- **The floor plan's non-room fill.** Built, it opened Bachman Hall's whole corridor ring
  round its court -- 914 m2, 45 % of the ground plate -- against a photograph that shows a
  portico on one face. A Space Inventory sheet draws rooms, not open air, and nothing in
  it tells that mistake from the Art Building's piers, which were right.
- **The lidar.** If pulses reached the ground under a standing roof, light got through.
  Measured over the roof cores of UH's buildings (eroded 1.5 m past the outline, so the
  mosaic's fringe is excluded): 0.8 % of the area under the buildings photographed as open
  and 0.4 % under the ones photographed as walled in. The same noise floor -- an airborne
  scanner does not see under a portico, so there is nothing there to find.

What is left is UH's own survey of its walking surface, which does say where a person
walks, and says it inside enclosed corridors too. So it is not evidence that a place is
open; it is evidence of *where* the walking is, and the photograph has already said the
ground is open. Used that way it names the faces: a wall with UH's surveyed walking
surface running along the inside of it, over most of its length, is the wall the opening
is behind. Bachman's west wall scores 64 % and the other three 30 %, 25 % and 1 %, which
is the portico and not the ring.

How deep the opening runs is an ASSUMPTION, named here for the same reason the bay rhythm
is one: a portico's depth is not in the plans and not in the lidar. One structural bay is
the default; a building overrides it from its own photograph, cited.
"""

from __future__ import annotations

import math

from shapely.geometry import Polygon
from shapely.geometry.polygon import orient
from shapely.ops import unary_union

MIN_WALL_M = 6.0        # shorter than this is a return or a chamfer, not a face
PROBE_M = 1.5           # how far inside the wall to ask what the survey says
STEP_M = 1.0            # how finely the wall is sampled
MIN_SHARE = 0.5         # the survey has to run along most of a wall to name it


def _parts(geom):
    return [geom] if geom.geom_type == "Polygon" else [
        g for g in getattr(geom, "geoms", []) if g.geom_type == "Polygon"]


def wall_faces(footprint, inside, min_share: float = MIN_SHARE, probe_m: float = PROBE_M,
               step_m: float = STEP_M, min_wall_m: float = MIN_WALL_M) -> dict[str, float]:
    """Share of each compass face of `footprint` with `inside(x, y)` true just behind it.

    `inside` is asked whether the point `probe_m` in from the wall is surveyed walking
    surface. The result is keyed by the eight bearings of `style.BEARINGS`, each wall
    counted under the bearing nearest its outward normal, so a face is the sum of the
    walls that point roughly the same way.
    """
    from .style import BEARINGS

    wall: dict[str, float] = {}
    behind: dict[str, float] = {}
    parts = [footprint] if footprint.geom_type == "Polygon" else list(footprint.geoms)
    for part in parts:
        if part.geom_type != "Polygon":
            continue
        ring = list(orient(part, 1.0).exterior.coords)       # counter-clockwise
        for (px, py), (qx, qy) in zip(ring, ring[1:], strict=False):
            dx, dy = qx - px, qy - py
            length = math.hypot(dx, dy)
            if length < min_wall_m:
                continue
            nx, ny = dy / length, -dx / length               # outward of a CCW ring
            face = max(BEARINGS, key=lambda k: nx * BEARINGS[k][0] + ny * BEARINGS[k][1])
            wall[face] = wall.get(face, 0.0) + length
            steps = max(int(length / step_m), 1)
            hit = 0
            for i in range(steps):
                t = (i + 0.5) / steps
                if inside(px + dx * t - nx * probe_m, py + dy * t - ny * probe_m):
                    hit += 1
            behind[face] = behind.get(face, 0.0) + length * hit / steps
    return {k: round(behind.get(k, 0.0) / v, 3) for k, v in wall.items() if v > 0}


def faces_from_survey(footprint, inside, min_share: float = MIN_SHARE, **kw) -> list[str]:
    """The faces UH's survey puts walking surface behind, worst case first out of the way.

    Only meaningful for a building whose photograph already says the ground is open; on
    its own this says where people walk, not whether they walk in the open.
    """
    shares = wall_faces(footprint, inside, **kw)
    return sorted((f for f, s in shares.items() if s >= min_share),
                  key=lambda f: -shares[f])


def face_apron(plate, faces, depth: float):
    """The band reaching `depth` in from every wall of `plate` that faces a read bearing.

    A photograph with a north arrow says which side of a building stands open at the
    ground. Nothing else does: the plan draws rooms, the lidar cannot see under a slab
    (measured -- its pulses reach the ground under 0.8 % of the roof core of the
    buildings photographed as open and 0.4 % of the ones photographed as walled in, the
    same noise floor), and UH's walkway layer runs through enclosed corridors too. So the
    bearings bound the opening and this is the region they allow.
    """
    from .style import BEARINGS

    want = [BEARINGS[b] for b in faces if b in BEARINGS]
    if not want or depth <= 0:
        return None
    bands = []
    for part in _parts(plate):
        ring = list(orient(part, 1.0).exterior.coords)      # counter-clockwise
        for (px, py), (qx, qy) in zip(ring, ring[1:], strict=False):
            dx, dy = qx - px, qy - py
            length = math.hypot(dx, dy)
            if length < 0.5:
                continue
            nx, ny = dy / length, -dx / length              # outward of a CCW ring
            if not any(nx * bx + ny * by >= 0.7071 for bx, by in want):
                continue                                    # this wall faces another way
            bands.append(Polygon([(px, py), (qx, qy),
                                  (qx - nx * depth, qy - ny * depth),
                                  (px - nx * depth, py - ny * depth)]).buffer(0.01))
    if not bands:
        return None
    got = unary_union(bands).intersection(plate)
    # an intersection can come back with stray lines or points along a shared edge
    keep = [g for g in getattr(got, "geoms", [got]) if g.geom_type == "Polygon"]
    return unary_union(keep) if keep else None


def geom_reader(geom):
    """`inside(x, y)` for a shapely geometry, prepared so the per-point test is cheap."""
    from shapely.geometry import Point
    from shapely.prepared import prep

    ready = prep(geom)

    def inside(x: float, y: float) -> bool:
        return bool(ready.contains(Point(x, y)))

    return inside


def mask_reader(mask, x0: float, y0: float, res: float):
    """`inside(x, y)` for a north-up raster mask whose row 0 is at `y0` (south)."""
    rows, cols = mask.shape

    def inside(x: float, y: float) -> bool:
        c, r = int((x - x0) / res), int((y - y0) / res)
        return 0 <= r < rows and 0 <= c < cols and bool(mask[r, c])

    return inside
