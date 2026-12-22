"""Run the twin for one building or the whole campus, and judge the result.

Every building gets a status, because a pipeline that fits 259 buildings automatically
will get some of them wrong and the ones it got wrong have to be findable:

- `PASS`        built from its floor plans and through every gate
- `REVIEW`      built from plans, but a floor registered weakly or a part was placed by
                footprint rather than by its match line. Look at the overlay
- `FALLBACK-B`  the plan fit failed the gates, so lidar massing was used instead
- `PASS-B`      no plans published for this building, lidar massing
- `SKIP-FLAT`   lidar sees no raised structure: a field, a court, a plaza
- `ERROR`       read `status.json`

The gates are deliberately about *evidence*, not looks. Containment asks whether the
plan ended up inside the mapped footprint, coverage whether it fills it, and the lidar
IoU whether the result is where the lidar says the building is. A small low building
under tree canopy is invisible to lidar, so a strong footprint fit passes on its own.
"""

from __future__ import annotations

import csv
import time
import traceback
from pathlib import Path

import numpy as np
from shapely.ops import unary_union

from . import build as build_stage
from . import config, evidence, facade, marks, place, sheets, stack, storeys
from .data import jload, jsave, raster_poly

MIN_CONTAINMENT = 0.80
MIN_COVERAGE = 0.45
MIN_LIDAR_IOU = 0.50
SOFT_CONTAINMENT = 0.75       # a hairline miss, rescued only by a strong fit
LOW_BUILDING_M = 6.0          # under this the lidar mask cannot judge the placement
STRONG_FIT_IOU = 0.75
OFF_NORTH_FIT_IOU = 0.80
WEAK_OVERLAP = 0.70


def lidar_iou(geom, footprint, grids) -> tuple[float, float]:
    """Overlap of the model's plan view with the cells lidar calls raised structure.

    Returns the overlap and the median height of the raised cells, because the two have
    to be read together: the mask is `nDSM > 2.5 m`, so a single-storey building with a
    tree over it cannot score well however exactly the plan was placed.
    """
    import cv2

    whole = unary_union([footprint, geom])
    x0, y0, x1, y1 = whole.buffer(6).bounds
    r0, c0 = int((grids.y1 - y1) / grids.res), int((x0 - grids.x0) / grids.res)
    rows = int((y1 - y0) / grids.res) + 1
    cols = int((x1 - x0) / grids.res) + 1
    if r0 < 0 or c0 < 0:
        return 0.0
    height = grids.ndsm[r0:r0 + rows, c0:c0 + cols]
    if height.size == 0:
        return 0.0
    built = cv2.morphologyEx((height > 2.5).astype(np.uint8), cv2.MORPH_CLOSE,
                             np.ones((5, 5), np.uint8)).astype(bool)
    built &= raster_poly(footprint.buffer(4), x0, y1, grids.res, height.shape).astype(bool)
    model = raster_poly(geom, x0, y1, grids.res, height.shape).astype(bool)
    union = (built | model).sum()
    iou = float((built & model).sum() / union) if union else 0.0
    raised = height[built & model]
    return iou, float(np.median(raised)) if raised.size else 0.0


def run_one(number: str, ws, grids, ortho, footprints: dict, doors: dict,
            redo: bool = False, keep_blend: bool = False, bevel: bool = True) -> dict:
    """Run all five stages for one building and judge the outcome."""
    started = time.time()
    entry = footprints[number]
    footprint = entry["geom"]
    status = dict(number=number, name=entry["name"], footprint_parts=entry["parts"])
    cfg = config.load(number, ws.configs, buildings=getattr(ws, "styles", None))
    out_dir = ws.dir(number)
    wanted = cfg.get("tier", "auto")
    tier = ("A" if ws.has_pdf(number) else "B") if wanted == "auto" else wanted
    status["tier_requested"] = tier
    if cfg.get("evidence"):
        status["evidence"] = {k: cfg["evidence"].get(k) for k in ("sheet", "confidence")}
    # The data rule: a plan is only used to build a building once a photograph has said
    # whether its corridors are open to the air. The plan cannot say. Get it wrong and a
    # whole glazed wall sits metres from where it belongs - at the plate edge instead of
    # at the back of an open gallery - so this is refused rather than guessed.
    if tier == "A" and wanted == "auto" and not evidence.corridors_known(cfg):
        status["fallback"] = (
            "lidar massing instead of the plan: no photograph says whether the "
            "corridors are open to the air or enclosed, and the plan cannot say")
        status["needs"] = "corridors"
        tier = "B"
    # A photograph said the ground is open; it did not say which wall it is open behind.
    # UH's survey does: `openground` names the walls with walking surface running along
    # the inside of them. The sheet's own `open_ground_faces` wins where it has one.
    if cfg.get("facade", {}).get("open_ground_from_non") \
            and not cfg["facade"].get("open_ground_faces"):
        from ..openground import faces_from_survey, geom_reader

        walk = ws.walkways() if hasattr(ws, "walkways") else None
        faces = faces_from_survey(footprint, geom_reader(walk)) if walk is not None else []
        cfg["facade"]["open_ground_faces"] = faces
        cfg["facade"]["open_ground_faces_source"] = "survey"
        if not faces:
            status["open_ground"] = ("no wall has UH's surveyed walking surface along most"
                                     " of it, so the ground floor is left closed")
    if cfg.get("facade", {}).get("open_ground_faces"):
        status["open_ground_faces"] = list(cfg["facade"]["open_ground_faces"])
    origin = ws.frame()["origin"]
    pbr = ws.root / "cache" / "assets" / "pbr"
    pbr_dir = pbr if (pbr / "concrete_albedo.jpg").exists() else None
    info: dict = {}

    try:
        if tier == "A":
            if redo or not (out_dir / "pages.json").exists():
                sheets.parse(number, ws.pdf(number), out_dir, cfg)
            stacked = stack.register(number, out_dir, cfg)
            points = ws.anchors(footprints).get(number, []) if hasattr(ws, "anchors") else []
            fitted = place.georef(number, out_dir, cfg, grids, footprint, points)
            levels = {k: v for k, v in place.placed_levels(out_dir).items()
                      if int(k) >= 1 and not v.is_empty}
            if not levels:
                raise RuntimeError("NO_PLAN: no floor above ground was placed")
            whole = unary_union(list(levels.values()))
            fit_lidar = lidar_iou(whole, footprint, grids)
            status.update(
                containment=round(whole.intersection(footprint.buffer(1.5)).area
                                  / max(whole.area, 1e-6), 3),
                coverage=round(whole.intersection(footprint).area / footprint.area, 3),
                fit_iou=round(fitted["iou"], 3),
                lidar_iou=round(fit_lidar[0], 3), lidar_h=round(fit_lidar[1], 1),
                north=fitted.get("north_prior"), theta=round(fitted["theta_deg"], 1),
                unplaced=stacked["unplaced_groups"], levels=len(levels))
            weak = [k for k, v in stacked["registration"].items()
                    if v.get("overlap", 1) < WEAK_OVERLAP]
            status["weak_registration"] = weak

            # Why a fit is accepted, kept as separate reasons so a rejection says which
            # evidence was missing instead of "failed QA".
            strong_fit = status["fit_iou"] >= STRONG_FIT_IOU
            held = status["containment"] >= MIN_CONTAINMENT or (
                status["containment"] >= SOFT_CONTAINMENT and strong_fit)
            fills = status["coverage"] >= MIN_COVERAGE
            # The lidar mask is nDSM > 2.5 m, so it cannot place a low building: a
            # single storey under a tree scores badly however exactly the plan sits.
            low = status["lidar_h"] < LOW_BUILDING_M
            agrees = status["lidar_iou"] >= MIN_LIDAR_IOU or strong_fit or low
            shape_ok = held and fills and agrees
            status["gates"] = dict(contained=held, fills=fills, lidar_agrees=agrees,
                                   lidar_too_low_to_judge=low)
            drift = (abs(((fitted["theta_deg"] - fitted["north_prior"]) + 180) % 360 - 180)
                     if fitted.get("north_prior") is not None else 0.0)
            status["north_dev"] = round(drift, 1)
            # Far from the north arrow on a weak fit: probably the wrong pose. Unless
            # the pose squares the plan to UH's mapped footprint, which is surveyed --
            # then the drift says the arrow was misread, not that the fit is wrong.
            squared = bool(fitted.get("axis_aligned"))
            status["squared"] = squared
            off_north = drift > 45 and status["fit_iou"] < OFF_NORTH_FIT_IOU and not squared
            if off_north:
                shape_ok = False
            ok = shape_ok and not stacked["unplaced_groups"]
            if (shape_ok and stacked["unplaced_groups"] and status["fit_iou"] >= 0.8
                    and status["containment"] >= 0.9):
                ok = True
                weak = weak + ["parts placed by footprint: "
                               + ",".join(stacked["unplaced_groups"])]

            if not ok and wanted != "A":
                missed = [why for flag, why in (
                    (held, f"only {status['containment']:.0%} of the plan lands inside "
                           "the mapped footprint"),
                    (fills, f"the plan covers only {status['coverage']:.0%} of the "
                            "footprint"),
                    (agrees, f"the lidar puts the building elsewhere "
                             f"(IoU {status['lidar_iou']:.2f})"),
                    (not stacked["unplaced_groups"],
                     "sheet parts that no match line placed: "
                     + ",".join(stacked["unplaced_groups"])),
                    (not off_north,
                     f"the fit turned {drift:.0f} deg off the sheet's north arrow "
                     f"on a weak fit (IoU {status['fit_iou']:.2f}), and does not "
                     "square the plan to the mapped footprint either"),
                ) if not flag]
                status["fallback"] = ("lidar massing instead of the plan: "
                                      + "; ".join(missed))
                tier = "B"
            else:
                measured = storeys.heights(number, out_dir, cfg, grids, footprint, levels)
                # the NON fill of every level: the ground floor's open area, and the
                # open galleries on the floors above
                non = {L: place.placed_non(out_dir, L) for L in levels}
                status["heights"] = dict(
                    grade=round(measured["grade"], 2),
                    floor_to_floor=round(measured["floor_to_floor_m"], 2),
                    roofs={L: (round(r["roof"], 1) if r["roof"] else None)
                           for L, r in measured["regions"].items()})
                # a frame building stands on the columns and doors UH drew, not on a rhythm
                drawn = (marks.read(ws.pdf(number), out_dir)
                         if cfg["facade"].get("frame") else None)
                info = build_stage.build(
                    number, "A", out_dir, cfg, grids, ortho, footprint, origin,
                    pbr_dir=pbr_dir, levels=levels, storeys=measured, non=non,
                    doors=doors.get(number, []), keep_blend=keep_blend, bevel=bevel,
                    marks=drawn)
                status["status"] = "PASS" if ok and not weak else "REVIEW"
                if weak:
                    status["why"] = "weak floor registration: " + ", ".join(weak)

        if tier == "B":
            steps = storeys.massing_steps(number, cfg, grids, footprint)
            grade = grids.grade(footprint)[0]
            info = build_stage.build(number, "B", out_dir, cfg, grids, ortho, footprint,
                                     origin, pbr_dir=pbr_dir, steps=steps,
                                     doors=doors.get(number, []),
                                     keep_blend=keep_blend, bevel=bevel)
            status.setdefault("status", "PASS-B" if "fallback" not in status
                              else "FALLBACK-B")
            status["lidar_iou_footprint"] = round(
                lidar_iou(footprint, footprint, grids)[0], 3)
            status["heights"] = dict(grade=round(grade, 2),
                                     steps=[round(h - grade, 2) for _, h in steps])

        status["tier"] = tier
        status["build"] = {k: info.get(k) for k in ("faces", "main_roof_m", "roofs", "glb")}
        # Both paths panelise their walls, so both can take a mapped door. What is
        # reported is what the facade actually cut, not what the map holds: a door
        # point more than a bay away from any wall is dropped by `wall`.
        mapped = len(doors.get(number, []))
        placed = int((info or {}).get("doors_placed") or 0)
        status["doors"] = placed
        if mapped > placed:
            status["doors_not_placed"] = mapped - placed
        # Whether a photograph stands behind the openings this facade has. A plan-built
        # building always has one -- `corridors` is what lets the plan be used at all --
        # but lidar massing is built for any footprint, and where no style sheet exists
        # the bay rhythm and window ratio are the config's named defaults, which is a
        # guess by the project's own rule. `into_world.built` reads this and refuses
        # such a model, so the guess cannot reach the rover's corridor.
        kinds = (info or {}).get("kinds") or {}
        status["glazed"] = bool(kinds.get(facade.GLASS))
        status["evidence_backed"] = bool((status.get("evidence") or {}).get("sheet"))
        try:
            overlay(number, out_dir, footprint, grids, ortho)
        except Exception as e:
            status["overlay_error"] = str(e)[:200]
    except Exception as e:
        text = traceback.format_exc()
        if "NO_STRUCTURE" in text:
            status["status"] = "SKIP-FLAT"
            status["why"] = "lidar sees no raised structure here"
        else:
            status["status"] = "ERROR"
            status["error"] = f"{type(e).__name__}: {e}"[:400]
            status["traceback"] = text[-1200:]
    status["seconds"] = round(time.time() - started, 1)
    jsave(status, out_dir / "status.json")
    return status


def overlay(number: str, out_dir, footprint, grids, ortho, path=None) -> str:
    """The QA picture: what was placed, over what the data says is there.

    Yellow is UH's mapped footprint, the colours are the floors read off the plans, and
    the white contours are lidar height every 3 m. With aerial imagery in the cache it
    sits on the photograph; without it, on a shaded height map, which is enough to see
    a building fitted 90 degrees out.
    """
    import cv2

    from .data import polys

    out_dir = Path(out_dir)
    levels = place.placed_levels(out_dir) if (out_dir / "georef.json").exists() else {}
    whole = unary_union([footprint] + [g for g in levels.values() if not g.is_empty])
    x0, y0, x1, y1 = whole.buffer(15).bounds
    res = ortho.index["res"] if ortho.ok else 0.25
    image = ortho.crop(x0, y0, x1, y1) if ortho.ok else None
    if image is None:
        w = max(1, int((x1 - x0) / res))
        h = max(1, int((y1 - y0) / res))
        image = np.full((h, w, 3), 60, np.uint8)
    r0, c0 = int((grids.y1 - y1) / grids.res), int((x0 - grids.x0) / grids.res)
    height = grids.ndsm[max(0, r0):max(0, r0) + int((y1 - y0) / grids.res),
                        max(0, c0):max(0, c0) + int((x1 - x0) / grids.res)]
    if height.size:
        height = cv2.resize(height, (image.shape[1], image.shape[0]),
                            interpolation=cv2.INTER_NEAREST)
        if not ortho.ok:
            shade = np.clip(height / max(height.max(), 1.0) * 190 + 45, 0, 255).astype(np.uint8)
            image = cv2.applyColorMap(shade, cv2.COLORMAP_BONE)
        for level in range(3, 60, 3):
            mask = (cv2.medianBlur((height > level).astype(np.uint8) * 255, 5) > 0)
            cnts, _ = cv2.findContours(mask.astype(np.uint8), cv2.RETR_LIST,
                                       cv2.CHAIN_APPROX_SIMPLE)
            cv2.drawContours(image, cnts, -1, (255, 255, 255), 1)

    def draw(geom, colour, width=2):
        for p in polys(geom):
            for ring in [p.exterior, *p.interiors]:
                pts = np.array([((x - x0) / res, (y1 - y) / res) for x, y in ring.coords],
                               np.int32)
                cv2.polylines(image, [pts], True, colour, width, cv2.LINE_AA)

    draw(footprint, (0, 255, 255), 2)
    palette = [(60, 60, 255), (60, 200, 60), (255, 120, 0), (200, 0, 200),
               (0, 140, 255), (255, 255, 0)]
    for i, (level, geom) in enumerate(sorted(levels.items(), key=lambda t: int(t[0]))):
        if int(level) >= 1:
            draw(geom, palette[i % len(palette)], 2)
    scale = 900 / max(image.shape[:2])
    if scale < 1:
        image = cv2.resize(image, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
    target = str(path or out_dir / "overlay.jpg")
    cv2.imwrite(target, image, [cv2.IMWRITE_JPEG_QUALITY, 88])
    return target


def run(numbers, ws, redo: bool = False, keep_blend: bool = False, bevel: bool = True,
        progress=print) -> list[dict]:
    """Run a list of buildings in this process, reporting as each one lands."""
    grids = ws.grids()
    ortho = ws.ortho()
    footprints = ws.footprints()
    doors = ws.doors()
    out = []
    for i, number in enumerate(numbers, 1):
        if number not in footprints:
            progress(f"{number}: not a mapped building number")
            continue
        status = run_one(number, ws, grids, ortho, footprints, doors, redo,
                         keep_blend, bevel)
        out.append(status)
        note = status.get("why") or status.get("fallback") or status.get("error") or ""
        progress(f"[{i}/{len(numbers)}] {number:7s} {status.get('status', '?'):11s}"
                 f" {status.get('name', '')[:30]:30s} {note[:70]}")
    return out


def summarise(ws, path=None) -> dict:
    """Collect every status into one CSV and count the outcomes."""
    rows = []
    for d in sorted(ws.out.glob("*/status.json")):
        s = jload(d)
        if s:
            rows.append(s)
    keys = ["number", "name", "status", "tier", "needs", "fallback", "why",
            "containment", "coverage", "fit_iou", "lidar_iou", "lidar_iou_footprint",
            "levels", "theta", "north", "north_dev", "squared", "doors",
            "open_ground_faces", "open_ground", "seconds"]
    target = Path(path or ws.out / "status.csv")
    with open(target, "w", newline="") as f:
        w = csv.DictWriter(f, keys, extrasaction="ignore")
        w.writeheader()
        for r in rows:
            w.writerow(r)
    counts: dict[str, int] = {}
    for r in rows:
        counts[r.get("status", "?")] = counts.get(r.get("status", "?"), 0) + 1
    return dict(csv=str(target), counts=counts, total=len(rows),
                faces=sum((r.get("build") or {}).get("faces") or 0 for r in rows))


__all__ = ["facade", "lidar_iou", "overlay", "run", "run_one", "summarise"]
