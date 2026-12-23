"""Site data the building twin is built from: footprints, lidar grids, aerial imagery, config.

Every number here comes from a published source, never from a guess:

- footprints and building numbers: UH OneMap's Buildings layer, already in the site CRS
- heights: the site's lidar, gridded by `lidar.py` and shifted onto the official contours
- roof texture: Hawai`i Statewide GIS imagery (fetched into the site's cache)
- floor plans: UH Planning's Space Inventory PDFs in `cache/floorplans/`

The twin works in absolute site-CRS metres with Z as the shifted lidar elevation, the
same frame as the rest of the world, so nothing has to be re-registered on the way out.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

import numpy as np
from shapely.geometry import Point, Polygon, shape
from shapely.ops import unary_union

FT = 0.3048                 # a survey foot, the unit the plans are drawn in
GRID_RES = 0.5              # lidar grid, metres


def polys(geom) -> list:
    """Every non-empty polygon in a geometry, as a flat list."""
    if geom is None or geom.is_empty:
        return []
    parts = geom.geoms if hasattr(geom, "geoms") else [geom]
    return [p for p in parts if getattr(p, "area", 0) > 0]


def jload(path, default=None):
    path = Path(path)
    return json.loads(path.read_text()) if path.exists() else default


def jsave(obj, path) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, indent=1, default=float))


# --------------------------------------------------------------------------- grids

@dataclass
class Grids:
    """Lidar grids, row 0 at the north edge.

    `dtm` is bare ground with the holes under buildings filled, `dsm` the highest
    solid return per cell (classified roofs) and NaN where nothing solid was seen,
    `ndsm` the height above ground, 0 where there is no roof. Z is already shifted
    onto the official contours, so these are the same elevations the terrain uses.
    """

    x0: float
    y1: float
    res: float
    dtm: np.ndarray
    dsm: np.ndarray
    ndsm: np.ndarray
    roof_i: np.ndarray | None = None    # mean return strength off roofs, for texturing

    @classmethod
    def from_rasters(cls, rasters, shift_z: float = 0.0) -> Grids:
        """Flip `lidar.Rasters` (row 0 south) into the twin's north-up convention."""
        rows, _ = rasters.dtm.shape
        dtm = np.flipud(np.asarray(rasters.dtm, dtype=np.float32)) + shift_z
        dsm = np.flipud(np.asarray(rasters.dsm_bldg, dtype=np.float32)) + shift_z
        ndsm = np.nan_to_num(dsm - dtm, nan=0.0)
        roof_i = getattr(rasters, "roof_intensity", None)
        if roof_i is not None:
            roof_i = np.flipud(np.asarray(roof_i, dtype=np.float32))
        return cls(float(rasters.x0), float(rasters.y0) + rows * float(rasters.res),
                   float(rasters.res), dtm, dsm, ndsm, roof_i)

    @classmethod
    def load(cls, path, shift_z: float = 0.0, shift_xy=(0.0, 0.0)) -> Grids:
        from ..lidar import Rasters
        rasters = Rasters.load(Path(path))
        rasters.shift_xy(*shift_xy)
        return cls.from_rasters(rasters, shift_z)

    @property
    def shape(self) -> tuple[int, int]:
        return self.dtm.shape

    @property
    def bounds(self) -> tuple[float, float, float, float]:
        rows, cols = self.shape
        return (self.x0, self.y1 - rows * self.res, self.x0 + cols * self.res, self.y1)

    def window(self, x0: float, y0: float, x1: float, y1: float):
        """(row0, col0, rows, cols) of the grid window covering a bbox, clipped."""
        r0 = max(0, int((self.y1 - y1) / self.res))
        c0 = max(0, int((x0 - self.x0) / self.res))
        r1 = min(self.shape[0], int(np.ceil((self.y1 - y0) / self.res)))
        c1 = min(self.shape[1], int(np.ceil((x1 - self.x0) / self.res)))
        return r0, c0, max(0, r1 - r0), max(0, c1 - c0)

    def mask(self, geom) -> np.ndarray:
        """Boolean grid of the cells a geometry covers."""
        return raster_poly(geom, self.x0, self.y1, self.res, self.shape).astype(bool)

    def values(self, geom, which: str = "ndsm") -> np.ndarray:
        """The finite grid values under a geometry."""
        if geom is None or geom.is_empty:
            return np.array([])
        a = getattr(self, which)[self.mask(geom)]
        return a[np.isfinite(a)]

    def grade(self, footprint) -> tuple[float, float, float]:
        """Ground elevation around a footprint: the ring 3-10 m outside it.

        Returns (median, 5th percentile, 95th percentile). The ring avoids the
        filled-in ground under the building itself, which is interpolated.
        """
        ring = footprint.buffer(10).difference(footprint.buffer(3))
        v = self.values(ring, "dtm")
        if len(v) < 20:
            v = self.values(footprint.buffer(12), "dtm")
        if not len(v):
            return 0.0, 0.0, 0.0
        return float(np.median(v)), float(np.percentile(v, 5)), float(np.percentile(v, 95))

    def roof_mask(self, geom, min_h: float = 2.5) -> np.ndarray:
        """Cells inside `geom` that lidar sees as raised structure, small gaps closed."""
        import cv2
        m = (self.ndsm > min_h).astype(np.uint8)
        m = cv2.morphologyEx(m, cv2.MORPH_CLOSE, np.ones((5, 5), np.uint8))
        return m.astype(bool) & self.mask(geom)


def raster_poly(geom, x0: float, y1: float, res: float, shape) -> np.ndarray:
    """Fill a geometry into a north-up grid (row 0 at y1). Holes are punched out."""
    import cv2
    m = np.zeros(shape, np.uint8)
    for p in polys(geom):
        ring = np.array([((x - x0) / res, (y1 - y) / res) for x, y in p.exterior.coords], np.int32)
        cv2.fillPoly(m, [ring], 1)
        for h in p.interiors:
            hole = np.array([((x - x0) / res, (y1 - y) / res) for x, y in h.coords], np.int32)
            cv2.fillPoly(m, [hole], 0)
    return m


def mask_to_polys(mask, x0: float, y1: float, res: float,
                  min_area: float, hole_area: float, simplify: float):
    """A binary north-up grid back to geometry in world units."""
    import cv2
    cnts, h = cv2.findContours(mask.astype(np.uint8), cv2.RETR_CCOMP, cv2.CHAIN_APPROX_SIMPLE)
    if h is None:
        return Polygon()

    def world(c):
        return [(x0 + float(p[0][0]) * res, y1 - float(p[0][1]) * res) for p in c]

    out = []
    for i, c in enumerate(cnts):
        if h[0][i][3] != -1 or len(c) < 3 or cv2.contourArea(c) * res * res < min_area:
            continue
        holes = [world(cnts[j]) for j in range(len(cnts))
                 if h[0][j][3] == i and len(cnts[j]) >= 3
                 and cv2.contourArea(cnts[j]) * res * res > hole_area]
        out.append(Polygon(world(c), holes).buffer(0).simplify(simplify))
    return unary_union(out) if out else Polygon()


# ---------------------------------------------------------------------- footprints

def footprints(path, number_field: str = "PROP_NUM", name_field: str = "PROP_NAME") -> dict:
    """UH's mapped building footprints by building number.

    One number can be mapped as several polygons (a wing and its annex); they are
    unioned, so a number always means one building.
    """
    doc = jload(path)
    if doc is None:
        raise FileNotFoundError(f"no footprints at {path}; run campus-rover fetch-layers")
    feats = doc["features"] if isinstance(doc, dict) else doc
    groups: dict[str, list] = {}
    names: dict[str, str] = {}
    for f in feats:
        props = f.get("properties") or f.get("attributes") or {}
        num = props.get(number_field)
        if num in (None, ""):
            continue
        num = str(num).strip()
        try:
            g = shape(f["geometry"]).buffer(0)
        except Exception:
            continue
        if g.is_empty:
            continue
        groups.setdefault(num, []).append(g)
        names.setdefault(num, str(props.get(name_field) or ""))
    out = {}
    for num, gs in groups.items():
        g = unary_union(gs).buffer(0)
        if g.is_empty:
            continue
        out[num] = dict(geom=g, name=names.get(num, ""), parts=len(gs))
    return out


def indoor_points(layers, footprints: dict) -> dict[str, list]:
    """UH's surveyed elevators and ground-floor restrooms by building: `(kind, x, y)`.

    They are what settles which way round a plan goes (`place.settle`).
    """
    layers = Path(layers)
    out: dict[str, list] = {}

    def features(name):
        doc = jload(layers / f"{name}.geojson") or {}
        for f in doc.get("features", []):
            xy = (f.get("geometry") or {}).get("coordinates")
            if xy and (f.get("geometry") or {}).get("type") == "Point":
                yield f.get("properties") or {}, float(xy[0]), float(xy[1])

    for props, x, y in features("elevators"):
        out.setdefault(str(props.get("BLDG_NO_") or "").strip(), []).append(("ELEV", x, y))
    for props, x, y in features("restrooms_ground"):
        kind = str(props.get("GENDER") or "").upper()
        if kind not in ("WOMEN", "MEN"):
            continue
        for num, entry in footprints.items():
            if entry["geom"].buffer(1.0).contains(Point(x, y)):
                out.setdefault(num, []).append((kind, x, y))
    return out


def door_points(path, number_field: str = "PROP_NUM") -> dict:
    """Mapped exterior door points by building number, with the door's facing.

    UH publishes 19 of these (the automatic, accessible entrances) and no general
    door layer, and the Space Inventory sheets draw no door swings. So these are
    every door the data supports, and a building without one gets no door bay.
    """
    doc = jload(path)
    if doc is None:
        return {}
    feats = doc["features"] if isinstance(doc, dict) else doc
    out: dict[str, list] = {}
    for f in feats:
        props = f.get("properties") or f.get("attributes") or {}
        if str(props.get("STATUS", "Active")).lower() not in ("active", "", "none"):
            continue
        if str(props.get("EXTERIOR", "Y")).upper() not in ("Y", "YES", "TRUE", ""):
            continue
        geom = f.get("geometry") or {}
        xy = geom.get("coordinates")
        if geom.get("type") != "Point" or not xy:
            continue
        num = str(props.get(number_field) or "").strip()
        angle = props.get("ANGLE")
        out.setdefault(num, []).append(dict(
            x=float(xy[0]), y=float(xy[1]),
            angle=float(angle) if angle not in (None, "") else None,
            kind=str(props.get("TYPE") or props.get("AUTO_TYPE") or "automatic"),
            ref=str(props.get("DOOR_NUM") or props.get("NAME") or ""),
        ))
    return out


# --------------------------------------------------------------------------- ortho

class Ortho:
    """Tiled aerial imagery, read from the site cache. North up, one CRS, one resolution."""

    def __init__(self, folder) -> None:
        self.folder = Path(folder)
        self.index = jload(self.folder / "index.json")
        self._cache: dict = {}

    @property
    def ok(self) -> bool:
        return bool(self.index)

    def crop(self, x0: float, y0: float, x1: float, y1: float):
        """BGR image covering a bbox at the imagery's own resolution, or None."""
        import cv2
        i = self.index
        if not i:
            return None
        res, tile = i["res"], i["tile"]
        span = tile * res
        w = int(round((x1 - x0) / res))
        h = int(round((y1 - y0) / res))
        if w <= 0 or h <= 0:
            return None
        out = np.zeros((h, w, 3), np.uint8)
        for tx in range(i["nx"]):
            for ty in range(i["ny"]):
                bx0 = i["x0"] + tx * span
                by1 = i["y1"] - ty * span
                if bx0 > x1 or bx0 + span < x0 or by1 < y0 or by1 - span > y1:
                    continue
                key = (tx, ty)
                if key not in self._cache:
                    p = self.folder / f"t_{tx}_{ty}.jpg"
                    self._cache[key] = cv2.imread(str(p)) if p.exists() else None
                t = self._cache[key]
                if t is None:
                    continue
                ox = int(round((bx0 - x0) / res))
                oy = int(round((y1 - by1) / res))
                sx, sy = max(0, -ox), max(0, -oy)
                dx, dy = max(0, ox), max(0, oy)
                cw = min(t.shape[1] - sx, w - dx)
                ch = min(t.shape[0] - sy, h - dy)
                if cw > 0 and ch > 0:
                    out[dy:dy + ch, dx:dx + cw] = t[sy:sy + ch, sx:sx + cw]
        return out
