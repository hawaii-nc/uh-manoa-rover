"""Stage 1: a UH Planning Space Inventory PDF to per-page masks in plan feet.

Each page of the PDF is one level of one part of one building. For every page this
writes three masks at a fixed feet-per-pixel:

- `plate`   anything drawn at all: the outline of the floor
- `line`    dark line work: walls, stairs, columns, the things that repeat floor to floor
- `non`     the light grey `NON` fill: corridors, lobbies, shafts, open areas

and reads the drawing scale, the level code, the part letter and the sheet's match line.

Two things about these PDFs that cost a lot of time once: most of them carry /Rotate 90,
so rendered pixels come out upright but `get_drawings` and `get_text` coordinates do not
(everything is mapped through `page.rotation_matrix`); and some templates put the
department area table or the colour legend inside the drawing frame, so those are blanked
before the masks are taken, or the table's own lines end up read as walls.
"""

from __future__ import annotations

import math
import re

import numpy as np

from .data import jsave

VIEWPORT = (0, 60, 945, 545)      # the drawing frame on the 1224 x 792 pt sheet
RES_FT = 0.3                      # feet per mask pixel
_SCALE = re.compile(r'(\d+(?:/\d+)?)"\s*=\s*(\d+)\'\s*-\s*(\d+)"')


def scale_ft_per_pt(text: str) -> list[float]:
    """Feet per point, from scale notes like `3/64" = 1'-0"`."""
    out = set()
    for frac, feet, inches in _SCALE.findall(text):
        num, den = (frac.split("/") + ["1"])[:2]
        out.add(round((int(feet) + int(inches) / 12) / (int(num) / int(den)) / 72.0, 6))
    return sorted(out)


def page_label(number: str, index: int, text: str) -> tuple[str, int | None, bool, str]:
    """`(label, level, is_mezzanine, part)` for one page.

    Sheets are titled `<number>-<code>`, where the code is the level (000 basement,
    100..1300), an optional part letter (E/W, N/S, A-D, T) and M for a mezzanine.
    """
    m = re.search(re.escape(number) + r"\s*-\s*([^\n]+)", text)
    label = m.group(1).strip() if m else None
    if label is None:
        alt = re.search(r"\n((?:Basement|Ground|Penthouse|Roof|Mezzanine|\d{3,4})"
                        r"[^\n]{0,30}Level[^\n]{0,20})\n", text)
        label = alt.group(1).strip() if alt else ("Summary" if index == 0 else f"P{index}")
    label = label.replace(" Level", "").strip()
    m = re.match(r"^(BAS|\d{3,4})(M?)([A-Z]*)$", label)
    if not m:
        return label, None, False, ""
    level = -1 if m.group(1) == "BAS" else int(m.group(1)) // 100
    return label, level, bool(m.group(2)), m.group(3)


def north_angle(page):
    """The sheet's north arrow, as degrees clockwise from sheet-up.

    A real north arrow is a full circle about 18-30 pt across with a crosshair through
    its centre and a filled chevron on the north side. All three are required: a
    detector that takes any filled wedge near an arc reads door swings as north.
    """
    import pymupdf

    drawings = page.get_drawings()
    arcs = [d for d in drawings
            if any(it[0] == "c" for it in d["items"])
            and 6 < max(d["rect"].width, d["rect"].height) < 34]
    lines = []
    for d in drawings:
        for it in d["items"]:
            if it[0] == "l":
                lines.append((it[1], it[2]))
    fills = [d for d in drawings
             if d.get("fill") == (0.0, 0.0, 0.0)
             and 4 < max(d["rect"].width, d["rect"].height) < 34]
    matrix = page.rotation_matrix
    cands = []
    for f in fills:
        rr = f["rect"]
        pad = max(rr.width, rr.height) * 0.7
        near = [a for a in arcs
                if a["rect"].intersects(pymupdf.Rect(rr.x0 - pad, rr.y0 - pad,
                                                     rr.x1 + pad, rr.y1 + pad))]
        if not near:
            continue
        x0 = min(a["rect"].x0 for a in near)
        x1 = max(a["rect"].x1 for a in near)
        y0 = min(a["rect"].y0 for a in near)
        y1 = max(a["rect"].y1 for a in near)
        w, h = x1 - x0, y1 - y0
        if not (16 < w < 32 and 16 < h < 32 and 0.85 < w / h < 1.18):
            continue                                        # not a full circle
        centre = ((x0 + x1) / 2, (y0 + y1) / 2)
        radius = w / 2

        def through(a, b, c=centre, r=radius):
            length = math.hypot(b.x - a.x, b.y - a.y)
            if length < 1.2 * r:
                return False
            d = abs((b.y - a.y) * c[0] - (b.x - a.x) * c[1]
                    + b.x * a.y - b.y * a.x) / length
            return d < 1.2

        if not any(through(a, b) for a, b in lines):
            continue                                        # no crosshair
        tip = ((rr.x0 + rr.x1) / 2, (rr.y0 + rr.y1) / 2)
        cp = pymupdf.Point(*centre) * matrix
        tp = pymupdf.Point(*tip) * matrix
        vx, vy = tp.x - cp.x, tp.y - cp.y
        if math.hypot(vx, vy) < 1.5:
            continue
        angle = math.degrees(math.atan2(vx, -vy)) % 360
        outside = not (VIEWPORT[0] <= cp.x <= VIEWPORT[2]
                       and VIEWPORT[1] <= cp.y <= VIEWPORT[3])
        cands.append((outside, radius, angle, (cp.x, cp.y)))
    if not cands:
        return None
    cands.sort(key=lambda t: (t[0], t[1]), reverse=True)
    _, radius, angle, centre = cands[0]
    return angle, radius, centre


def match_line(page):
    """The thick dashed match line where a sheet is cut, as `(axis, at_pt, lo, hi)`.

    Two sheets of the same building join along this line. It is drawn at 3.6 pt,
    heavier than any wall, which is what makes it findable.
    """
    import pymupdf

    matrix = page.rotation_matrix
    vertical, horizontal = [], []
    for d in page.get_drawings():
        r = pymupdf.Rect(d["rect"]) * matrix
        if abs((d.get("width") or 0) - 3.6) < 0.01 and r.x0 < VIEWPORT[2]:
            if r.width < 1:
                vertical.append(r)
            elif r.height < 1:
                horizontal.append(r)
    if len(vertical) >= 3:
        return ("V", float(np.median([r.x0 for r in vertical])),
                float(min(r.y0 for r in vertical)), float(max(r.y1 for r in vertical)))
    if len(horizontal) >= 3:
        return ("H", float(np.median([r.y0 for r in horizontal])),
                float(min(r.x0 for r in horizontal)), float(max(r.x1 for r in horizontal)))
    return None


def annotation_boxes(page) -> list[tuple[float, float, float, float]]:
    """Boxes of things that are not the plan but can land inside the drawing frame:
    the department area table and the organisation colour legend."""
    import pymupdf

    matrix = page.rotation_matrix
    blocks = []
    for b in page.get_text("blocks"):
        if b[4].strip():
            r = pymupdf.Rect(b[:4]) * matrix
            blocks.append((r.x0, r.y0, r.x1, r.y1, b[4]))
    rects = []
    for d in page.get_drawings():
        for it in d["items"]:
            if it[0] == "re":
                rects.append(pymupdf.Rect(it[1]) * matrix)
        if d["rect"].width * d["rect"].height < 0.3 * 1224 * 792:
            rects.append(pymupdf.Rect(d["rect"]) * matrix)

    def enclosing(cx, cy, maxw=420, maxh=300):
        near = [r for r in rects
                if r.x0 - 1 <= cx <= r.x1 + 1 and r.y0 - 1 <= cy <= r.y1 + 1
                and 20 < r.width < maxw and r.height < maxh]
        return max(near, key=lambda r: r.width * r.height) if near else None

    out = []
    for b in blocks:
        text = b[4]
        if "PLN Space Inventory" in text:
            tail = [g for g in blocks
                    if "Grand total" in g[4] and g[1] > b[1] - 2 and abs(g[0] - b[0]) < 260]
            y1 = (min(tail, key=lambda g: g[1])[3] if tail else b[3] + 120) + 6
            col = [g for g in blocks
                   if b[1] - 4 <= g[1] <= y1 and g[0] < b[2] + 260 and g[2] > b[0] - 260]
            out.append((min(g[0] for g in col + [b]) - 6, b[1] - 8,
                        max(g[2] for g in col + [b]) + 6, y1))
            r = enclosing((b[0] + b[2]) / 2, (b[1] + b[3]) / 2)
            if r:
                out.append((r.x0 - 3, r.y0 - 3, r.x1 + 3, y1))
        if "Org Occupancy" in text:
            y = b[3]
            entries = []
            for g in sorted(blocks, key=lambda g: g[1]):
                if g is not b and g[1] >= y - 1 and g[1] - y < 22 and abs(g[0] - b[0]) < 45:
                    entries.append(g)
                    y = g[3]
            out.append((b[0] - 30, b[1] - 6,
                        max([g[2] for g in entries] + [b[2]]) + 8,
                        max([g[3] for g in entries] + [b[3]]) + 6))
    return out


def render(page, ft_per_pt: float):
    """Rasterise the drawing frame so one pixel is `RES_FT` feet.

    Returns `(plate, line, non)` masks. The page is rendered no coarser than about
    100 dpi and then area-averaged down, so hairlines survive the downsample.
    """
    import cv2
    import pymupdf

    px_per_pt = ft_per_pt / RES_FT
    zoom = max(px_per_pt, 1.4)
    pix = page.get_pixmap(matrix=pymupdf.Matrix(zoom, zoom),
                          clip=pymupdf.Rect(*VIEWPORT), alpha=False)
    im = np.frombuffer(pix.samples, np.uint8).reshape(pix.h, pix.w, 3).copy()
    for (a, b, c, d) in annotation_boxes(page):
        x0 = int(max(0, (a - VIEWPORT[0]) * zoom))
        x1 = int(min(im.shape[1], (c - VIEWPORT[0]) * zoom))
        y0 = int(max(0, (b - VIEWPORT[1]) * zoom))
        y1 = int(min(im.shape[0], (d - VIEWPORT[1]) * zoom))
        if x1 > x0 and y1 > y0:
            im[y0:y1, x0:x1] = 255
    w = int(round((VIEWPORT[2] - VIEWPORT[0]) * px_per_pt))
    h = int(round((VIEWPORT[3] - VIEWPORT[1]) * px_per_pt))
    plate = (im < 245).any(2).astype(np.uint8)
    line = (im < 110).all(2).astype(np.uint8)
    non = (np.abs(im.astype(int) - 230).max(2) <= 8).astype(np.uint8)

    def down(mask, keep):
        small = cv2.resize(mask.astype(np.float32), (w, h), interpolation=cv2.INTER_AREA)
        return (small > keep).astype(np.uint8)

    return down(plate, 0.3), down(line, 0.08), down(non, 0.5)


def parse(number: str, pdf_path, out_dir, cfg=None) -> dict:
    """Read every usable page of one building's PDF into masks and metadata."""
    import pymupdf

    doc = pymupdf.open(str(pdf_path))
    meta, arrays, scales = [], {}, []
    for i, page in enumerate(doc):
        text = page.get_text()
        label, level, mezz, part = page_label(number, i, text)
        found = scale_ft_per_pt(text)
        if found:
            scales.append(found[0])
        meta.append(dict(page=i, label=label, level=level, mezz=mezz, part=part,
                         ftpt=found[0] if len(found) == 1 else (found or None), ml=None))
    default_ftpt = max(set(scales), key=scales.count) if scales else None
    scale_unknown = default_ftpt is None
    if scale_unknown:
        default_ftpt = 0.25            # a placeholder; stage 3 fits the scale instead

    for m in meta:
        if m["level"] is None or m["page"] == 0:
            continue
        if not isinstance(m["ftpt"], float):
            m["ftpt"], m["ftpt_src"] = default_ftpt, "building default"
        if m["ftpt"] is None:
            m["skip"] = "no scale"
            continue
        page = doc[m["page"]]
        plate, line, non = render(page, m["ftpt"])
        arrays[f"p{m['page']}_plate"] = plate
        arrays[f"p{m['page']}_line"] = line
        arrays[f"p{m['page']}_non"] = non
        m["ml"] = match_line(page) if m["part"] else None

    angles = [a[0] for a in (north_angle(doc[m["page"]]) for m in meta
                             if m["level"] is not None and m["page"] > 0) if a]
    north = None
    if angles:      # the angle most of the sheets agree on, within 5 degrees
        north = max(angles, key=lambda a: sum(
            1 for b in angles if abs(((a - b) + 180) % 360 - 180) < 5))

    out_dir = _ensure(out_dir)
    np.savez_compressed(out_dir / "pages.npz", **arrays)
    info = dict(number=number, res_ft=RES_FT, viewport=list(VIEWPORT),
                default_ftpt=default_ftpt, scale_unknown=scale_unknown,
                north_deg=north, pages=meta)
    jsave(info, out_dir / "pages.json")
    return info


def _ensure(path):
    from pathlib import Path
    p = Path(path)
    p.mkdir(parents=True, exist_ok=True)
    return p
