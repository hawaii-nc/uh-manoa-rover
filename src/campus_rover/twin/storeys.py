"""Stage 4: floor elevations and roof heights, measured from the lidar.

The plans say where the floors are in plan but nothing usable about height: the
isometric on page 1 compresses it badly (Holmes reads 59 ft there against a measured
20.4 m). So height comes from the lidar alone.

Grade is the median ground in a ring outside the footprint, not under it, because the
ground under a building is interpolated. For each floor, the region where that floor is
the *top* floor gets its roof from the median surface over that region; the region is
eroded first, so a 1 m overhang sliver does not read the neighbouring roof's edge.
Floor-to-floor then falls out of roof height divided by floor count, taken as an
area-weighted median across the floors that have a measurable roof.
"""

from __future__ import annotations

import numpy as np
from shapely.geometry import Polygon
from shapely.ops import unary_union

from .data import jsave, polys

FLAT_ROOF_M2, ROUGH_M = 60.0, 3.5     # a roof's reading that a floor may not stand above: wide
                                      # enough, and not the crown of a tree

def heights(number: str, out_dir, cfg: dict, grids, footprint, levels: dict) -> dict:
    """Measure one building's floor stack. `levels` are world-placed plates, level >= 1."""
    hcfg = cfg["heights"]
    grade, low, high = grids.grade(footprint)
    order = sorted(levels, key=int)
    regions: dict[str, dict] = {}

    for i, level in enumerate(order):
        above = unary_union([levels[m] for m in order[i + 1:]]) if i + 1 < len(order) else None
        region = levels[level] if above is None else levels[level].difference(above.buffer(0.5))
        region = region.buffer(-1.5)        # needs about 3 m of width to be measurable
        if not region.is_empty:
            # Parts too small to measure are dropped, not kept as a fallback: a sliver where
            # one floor oversails the next by a few centimetres reads the roof of the tall
            # part beside it and would be built as a tall blade of wall.
            keep = [q for q in polys(region) if q.area >= hcfg.get("min_region_m2", 25)]
            region = unary_union(keep) if keep else Polygon()
        v = grids.values(region, "dsm") if region.area > 4 else np.array([])
        regions[level] = dict(
            area=float(region.area), n=int(len(v)),
            roof=float(np.median(v) - grade) if len(v) >= 8 else None,
            spread=float(np.percentile(v, 75) - np.percentile(v, 25)) if len(v) >= 8 else None,
        )

    # floor-to-floor: area-weighted median of roof height over floor count
    given = hcfg.get("floor_z")
    if given and len(given) != len(order):
        raise ValueError(f"{number}: heights.floor_z has {len(given)} levels, "
                         f"the plan {len(order)} ({', '.join(order)})")
    under = 1 - int(order[0]) if order and int(order[0]) < 1 else 0      # a drawn basement
    est = [(regions[L]["roof"] / (int(L) + under), regions[L]["area"]) for L in order
           if regions[L]["roof"] and regions[L]["roof"] > 2 and int(L) + under > 0]
    if est:
        vals = np.array([e[0] for e in est])
        w = np.array([e[1] for e in est])
        o = np.argsort(vals)
        cw = np.cumsum(w[o]) / w.sum()
        ff = float(vals[o][min(np.searchsorted(cw, 0.5), len(vals) - 1)])
    else:
        ff = 4.0
    ff = float(np.clip(ff, hcfg["min_ff_m"], hcfg["max_ff_m"]))

    ratio = hcfg.get("floor_ratio")
    n = len(order)
    if ratio:
        # scale the given ratios so the stack under the largest measured roof matches it
        measured = [L for L in order if regions[L]["roof"]]
        main = max(measured, key=lambda L: regions[L]["area"]) if measured else None
        k = int(main) if main else n
        r = (list(ratio) + [ratio[-1]] * 20)[:max(n, k) + 1]
        scale = regions[main]["roof"] / sum(r[:k]) if main and sum(r[:k]) else ff / np.mean(r)
        storey = [x * scale for x in r]
    else:
        storey = [ff] * (n + 1)

    if not given:
        _under_the_roof(order, storey, regions)
    floor_z: dict[str, float] = {}
    acc = 0.0
    for i, level in enumerate(order):
        floor_z[level] = acc
        acc += storey[i]
    if given:
        roofs = [regions[L]["roof"] for L in order if regions[L]["roof"]]
        floor_z = {L: float(z) for L, z in zip(order, given, strict=True)}
        ends = [*given, max(max(roofs, default=0.0), given[-1] + hcfg["min_ff_m"])]
        storey = [b - a for a, b in zip(ends[:-1], ends[1:], strict=True)] + [ff]
        ff = float(max(storey[:-1]))
    for i, level in enumerate(order):
        nominal = floor_z[level] + storey[i]
        measured = regions[level]["roof"]
        regions[level]["nominal_top"] = nominal
        # A level that is not the top one is roofed where the floor above starts, so a measured
        # value far over that is the neighbouring tall part's roof bleeding in, not this roof.
        ceiling = None if i == len(order) - 1 else nominal + storey[i + 1]
        usable = (measured is not None and measured > floor_z[level] + 1.5
                  and (ceiling is None or measured <= ceiling))
        regions[level]["roof_used"] = measured if usable else nominal
        if measured is not None and not usable:
            regions[level]["roof_rejected"] = measured

    out = dict(grade=grade, ground_low=low, ground_high=high, floor_to_floor_m=ff,
               floor_heights_m=storey[:n], floor_z=floor_z, regions=regions)
    jsave(out, out_dir / "heights.json")
    return out


def _under_the_roof(order: list, storey: list, regions: dict) -> None:
    """Press the storeys together where they stand through a roof the lidar has measured flat.

    A mezzanine in a tall shed is a level of its own on the plan, and stacked on the shed's
    height it came out as a second storey on its roof (Campus Services, twice as tall as it is).
    A dormitory's storeys are lower than `min_ff_m`, thirteen times over."""
    for i, level in enumerate(order):
        r = regions[level]
        floor = sum(storey[:i])
        if i == 0 or not r["roof"] or r["area"] < FLAT_ROOF_M2 or r["spread"] > ROUGH_M \
                or r["roof"] <= 2.0 or r["roof"] > floor + 1.5:
            continue
        share = r["roof"] / (floor + storey[i])
        for k in range(i + 1):
            storey[k] *= share


def massing_steps(number: str, cfg: dict, grids, footprint) -> list[tuple]:
    """Stepped massing from the lidar alone, for a building with no usable plan.

    Roof heights inside the footprint are histogrammed into 1 m bins; bins holding at
    least 6% of the roof area become levels, merged when within 1.5 m. Still right in
    footprint and height, just without the floor-by-floor shape.
    """
    import cv2

    from .data import mask_to_polys, raster_poly

    grade, _, _ = grids.grade(footprint)
    x0, y0, x1, y1 = footprint.bounds
    r0, c0 = int((grids.y1 - y1) / grids.res), int((x0 - grids.x0) / grids.res)
    rows = int((y1 - y0) / grids.res) + 1
    cols = int((x1 - x0) / grids.res) + 1
    patch = grids.dsm[max(0, r0):r0 + rows, max(0, c0):c0 + cols] - grade
    if patch.size == 0:
        raise RuntimeError("NO_STRUCTURE: the footprint is outside the lidar")
    inside = raster_poly(footprint, x0, y1, grids.res, patch.shape).astype(bool)
    patch = np.where(inside, np.nan_to_num(patch, nan=0.0), 0).astype(np.float32)
    if patch.size > 25:
        patch = cv2.medianBlur(patch, 5)
    tall = patch[inside & (patch > 1.5)]
    if len(tall) < max(10, 0.10 * inside.sum()):
        raise RuntimeError("NO_STRUCTURE: lidar sees no raised structure here "
                           "(a field, court or plaza)")

    hist, edges = np.histogram(tall, bins=np.arange(0, tall.max() + 2, 1.0))
    peaks = [float((edges[i] + edges[i + 1]) / 2) for i in range(len(hist))
             if hist[i] >= 0.06 * len(tall)]
    steps: list[float] = []
    for p in sorted(peaks):
        if steps and p - steps[-1] < 1.5:
            steps[-1] = (steps[-1] + p) / 2
        else:
            steps.append(p)
    if not steps:
        steps = [float(np.median(tall))]

    label = np.argmin(np.abs(patch[..., None] - np.array(steps)[None, None, :]), axis=2)
    out = []
    for k, h in enumerate(steps):
        m = cv2.morphologyEx((inside & (label == k)).astype(np.uint8),
                             cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))
        g = mask_to_polys(m, x0, y1, grids.res, 6, 4, 0.5).intersection(footprint.buffer(0.2))
        if not g.is_empty:
            out.append((g, grade + h))
    if not out:
        raise RuntimeError("NO_STRUCTURE: no roof region survived cleaning")
    return out
