"""Planted rows a photograph shows and the tree survey records as a single plant.

UH's survey maps the bed as a planter polygon and, for a hedge or a screen of palms, one plant
in it. The row itself is only in the photographs. `plantings.yaml` says which bed (by a point
in it), which species, how tall and how far apart, and cites the photograph; the bed's own
surveyed outline says where the row runs. Spacing and height are read off the photograph by
eye, so the plants are marked `size_from: photo` in `world.json`."""

from __future__ import annotations

import math
from pathlib import Path

NEEDED = ("species", "bed", "height_m", "crown_radius_m", "spacing_m", "sources")


def load_plantings(path: Path) -> list[dict]:
    import yaml

    rows = (yaml.safe_load(path.read_text(encoding="utf-8")) or {}).get("rows") or []
    for row in rows:
        missing = [k for k in NEEDED if not row.get(k)]
        if missing:
            raise ValueError(f"{path.name}: a row is missing {', '.join(missing)}")
    return rows


def row_positions(row: dict, beds: list) -> list[tuple[float, float, int]]:
    """(x, y, seed) down the middle of the surveyed bed that holds `row["bed"]`.

    Nothing comes back when no mapped bed is there: a row without its bed would be a guess
    about where the plants stand, which is the one thing the survey does say. `skip` leaves
    out stretches the photograph shows open, as (from, to) in metres along the bed."""
    from shapely.geometry import Point

    at = Point(*row["bed"])
    parts = [p for g in beds for p in getattr(g, "geoms", [g]) if p.geom_type == "Polygon"]
    bed = next((p for p in parts if p.buffer(0.5).covers(at)), None)
    if bed is None:
        return []
    corners = list(bed.minimum_rotated_rectangle.exterior.coords)[:4]
    sides = [(math.dist(corners[i], corners[(i + 1) % 4]), i) for i in range(4)]
    length, i = max(sides)
    a, b = corners[i], corners[(i + 1) % 4]
    c, d = corners[(i + 3) % 4], corners[(i + 2) % 4]
    start = ((a[0] + c[0]) / 2, (a[1] + c[1]) / 2)
    end = ((b[0] + d[0]) / 2, (b[1] + d[1]) / 2)
    if start > end:                                  # always west to east, so `skip` means it
        start, end = end, start
    n = int(length // float(row["spacing_m"]))
    out = []
    for k in range(n):
        s = (k + 0.5) * length / n
        if any(lo <= s <= hi for lo, hi in row.get("skip") or []):
            continue
        t = s / length
        x, y = start[0] + (end[0] - start[0]) * t, start[1] + (end[1] - start[1]) * t
        if bed.buffer(0.3).covers(Point(x, y)):
            out.append((x, y, 9001 + k * 17))
    return out
