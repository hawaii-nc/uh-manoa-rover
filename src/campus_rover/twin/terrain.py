"""The campus-wide lidar grid the twin georeferences against.

`fetch-world-data` rasterises only the route corridor, because that is all build-world
needs: 869 x 674 m, which holds 153 of the 259 campus footprints. The twin places every
building, so it needs a grid over the whole footprint extent. This builds that grid once
from the tiles already in `cache/lidar/` and caches it next to the rest of the twin's
work, so the long rasterise happens on the first build-twin and never again.

The grid is the same `Rasters` product the corridor uses, at the same resolution, from
the same NOAA 2023 tiles, so a building measured here and a building measured by
build-world agree.
"""

from __future__ import annotations

from pathlib import Path

from ..lidar import rasterize_tiles

PAD_M = 60.0          # ring outside the footprints, so `grade` has ground to read
RES_M = 0.5


def tiles(root: Path) -> list[Path]:
    return sorted((root / "cache" / "lidar").glob("*.laz"))


def extent(ws, pad: float = PAD_M) -> tuple[float, float, float, float]:
    """The campus bounding box: every footprint, padded."""
    from shapely.ops import unary_union

    x0, y0, x1, y1 = unary_union([v["geom"] for v in ws.footprints().values()]).bounds
    return (x0 - pad, y0 - pad, x1 + pad, y1 + pad)


def missing(ws, box=None) -> list[str]:
    """Footprint ids with no lidar tile over them, so a caller can say which and why."""
    import laspy

    box = box or extent(ws)
    spans = []
    for path in tiles(ws.root):                 # pragma: no cover - network/data
        with laspy.open(str(path)) as reader:
            h = reader.header
            spans.append((h.mins[0], h.mins[1], h.maxs[0], h.maxs[1]))
    out = []
    for key, v in ws.footprints().items():
        a, b, c, d = v["geom"].bounds
        if not any(a < s[2] and c > s[0] and b < s[3] and d > s[1] for s in spans):
            out.append(key)
    return sorted(out)


def campus_rasters(ws, res: float = RES_M, progress=None) -> Path:
    """Build (or reuse) the campus-wide grid, and return its path."""
    path = ws.out / "lidar_campus.npz"
    if path.exists():
        return path
    found = tiles(ws.root)
    if not found:
        raise RuntimeError(
            f"NO_LIDAR: no tiles in {ws.root / 'cache' / 'lidar'}. "
            f"Run `campus-rover fetch-world-data --site {ws.root.name}` first.")
    box = extent(ws)
    if progress:
        progress(f"rasterising {len(found)} tiles over "
                 f"{box[2] - box[0]:.0f} x {box[3] - box[1]:.0f} m at {res} m")
    rasters = rasterize_tiles(found, box, res, progress=progress)   # pragma: no cover - data
    path.parent.mkdir(parents=True, exist_ok=True)
    rasters.save(path)
    return path
