"""Columns and doors, read off a floor plan's own vector drawing.

`sheets.py` turns a page into masks, which is enough for the outline of a floor and for
its corridors, but a mask at 0.3 ft a pixel cannot say "this is a column" or "this door is
1.8 m wide and opens here". The PDF can: a column is a filled square and a door is a leaf
with the arc it swings through. Reading them means the frame of a building stands where
UH drew it, instead of being spaced out evenly along a wall.

What comes out is a layout fitted from UH's drawing, so it is written to the site's cache
and never committed (see "Data sourcing rule" in CLAUDE.md).

Two steps, both pure geometry so they can be tested without a PDF:

- `find_columns` keeps filled, near-square rectangles of a column's size
- `find_doors` keeps a leaf line whose end is the centre of a run of short segments at the
  leaf's own length: a hinge and its swing. The door is the straight line from the hinge
  to the far end of the arc, which is the opening in the wall.
"""

from __future__ import annotations

import math

import numpy as np

COLUMN_FT = (1.4, 4.0)            # a building column, side to side
LEAF_FT = (2.0, 4.6)              # one leaf of a door
ARC_MIN_DEG = 55.0                # how much of a quarter turn has to be drawn


def find_columns(rects, size=COLUMN_FT, square: float = 0.2) -> list[tuple]:
    """`(x, y, w, h)` of each filled rectangle that is the size and shape of a column."""
    out: list[tuple] = []
    for x0, y0, x1, y1 in rects:
        w, h = abs(x1 - x0), abs(y1 - y0)
        if not (size[0] <= min(w, h) and max(w, h) <= size[1]):
            continue
        if abs(w - h) > square * max(w, h):
            continue
        cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
        if any(math.hypot(cx - o[0], cy - o[1]) < size[0] / 2 for o in out):
            continue                                    # the same column drawn twice
        out.append((cx, cy, w, h))
    return out


def find_doors(segments, leaf=LEAF_FT) -> list[tuple]:
    """Each door as `(hinge, far end of the swing, tip of the open leaf)`, six numbers.

    Hinge to far end is the opening in the wall; the tip says which side it opens to.
    """
    seg = np.asarray(segments, dtype=float).reshape(-1, 4)
    if not len(seg):
        return []
    length = np.hypot(seg[:, 2] - seg[:, 0], seg[:, 3] - seg[:, 1])
    short = seg[(length > 0.05) & (length < 1.6)]
    if not len(short):
        return []
    mid = (short[:, :2] + short[:, 2:]) / 2
    out: list[tuple] = []
    for s in seg[(length >= leaf[0]) & (length <= leaf[1])]:
        r = math.hypot(s[2] - s[0], s[3] - s[1])
        for hinge, tip in ((s[:2], s[2:]), (s[2:], s[:2])):
            near = short[np.abs(np.hypot(*(mid - hinge).T) - r) < 0.12 * r]
            if len(near) < 3:
                continue
            on = near[(np.abs(np.hypot(*(near[:, :2] - hinge).T) - r) < 0.05 * r)
                      & (np.abs(np.hypot(*(near[:, 2:] - hinge).T) - r) < 0.05 * r)]
            if len(on) < 3:
                continue
            # walk the arc outward from the leaf's tip, on whichever side it was drawn
            ends = np.vstack([on[:, :2], on[:, 2:]]) - hinge
            base = math.atan2(tip[1] - hinge[1], tip[0] - hinge[0])
            turn = np.degrees((np.arctan2(ends[:, 1], ends[:, 0]) - base + math.pi)
                              % (2 * math.pi) - math.pi)
            best = None
            for side in (1.0, -1.0):
                reach = np.sort(turn[(turn * side > -4) & (turn * side < 100)] * side)
                if len(reach) < 4 or reach[0] > 8 or np.diff(reach).max() > 35:
                    continue
                if reach[-1] >= ARC_MIN_DEG and (best is None or reach[-1] > best[0]):
                    best = (float(reach[-1]), side)
            if best is None:
                continue
            a = base + math.radians(best[0]) * best[1]
            far = (hinge[0] + r * math.cos(a), hinge[1] + r * math.sin(a))
            centre = ((hinge[0] + far[0]) / 2, (hinge[1] + far[1]) / 2)
            if any(math.dist(centre, ((d[0] + d[2]) / 2, (d[1] + d[3]) / 2)) < 0.6 * leaf[0]
                   for d in out):
                continue
            out.append((float(hinge[0]), float(hinge[1]), float(far[0]), float(far[1]),
                        float(tip[0]), float(tip[1])))
    return out


def page_shapes(page, ft_per_pt: float, viewport) -> tuple[list, list]:
    """`(rects, segments)` of one page in plan feet, y up, inside the drawing frame."""
    import pymupdf

    m = page.rotation_matrix
    x0, y0, x1, y1 = viewport
    rects, segments = [], []

    def ft(p):
        q = pymupdf.Point(p) * m
        return (q.x * ft_per_pt, -q.y * ft_per_pt) if x0 <= q.x <= x1 and y0 <= q.y <= y1 \
            else None

    for d in page.get_drawings():
        filled = "f" in (d.get("type") or "")
        for it in d["items"]:
            if it[0] == "re" and filled:
                a, b = ft(it[1].tl), ft(it[1].br)
                if a and b:
                    rects.append((*a, *b))
            elif it[0] == "l":
                a, b = ft(it[1]), ft(it[2])
                if a and b:
                    segments.append((*a, *b))
            elif it[0] == "c":                    # a swing drawn as a true curve
                p = [np.array([q.x, q.y]) for q in it[1:5]]
                t = np.linspace(0, 1, 7)[:, None]
                pts = ((1 - t) ** 3 * p[0] + 3 * (1 - t) ** 2 * t * p[1]
                       + 3 * (1 - t) * t ** 2 * p[2] + t ** 3 * p[3])
                run = [ft(tuple(q)) for q in pts]
                segments += [(*a, *b) for a, b in zip(run[:-1], run[1:], strict=True)
                             if a and b]
    return rects, segments


def page_labels(page, ft_per_pt: float, viewport) -> list[tuple]:
    """The box round each room label, in plan feet. Text knocks a hole in the fill under it."""
    import pymupdf

    m = page.rotation_matrix
    x0, y0, x1, y1 = viewport
    out = []
    for b in page.get_text("blocks"):
        r = pymupdf.Rect(b[:4]) * m
        if x0 <= r.x0 and r.x1 <= x1 and y0 <= r.y0 and r.y1 <= y1:
            out.append((r.x0 * ft_per_pt, -r.y1 * ft_per_pt,
                        r.x1 * ft_per_pt, -r.y0 * ft_per_pt))
    return out


def read(pdf_path, out_dir) -> dict:
    """Every level's columns, doors and label boxes in world metres. Writes `marks.json`."""
    from pathlib import Path

    import pymupdf
    from shapely import affinity
    from shapely.geometry import LineString, Point, box

    from .data import jload, jsave
    from .place import transform

    out_dir = Path(out_dir)
    pages = {p["page"]: p for p in jload(out_dir / "pages.json")["pages"]}
    viewport = jload(out_dir / "pages.json")["viewport"]
    stacked = jload(out_dir / "levels.json")
    g = jload(out_dir / "georef.json")
    pose = [g["theta_deg"], g["tx"], g["ty"], g["scale_m_per_ft"]]
    loose = g.get("group_place") or {}
    doc = pymupdf.open(str(pdf_path))
    out: dict[str, dict] = {}
    for part, levels in stacked["groups"].items():
        for level, page in levels.items():
            shift = stacked["page_shift"][str(page)]
            extra = loose.get(part, {}).get("shift_ft", (0.0, 0.0))
            nudge = g.get("level_shift_m", {}).get(level, (0.0, 0.0))
            rects, segments = page_shapes(doc[page], pages[page]["ftpt"], viewport)

            def world(geom, _s=shift, _e=extra, _n=nudge):
                geom = affinity.translate(geom, _s[0] + _e[0], _s[1] + _e[1])
                return affinity.translate(transform(geom, *pose), *_n)

            here = out.setdefault(level, dict(columns=[], doors=[], labels=[]))
            k = g["scale_m_per_ft"]
            for x, y, w, h in find_columns(rects):
                p = world(Point(x, y))
                if all(math.dist((p.x, p.y), c[:2]) > 0.5 for c in here["columns"]):
                    here["columns"].append([p.x, p.y, w * k, h * k])
            for d in find_doors(segments):
                a, b, c = world(LineString([d[:2], d[2:4], d[4:]])).coords
                mid = ((a[0] + b[0]) / 2, (a[1] + b[1]) / 2)
                if all(math.dist(mid, ((o[0] + o[2]) / 2, (o[1] + o[3]) / 2)) > 0.4
                       for o in here["doors"]):
                    here["doors"].append([*a, *b, *c])
            for b in page_labels(doc[page], pages[page]["ftpt"], viewport):
                here["labels"].append([list(p) for p in world(box(*b)).exterior.coords[:4]])
    jsave(out, out_dir / "marks.json")
    return out
