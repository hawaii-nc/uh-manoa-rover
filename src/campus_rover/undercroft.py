"""Open ground under a building's upper floors, at the level it really stands.

UH's Campus Center is lifted over a terrace: wide stairs climb to it from the lawn and from the
plaza, the upper floors run over it, and rooms and columns stand on it. Three things have to
agree for that to be built, and each has its own source:

- **that it is open** -- a photograph, as always (`walkway_under: open` on the style sheet);
- **where** -- UH's survey, which draws the walking surface inside the footprint, the rooms
  standing on it and, as squares under 3 m2, its columns;
- **how high** -- the lidar. It cannot see under the roof, so `Rasters.dtm` there is only its
  surroundings carried inwards, 2 m low in the middle of this terrace. But the same floor runs out
  past the roof somewhere, and there the lidar reads it: `level_at` on the sheet names that spot.

`raise_ground` then puts the terrace into the ground raster itself, so the drawn floor, the walk
network's grades, the rover and the people all stand on one level. Walking surface inside the
same footprint that lies most of a storey away from the terrace keeps the ground it is on.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

COLUMN_MAX_M2 = 3.0     # a surveyed piece of building smaller than this is a column
CLEAR_M = 2.6           # the lowest ceiling a floor line may make over open ground
SAME_LEVEL_M = 2.6      # surveyed ground this near the terrace's level is the terrace
FALL_M = 0.6            # a drop past this has a rail along it
STEP_M = 1.0            # an outside ground lower than this is a drop, not a doorway
EDGE_WIDE_M = 0.6       # a surveyed solid thinner than this in the open is a terrace's edge
KERB_M = 0.1            # how far that edge stands over the terrace: a named guess
READ_M = 2.5            # the lidar is read this far round `level_at`
WALKED = ("walkway", "ramp")


@dataclass
class Floor:
    region: object              # shapely polygon: open ground at one level
    z: float
    raised: bool                # True = its level is the terrace's, not the ground raster's


@dataclass
class Undercroft:
    building: str
    footprint: object
    z: float
    floors: list[Floor]
    rooms: list                 # polygons standing on it, up to the floor above
    columns: list
    stairs: object | None = None        # its flights, with the treads just past the footprint
    tall_at: list = field(default_factory=list)
    ground_z: object = None     # the ground raster, once `raise_ground` has set its levels

    def falls(self, x: float, y: float, z: float) -> bool:
        """Whether someone stepping off the terrace here would fall."""
        import shapely

        spot = shapely.Point(x, y)
        if self.ground_z is None or any(r.intersects(spot) for r in (*self.rooms, *self.columns)):
            return False
        # beside a flight, only its lower treads are a fall: over its top one one walks down
        steps = self.stairs is not None and self.stairs.distance(spot) < 0.5
        return float(self.ground_z(x, y)) < z - FALL_M * (2 if steps else 1)

    @property
    def region(self):
        import shapely

        return shapely.union_all([f.region for f in self.floors])


def thin_strips(rooms) -> list:
    """The parts of the surveyed solids too thin to be a room: a wall, or a terrace's edge."""
    out = []
    for room in rooms:
        thick = room.buffer(-EDGE_WIDE_M / 2, join_style=2).buffer(EDGE_WIDE_M / 2 + 0.02,
                                                                   join_style=2)
        out += _parts(room.difference(thick).buffer(0), 0.2)
    return out


def edge_strips(rooms, over) -> list:
    """Those of the thin strips that are a terrace's edge in the open, with no floor above them.
    `over`: what the building covers."""
    return [p for s in thin_strips(rooms) for p in _parts(s.difference(over), 0.2)]


def _parts(geom, least: float = 0.0) -> list:
    return [g for g in getattr(geom, "geoms", [geom])
            if g.geom_type == "Polygon" and g.area > least]


def deck_level(rasters, at, radius: float = READ_M) -> float | None:
    """The height of the flat thing the lidar sees at `at`, or None where it sees nothing."""
    r, c = rasters.cell(*at)
    n = max(int(round(radius / rasters.res)), 1)
    seen = rasters.dsm_bldg[max(r - n, 0):r + n + 1, max(c - n, 0):c + n + 1]
    good = seen[np.isfinite(seen)]
    return float(np.median(good)) if good.size >= 0.5 * seen.size else None


def find_undercrofts(buildings, styles: dict, features, rasters) -> list[Undercroft]:
    """The buildings whose sheet says so, with what UH surveyed under each.

    buildings: [(id, footprint)]. features: [(polygon, class, paint)] from `load_landcover`."""
    import shapely

    out = []
    for bid, poly in buildings:
        style = styles.get(bid)
        if style is None or not style.undercroft:
            continue
        z = deck_level(rasters, style.undercroft["level_at"])
        if z is None:
            continue
        inside: dict[str, list] = {}
        for geom, cls, _ in features:
            if cls == "stairs" and geom.distance(poly) < 3.0:
                inside.setdefault(cls, []).append(geom)
            elif cls in (*WALKED, "building_slab") and geom.intersects(poly):
                inside.setdefault(cls, []).append(geom.intersection(poly))
        walked = shapely.union_all([g for c in WALKED for g in inside.get(c, [])])
        walked = walked.buffer(-0.2, join_style=2).buffer(0.2, join_style=2)
        floors = []
        for part in _parts(walked, 6.0):
            pts = [part.representative_point(), part.centroid]
            ground = float(np.median([rasters.ground_z(p.x, p.y) for p in pts]))
            same = abs(ground - z) <= SAME_LEVEL_M
            floors.append(Floor(part, z if same else ground, same))
        if not floors:
            continue
        slabs = [p for g in inside.get("building_slab", []) for p in _parts(g, 0.02)]
        stairs = shapely.union_all(inside["stairs"]) if inside.get("stairs") else None
        out.append(Undercroft(
            bid, poly, z, floors,
            [p for p in slabs if p.area >= COLUMN_MAX_M2],
            [p for p in slabs if p.area < COLUMN_MAX_M2], stairs,
            [tuple(map(float, p)) for p in style.undercroft.get("tall_at", [])]))
    return out


def raise_ground(rasters, crofts: list[Undercroft]) -> int:
    """Put each terrace into the ground raster, and run the stairs inside the footprint up to it.

    Returns how many cells moved. A cell at the terrace's edge over a drop keeps the ground
    outside, so that the plaza below is not pulled up the wall."""
    import shapely
    from scipy import ndimage

    moved = 0
    rasters.dtm = rasters.dtm.copy()        # whoever holds the old one keeps the bare lidar
    for croft in crofts:
        croft.ground_z = rasters.ground_z
        up = [f.region for f in croft.floors if f.raised]
        if not up:
            continue
        up = shapely.union_all(up)
        x0, y0, x1, y1 = croft.footprint.bounds
        res = rasters.res
        c0, c1 = (max(int((v - rasters.x0) / res), 0) for v in (x0 - 3, x1 + 3))
        r0, r1 = (max(int((v - rasters.y0) / res), 0) for v in (y0 - 3, y1 + 3))
        dtm = rasters.dtm[r0:r1 + 1, c0:c1 + 1]
        gx, gy = np.meshgrid(rasters.x0 + (np.arange(dtm.shape[1]) + c0 + 0.5) * res,
                             rasters.y0 + (np.arange(dtm.shape[0]) + r0 + 0.5) * res)
        at = shapely.points(gx, gy)
        within = shapely.contains(croft.footprint, at)
        # the level just outside, carried in to the cells along the outline
        near, idx = ndimage.distance_transform_edt(within, return_indices=True)
        outside = dtm[tuple(idx)]
        drop = (near * res <= 0.75) & (outside < croft.z - STEP_M)
        floor = shapely.distance(up, at) <= 0.6
        steps = np.zeros_like(floor)
        old = dtm.copy()
        if croft.stairs is not None:
            steps = within & (shapely.distance(croft.stairs, at) <= 0.05) & \
                (shapely.distance(up, at) > 0.05)
            to_deck, to_edge = shapely.distance(up, at), near * res
            climb = outside + (croft.z - outside) * to_edge / np.maximum(to_edge + to_deck, 1e-6)
            dtm[steps] = climb[steps]
        flat = within & floor & ~steps & ~drop
        dtm[flat] = croft.z
        moved += int((np.abs(dtm - old) > 0.01).sum())
    return moved


def level_terraces(rasters, buildings, styles: dict, features) -> list[Undercroft]:
    """Find the terraces under `buildings` and put them into the ground raster."""
    crofts = find_undercrofts(buildings, styles, features, rasters)
    if crofts:
        raise_ground(rasters, crofts)
    return crofts


def on_levels(poly, crofts: list[Undercroft], ground_z) -> list:
    """Cut a surveyed surface at the terraces' edges: [(piece, height function)]."""
    import shapely

    out, rest = [], poly
    for croft in crofts:
        if not poly.intersects(croft.footprint):
            continue
        for floor in croft.floors:
            if not floor.raised:
                continue
            for part in _parts(shapely.set_precision(poly.intersection(floor.region), 1e-3),
                               0.01):
                out.append((part, lambda x, y, z=floor.z: np.full(np.shape(x), z)))
            rest = rest.difference(floor.region)
    if not out:
        return [(poly, ground_z)]
    return out + [(p, ground_z) for p in _parts(shapely.set_precision(rest, 1e-3), 0.01)]
