"""Stage 2: the sheets of one building assembled into a single plan frame, in feet.

A building is drawn as one sheet per level, and a big building is cut into parts (E/W,
N/S, A-D) with one sheet each. So the sheets have to be stacked two ways:

- floors of the same part line up by cross-correlating their *line work*. Walls, stairs,
  columns and shafts repeat floor to floor, which is what makes the correlation sharp;
  the top peaks are then re-ranked by how well the whole drawn area overlaps, because a
  building with a repeating bay can correlate well one bay out.
- parts join along the thick dashed match line both sheets draw. Where only one sheet
  draws it, or there is none, the part is left `unplaced` and stage 3 slides it into the
  footprint instead.

Output: one plate and one NON region per level, in plan feet with y up.
"""

from __future__ import annotations

import numpy as np
from shapely import wkt
from shapely.ops import unary_union

from .data import jload, jsave, mask_to_polys, polys


def _item(meta: dict, arrays, page_meta: dict) -> dict:
    """One page's masks plus the plan-foot position of its top-left pixel."""
    ft = page_meta["ftpt"]
    vp = meta["viewport"]
    p = page_meta["page"]
    return dict(plate=arrays[f"p{p}_plate"], line=arrays[f"p{p}_line"],
                non=arrays[f"p{p}_non"], ox=vp[0] * ft, oy=-vp[1] * ft,
                res=meta["res_ft"], m=page_meta)


def xcorr_shift(a_line, b_line, max_px: int, a_plate, b_plate):
    """The integer shift `(dy, dx)` that best lays B's line work over A's.

    Correlation finds candidates; drawn-area overlap picks between them. Returns the
    shift and a confidence dict, so a weak match can be flagged rather than trusted.
    """
    import cv2

    h = max(a_line.shape[0], b_line.shape[0]) + 2 * max_px
    w = max(a_line.shape[1], b_line.shape[1]) + 2 * max_px

    def pad(x):
        out = np.zeros((h, w), np.float32)
        out[max_px:max_px + x.shape[0], max_px:max_px + x.shape[1]] = x
        return out

    a = cv2.GaussianBlur(pad(a_line.astype(np.float32)), (0, 0), 1.2)
    b = cv2.GaussianBlur(pad(b_line.astype(np.float32)), (0, 0), 1.2)
    a -= a.mean()
    b -= b.mean()
    corr = np.fft.fftshift(np.fft.irfft2(np.fft.rfft2(a) * np.conj(np.fft.rfft2(b)), s=(h, w)))
    cy, cx = h // 2, w // 2
    win = corr[cy - max_px:cy + max_px + 1, cx - max_px:cx + max_px + 1].copy()
    pa, pb = pad(a_plate.astype(np.float32)), pad(b_plate.astype(np.float32))
    cands = []
    for _ in range(6):
        r, c = np.unravel_index(np.argmax(win), win.shape)
        peak = win[r, c]
        dy, dx = r - max_px, c - max_px
        shifted = np.roll(np.roll(pb, dy, 0), dx, 1)
        overlap = (pa * shifted).sum() / max(1.0, min(pa.sum(), shifted.sum()))
        cands.append((peak, overlap, dy, dx))
        win[max(0, r - 8):r + 9, max(0, c - 8):c + 9] = -np.inf
    vmax = max(c[0] for c in cands) or 1.0
    def rank(t):
        return 0.5 * t[0] / vmax + 0.5 * t[1]

    best = max(cands, key=rank)
    second = sorted(cands, key=lambda t: -rank(t))[1]
    conf = dict(overlap=float(best[1]), corr_rel=float(best[0] / vmax),
                margin=float(rank(best) - rank(second)))
    return int(best[2]), int(best[3]), conf


def match_line_offset(a: dict, b: dict) -> tuple[float, float]:
    """The plan-foot offset to add to B so its match line lands on A's.

    Across the line the offset is exact: both sheets say where the cut is. Along it,
    the sheets are searched against each other for wall continuity, because the cut
    says nothing about how far along the other half starts.
    """
    ml_a, ml_b = a["m"]["ml"], b["m"]["ml"]
    ft_a, ft_b = a["m"]["ftpt"], b["m"]["ftpt"]
    res = a["res"]
    span = int(30 / res)

    def content_side(item, at_ft, axis):
        """Which side of the cut this sheet draws on."""
        if axis == "V":
            c = int((at_ft - item["ox"]) / item["res"])
            return -1 if item["plate"][:, :c].sum() > item["plate"][:, c:].sum() else 1
        r = int((item["oy"] - at_ft) / item["res"])
        return -1 if item["plate"][:r].sum() > item["plate"][r:].sum() else 1

    def profile(item, at_ft, side, axis):
        band = int(6 / item["res"])
        if axis == "V":
            c = int((at_ft - item["ox"]) / item["res"])
            strip = item["line"][:, max(0, c - band):c] if side < 0 else item["line"][:, c:c + band]
            return strip.sum(1).astype(np.float32)
        r = int((item["oy"] - at_ft) / item["res"])
        strip = item["line"][max(0, r - band):r, :] if side < 0 else item["line"][r:r + band, :]
        return strip.sum(0).astype(np.float32)

    if ml_a[0] == "V":
        dx = ml_a[1] * ft_a - ml_b[1] * ft_b
        at_a, at_b = ml_a[1] * ft_a, ml_b[1] * ft_b
        pa = profile(a, at_a, content_side(a, at_a, "V"), "V")
        pb = profile(b, at_b, content_side(b, at_b, "V"), "V")
        start = (-ml_a[2] * ft_a) - (-ml_b[2] * ft_b)
        best, best_v = start, -1.0
        for k in range(-span, span + 1):
            dy = start + k * res
            roll = int(round((a["oy"] - (b["oy"] + dy)) / res))
            n = min(len(pa), len(pb))
            v = float((pa[:n] * np.roll(pb, roll)[:n]).sum()) - 0.002 * abs(k)
            if v > best_v:
                best_v, best = v, dy
        return dx, best

    dy = -ml_a[1] * ft_a - (-ml_b[1] * ft_b)
    at_a, at_b = -ml_a[1] * ft_a, -ml_b[1] * ft_b
    pa = profile(a, at_a, content_side(a, at_a, "H"), "H")
    pb = profile(b, at_b, content_side(b, at_b, "H"), "H")
    start = ml_a[2] * ft_a - ml_b[2] * ft_b
    best, best_v = start, -1.0
    for k in range(-span, span + 1):
        dx = start + k * res
        roll = int(round(((b["ox"] + dx) - a["ox"]) / res))
        n = min(len(pa), len(pb))
        v = float((pa[:n] * np.roll(pb, roll)[:n]).sum()) - 0.002 * abs(k)
        if v > best_v:
            best_v, best = v, dx
    return best, dy


def _paste(dst_line, dst_plate, item, dy_px: int, dx_px: int):
    """Copy an item's masks into another grid at a pixel offset, clipped."""
    h = min(item["line"].shape[0], dst_line.shape[0] - max(0, dy_px))
    w = min(item["line"].shape[1], dst_line.shape[1] - max(0, dx_px))
    if h <= 0 or w <= 0:
        return False
    r0, c0 = max(0, dy_px), max(0, dx_px)
    dst_line[r0:r0 + h, c0:c0 + w] = item["line"][:h, :w]
    dst_plate[r0:r0 + h, c0:c0 + w] = item["plate"][:h, :w]
    return True


def register(number: str, out_dir, cfg: dict) -> dict:
    """Stack one building's sheets. Reads stage 1's output, writes `levels.json`."""
    from pathlib import Path

    import cv2

    out_dir = Path(out_dir)
    meta = jload(out_dir / "pages.json")
    arrays = np.load(out_dir / "pages.npz")
    plans_cfg = cfg["plans"]
    pages = [m for m in meta["pages"]
             if m["level"] is not None and m["page"] > 0 and not m.get("skip")
             and (plans_cfg.get("use_mezzanine") or not m["mezz"])
             and m["label"] not in plans_cfg.get("skip_labels", [])]
    if not pages:
        raise RuntimeError("NO_SHEETS: the PDF has no usable floor sheet")
    items = {m["page"]: _item(meta, arrays, m) for m in pages}
    groups: dict[str, dict] = {}
    for m in pages:
        groups.setdefault(m["part"], {})[m["level"]] = m["page"]

    # ---- floors within one part
    frames: dict[str, dict] = {}
    report: dict[str, dict] = {}
    for part, levels in groups.items():
        ref = max(levels.values(), key=lambda p: items[p]["plate"].sum())
        R = items[ref]
        offs = {ref: (0.0, 0.0)}
        for level, page in levels.items():
            if page == ref:
                continue
            it = items[page]
            max_px = int(plans_cfg["max_level_shift_ft"] / R["res"])
            dy_px = int(round((R["oy"] - it["oy"]) / R["res"]))
            dx_px = int(round((it["ox"] - R["ox"]) / R["res"]))
            b_line = np.zeros_like(R["line"])
            b_plate = np.zeros_like(R["plate"])
            if not _paste(b_line, b_plate, it, dy_px, dx_px):
                offs[page] = (0.0, 0.0)
                continue
            dy, dx, conf = xcorr_shift(R["line"], b_line, max_px, R["plate"], b_plate)
            offs[page] = (R["ox"] + (dx_px + dx) * R["res"] - it["ox"],
                          R["oy"] - (dy_px + dy) * R["res"] - it["oy"])
            report[f"{part}:{level}"] = conf
        frames[part] = offs

    # ---- parts joined at their match lines
    order = sorted(groups, key=lambda g: -sum(int(items[p]["plate"].sum())
                                              for p in groups[g].values()))
    shift = {order[0]: (0.0, 0.0)}
    unplaced: list[str] = []
    for part in order[1:]:
        joined = False
        for done in list(shift):
            shared = [L for L in groups[part]
                      if L in groups[done]
                      and items[groups[part][L]]["m"]["ml"]
                      and items[groups[done][L]]["m"]["ml"]]
            if not shared:
                continue
            level = shared[0]
            pa, pb = groups[done][level], groups[part][level]
            dx, dy = match_line_offset(items[pa], items[pb])
            oa, ob = frames[done][pa], frames[part][pb]
            shift[part] = (shift[done][0] + oa[0] + dx - ob[0],
                           shift[done][1] + oa[1] + dy - ob[1])
            joined = True
            break
        if not joined:
            manual = plans_cfg.get("group_offsets_ft", {})
            if part in manual:
                shift[part] = tuple(manual[part])
            else:
                unplaced.append(part)
                shift[part] = (0.0, 0.0)

    # ---- a part with no match line: try it against everything already placed
    def composite(level):
        placed = [(items[groups[g][level]], frames[g][groups[g][level]], shift[g])
                  for g in shift if g not in unplaced and level in groups[g]]
        if not placed:
            return None
        res = placed[0][0]["res"]
        x0 = min(it["ox"] + o[0] + s[0] for it, o, s in placed)
        y1 = max(it["oy"] + o[1] + s[1] for it, o, s in placed)
        x1 = max(it["ox"] + o[0] + s[0] + it["line"].shape[1] * res for it, o, s in placed)
        y0 = min(it["oy"] + o[1] + s[1] - it["line"].shape[0] * res for it, o, s in placed)
        h = int((y1 - y0) / res) + 2
        w = int((x1 - x0) / res) + 2
        line = np.zeros((h, w), np.uint8)
        plate = np.zeros((h, w), np.uint8)
        for it, o, s in placed:
            r0 = int(round((y1 - (it["oy"] + o[1] + s[1])) / res))
            c0 = int(round((it["ox"] + o[0] + s[0] - x0) / res))
            ih, iw = it["line"].shape
            line[r0:r0 + ih, c0:c0 + iw] |= it["line"][:h - r0, :w - c0]
            plate[r0:r0 + ih, c0:c0 + iw] |= it["plate"][:h - r0, :w - c0]
        return dict(line=line, plate=plate, ox=x0, oy=y1, res=res)

    need = plans_cfg.get("composite_min_overlap", 0.8)
    for part in list(unplaced):
        placed_levels = sorted({L for g in shift if g not in unplaced for L in groups[g]})
        if not placed_levels:
            break
        page = max(groups[part].values(), key=lambda p: int(items[p]["plate"].sum()))
        it = items[page]
        own = it["m"]["level"]
        level = own if own in placed_levels else min(placed_levels,
                                                    key=lambda x: (abs(x - own), -x))
        C = composite(level)
        if C is None:
            continue
        f = 3

        def shrink(a, f=f):
            small = cv2.resize(a.astype(np.float32),
                               (max(1, a.shape[1] // f), max(1, a.shape[0] // f)),
                               interpolation=cv2.INTER_AREA)
            return small > 0.15

        dy, dx, _ = xcorr_shift(shrink(C["line"]), shrink(it["line"]),
                                max(shrink(C["line"]).shape + shrink(it["line"]).shape),
                                shrink(C["plate"]), shrink(it["plate"]))
        b_line = np.zeros_like(C["line"])
        b_plate = np.zeros_like(C["plate"])
        if not _paste(b_line, b_plate, it, dy * f, dx * f):
            continue
        dy2, dx2, conf = xcorr_shift(C["line"], b_line, 12, C["plate"], b_plate)
        # an upper sheet may sit over any lower floor, so compare against all of them
        every = np.zeros_like(C["plate"])
        for other in placed_levels:
            C2 = composite(other)
            r1 = int(round((C["oy"] - C2["oy"]) / C["res"]))
            c1 = int(round((C2["ox"] - C["ox"]) / C["res"]))
            h2, w2 = C2["plate"].shape
            rs = slice(max(0, r1), min(every.shape[0], r1 + h2))
            cs = slice(max(0, c1), min(every.shape[1], c1 + w2))
            if rs.stop > rs.start and cs.stop > cs.start:
                every[rs, cs] |= C2["plate"][rs.start - r1:rs.stop - r1,
                                             cs.start - c1:cs.stop - c1]
        cover = float((every.astype(bool) & b_plate.astype(bool)).sum()
                      / max(1, int(b_plate.astype(bool).sum())))
        conf["overlap_all"] = cover
        if max(conf["overlap"], cover) >= need:
            place = (C["ox"] + (dx * f + dx2) * C["res"] - it["ox"],
                     C["oy"] - (dy * f + dy2) * C["res"] - it["oy"])
            shift[part] = (place[0] - frames[part][page][0],
                           place[1] - frames[part][page][1])
            unplaced.remove(part)
            report[f"{part}:composite@{level}"] = conf
        else:
            report[f"{part}:composite_failed@{level}"] = conf

    # ---- geometry per level, in plan feet
    close_k = cv2.getStructuringElement(cv2.MORPH_RECT, (5, 5))
    open_k = cv2.getStructuringElement(cv2.MORPH_RECT, (7, 7))
    gathered: dict[str, dict] = {}
    for part, levels in groups.items():
        for level, page in levels.items():
            it = items[page]
            o, s = frames[part][page], shift[part]
            ox, oy = it["ox"] + o[0] + s[0], it["oy"] + o[1] + s[1]
            solid = cv2.morphologyEx(cv2.morphologyEx(it["plate"] * 255, cv2.MORPH_CLOSE, close_k),
                                     cv2.MORPH_OPEN, open_k) > 0
            plate = mask_to_polys(solid, ox, oy, it["res"], plans_cfg["min_part_sf"], 60, 0.6)
            non = mask_to_polys(cv2.morphologyEx(it["non"] * 255, cv2.MORPH_OPEN, close_k) > 0,
                               ox, oy, it["res"], 40, 60, 0.6)
            e = gathered.setdefault(str(level), dict(plate=[], non=[], parts=[]))
            e["plate"].append(plate)
            e["non"].append(non)
            e["parts"].append(part)

    levels_out: dict[str, dict] = {}
    for level, e in gathered.items():
        whole = unary_union([p for p in e["plate"] if not p.is_empty]).buffer(0)
        biggest = max([p.area for p in polys(whole)] or [0])
        floor = max(plans_cfg["min_part_sf"], 0.02 * biggest)
        whole = unary_union([p for p in polys(whole) if p.area > floor])
        # One sheet per (part, level), so each part appears once at this level.
        by_part = {part: unary_union([q for q in polys(geom) if q.area > floor]).wkt
                   for part, geom in zip(e["parts"], e["plate"], strict=True)}
        # The NON fill is kept per part as well as whole: stage 3 slides an unjoined
        # part into the footprint on its own, and the corridors drawn on that sheet have
        # to travel with it, or the open gallery is cut out of the wrong place.
        by_non = {part: unary_union([q for q in polys(geom)]).wkt
                  for part, geom in zip(e["parts"], e["non"], strict=True)}
        levels_out[level] = dict(
            plate_wkt=whole.wkt,
            non_wkt=unary_union([n for n in e["non"] if not n.is_empty]).buffer(0).wkt,
            parts=by_part, non_parts=by_non, part_names=e["parts"],
            area_sf=round(whole.area))

    # ---- parts that joined on top of each other rather than beside each other
    # The parts of one level are different sheets of the same floor, so they tile: they
    # meet along the match line and barely overlap. When `match_line_offset` reads the
    # wrong line it returns a near-zero offset instead of failing, and the part lands on
    # the one before it -- six wings of a building stacked in the same place, which no
    # later stage can tell from a genuinely small building. Any part that covers the ones
    # already kept by more than `max_part_overlap` of its own area is handed to the
    # unplaced list, where `place._place_loose` slides it into the footprint area nothing
    # else covers. That is the fallback already written for a part with no match line.
    for part, over in stacked_parts(order, groups, levels_out, unplaced,
                                    plans_cfg.get("max_part_overlap", 0.35),
                                    with_scores=True):
        unplaced.append(part)
        # the same shape every other entry has: `pipeline` reads `overlap` off it,
        # and a part that landed on its neighbour is a weak registration by any
        # reading, so it is right that this flags the building for review
        report[f"{part}:stacked"] = dict(overlap=round(1.0 - over, 3),
                                         stacked_over=round(over, 3))

    result = dict(levels=levels_out,
                  groups={g: {str(k): v for k, v in lv.items()} for g, lv in groups.items()},
                  group_shift={k: list(v) for k, v in shift.items()},
                  # each page's own move into the shared frame, in plan feet: what
                  # `marks.py` needs to put a column where the walls were put
                  page_shift={str(p): [o[0] + shift[g][0], o[1] + shift[g][1]]
                              for g, offs in frames.items() for p, o in offs.items()},
                  unplaced_groups=unplaced, registration=report)
    jsave(result, out_dir / "levels.json")
    return result


def stacked_parts(order, groups, levels_out, unplaced, limit: float = 0.35,
                  with_scores: bool = False):
    """Sheet parts that joined on top of the ones before them, not beside them.

    The parts of one level are different sheets of the same floor, so they tile: they
    meet along the match line and barely overlap. When `match_line_offset` reads the
    wrong line it returns a near-zero offset rather than failing, and the part lands on
    the one before it -- six wings of a building stacked in one place, which no later
    stage can tell from a genuinely small building. A part covering the ones already
    kept by more than `limit` of its own area is handed back here, for the caller to
    put on the unplaced list: `place._place_loose` then slides it into the footprint
    area nothing else covers, which is the fallback already written for a part with no
    match line. The first part in `order` is the frame the rest join to, so it is never
    the one blamed.
    """
    kept: dict[str, object] = {}
    out = []
    for part in order:
        if part in unplaced:
            continue
        mine = unary_union([wkt.loads(levels_out[str(L)]["parts"][part])
                            for L in groups[part]
                            if str(L) in levels_out
                            and part in levels_out[str(L)]["parts"]])
        if mine.is_empty:
            continue
        others = [g for L, g in kept.items() if L in groups[part]]
        if others:
            over = unary_union(others).intersection(mine).area / max(mine.area, 1e-9)
            if over > limit:
                out.append((part, over) if with_scores else part)
                continue
        for L in groups[part]:
            kept[L] = unary_union([kept[L], mine]) if L in kept else mine
    return out
