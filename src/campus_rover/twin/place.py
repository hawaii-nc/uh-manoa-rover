"""Stage 3: the stacked plan georeferenced onto the mapped footprint and the lidar.

The plan is in feet with an arbitrary origin; the world is in site-CRS metres. Finding
the transform is a fit, not a calculation, so it is done in the order that each piece of
evidence deserves to be trusted:

1. the drawing scale is taken from the sheet's own scale note, not fitted, unless the
   sheet has no scale note at all
2. rotation starts from the sheet's north arrow and stays within a window of it, with a
   small penalty per degree away. A symmetric building fits almost as well at several
   angles, and without the arrow the fit happily lands 90 degrees out
3. translation and any remaining rotation maximise overlap with UH's mapped footprint
4. where several angles tie, the lidar breaks the tie: the plan's floor-count surface
   should correlate with measured height
5. finally the whole thing snaps up to 4 m onto the lidar's own idea of where the
   building is, because a mapped footprint can be a few metres out and the lidar cannot

Output: `georef.json`, one rotation, translation and scale per building.
"""

from __future__ import annotations

import math
from pathlib import Path

import numpy as np
from scipy.optimize import minimize
from shapely import affinity, wkt
from shapely.geometry import Polygon
from shapely.ops import unary_union

from .data import FT, jload, jsave, polys, raster_poly

LOW_STOREY_M = 2.8          # no floor of UH's is lower; only used to rule a place out
KEY_SLACK_FT = 45.0         # how far a sheet may sit from where its key plan boxes it


def transform(geom, theta_deg: float, tx: float, ty: float, scale: float = FT):
    """Plan feet to world metres: scale about the origin, rotate, then translate."""
    g = affinity.scale(geom, scale, scale, origin=(0, 0))
    g = affinity.rotate(g, theta_deg, origin=(0, 0))
    return affinity.translate(g, tx, ty)


def outline(geom):
    """The outer boundary only: courtyards should not be scored as a miss."""
    return unary_union([Polygon(p.exterior) for p in polys(geom)])


def iou(a, b) -> float:
    union = a.union(b).area
    return a.intersection(b).area / union if union else 0.0


def footprint_axis(geom) -> float | None:
    """The dominant edge direction of UH's mapped footprint, folded to 0-90 degrees.

    A building's plan is drawn square to its sheet, so the angle that puts the plan on
    the world is the one that squares it to the building -- and the mapped footprint is
    surveyed, in-world geometry that says what that angle is, give or take the right
    angle nobody can tell from the outline alone. Length-weighted, so one short jog does
    not outvote a 60 m elevation. None when the outline has no edge over a metre.
    """
    bins: dict[float, float] = {}
    for p in polys(outline(geom)):
        coords = list(p.exterior.coords)
        for a, b in zip(coords[:-1], coords[1:], strict=True):
            L = math.hypot(b[0] - a[0], b[1] - a[1])
            if L < 1.0:
                continue
            ang = round((math.degrees(math.atan2(b[1] - a[1], b[0] - a[0])) % 90.0) * 2) / 2
            bins[ang] = bins.get(ang, 0.0) + L
    return max(bins.items(), key=lambda kv: kv[1])[0] if bins else None


def is_aligned(theta: float, aligned, tol: float = 4.0) -> bool:
    """Whether an angle squares the plan to the mapped footprint, to within `tol`."""
    return any(abs(((theta - a) + 180) % 360 - 180) <= tol for a in aligned)


def prefer_arrow(cands, prior: float, aligned: tuple, pen: float, tie: float):
    """Re-score candidate poses by how far each one turns from the sheet's north arrow.

    Prefer angles near the arrow; a symmetric plan fits at several. An angle that squares
    the plan to the mapped footprint pays no penalty *for being square*: the footprint is
    surveyed and the arrow is a mark read off a drawing, so the arrow does not get to
    outvote the surveyed shape.

    But squaring to the footprint picks an *axis*, and an axis has four quarter-turns on
    it. The footprint cannot tell them apart -- a building's outline and the same outline
    turned 180 degrees overlap almost exactly -- and the arrow can. So an aligned angle
    pays only for being a worse quarter-turn than the best one available, which leaves the
    best quarter-turn paying nothing and still beating any unsquared angle. A half-turn puts
    every window, wing and door on the wrong side of the building while the outline still
    matches, so nothing downstream complains.

    Measured over all 259 of UH's buildings, this turns six plans and changes no statuses:
    five now face their own north arrow and none was turned away from it (Lower Campus
    Parking 176.0 deg out to 5.1, the Law Library 174.5 to 5.5, Pamoa A 179.7 to 4.5,
    St. John Plant Science 177.0 to 3.0, the Hamilton Library addition 89.0 to 4.0, and
    Varsity H 150.0 to 34.0). Mean deviation from the arrow falls from 51.3 to 45.0 degrees
    and the count more than 90 degrees out from 36 to 31, while mean footprint overlap and
    mean agreement with the measured roof both hold to within 0.0003.

    The quarter-turn penalty is capped at `tie`, so the arrow only decides between poses
    the overlap itself calls a tie. Where the surveyed shape really does prefer one
    quarter-turn -- the PE complex loses 0.03 of overlap and 0.09 of lidar agreement when
    it is turned to face its arrow -- the shape still wins.

    The adjusted score is carried out of here, so the lidar tie-break downstream cannot
    quietly hand the building back to a half-turn the arrow ruled out. Each entry comes back
    as `(adjusted, pose, raw)`: the adjusted score orders the poses, and the raw overlap is
    kept beside it because the caller sets its tie window from the shape alone. Were the
    window set from the adjusted score, the arrow could push a rival out of the tie set and
    take the lidar's vote away before it was cast, which is more than a tie-break.
    """
    def off(theta: float) -> float:
        return abs(((theta - prior) + 180) % 360 - 180)

    floor = min((off(a) for a in aligned), default=0.0)

    def penalty(theta: float) -> float:
        if not is_aligned(theta, aligned):
            return pen * off(theta)
        return min(pen * max(off(theta) - floor, 0.0), tie)

    return sorted(((raw - penalty(pose[0]), pose, raw) for raw, pose in cands),
                  key=lambda t: -t[0])


def fit(plan, footprint, step: float = 2, fit_scale: bool = False,
        prior: float | None = None, window: float = 35,
        aligned: tuple = ()) -> list[tuple[float, list]]:
    """Candidate poses, best overlap first. A coarse angle sweep, then Nelder-Mead.

    `aligned` are angles the mapped footprint itself points at (see `footprint_axis`).
    They are swept whatever the north arrow says and are not held to its window: the
    footprint is surveyed in-world geometry, the arrow is a mark read off a drawing,
    and where the two disagree the overlap the search is maximising decides it.
    """
    P = outline(plan).simplify(0.5)
    F = outline(footprint)
    centre = F.centroid
    angles = (np.arange(0, 360, step) if prior is None
              else np.arange(prior - window, prior + window + 0.01, step / 2))
    near = [t for a in aligned for t in np.arange(a - 2.0, a + 2.01, step / 2)]
    angles = np.concatenate([angles, np.array(near)]) if near else angles
    coarse = []
    for theta in angles:
        placed = transform(P, theta, 0, 0)
        start = (theta, centre.x - placed.centroid.x, centre.y - placed.centroid.y)
        coarse.append((iou(transform(P, *start), F), start))
    coarse.sort(key=lambda r: -r[0])
    # the best eight starts, plus the best start at each footprint-aligned angle, so a
    # pose that squares the plan to the footprint always gets refined even when its
    # centroid-aligned score does not make the top eight on its own
    starts = [st for _, st in coarse[:8]]
    for a in aligned:
        best = max((r for r in coarse if is_aligned(r[1][0], (a,), 2.01)),
                   key=lambda r: r[0], default=None)
        if best is not None and all(best[1][0] != st[0] for st in starts):
            starts.append(best[1])

    refined = []
    for start in starts:
        x0 = list(start) + ([FT] if fit_scale else [])

        def cost(p):
            return -iou(transform(P, *p[:3], p[3] if fit_scale else FT), F)

        r = minimize(cost, x0, method="Nelder-Mead",
                     options=dict(xatol=0.02, fatol=1e-5, maxiter=600))
        pose = [float(v) for v in r.x]
        score = -r.fun
        if prior is not None and abs(((pose[0] - prior) + 180) % 360 - 180) > window:
            # the optimiser walked out of the allowed window: hold the angle, move only
            def cost_xy(q, theta=x0[0], s=x0[3] if fit_scale else FT):
                return -iou(transform(P, theta, q[0], q[1], s), F)

            r2 = minimize(cost_xy, x0[1:3], method="Nelder-Mead",
                          options=dict(xatol=0.02, fatol=1e-5))
            theta = x0[0]
            pose = [theta, float(r2.x[0]), float(r2.x[1])] + ([x0[3]] if fit_scale else [])
            score = -r2.fun
        refined.append((score, pose))

    kept: list[tuple[float, list]] = []
    for score, pose in sorted(refined, key=lambda t: -t[0]):
        if (prior is not None and abs(((pose[0] - prior) + 180) % 360 - 180) > window
                and not is_aligned(pose[0], aligned)):
            continue
        if all(abs(((pose[0] - other[0]) + 180) % 360 - 180) > 4 for _, other in kept):
            kept.append((score, pose))
    return kept


def lidar_score(levels: dict, pose, grids, footprint) -> float:
    """How well the plan's floor count tracks measured height inside the footprint.

    Where the plan says five floors the lidar should be high; where it says one, low.
    A correlation, so it does not care about the floor-to-floor height.
    """
    x0, y0, x1, y1 = footprint.buffer(5).bounds
    shape = (int((y1 - y0) / grids.res) + 1, int((x1 - x0) / grids.res) + 1)
    count = np.zeros(shape, np.float32)
    for level, geom in levels.items():
        if int(level) < 1:
            continue
        count += raster_poly(transform(geom, *pose), x0, y1, grids.res, shape)
    r0, c0 = int((grids.y1 - y1) / grids.res), int((x0 - grids.x0) / grids.res)
    if r0 < 0 or c0 < 0:
        return 0.0
    height = grids.ndsm[r0:r0 + shape[0], c0:c0 + shape[1]]
    if height.shape != shape:
        return 0.0
    inside = raster_poly(footprint, x0, y1, grids.res, shape).astype(bool)
    if inside.sum() < 20:
        return 0.0
    a, b = count[inside], height[inside]
    if b.std() < 1e-6:
        return 0.0
    if a.std() < 1e-6:
        # Every cell inside the footprint carries the same number of floors, so there is no
        # stacking for the height to correlate with and the lidar has nothing to say about
        # which way round the plan goes. It abstains, and the sheet's north arrow decides.
        #
        # It is tempting to give it a vote anyway by comparing the plan's own outline with
        # the cells where the lidar found a building standing. That was tried and measured
        # over all 259 of UH's buildings: the branch fires on 14 of them and separates the
        # candidate poses on *none*, because a flat floor count means the plan covers every
        # cell inside the footprint, so the comparison comes out the same whichever way the
        # plan is turned. Worse, it is an overlap (0.4 to 1.0 here) handed to one candidate
        # while its rivals are scored by a correlation, and on Krauss Annex 7 that
        # mismatched scale turned the building half round and cost 0.066 of agreement with
        # the measured roof. A vote that cannot tell the poses apart is not a vote.
        return 0.0
    return float(np.corrcoef(a, b)[0, 1])


ANCHOR_KINDS = {"ELEV": "ELEV", "WOMEN": "WOMEN", "MEN": "MEN"}
ANCHOR_CLEAR_M = 3.0          # how much nearer one pose must put them to settle the matter


def anchor_miss(anchors, labels, pose) -> float | None:
    """Mean distance from UH's surveyed indoor points to the same thing on the placed plan.

    `anchors` are `(kind, x, y)` in the world, `labels` `(kind, x, y)` in plan feet. None
    when no surveyed point has a label to be matched with.
    """
    theta, tx, ty = pose[:3]
    k = pose[3] if len(pose) > 3 else FT
    c, s = math.cos(math.radians(theta)), math.sin(math.radians(theta))
    placed: dict[str, list] = {}
    for kind, x, y in labels:
        placed.setdefault(kind, []).append((k * (c * x - s * y) + tx, k * (s * x + c * y) + ty))
    miss = [min(math.dist((x, y), q) for q in placed[kind])
            for kind, x, y in anchors if kind in placed]
    return float(np.mean(miss)) if miss else None


def settle(cands, misses, votes, arrow: bool):
    """Pick the pose: `cands` as `(adjusted, pose, raw)`, with one miss and one lidar vote each.

    Three witnesses, best first. UH's surveyed elevators and restrooms: put the right way
    round, a plan has them about 2 m from their surveyed points; the wrong way, 5 to 150 m.
    Then the sheet's north arrow. Then, where a sheet has no arrow, how well the floor count
    follows the lidar's heights.

    The lidar used to be asked before the arrow. On the 66 buildings with a surveyed point to
    check against, it had overruled the arrow by a half-turn on four (Lower Campus Parking,
    the Art Building, Sakamaki Hall and Crawford Hall) and was wrong on all four.
    """
    known = [(m, i) for i, m in enumerate(misses) if m is not None]
    if len(known) > 1:
        known.sort()
        if known[1][0] - known[0][0] >= ANCHOR_CLEAR_M:
            return known[0][1]
    if arrow or len(cands) == 1:
        return max(range(len(cands)), key=lambda i: cands[i][0])
    return max(range(len(cands)), key=lambda i: cands[i][0] + votes[i])


def georef(number: str, out_dir, cfg: dict, grids, footprint, anchors=()) -> dict:
    """Fit one building's plan onto the world. Writes `georef.json`.

    `anchors`: UH's surveyed elevators and ground-floor restrooms in this building.
    """
    out_dir = Path(out_dir)
    stacked = jload(out_dir / "levels.json")
    pages = jload(out_dir / "pages.json")
    gcfg = cfg["georef"]

    levels = {L: wkt.loads(v["plate_wkt"]) for L, v in stacked["levels"].items()
              if not wkt.loads(v["plate_wkt"]).is_empty}
    above = {L: g for L, g in levels.items() if int(L) >= 1}
    # a basement or a roof plan nobody could join does not hold the building up
    loose = [n for n in stacked["unplaced_groups"]
             if any(int(L) >= 1 and not wkt.loads(v["parts"][n]).is_empty
                    for L, v in stacked["levels"].items() if n in (v.get("parts") or {}))]
    axis = footprint_axis(footprint) if gcfg.get("use_footprint_axis", True) else None
    aligned = tuple((axis + k * 90.0) % 360.0 for k in range(4)) if axis is not None else ()
    laid: dict[str, list] = {}
    if loose and aligned and not pages.get("scale_unknown") and not gcfg.get("fit_scale"):
        keys = {p["part"]: p["key"] for p in reversed(pages["pages"]) if p.get("key")}
        joined = [k.split(":")[0] for k in stacked.get("registration", {}) if "composite@" in k]
        found = None
        # a sheet joined by its line work alone can be a bay out: free it too if that is
        # what makes the building fill its footprint
        for free in [loose, loose + [n for n in joined if n not in loose]][:2 if joined else 1]:
            trial = puzzle({**stacked, "unplaced_groups": free}, footprint, grids,
                           gcfg.get("rotation_prior_deg", pages.get("north_deg")), aligned,
                           gcfg.get("prior_window_deg", 35), keys=keys)
            if trial and (found is None or trial[0] > found[0] + 0.05):
                found = trial
        if found and found[0] >= gcfg.get("puzzle_min_iou", 0.75):
            laid = tighten(stacked, np.load(out_dir / "pages.npz"), pages, found[2])
            loose = [n for n in loose if n not in laid]

    def placed_parts(level: str):
        v = stacked["levels"][level]
        parts = v.get("parts") or {"": v["plate_wkt"]}
        return unary_union([affinity.translate(wkt.loads(w), *laid.get(name, (0.0, 0.0)))
                            for name, w in parts.items() if name not in loose])

    fit_levels = {L: placed_parts(L) for L in (above or levels)}
    fit_geom = unary_union([g for g in fit_levels.values() if not g.is_empty])
    if fit_geom.is_empty:
        raise RuntimeError("NO_PLAN: every sheet group is unplaced")

    prior = gcfg.get("rotation_prior_deg", pages.get("north_deg"))
    fit_scale = bool(gcfg.get("fit_scale")) or bool(pages.get("scale_unknown"))
    scale_pre = 1.0
    if fit_scale:          # no scale note on the sheet: start from the area ratio
        k = math.sqrt(outline(footprint).area / max(outline(fit_geom).area, 1e-6))
        scale_pre = k / FT
        fit_geom = affinity.scale(fit_geom, scale_pre, scale_pre, origin=(0, 0))
        fit_levels = {L: affinity.scale(g, scale_pre, scale_pre, origin=(0, 0))
                      for L, g in fit_levels.items()}

    cands = fit(fit_geom, footprint, gcfg["rot_step_deg"], fit_scale, prior,
                gcfg.get("prior_window_deg", 35), aligned)
    if not cands:
        cands = fit(fit_geom, footprint, gcfg["rot_step_deg"], fit_scale,
                    aligned=aligned)
    if not cands:
        raise RuntimeError("NO_FIT: no pose put the plan on the footprint")

    if prior is not None:
        cands = prefer_arrow(cands, prior, aligned,
                             gcfg.get("prior_penalty_per_deg", 0.003), gcfg["tie_iou"])
    else:
        cands = [(raw, pose, raw) for raw, pose in cands]

    # Which poses the *surveyed shape* cannot separate. The window is on the raw overlap on
    # purpose: a north arrow is allowed to choose between poses the footprint calls a tie,
    # but it must not shift a rival out of the tie set. A surveyed elevator is better
    # evidence than a hundredth of overlap, so where there is one the set is wider.
    labels = plan_labels(stacked, pages, scale_pre if fit_scale else 1.0)
    best_raw = max(c[2] for c in cands)
    window = gcfg["tie_iou"] if not anchors else max(gcfg["tie_iou"], 0.2)
    ties = [c for c in cands if c[2] >= best_raw - window]
    misses = [anchor_miss(anchors, labels, c[1]) for c in ties]
    votes = [lidar_score(fit_levels, c[1][:3], grids, footprint) for c in ties]
    if len({m is None for m in misses}) == 1 and misses[0] is None:
        ties = [c for c in ties if c[2] >= best_raw - gcfg["tie_iou"]]
        misses, votes = misses[:len(ties)], votes[:len(ties)]
    picked = settle(ties, misses, votes, prior is not None)
    scored = [(c[0], v, c[1]) for c, v in zip(ties, votes, strict=True)]
    chosen = scored[picked]
    theta, tx, ty = chosen[2][:3]
    scale = chosen[2][3] if len(chosen[2]) > 3 else FT

    if "rotation_deg" in gcfg:        # a hand-set angle still gets its position fitted
        theta = float(gcfg["rotation_deg"])
        placed = transform(outline(fit_geom), theta, 0, 0, scale)
        c = outline(footprint).centroid
        r = minimize(lambda p: -iou(transform(outline(fit_geom), theta, p[0], p[1], scale),
                                    outline(footprint)),
                     [c.x - placed.centroid.x, c.y - placed.centroid.y], method="Nelder-Mead")
        tx, ty = float(r.x[0]), float(r.x[1])

    scale *= scale_pre
    pose = [theta, tx, ty, scale]
    if fit_scale:
        fit_geom = affinity.scale(fit_geom, 1 / scale_pre, 1 / scale_pre, origin=(0, 0))
        fit_levels = {L: affinity.scale(g, 1 / scale_pre, 1 / scale_pre, origin=(0, 0))
                      for L, g in fit_levels.items()}

    # a roof or penthouse sheet placed against the composite can be a few metres out:
    # slide it to where the lidar is tallest
    weak = {k.split(":")[0] for k in stacked.get("registration", {}) if "composite@" in k}
    level_shift: dict[str, list[float]] = {}
    for level, geom in (above if weak else {}).items():
        if not any(part in weak for part in stacked["levels"][level]["part_names"]):
            continue
        here = transform(geom, *pose)
        best = (float(np.mean(grids.values(here))) if here.area > 4 else 0.0, 0.0, 0.0)
        for dx in np.arange(-6, 6.01, 0.5):
            for dy in np.arange(-6, 6.01, 0.5):
                v = grids.values(affinity.translate(here, dx, dy))
                if len(v):
                    s = float(np.mean(v)) - 0.02 * math.hypot(dx, dy)
                    if s > best[0]:
                        best = (s, dx, dy)
        level_shift[level] = [best[1], best[2]]

    # a part with no match line: slide it into the footprint area nothing else covers
    group_place: dict[str, dict] = {n: dict(shift_ft=v, laid=True) for n, v in laid.items()}
    whole = fit_geom
    if loose:
        slid = _place_loose(stacked, loose, fit_geom, footprint, pose)
        whole = unary_union([fit_geom] + [
            affinity.translate(outline(_part_geom(stacked, name)), *gp["shift_ft"])
            for name, gp in slid.items()])
        group_place.update(slid)
        r = minimize(lambda p: -iou(transform(outline(whole), p[0], p[1], p[2], scale),
                                    outline(footprint)),
                     [theta, tx, ty], method="Nelder-Mead",
                     options=dict(xatol=0.02, fatol=1e-5))
        cand = [float(v) for v in r.x]
        # the refit is free in theta, so it can walk back out of the north-arrow window
        window = gcfg.get("prior_window_deg", 35)
        if prior is None or abs(((cand[0] - prior) + 180) % 360 - 180) <= window:
            theta, tx, ty = cand
            pose = [theta, tx, ty, scale]

    before = after = None
    reach = gcfg.get("lidar_refine_m", 4.0)
    if reach:
        snapped, before, after = _snap_to_lidar(
            outline(whole), pose, grids, reach, footprint,
            gcfg.get("snap_max_fit_loss", 0.02))
        if snapped is not None:
            theta, tx, ty = snapped
            pose = [theta, tx, ty, scale]

    # a stack somebody has checked by eye is left as it was checked
    moved = {} if gcfg.get("accept_fit") else stranded(
        stacked, pose, grids, {n: v["shift_ft"] for n, v in group_place.items()})
    for level, by in moved.items():
        shift_level(stacked, level, *by)
        stacked.setdefault("registration", {})[f"{level}:stranded"] = dict(
            overlap=1.0, moved_ft=[round(v, 1) for v in by])
    cut = [L for L in map(str, cfg["plans"].get("roof_drawn", [])) if cut_to_above(stacked, L)]
    if moved or cut:
        jsave(stacked, out_dir / "levels.json")

    # report the overlap of the pose actually written, not of the pose the sweep scored:
    # the loose-group refit and the lidar nudge both move it after `fit` has had its say
    best_iou = iou(transform(outline(whole), *pose), outline(footprint))

    result = dict(north_prior=prior, footprint_axis_deg=axis,
                  axis_aligned=is_aligned(theta, aligned),
                  theta_deg=theta, tx=tx, ty=ty, scale_m_per_ft=scale,
                  iou=best_iou, lidar_iou_before=before, lidar_iou_after=after,
                  candidates=[(round(a, 3), round(b, 3), [round(x, 2) for x in p])
                              for a, b, p in scored],
                  anchor_miss_m=misses[picked], accepted=gcfg.get("accept_fit"),
                  level_shift_m=level_shift, unplaced_groups=loose, group_place=group_place,
                  stranded_ft={k: [round(v, 1) for v in by] for k, by in moved.items()})
    jsave(result, out_dir / "georef.json")
    return result


STRANDED_M = 3.0             # a roof this much higher elsewhere is a storey the plan left behind
UPPER_SHARE = 0.6            # a floor this much smaller than the biggest has a choice of places


def stranded(stacked: dict, pose, grids, laid=None) -> dict[str, tuple[float, float]]:
    """Upper floors standing on the wrong part of the building, and the move that mends it.

    The office tower's top floors are drawn alone in the middle of their sheet, with no wall
    of the floor below to line them up by, so `stack.py` leaves them wherever the sheets
    happen to overlap. The lidar settles it: a floor belongs under a roof high enough to
    cover it. `{level: (dx, dy)}` in plan feet, only for floors whose roof as placed is a
    storey lower than one they fit under elsewhere on the same building. `laid`: what
    `group_place` already moves each part by, which `levels.json` does not hold; left out of the
    reckoning, it put the Art Building's plant room 130 m off its roof.
    """
    def plate(said):
        parts = {n: w for n, w in (said.get("parts") or {}).items() if n in (laid or {})}
        if not parts:
            return wkt.loads(said["plate_wkt"])
        return unary_union([affinity.translate(wkt.loads(w), *laid.get(n, (0.0, 0.0)))
                            for n, w in said["parts"].items()])

    plates = {int(L): plate(v) for L, v in stacked["levels"].items() if int(L) >= 1}
    # a stray scrap far from the rooms (a note, a scale) would hold the whole floor back
    plates = {n: unary_union([q for q in polys(p) if q.area > 0.2 * max(
        r.area for r in polys(p))]) for n, p in plates.items() if polys(p)}
    if len(plates) < 2:
        return {}
    big = max(p.area for p in plates.values())
    lowest = max(n for n, p in plates.items() if p.area > UPPER_SHARE * big)
    base = plates[lowest].buffer(2.0)
    x0, y0, x1, y1 = base.bounds

    def tall(geom) -> float:
        v = grids.values(transform(geom, *pose))
        return float(np.mean(v)) if len(v) else 0.0

    out: dict[str, tuple[float, float]] = {}
    last = None
    for n in sorted((n for n in plates if n > lowest), reverse=True):
        p = plates[n]
        if last and iou(p, last[0]) > 0.7:            # the same tower, one floor down
            if last[1]:
                out[str(n)] = last[1]
            continue
        a0, b0, a1, b1 = p.bounds
        seen = []
        for dx in np.arange(x0 - a0, x1 - a1 + 0.01, 3.0):
            for dy in np.arange(y0 - b0, y1 - b1 + 0.01, 3.0):
                spot = affinity.translate(p, dx, dy)
                if spot.intersection(base).area > 0.9 * p.area:
                    seen.append((tall(spot), float(dx), float(dy)))
        move = None
        if seen and max(seen)[0] > tall(p) + STRANDED_M:
            top = max(seen)[0]
            near = np.array([s[1:] for s in seen if s[0] > top - 0.3])
            move = tuple(float(v) for v in np.median(near, axis=0))
            out[str(n)] = move
        last = (p, move)
    return out


def shift_level(stacked: dict, level: str, dx: float, dy: float) -> None:
    """Move one floor of `levels.json`, with its rooms, corridors and page."""
    said = stacked["levels"][level]
    for key in ("plate_wkt", "non_wkt"):
        if key in said:
            said[key] = affinity.translate(wkt.loads(said[key]), dx, dy).wkt
    for key in ("parts", "non_parts"):
        if key in said:
            said[key] = {k: affinity.translate(wkt.loads(w), dx, dy).wkt
                         for k, w in said[key].items()}
    for pages in stacked.get("groups", {}).values():
        page = str(pages.get(level))
        if page in stacked.get("page_shift", {}):
            was = stacked["page_shift"][page]
            stacked["page_shift"][page] = [was[0] + dx, was[1] + dy]


def cut_to_above(stacked: dict, level: str) -> bool:
    """Leave of one floor only what the floor over it stands on.

    A tower's sheet draws the lower wing's roof beside the tower's own rooms, with the same
    pen: read as it stands, the wing has a storey too many. A building's config names such
    sheets (`plans: {roof_drawn: [...]}`), from a photograph that counts the storeys.
    """
    up = str(int(level) + 1)
    if level not in stacked["levels"] or up not in stacked["levels"]:
        return False
    keep = wkt.loads(stacked["levels"][up]["plate_wkt"]).buffer(1.5, join_style=2)
    said = stacked["levels"][level]
    for key in ("plate_wkt", "non_wkt"):
        if key in said:
            said[key] = wkt.loads(said[key]).buffer(0).intersection(keep).wkt
    for key in ("parts", "non_parts"):
        if key in said:
            said[key] = {k: wkt.loads(w).buffer(0).intersection(keep).wkt
                         for k, w in said[key].items()}
    return True


def _part_geom(stacked: dict, name: str):
    return unary_union([wkt.loads(v["parts"][name]) for v in stacked["levels"].values()
                        if name in (v.get("parts") or {})])


def puzzle(stacked: dict, footprint, grids=None, prior=None, aligned: tuple = (),
           window: float = 35,
           scale: float = FT, keys: dict | None = None, res: float = 2.0, beam: int = 14):
    """The sheets of a building in parts, laid out together inside its footprint.

    Two sheets that draw no match line still tile: on one level they cover the footprint
    between them and do not overlap. Fitting the biggest one alone puts it in the middle of
    a footprint it only half fills, and nothing slid in afterwards can be right. So every
    piece (the sheets already joined count as one) is tried in turn at the places it covers
    most free footprint, keeping the best few layouts so far. A sheet of the sixth floor
    belongs where the lidar measures six storeys, so an upper level only counts footprint
    that stands high enough for it, and an open court belongs where it measures ground.
    `keys` holds where the key plan puts a part, as shares
    of the building (`sheets.key_box`); such a part stays within `KEY_SLACK_FT` of it. Returns
    `(overlap, pose, {part: shift in plan feet})`, or None.
    """
    import cv2

    loose = list(stacked["unplaced_groups"])
    levels = sorted((L for L in stacked["levels"] if int(L) >= 1), key=int)
    pieces, courts = [], {}
    joined = [n for n in stacked["groups"] if n not in loose]
    for names in [joined, *[[n] for n in loose]]:
        plate = {}
        for L in levels:
            parts = stacked["levels"][L].get("parts") or {}
            g = outline(unary_union([wkt.loads(parts[n]) for n in names if n in parts]))
            # a key plan in the corner of a sheet is not part of the building
            most = max((q.area for q in polys(g)), default=0.0)
            if most > 1:
                plate[L] = unary_union([q for q in polys(g) if q.area > 0.12 * most])
                drawn = unary_union([wkt.loads(parts[n]) for n in names if n in parts])
                courts[names[0], L] = unary_union([q for q in polys(plate[L].difference(drawn))
                                                   if q.area > 400])
        if plate:
            pieces.append((names, plate))
    if len(pieces) < 2:
        return None
    pieces.sort(key=lambda p: -max(g.area for g in p[1].values()))
    foot = outline(footprint)
    near = [a for a in aligned if prior is None
            or abs(((a - prior) + 180) % 360 - 180) <= window]
    best = None
    for theta in near or list(aligned):
        def to_plan(g, theta=theta):
            c = foot.centroid
            g = affinity.rotate(affinity.translate(g, -c.x, -c.y), -theta, origin=(0, 0))
            return affinity.scale(g, 1 / scale, 1 / scale, origin=(0, 0))

        F = to_plan(foot)
        reach = max(max(g.bounds[2] - g.bounds[0], g.bounds[3] - g.bounds[1])
                    for _, plate in pieces for g in plate.values())
        x0, y0, x1, y1 = F.buffer(reach * 0.75 + 10).bounds
        shape = (int((y1 - y0) / res) + 1, int((x1 - x0) / res) + 1)
        ground = raster_poly(F, x0, y1, res, shape).astype(np.float32)
        fits = {L: ground * 2 - 1 for L in levels}
        if grids is not None:
            row, col = np.mgrid[0:shape[0], 0:shape[1]]
            px, py = (x0 + (col + 0.5) * res) * scale, (y1 - (row + 0.5) * res) * scale
            t = math.radians(theta)
            wx = foot.centroid.x + px * math.cos(t) - py * math.sin(t)
            wy = foot.centroid.y + px * math.sin(t) + py * math.cos(t)
            r = np.clip(((grids.y1 - wy) / grids.res).astype(int), 0, grids.ndsm.shape[0] - 1)
            c = np.clip(((wx - grids.x0) / grids.res).astype(int), 0, grids.ndsm.shape[1] - 1)
            tall = np.nan_to_num(grids.ndsm[r, c])
            for L in levels:
                least = max((int(L) - 1) * LOW_STOREY_M, 2.0)
                fits[L] = np.where(tall < least, -1.0, fits[L])
        alone = {}
        states = [(0.0, {}, {L: np.zeros(shape, np.float32) for L in levels})]
        for names, plate in pieces:
            bx0 = min(g.bounds[0] for g in plate.values())
            by1 = max(g.bounds[3] for g in plate.values())
            bx1 = max(g.bounds[2] for g in plate.values())
            by0 = min(g.bounds[1] for g in plate.values())
            size = (int((by1 - by0) / res) + 2, int((bx1 - bx0) / res) + 2)
            if size[0] >= shape[0] or size[1] >= shape[1]:
                return None
            stamp = {L: raster_poly(g, bx0, by1, res, size).astype(np.float32)
                     for L, g in plate.items()}
            for L, k in stamp.items():
                court = courts[names[0], L]
                if not court.is_empty:
                    k -= 2 * raster_poly(court, bx0, by1, res, size).astype(np.float32)
            told = [keys[n] for n in names if keys and keys.get(n)]
            allow = None
            if told:
                kx, ky = np.mean(told, axis=0)
                big = max(plate.values(), key=lambda g: g.area).envelope.centroid
                fx0, fy0, fx1, fy1 = F.bounds
                col = (fx0 + kx * (fx1 - fx0) - (big.x - bx0) - x0) / res
                row = (y1 - fy0 - ky * (fy1 - fy0) - (by1 - big.y)) / res
                rr, cc = np.mgrid[0:shape[0] - size[0] + 1, 0:shape[1] - size[1] + 1]
                allow = np.maximum(abs(rr - row), abs(cc - col)) <= KEY_SLACK_FT / res
            here = sum(cv2.matchTemplate(fits[L].astype(np.float32), k, cv2.TM_CCORR)
                       for L, k in stamp.items())
            alone[names[0]] = (here, bx0, by1)
            grown = []
            for score, where, taken in states:
                field = sum(cv2.matchTemplate(np.where(taken[L] > 0, np.minimum(fits[L], 0),
                                                     fits[L])
                                              .astype(np.float32), k, cv2.TM_CCORR)
                            for L, k in stamp.items())
                if allow is not None and allow.any():
                    field = np.where(allow, field, -1e9).astype(np.float32)
                for _ in range(6):
                    _, peak, _, (c, r) = cv2.minMaxLoc(field)
                    grown.append((score + peak, where, taken, r, c))
                    field[max(0, r - 5):r + 6, max(0, c - 5):c + 6] = -np.inf
            grown.sort(key=lambda t: -t[0])
            states = []
            for score, where, taken, r, c in grown[:beam]:
                after = dict(taken)
                for L, k in stamp.items():
                    after[L] = taken[L].copy()
                    after[L][r:r + size[0], c:c + size[1]] += np.maximum(k, 0)
                move = [x0 + c * res - bx0, y1 - r * res - by1]
                states.append((score, {**where, **dict.fromkeys(names, move)}, after))
        cells = sum(g.area for _, plate in pieces for g in plate.values()) / res ** 2
        for score, where, _ in states:
            whole = unary_union([affinity.translate(g, *where[names[0]])
                                 for names, plate in pieces for g in plate.values()])
            over = iou(whole, F)
            rank = over + 0.25 * score / cells
            if best is None or rank > best[3]:
                best = (over, theta, where, rank, F, alone, x0, y1, cells)
    if best is None:
        return None
    _, theta, where, _, F, alone, x0, y1, cells = best

    def stands(name, x, y):
        """How well one piece sits on the footprint and on what the lidar measures there."""
        here, bx0, by1 = alone[name]
        r, c = round((y1 - by1 - y) / res), round((bx0 + x - x0) / res)
        inside = 0 <= r < here.shape[0] and 0 <= c < here.shape[1]
        return 0.5 * float(here[r, c]) / cells if inside else -1.0

    # each piece in turn walks to where the whole covers the footprint best
    solid = {names[0]: unary_union(list(plate.values())).simplify(0.5) for names, plate in pieces}
    where = {k: list(v) for k, v in where.items()}
    for step in (6.0, 2.0):
        moved = True
        while moved:
            moved = False
            for names, _plate in pieces:
                rest = unary_union([affinity.translate(solid[m[0]], *where[m[0]])
                                    for m, _ in pieces if m is not names])
                x, y = where[names[0]]
                tries = [(iou(rest.union(affinity.translate(solid[names[0]], x + i, y + j)), F)
                          + stands(names[0], x + i, y + j), i == j == 0, x + i, y + j)
                         for i in (-step, 0, step) for j in (-step, 0, step)]
                top = max(tries)
                if not top[1]:
                    moved = True
                    for n in names:
                        where[n] = [top[2], top[3]]
    over = iou(unary_union([affinity.translate(g, *where[k]) for k, g in solid.items()]), F)
    # the joined sheets are the frame the others are given in
    hold = where[joined[0]] if joined and joined[0] in where else [0.0, 0.0]
    shifts = {n: [where[n][0] - hold[0], where[n][1] - hold[1]] for n in loose if n in where}
    c = foot.centroid
    turn = math.radians(theta)
    hx, hy = hold[0] * scale, hold[1] * scale
    pose = [theta, c.x + hx * math.cos(turn) - hy * math.sin(turn),
            c.y + hx * math.sin(turn) + hy * math.cos(turn), scale]
    return over, pose, shifts


def tighten(stacked: dict, arrays, pages: dict, shifts: dict, reach_ft: float = 6.0) -> dict:
    """Slide each part until the walls it shares with its neighbour lie on top of each other.

    Sheets without a match line draw past the cut, so the same rooms are on both. The
    layout is only good to a couple of feet; that strip of repeated walls is good to one
    pixel. A part that shares no walls is left where it is.
    """
    import cv2

    res = pages["res_ft"]
    of = {p["page"]: p for p in pages["pages"]}
    out = {n: list(v) for n, v in shifts.items()}
    fixed = [n for n in stacked["groups"] if n not in shifts]
    for name in sorted(shifts, key=lambda n: -_part_geom(stacked, n).area):
        votes = []
        for level, page in stacked["groups"][name].items():
            for other in fixed:
                mate = stacked["groups"][other].get(level)
                if mate is None or int(level) < 1:
                    continue
                spot = []
                for n, pg in ((other, mate), (name, page)):
                    dx, dy = stacked["page_shift"][str(pg)]
                    gx, gy = out.get(n, (0.0, 0.0))
                    ft, vp = of[pg]["ftpt"], pages["viewport"]
                    spot.append((vp[0] * ft + dx + gx, -vp[1] * ft + dy + gy))
                a, b = arrays[f"p{mate}_line"], arrays[f"p{page}_line"]
                pa, pb = arrays[f"p{mate}_plate"], arrays[f"p{page}_plate"]
                col = int(round((spot[1][0] - spot[0][0]) / res))
                row = int(round((spot[0][1] - spot[1][1]) / res))
                h, w = a.shape
                move = np.float32([[1, 0, col], [0, 1, row]])
                lines, plate = (cv2.warpAffine(m.astype(np.uint8), move, (w, h)) for m in (b, pb))
                both = cv2.erode((plate > 0).astype(np.uint8) & (pa > 0).astype(np.uint8),
                                 np.ones((5, 5), np.uint8))
                n = int(reach_ft / res)
                rows, cols = np.nonzero(both)
                if len(rows) < 400 / res ** 2:
                    continue
                r0, r1, c0, c1 = rows.min(), rows.max() + 1, cols.min(), cols.max() + 1
                r0, c0, r1, c1 = max(r0, n), max(c0, n), min(r1, h - n), min(c1, w - n)
                if r1 - r0 < 4 or c1 - c0 < 4:
                    continue
                stamp = cv2.GaussianBlur((lines[r0:r1, c0:c1] * both[r0:r1, c0:c1])
                                         .astype(np.float32), (0, 0), 1.0)
                field = cv2.GaussianBlur(a.astype(np.float32), (0, 0), 1.0)
                match = cv2.matchTemplate(field[r0 - n:r1 + n, c0 - n:c1 + n], stamp,
                                          cv2.TM_CCORR_NORMED)
                _, peak, _, (cx, cy) = cv2.minMaxLoc(match)
                votes.append((peak, (cx - n) * res, -(cy - n) * res))
        if votes and max(votes)[0] > 0.45:
            _, dx, dy = max(votes)
            out[name] = [out[name][0] + dx, out[name][1] + dy]
        fixed.append(name)
    return out


def _place_loose(stacked, loose, fit_geom, footprint, pose) -> dict:
    """Slide each unjoined part to where it fills footprint area nothing else covers."""
    import cv2

    theta, tx, ty, scale = pose

    def to_plan(g):
        g = affinity.translate(g, -tx, -ty)
        g = affinity.rotate(g, -theta, origin=(0, 0))
        return affinity.scale(g, 1 / scale, 1 / scale, origin=(0, 0))

    free_frame = to_plan(outline(footprint))
    taken = outline(fit_geom)
    res = 1.0
    out: dict[str, dict] = {}
    for name in loose:
        template = outline(_part_geom(stacked, name))
        if template.is_empty:
            continue
        x0, y0, x1, y1 = unary_union([free_frame, template]).buffer(40).bounds
        shape = (int((y1 - y0) / res) + 1, int((x1 - x0) / res) + 1)
        score = raster_poly(free_frame.difference(taken), x0, y1, res,
                            shape).astype(np.float32) * 2 - 1       # +1 free, -1 taken
        tx0, ty0, tx1, ty1 = template.bounds
        tshape = (int((ty1 - ty0) / res) + 1, int((tx1 - tx0) / res) + 1)
        stamp = raster_poly(template, tx0, ty1, res, tshape).astype(np.float32)
        if stamp.shape[0] >= shape[0] or stamp.shape[1] >= shape[1] or stamp.sum() <= 0:
            continue
        _, peak, _, loc = cv2.minMaxLoc(cv2.matchTemplate(score, stamp, cv2.TM_CCORR))
        shift = [x0 + loc[0] * res - tx0, y1 - loc[1] * res - ty1]
        out[name] = dict(shift_ft=shift, fill=float(peak / stamp.sum()))
        taken = taken.union(affinity.translate(template, *shift))
    return out


def _snap_to_lidar(plan_outline, pose, grids, reach: float, footprint=None,
                   max_fit_loss: float = 0.02):
    """Nudge the placed plan onto the lidar's building cells. Mapped footprints drift.

    The lidar's "built" mask is every cell over 2.5 m, so it also holds the neighbours
    and the tree canopy. Left to itself the nudge will happily slide a building several
    metres into the next one for a fraction of a point of lidar overlap. UH's mapped
    footprint is surveyed and the mask is a proxy, so the footprint wins ties: a nudge
    that costs more than `max_fit_loss` of footprint IoU is refused, however much lidar
    it gains. Pass `footprint=None` to nudge without that check.
    """
    import cv2

    theta, tx, ty, scale = pose
    placed = transform(plan_outline, *pose)
    x0, y0, x1, y1 = placed.buffer(reach + 6).bounds
    r0, c0 = int((grids.y1 - y1) / grids.res), int((x0 - grids.x0) / grids.res)
    rows = int((y1 - y0) / grids.res) + 1
    cols = int((x1 - x0) / grids.res) + 1
    if r0 < 0 or c0 < 0:
        return None, None, None
    height = grids.ndsm[r0:r0 + rows, c0:c0 + cols]
    if height.shape != (rows, cols):
        return None, None, None
    built = cv2.morphologyEx((height > 2.5).astype(np.uint8), cv2.MORPH_CLOSE,
                             np.ones((5, 5), np.uint8)).astype(np.float32)

    def score(dtheta, dx, dy):
        q = affinity.rotate(placed, dtheta, origin=placed.centroid)
        q = affinity.translate(q, dx, dy)
        m = raster_poly(q, x0, y1, grids.res, built.shape).astype(np.float32)
        union = ((m + built) > 0).sum()
        return float((m * built).sum() / union) if union else 0.0

    F = outline(footprint) if footprint is not None else None
    floor_iou = (iou(placed, F) - max_fit_loss) if F is not None else 0.0

    def keeps_footprint(dtheta, dx, dy) -> bool:
        if F is None:
            return True
        q = affinity.rotate(placed, dtheta, origin=placed.centroid)
        return iou(affinity.translate(q, dx, dy), F) >= floor_iou

    before = score(0, 0, 0)
    best = (before, 0.0, 0.0, 0.0)
    for dtheta in (-1.0, -0.5, 0.0, 0.5, 1.0):
        for dx in np.arange(-reach, reach + 0.01, 0.5):
            for dy in np.arange(-reach, reach + 0.01, 0.5):
                s = score(dtheta, dx, dy)
                if s > best[0] + 1e-4 and keeps_footprint(dtheta, dx, dy):
                    best = (s, dtheta, dx, dy)
    _, dtheta, dx, dy = best
    for ddx in (-0.25, 0, 0.25):
        for ddy in (-0.25, 0, 0.25):
            s = score(dtheta, dx + ddx, dy + ddy)
            if s > best[0] and keeps_footprint(dtheta, dx + ddx, dy + ddy):
                best = (s, dtheta, dx + ddx, dy + ddy)
    after, dtheta, dx, dy = best
    if after <= before + 0.01:
        return None, before, after
    # rotating about the placed centroid then translating is one new (theta, tx, ty)
    c = placed.centroid
    a = math.radians(dtheta)
    ntx = math.cos(a) * (tx - c.x) - math.sin(a) * (ty - c.y) + c.x + dx
    nty = math.sin(a) * (tx - c.x) + math.cos(a) * (ty - c.y) + c.y + dy
    return (theta + dtheta, ntx, nty), before, after


def plan_labels(stacked: dict, pages: dict, scale: float = 1.0) -> list[tuple]:
    """Elevator and ground-floor restroom labels, in the stacked plan's feet."""
    by_page = {p["page"]: p.get("labels") or [] for p in pages["pages"]}
    out = []
    for part, levels in stacked["groups"].items():
        if part in stacked.get("unplaced_groups", []):
            continue
        for level, page in levels.items():
            dx, dy = stacked["page_shift"].get(str(page), (0.0, 0.0))
            for kind, x, y in by_page.get(page, []):
                if kind == "ELEV" or int(level) == 1:
                    out.append((kind, (x + dx) * scale, (y + dy) * scale))
    return out


def placed_levels(out_dir) -> dict:
    """Every level's plate as world geometry, with the stage-3 corrections applied."""
    out_dir = Path(out_dir)
    stacked = jload(out_dir / "levels.json")
    g = jload(out_dir / "georef.json")
    pose = [g["theta_deg"], g["tx"], g["ty"], g["scale_m_per_ft"]]
    out = {}
    for level, v in stacked["levels"].items():
        parts = v.get("parts") or {"": v["plate_wkt"]}
        pieces = []
        for name, w in parts.items():
            geom = wkt.loads(w)
            if name in g.get("group_place", {}):
                geom = affinity.translate(geom, *g["group_place"][name]["shift_ft"])
            pieces.append(geom)
        world = transform(unary_union(pieces), *pose)
        if level in g.get("level_shift_m", {}):
            world = affinity.translate(world, *g["level_shift_m"][level])
        out[level] = world
    return out


def placed_non(out_dir, level: str = "1"):
    """The NON fill of one level as world geometry: corridors, lobbies, open ground."""
    out_dir = Path(out_dir)
    stacked = jload(out_dir / "levels.json")
    g = jload(out_dir / "georef.json")
    v = stacked["levels"].get(level)
    if not v:
        return Polygon()
    # Same corrections as `placed_levels`: a part stage 3 slid into the footprint on its
    # own carries its corridors with it, and a level nudged in world metres takes them
    # too. Without this the gallery is cut from the walls' old position.
    gp = g.get("group_place") or {}
    non_parts = v.get("non_parts")
    if non_parts:
        pieces = [affinity.translate(wkt.loads(w), *gp[name]["shift_ft"]) if name in gp
                  else wkt.loads(w) for name, w in non_parts.items()]
        non = unary_union(pieces)
    else:
        non = wkt.loads(v["non_wkt"])
    world = transform(non, g["theta_deg"], g["tx"], g["ty"], g["scale_m_per_ft"])
    if level in g.get("level_shift_m", {}):
        world = affinity.translate(world, *g["level_shift_m"][level])
    return world


def backing(out_dir, footprint, grids) -> dict:
    """How much of the footprint the plan covers, and how much of the rest is a building.

    UH's mapped outline is older than some of its additions: a plan can run past it onto
    walls the lidar plainly measures. `standing` is the share of the plan's rooms outside
    the outline that stand over 2 m; open ground a ground-floor sheet draws round the
    building (its unassigned fill) says nothing either way and is left out.
    """
    from .drawn import crop

    levels = {k: g for k, g in placed_levels(out_dir).items() if int(k) >= 1}
    whole = unary_union(list(levels.values()))
    rooms = unary_union([g if int(k) > 1 else g.difference(placed_non(out_dir, k))
                         for k, g in levels.items()])
    past = rooms.difference(footprint.buffer(0.3))
    v = np.nan_to_num(crop(grids, unary_union([footprint, whole])).values(past)) \
        if past.area > 1 else np.ones(1)
    return dict(covers=round(whole.intersection(footprint).area / footprint.area, 3),
                standing=round(float((v > 2.0).mean()) if len(v) else 1.0, 3))
