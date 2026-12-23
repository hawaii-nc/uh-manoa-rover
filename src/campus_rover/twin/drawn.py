"""One building as drawn: every floor off its plan, under the roof the lidar measured.

`drawing.read` gives the floors. This adds what a plan does not have -- where each roof is and
how high, how far it stands out past the walls, what stands on it -- and writes the lot to
`cache/twin/<number>/drawn.json`, which is what `drawnbuild` builds from. It holds a layout
fitted from UH's floor plan, so it stays in the cache.
"""

from __future__ import annotations

import math
from pathlib import Path

import numpy as np
from shapely.geometry import LineString, Point, Polygon
from shapely.ops import unary_union
from shapely.validation import make_valid

from . import drawing, posts, survey
from .data import jload, jsave, mask_to_polys, polys
from .setback import not_there, set_back

OPEN_SKY_M = 1.9          # a floor with nothing measured this far over it has no roof
MIN_ROOF_M2 = 4.0
EAVE_REACH_M = 5.0        # further out than this and it is a canopy, not the roof's edge
HEAD_ROOM_M = 2.2
MIN_FIT_IOU = 0.70        # how well the plan has to cover the surveyed outline to be used
MIN_BACKED_IOU = 0.60     # the same where the lidar shows a building past that outline


def crop(grids, geom, margin: float = 20.0):
    """The lidar grids round one building: every reading below masks the whole grid."""
    from dataclasses import replace

    x0, y0, x1, y1 = geom.bounds
    r0, c0, rows, cols = grids.window(x0 - margin, y0 - margin, x1 + margin, y1 + margin)
    cut = (slice(r0, r0 + rows), slice(c0, c0 + cols))
    return replace(grids, x0=grids.x0 + c0 * grids.res, y1=grids.y1 - r0 * grids.res,
                   dtm=grids.dtm[cut], dsm=grids.dsm[cut], ndsm=grids.ndsm[cut],
                   roof_i=None if grids.roof_i is None else grids.roof_i[cut])


def clean(geom, least: float = MIN_ROOF_M2, thin: float = 0.25) -> list:
    """The parts of a shape that are wider than `2 * thin` and bigger than `least`."""
    if geom is None or geom.is_empty:
        return []
    opened = geom.buffer(-thin, join_style=2).buffer(thin, join_style=2)
    return [p.simplify(0.05) for p in polys(opened) if p.area >= least]


def measured(grids, poly, grade: float, inset: float = 0.8):
    """`(height over grade, spread)` of what the lidar found on top of a shape."""
    inner = poly.buffer(-inset)
    if inner.is_empty or inner.area < 3.0:
        inner = poly.buffer(-0.3)
    if inner.is_empty:
        return None, None
    v = grids.values(inner, "dsm")
    v = v[np.isfinite(v)]
    if len(v) < 6:
        return None, None
    return float(np.median(v) - grade), float(np.percentile(v, 80) - np.percentile(v, 20))


def overhangs(pieces: list, taken, grids, grade: float, z, near_m: float = 0.7) -> list:
    """How far one roof stands out past the walls under it, side by side, from the lidar.

    Along each side the grid is read further and further out until fewer than two thirds of the
    cells are still at the roof's height. The grid is half a metre and a wall is placed to about
    the same, so a reach under a metre is nothing measured, and a cell's half comes off the rest.
    `z` is the roof's height, or for a sloped one a function of the points on the wall and the
    points out from it.
    """
    whole = unary_union([p.buffer(0.3, join_style=2) for p in pieces]).buffer(-0.3, join_style=2)
    out = []
    for p in polys(whole):
        for k, ring in enumerate([p.exterior, *p.interiors]):
            c = list(ring.simplify(0.15).coords)[:-1]
            if ring.is_ccw != (k == 0):          # so that the open side is on the right
                c = c[::-1]
            sides = []
            for a, b in zip(c, c[1:] + c[:1], strict=True):
                size = math.dist(a, b)
                u = ((b[0] - a[0]) / max(size, 1e-9), (b[1] - a[1]) / max(size, 1e-9))
                n = (u[1], -u[0])
                reach = 0.0
                if size >= 3.0:
                    s = np.arange(0.75, size - 0.5, 0.5)
                    wx, wy = a[0] + u[0] * s - n[0] * 0.2, a[1] + u[1] * s - n[1] * 0.2
                    for d in np.arange(0.5, EAVE_REACH_M + 0.01, 0.25):
                        x, y = a[0] + u[0] * s + n[0] * d, a[1] + u[1] * s + n[1] * d
                        col = ((x - grids.x0) / grids.res).astype(int)
                        row = ((grids.y1 - y) / grids.res).astype(int)
                        ok = (row >= 0) & (col >= 0) & (row < grids.shape[0]) \
                            & (col < grids.shape[1])
                        if ok.sum() < len(s):
                            break
                        want = z(wx, wy, x, y) if callable(z) else z
                        level = np.abs(grids.dsm[row, col] - grade - want) < near_m
                        if np.nanmean(level) < 0.66:
                            break
                        reach = float(d)
                sides.append((a, b, u, n, size, reach - 0.25 if reach >= 1.0 else 0.0))
            for i, (a, b, u, n, _, reach) in enumerate(sides):
                if not reach:
                    continue
                before, after = sides[i - 1], sides[(i + 1) % len(sides)]
                # round an outside corner the roof carries on as far as the next side's does
                lo = before[5] if before[2][0] * u[1] - before[2][1] * u[0] > 0.5 else 0.0
                hi = after[5] if u[0] * after[2][1] - u[1] * after[2][0] > 0.5 else 0.0
                p0 = (a[0] - u[0] * lo, a[1] - u[1] * lo)
                p1 = (b[0] + u[0] * hi, b[1] + u[1] * hi)
                out.append(Polygon([p0, p1, (p1[0] + n[0] * reach, p1[1] + n[1] * reach),
                                    (p0[0] + n[0] * reach, p0[1] + n[1] * reach)]))
    if not out:
        return []
    return clean(unary_union(out).difference(whole.union(taken).buffer(0.02)), 1.5, 0.3)


def sloped_roofs(footprint, tops: dict, rooms, grids, grade: float) -> list[dict]:
    """The sloped roofs, cut into their planes over the outline UH and the city traced.

    That outline is the roof's, seen from the air, so it carries the overhang with it. `tops`
    is what each floor leaves uncovered. A slope is `{poly, plane, z, over, kind: slope}`,
    `plane` being `(dz/dx, dz/dy, x, y, height over grade there)`; a roof that curves is
    `kind: drape`, a net of points.
    """
    from . import planes

    def level_at(p):
        q = p.representative_point()
        return max(tops, key=lambda n: (-round(tops[n].distance(q), 1), n))

    out = []
    for part in polys(footprint):
        if part.area < 12:
            continue
        # the traced outline and the walls are each good to about a metre: the roof covers both
        near = rooms.intersection(part.buffer(1.6, join_style=2))
        part = max(polys(part.union(near).buffer(0.05, join_style=2).buffer(-0.05, join_style=2)
                         .simplify(0.05)), key=lambda q: q.area)
        found = planes.fit(part, grids)
        cut = planes.facets(part, found, grids,
                            [t.boundary for t in tops.values() if not t.is_empty]) \
            if found else []
        if cut and planes.miss(cut, grids) < 0.3:
            # past the walls the roof keeps its slope: follow each side out on its own plane
            shapes = [q for q, _ in cut]
            table = np.array([p for _, p in cut])

            def carried(wx, wy, x, y, shapes=shapes, table=table):
                on = np.array([[q.distance(Point(a, b)) for q in shapes]
                               for a, b in zip(wx, wy, strict=True)]).argmin(axis=1)
                a, b, c = table[on].T
                return a * x + b * y + c - grade

            eaves = overhangs([part], Polygon(), grids, grade, carried, 0.45)
            if eaves:
                part = max(polys(unary_union([part, *eaves]).buffer(0.05, join_style=2)
                                 .buffer(-0.05, join_style=2)), key=lambda q: q.area)
                cut = planes.facets(part, found, grids,
                                    [t.boundary for t in tops.values() if not t.is_empty])
            for p, (a, b, c) in cut:
                # a step the planes do not explain is a flat roof beside the sloped one
                if p.area < 0.3 or (p.area > 6 and planes.miss([(p, (a, b, c))], grids) > 0.6):
                    continue
                q = p.centroid
                z = a * q.x + b * q.y + c - grade
                if z > 1.8:
                    out.append(dict(poly=p, plane=(a, b, q.x, q.y, z), z=z, over=level_at(p),
                                    kind="slope"))
        elif part.area > 300 and planes.sloped(part, grids):
            net = planes.drape(part, grids)
            if net is not None:
                pts, tri = net
                pts = pts - [0, 0, grade]
                out.append(dict(poly=part, z=float(np.median(pts[:, 2])), over=level_at(part),
                                kind="drape", net=[np.round(pts, 2).tolist(), tri.tolist()]))
    return out


def supported(floors: dict) -> list[str]:
    """Drop the rooms and floors that hang in the air: a detail or a neighbour that shares a
    sheet, read as part of an upper floor. Says what went."""
    gone = []
    order = sorted(floors)
    for low, n in zip(order[:-1], order[1:], strict=True):
        base = unary_union(floors[low].slab).buffer(1.0)
        f = floors[n]
        keep = [p for p in f.slab if p.intersection(base).area > 0.25 * p.area]
        lost = [p for p in f.slab if p not in keep]
        if not lost or not keep:
            continue
        gone += [f"level {n}: {p.area:.0f} m2 with nothing under it" for p in lost]
        off = unary_union(lost).buffer(0.3)
        f.slab = keep
        f.solid = [(r, e) for r, e in f.solid if not off.contains(Polygon(r).centroid)]
        f.air = [p for p in f.air if not off.contains(p.centroid)]
        f.piers = [p for p in f.piers if not off.contains(p.centroid)]
        f.rails = [v for v in f.rails if not off.intersects(LineString(v))]
        f.flights = [v for v in f.flights if not off.contains(Point(v[0]))]
    return gone


def roofs(floors: dict, heights: dict, grids, footprint, flat: bool = False) -> list[dict]:
    """Every roof: `{poly, z, over, kind}`, heights over grade.

    `flat`: a photograph shows no slope, so none is looked for in the plant standing on it.

    `kind` is `roof` over rooms, `cover` over open floor, `eave` past the walls, `house` for
    something standing on a roof (a lift or plant room the plans leave out).
    """
    grade, floor_z = heights["grade"], {int(k): v for k, v in heights["floor_z"].items()}
    regions = {int(k): v for k, v in heights["regions"].items()}
    order = sorted(floors)
    out: list[dict] = []
    slabs = {n: unary_union(floors[n].slab).buffer(0) for n in order}
    # a court with a roof over it is a hall whose floor the sheets leave white (the arena)
    for n in order[:1]:
        for p in floors[n].courts:
            v = grids.values(p.buffer(-0.5), "dsm")
            if len(v) > 40 and np.mean(v - grade > 3.0) > 0.75:
                slabs[n] = slabs[n].union(p.buffer(0.1))
    tops = {}
    for i, n in enumerate(order):
        above = unary_union([slabs[m] for m in order[i + 1:]]) if i + 1 < len(order) \
            else Polygon()
        tops[n] = slabs[n].difference(above.buffer(0.35, join_style=2))
    rooms = unary_union([Polygon(r).buffer(0) for n in order for r, _ in floors[n].solid
                         if Polygon(r).exterior.is_ccw])
    if not flat:
        out += sloped_roofs(footprint, tops, rooms, grids, grade)
    slopes = unary_union([r["poly"] for r in out])
    for n in order:
        top = tops[n] if slopes.is_empty else tops[n].difference(slopes.buffer(0.05))
        rooms = unary_union([Polygon(r).buffer(0) for r, _ in floors[n].solid
                             if Polygon(r).exterior.is_ccw])
        given = regions.get(n, {}).get("roof_used") or floor_z.get(n, 0.0) + 4.0
        for kind, piece in (("roof", top.intersection(rooms)), ("cover", top.difference(rooms))):
            for p in clean(piece):
                z, spread = measured(grids, p, grade)
                low = floor_z.get(n, 0.0) + (OPEN_SKY_M if kind == "cover" else 2.2)
                if z is None or z < low:
                    if kind == "cover":
                        continue
                    z = given
                # a tree over a roof reads high and rough: the storey's own roof stands
                if kind == "roof" and (z > given + 6.0 or ((spread or 0) > 2.5 and z > given)):
                    z = given
                out.append(dict(poly=p, z=float(z), over=n, kind=kind))
    # one roof is one height: pieces that touch and nearly agree take the bigger one's
    out.sort(key=lambda r: -r["poly"].area)
    for i, r in enumerate(out):
        for big in out[:i] if r["kind"] in ("roof", "cover") else []:
            if big["kind"] in ("roof", "cover") and abs(big["z"] - r["z"]) < 0.7 \
                    and big["poly"].buffer(0.6).intersects(r["poly"]):
                r["z"] = big["z"]
                break
    whole = unary_union([slabs[n] for n in order])
    for z in sorted({r["z"] for r in out if r["kind"] == "roof"}):
        level = [r for r in out if r["z"] == z]
        # a higher part of the building beside this roof is a wall, not its overhang
        taken = unary_union([r["poly"] for r in out if r["z"] != z])
        for p in overhangs([r["poly"] for r in level], taken, grids, grade, z):
            out.append(dict(poly=p, z=z, over=max(r["over"] for r in level), kind="eave"))
    whole = unary_union([whole, *[r["poly"] for r in out
                                  if r["kind"] in ("eave", "slope", "drape")]])
    tallest = max((r["z"] for r in out), default=0.0)
    past = footprint.difference(whole.buffer(0.15, join_style=2))
    for p in clean(past, 1.0, 0.2):
        z, _ = measured(grids, p, grade, 0.3)
        if z is None or z < HEAD_ROOM_M:
            continue
        near = [r for r in out if abs(r["z"] - z) < 1.2
                and r["poly"].distance(p) < 0.8]
        reach = p.hausdorff_distance(whole) if near else math.inf
        if near and reach < EAVE_REACH_M:
            out.append(dict(poly=p, z=near[0]["z"], over=near[0]["over"], kind="eave"))
        elif not near and p.distance(whole) < 1.0 and p.area >= 4.0 and z < tallest + 0.5:
            out.append(dict(poly=p, z=z, over=0, kind="canopy"))
    out += _houses(out, grids, grade)
    return out


def _houses(found: list[dict], grids, grade: float) -> list[dict]:
    """What stands on the roofs, from the lidar: flat-topped and at least 1.6 m higher."""
    import cv2

    from .data import raster_poly

    out = []
    for r in [q for q in found if q["kind"] == "roof" and q["poly"].area > 60]:
        core = r["poly"].buffer(-0.6)
        if core.is_empty:
            continue
        x0, y0, x1, y1 = core.bounds
        r0, c0 = int((grids.y1 - y1) / grids.res), int((x0 - grids.x0) / grids.res)
        rows, cols = int((y1 - y0) / grids.res) + 1, int((x1 - x0) / grids.res) + 1
        if r0 < 0 or c0 < 0:
            continue
        got = grids.dsm[r0:r0 + rows, c0:c0 + cols] - grade - r["z"]
        if got.shape != (rows, cols):
            continue
        # the grid's own corner, not the shape's, or the house slides by half a cell
        gx, gy = grids.x0 + c0 * grids.res, grids.y1 - r0 * grids.res
        inside = raster_poly(core, gx, gy, grids.res, got.shape).astype(bool)
        up = ((np.nan_to_num(got) > 1.6) & (np.nan_to_num(got) < 7.0) & inside).astype(np.uint8)
        up = cv2.morphologyEx(up, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))
        n, lab = cv2.connectedComponents(up, connectivity=4)
        for i in range(1, n):
            me = (lab == i).astype(np.uint8)
            if me.sum() * grids.res ** 2 < 6.0:
                continue
            v = got[me > 0]
            if np.percentile(v, 85) - np.percentile(v, 15) > 0.9:
                continue                                     # rough: a crown, not a plant room
            for p in polys(mask_to_polys(me, gx, gy, grids.res, 5.0, 5.0, 0.3)):
                box = p.minimum_rotated_rectangle
                p = box if p.area > 0.75 * box.area else p.simplify(0.4)
                p = p.intersection(r["poly"])
                if p.geom_type == "Polygon" and p.area >= 5.0:
                    out.append(dict(poly=p, z=float(r["z"] + np.median(v)), over=r["over"],
                                    kind="house", stands_on=r["z"]))
    return out


def _cut(runs, lo: float, hi: float) -> list:
    """A wall's runs with one stretch taken out."""
    out = []
    for k, w, h, extra in runs:
        for a, b in ((w, min(h, lo)), (max(w, hi), h)):
            if b - a > 0.02:
                out.append((k, a, b, [m for m in extra if a < m < b]))
    return out


def _repeat(floor, edges: list, off_m: float = 0.8, least_m: float = 0.5) -> float:
    """Another storey's windows, on every wall of this one that stands in line with theirs."""
    lent = 0.0
    for ring, runs in floor.solid:
        for i, edge in enumerate(runs):
            a, b = np.array(ring[i]), np.array(ring[(i + 1) % len(ring)])
            length = float(np.hypot(*(b - a)))
            if length < 1.0:
                continue
            u = (b - a) / length
            out = np.array([u[1], -u[0]])
            for p, q, other in edges:
                size = float(np.hypot(*(q - p)))
                if size < 0.3 or np.dot(q - p, u) < 0.99 * size \
                        or abs(float(np.dot(p - a, out))) > off_m:
                    continue
                s0 = float(np.dot(p - a, u))
                for k, w, h, extra in other:
                    lo, hi = max(w + s0, 0.15), min(h + s0, length - 0.15)
                    if k != "glass" or any(t == "glass" and v0 < hi + 0.2 and v1 > lo - 0.2
                                           for t, v0, v1, _ in edge):
                        continue
                    for t, v0, v1, _ in list(edge):       # the wall left either side of a door
                        v0, v1 = max(v0, lo), min(v1, hi)
                        if t == "wall" and v1 - v0 >= least_m:
                            edge = sorted([*_cut(edge, v0, v1), (
                                "glass", v0, v1, [m + s0 for m in extra if v0 < m + s0 < v1])],
                                key=lambda r: r[1])
                            lent += v1 - v0
            runs[i] = edge
    return lent


def lend_windows(floors: dict, least_m: float = 6.0, like: dict | None = None
                 ) -> dict[int, float]:
    """Give a wall its neighbours' windows where one sheet forgot to draw them.

    Sakamaki Hall's third-floor sheet draws the west wing's outer wall solid from end to end;
    the second and fourth draw the same wall as windows between piers, and so does UH's
    photograph of it. Only a stretch over `least_m` with windows on the next floor up or down
    is filled in, and how much is returned so that the record can say so. A ground floor is left
    alone, being the one that does differ, unless a photograph has shown its windows to be those
    of another storey: `like` is `{1: 2}` then. What is drawn there stays, windows and doors.
    """
    lent: dict[int, float] = {}
    edges = {n: [(np.array(ring[i]), np.array(ring[(i + 1) % len(ring)]), runs[i])
                 for ring, runs in f.solid for i in range(len(ring))]
             for n, f in floors.items()}
    for n, m in (like or {}).items():
        if n in floors and m in floors:
            lent[n] = _repeat(floors[n], edges[m])
    for n, f in floors.items():
        beside = [e for m in (n + 1, n - 1) if m in edges and m >= 2 for e in edges[m]]
        for ring, runs in f.solid:
            for i, edge in enumerate(runs):
                a, b = np.array(ring[i]), np.array(ring[(i + 1) % len(ring)])
                length = float(np.hypot(*(b - a)))
                if length < least_m or any(k == "glass" and hi - lo > 0.5
                                           for k, lo, hi, _ in edge) or n < 2:
                    continue
                u = (b - a) / length
                nrm = np.array([u[1], -u[0]])
                for p, q, other in beside:
                    size = float(np.hypot(*(q - p)))
                    if size < least_m or abs(float(np.dot(q - p, nrm))) > 0.05 * size \
                            or np.dot(q - p, u) < 0 or abs(float(np.dot(p - a, nrm))) > 0.6:
                        continue
                    s0 = float(np.dot(p - a, u))
                    lo, hi = max(s0, 0.0), min(s0 + size, length)
                    glass = sum(min(h + s0, hi) - max(w + s0, lo) for k, w, h, _ in other
                                if k == "glass" and h + s0 > lo and w + s0 < hi)
                    if hi - lo < least_m or glass < 0.3 * (hi - lo):
                        continue
                    new = [("wall", 0.0, lo, [])] if lo > 0.01 else []
                    for k, w, h, extra in other:
                        w, h = max(w + s0, lo), min(h + s0, hi)
                        if h - w > 0.02:
                            new.append(("wall" if k == "door" else k, w, h,
                                        [m + s0 for m in extra if w < m + s0 < h]))
                    if hi < length - 0.01:
                        new.append(("wall", hi, length, []))
                    runs[i] = new
                    lent[n] = lent.get(n, 0.0) + glass
                    break
    return lent


def read_building(number: str, ws, grids, footprints: dict, open_corridors: bool,
                  out_dir=None, cfg: dict | None = None) -> dict:  # pragma: no cover - PDFs
    """Read, roof and save one building whose plan `build-twin`'s first stages have placed."""
    from . import config

    cfg = cfg or config.load(number, ws.configs, buildings=ws.styles)
    out_dir = Path(out_dir) if out_dir else ws.dir(number)
    floors = drawing.read(ws.pdf(number), out_dir, open_corridors,
                          lowest=0 if cfg["plans"].get("basement") else 1)
    heights = jload(out_dir / "heights.json")
    from .place import backing

    fitted = jload(out_dir / "georef.json")
    footprint = footprints[number]["geom"]
    hanging = supported(floors)
    lent = lend_windows(floors, like=cfg["plans"].get("windows_like"))
    near, back = crop(grids, footprint), {}
    for n in cfg["plans"].get("set_back", []):
        back[str(n)] = set_back(floors[n], near, heights["grade"]
                                + float(heights["floor_z"][str(n)]))
    off = not_there(floors, {int(k): v for k, v in heights["floor_z"].items()}, near,
                    heights["grade"])
    found = roofs(floors, heights, near, footprint,
                  flat=bool(cfg["roof"].get("flat")))
    doc = dict(
        number=number, grade=heights["grade"], floor_z=heights["floor_z"],
        storey_m=heights["floor_to_floor_m"], fit_iou=fitted["iou"],
        **backing(out_dir, footprint, grids), accepted=fitted.get("accepted"),
        anchor_miss_m=fitted.get("anchor_miss_m"), open_corridors=open_corridors,
        windows_lent_m={str(k): round(v, 1) for k, v in lent.items()}, set_back_m=back,
        not_there_m2={str(k): v for k, v in off.items()},
        left_out=hanging, unplaced=fitted.get("unplaced_groups") or [],
        floors=[drawing.to_json(floors[n]) for n in sorted(floors)],
        roofs=[{**r, "z": round(r["z"], 2), "poly": _rings(r["poly"])} for r in found])
    jsave(doc, out_dir / "drawn.json")
    return doc


def _rings(p) -> list:
    return [[[round(float(x), 2), round(float(y), 2)] for x, y in ring.coords[:-1]]
            for ring in (p.exterior, *p.interiors)]


def fits(doc: dict) -> bool:
    """Whether a saved plan sits on its building well enough to be built from."""
    if doc.get("unplaced"):
        return False
    iou = doc.get("fit_iou", 0)
    if doc.get("accepted") and iou >= MIN_BACKED_IOU:       # somebody looked: see the sheet
        return True
    return iou >= MIN_FIT_IOU or (iou >= MIN_BACKED_IOU and doc.get("covers", 0) >= 0.9
                                  and doc.get("standing", 0) >= 0.7)


def load(path) -> dict | None:
    """A saved building ready to build, or None if it is missing or its plan did not fit."""
    doc = jload(path)
    if not doc or not doc.get("floors") or not fits(doc):
        return None
    doc["floors"] = {f["level"]: drawing.from_json(f) for f in doc["floors"]}
    doc["floor_z"] = {int(k): float(v) for k, v in doc["floor_z"].items()}
    roofs = []
    for r in doc["roofs"]:
        p = Polygon(r["poly"][0], r["poly"][1:])
        # written to the centimetre, so a hairline neck can come back crossing itself
        for q in [p] if p.is_valid else [g for g in polys(make_valid(p)) if g.area > 0.05]:
            roofs.append({**r, "poly": q})
    doc["roofs"] = roofs
    return doc


# ------------------------------------------------------------------- the whole campus

_SITE: dict = {}


def prepare_site(site_name: str, sites_dir=None) -> dict:        # pragma: no cover - site data
    """The site's grids, outlines and evidence, loaded once a process."""
    if _SITE.get("name") != (site_name, str(sites_dir)):
        from ..site import load_site
        from .evidence import load as load_evidence
        from .workspace import Workspace

        site = load_site(site_name, sites_dir) if sites_dir else load_site(site_name)
        ws = Workspace.for_site(site)
        prints = ws.footprints()
        _SITE.update(name=(site_name, str(sites_dir)), ws=ws, prints=prints, grids=ws.grids(),
                     points=ws.anchors(prints), said=load_evidence(ws.styles),
                     slabs=surveyed_slabs(site))
    return _SITE


def surveyed_slabs(site) -> list:                                # pragma: no cover - site data
    """Every piece of building slab UH's survey of the ground draws."""
    from ..world import WorldConfig, load_landcover

    cover = WorldConfig.from_site(site).landcover
    path = site.root / cover["file"] if cover else None
    if path is None or not path.exists():
        return []
    return [q for g, cls, _ in load_landcover(path, cover) if cls == "building_slab"
            for q in polys(g) if q.area > 0.03]


FIT_FILES = ("pages.json", "pages.npz", "levels.json", "georef.json")


def better_fit(fits: dict[int, dict], off_beat: dict[int, float] | None = None) -> int:
    """Which of several fits of one plan to keep, each named by how smoothly it was drawn.

    The one that covers UH's surveyed outline best. A floor that had to be moved onto its roof
    afterwards counts a hundredth against a fit: it stacked worse. So does a column grid that
    loses its beat where two sheets join (`posts.out_of_step`). A tie goes to the crisp one.
    """
    off_beat = off_beat or {}

    def score(smooth):
        g = fits[smooth]
        return round(g["iou"] - 0.01 * len(g.get("stranded_ft") or {})
                     - 0.05 * off_beat.get(smooth, 0.0), 3), -smooth

    return max(fits, key=score)


def fit_best(number, pdf, folder, cfg, grids, footprint,
             points) -> dict:                                    # pragma: no cover - needs a PDF
    """Parse, stack and place one plan twice, from crisp and from smoothed lines, and keep the
    better.

    Neither is right for all: smoothing joins a wall's broken strokes on one set of sheets and
    on another blurs the thin line two floors are matched by. Building 1168 covers 0.93 of its
    outline crisp and 0.81 smoothed, building 1133 0.87 and 0.93.
    """
    import tempfile

    from . import place, sheets, stack

    fits, failed = {}, None
    with tempfile.TemporaryDirectory(dir=folder) as tmp:
        for smooth in (0, 8):
            at = Path(tmp) / str(smooth)
            try:
                sheets.parse(number, pdf, at, cfg, smooth)
                stack.register(number, at, cfg)
                fits[smooth] = place.georef(number, at, cfg, grids, footprint, points)
            except Exception as e:                   # one way of drawing it can come out empty
                failed = e
        if not fits:
            raise failed
        off = {}
        if len(fits) > 1:
            for smooth, g in fits.items():
                at = Path(tmp) / str(smooth)
                if len(jload(at / "levels.json")["groups"]) > 1:
                    floors = drawing.read(pdf, at, True).values()
                    off[smooth] = posts.out_of_step(
                        [p.centroid.coords[0] for f in floors for p in f.posts], g["theta_deg"])
        keep = better_fit(fits, off)
        for name in FIT_FILES:
            (Path(tmp) / str(keep) / name).replace(folder / name)
    fitted = {**fits[keep], "smooth": keep, "off_beat": round(off.get(keep, 0.0), 3)}
    jsave(fitted, folder / "georef.json")
    return fitted


def read_one(job) -> dict:                                       # pragma: no cover - site data
    """`(site, sites_dir, number, redo)`: fit one plan and read it. Never raises."""
    from . import config, place, sheets, storeys

    site_name, sites_dir, number, redo = job
    out = dict(number=number)
    try:
        s = prepare_site(site_name, sites_dir)
        ws, folder = s["ws"], s["ws"].dir(number)
        corridors = (s["said"].get(number) or {}).get("corridors")
        if number not in s["prints"]:
            return {**out, "status": "NOT-MAPPED"}
        cfg = config.load(number, ws.configs, buildings=ws.styles)
        meta = jload(folder / "pages.json")
        fitted = jload(folder / "georef.json")
        stale = (redo or not meta or meta.get("viewport") != list(sheets.VIEWPORT)
                 or not fitted or "anchor_miss_m" not in fitted)
        if stale:
            footprint = s["prints"][number]["geom"]
            fitted = fit_best(number, ws.pdf(number), folder, cfg, s["grids"], footprint,
                              s["points"].get(number, []))
            levels = {k: v for k, v in place.placed_levels(folder).items()
                      if int(k) >= (0 if cfg["plans"].get("basement") else 1)
                      and not v.is_empty}
            storeys.heights(number, folder, cfg, s["grids"], footprint, levels)
        # A plan does not say whether a corridor is open to the air. Without a photograph that
        # does, it is read as closed and `world` leaves the building to its other builders.
        doc = read_building(number, ws, s["grids"], s["prints"], corridors == "open", folder,
                            cfg)
        if "survey" not in fitted and s["slabs"]:
            moved = survey.of_plan({f["level"]: drawing.from_json(f) for f in doc["floors"]},
                                   s["slabs"], s["prints"][number]["geom"])
            fitted["survey"] = moved
            if moved and math.hypot(*moved["move_m"]) >= survey.LEAST_M:
                fitted["tx"] += moved["move_m"][0]
                fitted["ty"] += moved["move_m"][1]
            jsave(fitted, folder / "georef.json")
            if moved and math.hypot(*moved["move_m"]) >= survey.LEAST_M:
                out["moved_m"] = moved["move_m"]
                doc = read_building(number, ws, s["grids"], s["prints"], corridors == "open",
                                    folder, cfg)
        good = fits(doc)
        out.update(status="OK" if good and corridors else "NO-PHOTO" if good else "POOR-FIT",
                   iou=round(fitted["iou"], 2), corridors=corridors,
                   miss=doc["anchor_miss_m"] and round(doc["anchor_miss_m"], 1),
                   floors=len(doc["floors"]), roofs=len(doc["roofs"]))
    except Exception as e:
        import traceback

        out.update(status="ERROR", why=f"{type(e).__name__}: {e}"[:200],
                   trace=traceback.format_exc()[-600:])
    return out


def read_all(site_name: str, numbers, sites_dir=None, redo: bool = False, jobs: int = 4,
             progress=print) -> list[dict]:                      # pragma: no cover - site data
    from concurrent.futures import ProcessPoolExecutor

    todo = [(site_name, sites_dir, n, redo) for n in numbers]
    out = []
    if jobs <= 1 or len(todo) == 1:
        results = map(read_one, todo)
    else:
        pool = ProcessPoolExecutor(min(jobs, len(todo)))
        results = pool.map(read_one, todo)
    for i, r in enumerate(results, 1):
        out.append(r)
        extra = r.get("why") or f"fit {r.get('iou')}  floors {r.get('floors')}"
        if r.get("moved_m"):
            extra += "  moved {:+.2f} E {:+.2f} N onto UH's survey".format(*r["moved_m"])
        progress(f"[{i}/{len(todo)}] {r['number']:6s} {r['status']:9s} {extra}")
    return out
